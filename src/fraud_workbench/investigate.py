"""Two-baseline anomaly triage and segment attribution."""

from __future__ import annotations

from typing import Any

import duckdb

from fraud_workbench.db import quote_ident
from fraud_workbench.dimensions import discover_dimensions
from fraud_workbench.evidence import EvidenceLog
from fraud_workbench.metrics import (
    amount_expr,
    detect_partial_periods,
    fraud_expr,
    median,
    period_trunc_sql,
    robust_z,
)
from fraud_workbench.reports import human_approval_checklist
from fraud_workbench.schema_map import SchemaMap
from fraud_workbench.views import create_unified_view

METRIC_FLOORS = {
    "volume": 1.0,
    "amount": 1.0,
    "fraud_count": 1.0,
    "fraud_amount": 1.0,
}
MIN_ABS_LIFT = {
    "volume": 1.0,
    "amount": 1.0,
    "fraud_count": 2.0,
    "fraud_amount": 1.0,
}


def series_floors(series: list[dict[str, Any]]) -> dict[str, float]:
    """Scale MAD floors to the observed series so sparse zeros cannot explode z."""
    floors: dict[str, float] = {}
    for metric, base in METRIC_FLOORS.items():
        values = [float(r.get(metric) or 0.0) for r in series]
        positives = [v for v in values if v > 0]
        typical = median(positives) if positives else 0.0
        if metric in {"fraud_count", "volume"}:
            floors[metric] = max(base, 0.5 * typical if typical else base)
        else:
            floors[metric] = max(base, 0.35 * typical if typical else base)
    return floors


def _daily_sql(schema: SchemaMap, period: str) -> str:
    trunc = period_trunc_sql(period)
    fraud = fraud_expr(schema)
    amt = amount_expr()
    view = quote_ident(schema.view_name)
    return f"""
        SELECT
          {trunc} AS period,
          COUNT(*) AS volume,
          SUM({amt}) AS amount,
          SUM({fraud}) AS fraud_count,
          SUM(CASE WHEN {fraud} = 1 THEN {amt} ELSE 0 END) AS fraud_amount,
          MIN("timestamp") AS min_ts,
          MAX("timestamp") AS max_ts
        FROM {view}
        WHERE "timestamp" IS NOT NULL
        GROUP BY 1
        ORDER BY 1
    """


def score_period_anomalies(
    series: list[dict[str, Any]],
    *,
    recent_window: int = 7,
    older_gap: int = 7,
    older_window: int = 28,
    z_threshold: float = 3.5,
    exclude_periods: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Score each complete period against a recent and an older baseline."""
    exclude = exclude_periods or set()
    scored: list[dict[str, Any]] = []
    complete = [row for row in series if str(row["period"])[:10] not in exclude]
    metrics = ("volume", "amount", "fraud_count", "fraud_amount")
    floors = series_floors(complete)

    for idx, row in enumerate(complete):
        recent = complete[max(0, idx - recent_window) : idx]
        older_end = max(0, idx - older_gap)
        older_start = max(0, older_end - older_window)
        older = complete[older_start:older_end]
        period_flags: list[dict[str, Any]] = []
        metric_scores: dict[str, Any] = {}
        for metric in metrics:
            value = float(row.get(metric) or 0.0)
            recent_vals = [float(r.get(metric) or 0.0) for r in recent]
            older_vals = [float(r.get(metric) or 0.0) for r in older]
            floor = floors[metric]
            recent_score = robust_z(value, recent_vals, floor=floor)
            older_score = robust_z(value, older_vals, floor=floor)
            metric_scores[metric] = {
                "value": value,
                "recent": recent_score,
                "older": older_score,
            }
            recent_lift = value - recent_score["median"]
            older_lift = value - older_score["median"]
            min_lift = max(MIN_ABS_LIFT[metric], floor)
            if (
                recent_score["n"] >= 5
                and recent_score["z"] >= z_threshold
                and recent_lift >= min_lift
            ):
                period_flags.append(
                    {
                        "metric": metric,
                        "baseline": "recent",
                        "kind": "spike",
                        "z": recent_score["z"],
                        "value": value,
                        "baseline_median": recent_score["median"],
                    }
                )
            if (
                older_score["n"] >= 8
                and older_score["z"] >= z_threshold
                and older_lift >= min_lift
            ):
                # Slow drift: elevated vs older history, even if the recent window has caught up.
                recent_median = recent_score["median"] if recent_score["n"] else value
                if value > older_score["median"] and (
                    recent_score["n"] < 5 or recent_median >= older_score["median"]
                ):
                    period_flags.append(
                        {
                            "metric": metric,
                            "baseline": "older",
                            "kind": "drift",
                            "z": older_score["z"],
                            "value": value,
                            "baseline_median": older_score["median"],
                        }
                    )
        scored.append(
            {
                "period": str(row["period"])[:10],
                "metrics": {m: float(row.get(m) or 0.0) for m in metrics},
                "scores": metric_scores,
                "flags": period_flags,
                "is_anomaly": bool(period_flags),
            }
        )
    return scored


def _segment_sql(
    schema: SchemaMap,
    dimension: str,
    period: str,
    period_value: str,
) -> str:
    trunc = period_trunc_sql(period)
    fraud = fraud_expr(schema)
    amt = amount_expr()
    view = quote_ident(schema.view_name)
    dim = quote_ident(dimension)
    return f"""
        SELECT
          CAST({dim} AS VARCHAR) AS segment,
          COUNT(*) AS volume,
          SUM({amt}) AS amount,
          SUM({fraud}) AS fraud_count,
          SUM(CASE WHEN {fraud} = 1 THEN {amt} ELSE 0 END) AS fraud_amount
        FROM {view}
        WHERE {trunc} = DATE '{period_value}'
        GROUP BY 1
        ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC, segment
    """


def attribute_segments(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    evidence: EvidenceLog,
    *,
    period: str,
    period_value: str,
    baseline_periods: list[str],
    dimensions: list[str],
    top_n: int = 8,
) -> dict[str, Any]:
    attributions: list[dict[str, Any]] = []
    for dimension in dimensions:
        current_sql = _segment_sql(schema, dimension, period, period_value)
        current_rows = evidence.run(
            con,
            f"segment_{dimension}_{period_value}",
            current_sql,
            {"dimension": dimension, "period": period_value},
        )
        baseline_map: dict[str, dict[str, float]] = {}
        if baseline_periods:
            in_list = ", ".join(f"DATE '{p}'" for p in baseline_periods)
            trunc = period_trunc_sql(period)
            fraud = fraud_expr(schema)
            amt = amount_expr()
            base_sql = f"""
                SELECT
                  CAST({quote_ident(dimension)} AS VARCHAR) AS segment,
                  COUNT(*) * 1.0 / {len(baseline_periods)} AS volume,
                  SUM({amt}) * 1.0 / {len(baseline_periods)} AS amount,
                  SUM({fraud}) * 1.0 / {len(baseline_periods)} AS fraud_count,
                  SUM(CASE WHEN {fraud} = 1 THEN {amt} ELSE 0 END) * 1.0 / {len(baseline_periods)} AS fraud_amount
                FROM {quote_ident(schema.view_name)}
                WHERE {trunc} IN ({in_list})
                GROUP BY 1
            """
            base_rows = evidence.run(
                con,
                f"segment_baseline_{dimension}_{period_value}",
                base_sql,
                {"dimension": dimension, "baseline_periods": baseline_periods},
            )
            baseline_map = {
                str(r["segment"]): {
                    "volume": float(r["volume"] or 0),
                    "amount": float(r["amount"] or 0),
                    "fraud_count": float(r["fraud_count"] or 0),
                    "fraud_amount": float(r["fraud_amount"] or 0),
                }
                for r in base_rows
            }

        ranked = []
        total_excess_fraud = 0.0
        total_excess_amount = 0.0
        for row in current_rows:
            key = str(row["segment"])
            base = baseline_map.get(
                key, {"volume": 0.0, "amount": 0.0, "fraud_count": 0.0, "fraud_amount": 0.0}
            )
            excess_fraud = float(row["fraud_count"] or 0) - base["fraud_count"]
            excess_amount = float(row["fraud_amount"] or 0) - base["fraud_amount"]
            excess_volume = float(row["volume"] or 0) - base["volume"]
            ranked.append(
                {
                    "segment": key,
                    "volume": int(row["volume"] or 0),
                    "amount": float(row["amount"] or 0),
                    "fraud_count": float(row["fraud_count"] or 0),
                    "fraud_amount": float(row["fraud_amount"] or 0),
                    "excess_fraud_count": excess_fraud,
                    "excess_fraud_amount": excess_amount,
                    "excess_volume": excess_volume,
                }
            )
            total_excess_fraud += max(excess_fraud, 0.0)
            total_excess_amount += max(excess_amount, 0.0)

        ranked.sort(
            key=lambda r: (r["excess_fraud_amount"], r["excess_fraud_count"], r["excess_volume"]),
            reverse=True,
        )
        top = ranked[:top_n]
        top3_fraud = sum(max(r["excess_fraud_count"], 0.0) for r in ranked[:3])
        top3_amount = sum(max(r["excess_fraud_amount"], 0.0) for r in ranked[:3])
        fraud_share = (top3_fraud / total_excess_fraud) if total_excess_fraud else 0.0
        amount_share = (top3_amount / total_excess_amount) if total_excess_amount else 0.0
        meaningful_excess = total_excess_fraud >= 2.0 or total_excess_amount >= 50.0
        pattern = (
            "concentrated"
            if meaningful_excess and max(fraud_share, amount_share) >= 0.6
            else "broad"
        )
        attributions.append(
            {
                "dimension": dimension,
                "pattern": pattern,
                "top3_excess_fraud_share": fraud_share,
                "top3_excess_amount_share": amount_share,
                "top_segments": top,
                "sql": " ".join(current_sql.split()),
            }
        )
    concentrated = [a for a in attributions if a["pattern"] == "concentrated"]
    overall = "concentrated" if concentrated else "broad"
    return {
        "period": period_value,
        "overall_pattern": overall,
        "dimensions": attributions,
    }


def run_investigation(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    *,
    period: str = "day",
    recent_window: int = 7,
    older_window: int = 28,
    z_threshold: float = 3.5,
) -> dict[str, Any]:
    create_unified_view(con, schema)
    evidence = EvidenceLog()
    daily_sql = _daily_sql(schema, period)
    series = evidence.run(
        con,
        "period_metrics",
        daily_sql,
        {"period": period, "view": schema.view_name},
    )
    partial = detect_partial_periods(series, period=period)
    evidence.queries.append(
        evidence.queries[-1].__class__(
            name="partial_period_assessment",
            sql="derived from period_metrics max_ts / volume vs median",
            parameters={"period": period},
            result=partial,
        )
    )
    exclude = set(partial["exclude_from_scoring"])
    scored = score_period_anomalies(
        series,
        recent_window=recent_window,
        older_window=older_window,
        z_threshold=z_threshold,
        exclude_periods=exclude,
    )
    anomalies = [row for row in scored if row["is_anomaly"]]
    dims = discover_dimensions(con, schema)
    complete_periods = [
        str(r["period"])[:10]
        for r in series
        if str(r["period"])[:10] not in exclude
    ]
    attributions = []
    anomaly_by_period = {a["period"]: a for a in anomalies}
    target_periods = [a["period"] for a in anomalies[-5:]]
    if not target_periods and complete_periods:
        target_periods = [complete_periods[-1]]
    older_gap = recent_window
    for period_value in target_periods:
        idx = complete_periods.index(period_value) if period_value in complete_periods else 0
        flags = (anomaly_by_period.get(period_value) or {}).get("flags") or []
        has_spike = any(flag.get("kind") == "spike" for flag in flags)
        if has_spike or not flags:
            baseline = complete_periods[max(0, idx - recent_window) : idx]
            baseline_kind = "recent"
        else:
            older_end = max(0, idx - older_gap)
            older_start = max(0, older_end - older_window)
            baseline = complete_periods[older_start:older_end]
            baseline_kind = "older"
        attributed = attribute_segments(
            con,
            schema,
            evidence,
            period=period,
            period_value=period_value,
            baseline_periods=baseline,
            dimensions=dims["categorical"][:12],
        )
        attributed["baseline_kind"] = baseline_kind
        attributed["baseline_periods"] = baseline
        attributions.append(attributed)

    return {
        "dataset_name": schema.dataset_name,
        "view_name": schema.view_name,
        "period": period,
        "parameters": {
            "recent_window": recent_window,
            "older_window": older_window,
            "z_threshold": z_threshold,
        },
        "partial_periods": partial,
        "dimensions": dims,
        "series": series,
        "scored_periods": scored,
        "anomalies": anomalies,
        "attributions": attributions,
        "evidence": evidence.to_list(),
    }


def investigation_markdown(findings: dict[str, Any]) -> str:
    findings.setdefault("report_meta", {})["evidence_preview_limit"] = 12
    lines = [
        f"# Investigation — {findings['dataset_name']}",
        "",
        f"- View: `{findings['view_name']}`",
        f"- Period grain: `{findings['period']}`",
        f"- Anomalies flagged: **{len(findings['anomalies'])}**",
        "",
        "## Partial-period flags",
        "",
    ]
    flags = findings["partial_periods"].get("flags") or []
    if flags:
        for flag in flags:
            lines.append(f"- {flag}")
        excluded = findings["partial_periods"].get("exclude_from_scoring") or []
        if excluded:
            lines.append(f"- Excluded from anomaly scoring: {', '.join(excluded)}")
    else:
        lines.append("- None. Trailing periods look complete.")
    lines.extend(["", "## Anomalies", ""])
    if not findings["anomalies"]:
        lines.append("No period exceeded the two-baseline MAD z-score threshold.")
    for anomaly in findings["anomalies"]:
        lines.append(f"### {anomaly['period']}")
        lines.append("")
        for flag in anomaly["flags"]:
            lines.append(
                f"- {flag['kind']} on `{flag['metric']}` vs {flag['baseline']} baseline: "
                f"value={flag['value']:.4g}, median={flag['baseline_median']:.4g}, z={flag['z']:.2f}"
            )
        lines.append("")
    lines.extend(["## Segment attribution", ""])
    for attr in findings["attributions"]:
        baseline_kind = attr.get("baseline_kind") or "recent"
        lines.append(
            f"### Period {attr['period']} — {attr['overall_pattern']} "
            f"(vs {baseline_kind} baseline)"
        )
        lines.append("")
        for dim in attr["dimensions"][:6]:
            lines.append(
                f"- `{dim['dimension']}`: {dim['pattern']} "
                f"(top-3 excess fraud share {dim['top3_excess_fraud_share']:.0%})"
            )
            for seg in dim["top_segments"][:3]:
                lines.append(
                    f"  - {seg['segment']}: excess fraud count {seg['excess_fraud_count']:.2f}, "
                    f"excess fraud amount {seg['excess_fraud_amount']:.2f}"
                )
        lines.append("")
    lines.extend(["## Evidence", ""])
    preview = findings["evidence"][:12]
    if len(findings["evidence"]) > 12:
        lines.append(
            f"Showing 12 of {len(findings['evidence'])} queries. "
            "Full SQL, parameters, and outputs are in `queries.json`."
        )
        lines.append("")
    for item in preview:
        lines.append(f"### {item['name']}")
        lines.append("")
        lines.append("```sql")
        lines.append(item["sql"])
        lines.append("```")
        lines.append("")
    lines.extend(["", human_approval_checklist(), ""])
    return "\n".join(lines)
