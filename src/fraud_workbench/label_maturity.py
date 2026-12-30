"""Schema-agnostic label maturity assessment.

Fraud labels often arrive late. A growing attack can hide that lag in overall
reported counts. This module records an explicit maturity assumption and looks
for lag signals that do not depend on the overall reported rate falling.
It does not invent a mature remainder when maturity is unknown.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from typing import Any

import duckdb

from fraud_workbench.db import quote_ident
from fraud_workbench.metrics import FRAUD_TRUE_SQL, fraud_expr
from fraud_workbench.schema_map import LabelMaturityConfig, SchemaMap

REPORT_TS_ALIASES = (
    "reported_at",
    "fraud_reported_at",
    "label_ts",
    "label_timestamp",
    "report_ts",
    "report_timestamp",
    "chargeback_at",
    "chargeback_ts",
    "labeled_at",
)
SECONDARY_LABEL_ALIASES = (
    "chargeback",
    "chargebacks",
    "is_chargeback",
    "cbk",
    "chargeback_flag",
)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
SEGMENT_FIELDS = ("merchant", "card_country", "counterparty", "channel")


def maturity_window_days() -> int | None:
    """Return an explicit env override. Unset means no default window."""
    raw = os.environ.get("FRAUD_LABEL_MATURITY_DAYS", "").strip()
    if not raw:
        return None
    return max(1, int(raw))


def parse_maturity_answer(answer: str | None) -> LabelMaturityConfig | None:
    text = (answer or "").strip().lower()
    if not text:
        return None
    if text in {"unknown", "unsure", "not sure"}:
        return LabelMaturityConfig(status="unknown", confirmed=True, notes=answer or "")
    if text in {"complete", "labels complete", "final", "mature"}:
        return LabelMaturityConfig(status="complete", confirmed=True, notes=answer or "")
    match = re.search(r"(\d+)", text)
    if match:
        return LabelMaturityConfig(
            status="window",
            window_days=max(1, int(match.group(1))),
            confirmed=True,
            notes=answer or "",
        )
    return None


def resolve_maturity_config(
    schema: SchemaMap,
    *,
    window_days: int | None = None,
    status: str | None = None,
) -> LabelMaturityConfig:
    if status or window_days is not None:
        resolved_status = (status or ("window" if window_days else "unknown")).strip().lower()
        if resolved_status not in {"unknown", "window", "complete"}:
            raise ValueError("maturity status must be unknown, window, or complete")
        return LabelMaturityConfig(
            status=resolved_status,  # type: ignore[arg-type]
            window_days=window_days,
            confirmed=True,
            notes="investigation override",
        )
    env_window = maturity_window_days()
    if env_window is not None:
        return LabelMaturityConfig(
            status="window",
            window_days=env_window,
            confirmed=True,
            notes="FRAUD_LABEL_MATURITY_DAYS",
        )
    cfg = schema.label_maturity or LabelMaturityConfig()
    if cfg.confirmed or cfg.status != "unknown" or cfg.window_days:
        return cfg
    for question in schema.questions:
        if question.id == "q_label_maturity" and question.answer:
            parsed = parse_maturity_answer(question.answer)
            if parsed:
                return parsed
    return cfg


def _columns(con: duckdb.DuckDBPyConnection, relation: str) -> list[str]:
    return [str(r[0]) for r in con.execute(f"DESCRIBE {quote_ident(relation)}").fetchall()]


def find_report_timestamp(con: duckdb.DuckDBPyConnection, schema: SchemaMap) -> dict[str, str] | None:
    """Find a report timestamp for the canonical label on the fact grain only.

    Related dispute tables are not treated as the fraud-label clock. A dispute
    can lag even when the investigation label is already complete.
    """
    relations = [schema.view_name, schema.base_table]
    seen: set[str] = set()
    for relation in relations:
        if relation in seen:
            continue
        seen.add(relation)
        try:
            cols = _columns(con, relation)
        except Exception:
            continue
        lowered = {c.lower(): c for c in cols}
        mapped = schema.fields.get("fraud_flag") or schema.fields.get("label")
        preferred = list(REPORT_TS_ALIASES)
        if mapped and mapped.column.lower() == "chargeback":
            preferred = ["chargeback_at", "chargeback_ts", *preferred]
        elif "fraud_reported_at" in lowered:
            preferred = ["fraud_reported_at", *preferred]
        for alias in preferred:
            if alias in lowered:
                return {"table": relation, "column": lowered[alias]}
    return None


def _flag_sql(column: str) -> str:
    return FRAUD_TRUE_SQL.format(flag=quote_ident(column))


def _daily_labels(con: duckdb.DuckDBPyConnection, schema: SchemaMap) -> list[dict[str, Any]]:
    fraud = fraud_expr(schema)
    view = quote_ident(schema.view_name)
    rows = con.execute(
        f"""
        SELECT CAST("timestamp" AS DATE) AS day,
               COUNT(*) AS n,
               SUM({fraud}) AS fraud_n
        FROM {view}
        WHERE "timestamp" IS NOT NULL
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()
    return [
        {"day": str(day)[:10], "n": int(n or 0), "fraud_n": int(fraud_n or 0)}
        for day, n, fraud_n in rows
    ]


def _week_start(day: str) -> str:
    value = datetime.fromisoformat(day).date()
    return (value - timedelta(days=value.weekday())).isoformat()


def _weekly(daily: list[dict[str, Any]], value_key: str = "fraud_n") -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = {}
    for row in daily:
        key = _week_start(row["day"])
        bucket = buckets.setdefault(key, {"week": key, "n": 0, "value": 0, "days": 0})
        bucket["n"] += int(row["n"])
        bucket["value"] += int(row.get(value_key) or 0)
        bucket["days"] += 1
    return [buckets[key] for key in sorted(buckets)]


def _complete_weeks(weeks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if weeks and weeks[-1]["days"] < 7:
        return weeks[:-1]
    return weeks


def _assess_from_report_timestamp(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    report_ts: dict[str, str],
    daily: list[dict[str, Any]],
) -> dict[str, Any]:
    table = quote_ident(report_ts["table"])
    col = quote_ident(report_ts["column"])
    ts_col = (
        quote_ident(schema.fields["timestamp"].column)
        if report_ts["table"] == schema.base_table
        else '"timestamp"'
    )
    relation = table if report_ts["table"] != schema.view_name else quote_ident(schema.view_name)
    if report_ts["table"] == schema.view_name:
        ts_col = '"timestamp"'
    lags = con.execute(
        f"""
        SELECT DATE_DIFF('day', CAST({ts_col} AS DATE), CAST({col} AS DATE)) AS lag_days
        FROM {relation}
        WHERE {col} IS NOT NULL AND {ts_col} IS NOT NULL
        """
    ).fetchall()
    lag_values = sorted(int(r[0]) for r in lags if r[0] is not None and int(r[0]) >= 0)
    if len(lag_values) < 5:
        return {
            "method": "report_timestamp_insufficient",
            "report_timestamp": report_ts,
            "immature_days": [],
            "assumptions": [
                "A report timestamp column exists, but fewer than 5 usable lags were found.",
                "No maturity-adjusted precision is estimated.",
            ],
        }
    p90 = lag_values[int(0.9 * (len(lag_values) - 1))]
    last_day = datetime.fromisoformat(daily[-1]["day"])
    cutoff = (last_day - timedelta(days=p90)).date().isoformat()
    immature = [row["day"] for row in daily if row["day"] > cutoff]
    return {
        "method": "report_timestamp",
        "report_timestamp": report_ts,
        "lag_p90_days": p90,
        "mature_through": cutoff,
        "immature_days": immature,
        "assumptions": [
            f"Reporting delay p90 is {p90} days, estimated from observed report timestamps.",
            f"Days after {cutoff} are treated as likely immature.",
            "Days on or before that cutoff are not certified mature unless a human confirmed the labels.",
            "Precision is not scaled up. Mature-only metrics exclude the likely immature days.",
        ],
    }


def find_secondary_label(
    con: duckdb.DuckDBPyConnection, schema: SchemaMap
) -> str | None:
    primary = None
    mapping = schema.fields.get("fraud_flag") or schema.fields.get("label")
    if mapping is not None:
        primary = mapping.column.lower()
    try:
        cols = _columns(con, schema.view_name)
    except Exception:
        return None
    lowered = {c.lower(): c for c in cols}
    for alias in SECONDARY_LABEL_ALIASES:
        if alias in lowered and alias != primary and lowered[alias].lower() not in {"fraud_flag", "label"}:
            return lowered[alias]
    return None


def _dual_label_signal(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    daily: list[dict[str, Any]],
) -> dict[str, Any] | None:
    secondary = find_secondary_label(con, schema)
    if not secondary:
        return None
    fraud = fraud_expr(schema)
    view = quote_ident(schema.view_name)
    sec = _flag_sql(secondary)
    rows = con.execute(
        f"""
        SELECT CAST("timestamp" AS DATE) AS day,
               COUNT(*) AS n,
               SUM({fraud}) AS fraud_n,
               SUM({sec}) AS secondary_n
        FROM {view}
        WHERE "timestamp" IS NOT NULL
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()
    paired = [
        {
            "day": str(day)[:10],
            "n": int(n or 0),
            "fraud_n": int(fraud_n or 0),
            "secondary_n": int(secondary_n or 0),
        }
        for day, n, fraud_n, secondary_n in rows
    ]
    weeks = _weekly(
        [{"day": r["day"], "n": r["fraud_n"], "fraud_n": r["secondary_n"]} for r in paired]
    )
    # _weekly stores primary counts in n and secondary counts in value.
    usable = [w for w in weeks if w["n"] >= 8]
    if len(usable) < 8:
        return None
    baseline = usable[:-6] or usable[: max(len(usable) - 3, 1)]
    if len(baseline) < 4:
        return None
    base_primary = sum(w["n"] for w in baseline)
    base_secondary = sum(w["value"] for w in baseline)
    if base_primary < 30 or base_secondary <= 0:
        return None
    baseline_ratio = base_secondary / base_primary
    if not 0.15 <= baseline_ratio <= 1.05:
        return None
    if any(w["value"] > 1.15 * w["n"] for w in baseline):
        return None

    trailing = usable[-8:]
    lagging_weeks: list[str] = []
    for week in reversed(trailing):
        ratio = week["value"] / week["n"]
        if ratio < 0.75 * baseline_ratio:
            lagging_weeks.append(week["week"])
        elif lagging_weeks:
            break
    if len(lagging_weeks) < 2:
        return None
    lagging_weeks.reverse()
    start = lagging_weeks[0]
    immature = [row["day"] for row in daily if row["day"] >= start]
    return {
        "signal": "dual_label_ratio",
        "secondary_column": secondary,
        "baseline_ratio": baseline_ratio,
        "lagging_weeks": lagging_weeks,
        "immature_days": immature,
        "weekly": [
            {
                "week": w["week"],
                "primary_n": w["n"],
                "secondary_n": w["value"],
                "ratio": (w["value"] / w["n"]) if w["n"] else None,
            }
            for w in weeks
        ],
    }


def _segment_columns(con: duckdb.DuckDBPyConnection, schema: SchemaMap) -> list[str]:
    try:
        cols = set(_columns(con, schema.view_name))
    except Exception:
        return []
    found = []
    for field in SEGMENT_FIELDS:
        if field in cols and schema.fields.get(field) is not None:
            found.append(field)
    return found


def _elevated_segments(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    daily: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if len(daily) < 35:
        return []
    cutoff = daily[-21]["day"]
    view = quote_ident(schema.view_name)
    elevated: list[dict[str, Any]] = []
    for column in _segment_columns(con, schema):
        ident = quote_ident(column)
        rows = con.execute(
            f"""
            SELECT CAST({ident} AS VARCHAR) AS segment,
                   SUM(CASE WHEN CAST("timestamp" AS DATE) < DATE '{cutoff}' THEN 1 ELSE 0 END) AS prior_n,
                   COUNT(DISTINCT CASE WHEN CAST("timestamp" AS DATE) < DATE '{cutoff}' THEN CAST("timestamp" AS DATE) END) AS prior_days,
                   SUM(CASE WHEN CAST("timestamp" AS DATE) >= DATE '{cutoff}' THEN 1 ELSE 0 END) AS recent_n,
                   COUNT(DISTINCT CASE WHEN CAST("timestamp" AS DATE) >= DATE '{cutoff}' THEN CAST("timestamp" AS DATE) END) AS recent_days
            FROM {view}
            WHERE "timestamp" IS NOT NULL AND {ident} IS NOT NULL
            GROUP BY 1
            """
        ).fetchall()
        for segment, prior_n, prior_days, recent_n, recent_days in rows:
            prior_daily = (prior_n or 0) / max(int(prior_days or 0), 1)
            recent_daily = (recent_n or 0) / max(int(recent_days or 0), 1)
            if prior_daily >= 30 and recent_daily >= 1.4 * prior_daily:
                elevated.append(
                    {
                        "column": column,
                        "segment": str(segment),
                        "prior_daily_volume": prior_daily,
                        "recent_daily_volume": recent_daily,
                        "volume_lift": recent_daily / prior_daily,
                    }
                )
    elevated.sort(key=lambda item: item["volume_lift"], reverse=True)
    deduped: list[dict[str, Any]] = []
    seen_segments: set[str] = set()
    for item in elevated:
        if item["segment"] in seen_segments:
            continue
        seen_segments.add(item["segment"])
        deduped.append(item)
    return deduped[:8]


def _background_signal(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    daily: list[dict[str, Any]],
    elevated: list[dict[str, Any]],
) -> dict[str, Any] | None:
    fraud = fraud_expr(schema)
    view = quote_ident(schema.view_name)
    clauses = []
    for item in elevated:
        clauses.append(
            f"CAST({quote_ident(item['column'])} AS VARCHAR) = '{str(item['segment']).replace(chr(39), chr(39)+chr(39))}'"
        )
    where_bg = " AND ".join(f"NOT ({clause})" for clause in clauses) if clauses else "TRUE"
    rows = con.execute(
        f"""
        SELECT CAST("timestamp" AS DATE) AS day,
               COUNT(*) AS n,
               SUM({fraud}) AS fraud_n
        FROM {view}
        WHERE "timestamp" IS NOT NULL AND {where_bg}
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()
    bg_daily = [
        {"day": str(day)[:10], "n": int(n or 0), "fraud_n": int(fraud_n or 0)}
        for day, n, fraud_n in rows
    ]
    weeks = _complete_weeks(_weekly(bg_daily))
    if len(weeks) < 8:
        return None
    baseline = weeks[:-4]
    base_n = sum(w["n"] for w in baseline)
    base_fraud = sum(w["value"] for w in baseline)
    if base_fraud < 40 or base_n <= 0:
        return None
    base_rate = base_fraud / base_n
    base_volume = base_n / len(baseline)
    depressed: list[str] = []
    for week in reversed(weeks[-4:]):
        rate = week["value"] / week["n"] if week["n"] else 0.0
        if week["n"] >= 0.7 * base_volume and rate < 0.55 * base_rate:
            depressed.append(week["week"])
        elif depressed:
            break
    if len(depressed) < 2:
        return None
    depressed.reverse()
    start = depressed[0]
    return {
        "signal": "background_rate",
        "excluded_segments": elevated,
        "baseline_rate": base_rate,
        "depressed_weeks": depressed,
        "immature_days": [row["day"] for row in daily if row["day"] >= start],
    }


def _primary_collapse_signal(daily: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Trailing collapse of the canonical label, used only when labels are dense."""
    if len(daily) < 21:
        return None
    baseline = daily[:-14]
    base_n = sum(r["n"] for r in baseline)
    base_fraud = sum(r["fraud_n"] for r in baseline)
    if base_n <= 0 or base_fraud < 20:
        return None
    base_rate = base_fraud / base_n
    base_daily_fraud = base_fraud / len(baseline)
    if base_daily_fraud < 1.0:
        return None
    base_volume = base_n / len(baseline)
    immature: list[str] = []
    for row in reversed(daily):
        rate = (row["fraud_n"] / row["n"]) if row["n"] else 0.0
        if row["n"] >= 0.7 * base_volume and rate < 0.4 * base_rate:
            immature.append(row["day"])
        elif immature:
            break
    if len(immature) < 5:
        return None
    immature.reverse()
    return {
        "signal": "primary_label_collapse",
        "baseline_rate": base_rate,
        "immature_days": immature,
    }


def _excess_volume_estimates(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    daily: list[dict[str, Any]],
    elevated: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not elevated or len(daily) < 35:
        return []
    fraud = fraud_expr(schema)
    view = quote_ident(schema.view_name)
    cutoff = daily[-28]["day"]
    estimates = []
    for item in elevated[:3]:
        column = quote_ident(item["column"])
        segment = str(item["segment"]).replace("'", "''")
        rows = con.execute(
            f"""
            SELECT CAST(date_trunc('week', "timestamp") AS DATE) AS week,
                   COUNT(*) AS n,
                   SUM({fraud}) AS fraud_n
            FROM {view}
            WHERE "timestamp" IS NOT NULL
              AND CAST({column} AS VARCHAR) = '{segment}'
            GROUP BY 1
            ORDER BY 1
            """
        ).fetchall()
        weeks = [
            {"week": str(week)[:10], "n": int(n or 0), "fraud_n": int(fraud_n or 0)}
            for week, n, fraud_n in rows
        ]
        prior = [w for w in weeks if w["week"] < _week_start(cutoff)]
        recent = [w for w in weeks if w["week"] >= _week_start(cutoff)]
        if len(prior) < 4 or len(recent) < 2:
            continue
        volumes = [w["n"] for w in prior]
        mean_vol = sum(volumes) / len(volumes)
        if mean_vol < 40:
            continue
        variance = sum((v - mean_vol) ** 2 for v in volumes) / len(volumes)
        if mean_vol and (variance ** 0.5) / mean_vol > 0.35:
            continue
        elevated_weeks = [w for w in recent if w["n"] >= 1.3 * mean_vol and w["fraud_n"] > 0]
        if len(elevated_weeks) < 2:
            continue
        peak = max(elevated_weeks, key=lambda w: w["fraud_n"] / w["n"])
        late = elevated_weeks[-1]
        peak_rate = peak["fraud_n"] / peak["n"]
        late_rate = late["fraud_n"] / late["n"]
        if peak["week"] == late["week"] or late_rate >= 0.5 * peak_rate:
            continue
        excess = max(0, late["n"] - int(round(mean_vol)))
        estimates.append(
            {
                "column": item["column"],
                "segment": item["segment"],
                "baseline_weekly_volume": mean_vol,
                "peak_week": peak["week"],
                "peak_reported_rate": peak_rate,
                "late_week": late["week"],
                "late_week_volume": late["n"],
                "late_week_reported_fraud": late["fraud_n"],
                "excess_volume": excess,
                "assumption_likely_fraud": max(late["fraud_n"], excess),
                "assumption": (
                    "ASSUMPTION: volume above the pre-period baseline is treated as likely fraud. "
                    "This is not a measured fraud count and is not used in precision or recall."
                ),
            }
        )
    return estimates


def _assumed_window_days(daily: list[dict[str, Any]], window_days: int) -> list[str]:
    if not daily or window_days <= 0:
        return []
    last = datetime.fromisoformat(daily[-1]["day"])
    cutoff = (last - timedelta(days=window_days - 1)).date().isoformat()
    return [row["day"] for row in daily if row["day"] >= cutoff]


def assess_label_maturity(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    *,
    window_days: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    daily = _daily_labels(con, schema)
    config = resolve_maturity_config(schema, window_days=window_days, status=status)
    if not daily:
        return {
            "method": "unavailable",
            "maturity_status": "unknown",
            "immature_days": [],
            "mature_metrics_available": False,
            "assumptions": ["No timestamps were available for a maturity assessment."],
            "raw_daily": [],
        }

    report_ts = find_report_timestamp(con, schema)
    signals: list[dict[str, Any]] = []
    report_assessment = None
    if report_ts and schema.fields.get("timestamp") is not None:
        report_assessment = _assess_from_report_timestamp(con, schema, report_ts, daily)
        if report_assessment.get("method") == "report_timestamp":
            signals.append(
                {
                    "signal": "report_timestamp",
                    "immature_days": report_assessment["immature_days"],
                    "lag_p90_days": report_assessment.get("lag_p90_days"),
                }
            )

    dual = _dual_label_signal(con, schema, daily)
    if dual:
        signals.append(dual)
    elevated = _elevated_segments(con, schema, daily)
    background = _background_signal(con, schema, daily, elevated)
    if background:
        signals.append(background)
    collapse = _primary_collapse_signal(daily)
    if collapse:
        signals.append(collapse)

    assumed_days: list[str] = []
    if config.status == "window" and config.window_days:
        assumed_days = _assumed_window_days(daily, int(config.window_days))

    signal_days = sorted({day for signal in signals for day in signal.get("immature_days") or []})
    immature = sorted(set(assumed_days) | set(signal_days))

    measured = report_assessment if report_assessment and report_assessment.get("method") == "report_timestamp" else None
    if measured:
        immature = sorted(set(assumed_days) | set(measured.get("immature_days") or []))
        maturity_status = "measured_report_dates"
        method = "report_timestamp"
    elif config.status == "complete" and config.confirmed and not signal_days:
        immature = []
        maturity_status = "confirmed_complete"
        method = "confirmed_complete"
    elif signal_days and assumed_days:
        maturity_status = "assumed_window_with_signals"
        method = "assumption_and_signals"
    elif signal_days:
        maturity_status = "signal_detected"
        method = signals[0]["signal"] if len(signals) == 1 else "combined_signals"
    elif assumed_days:
        maturity_status = "assumed_window"
        method = "confirmed_window"
    else:
        maturity_status = "unknown"
        method = "unknown"
        immature = []

    assumptions = [
        "Label maturity is an explicit assumption. Days outside a detected or confirmed window are not certified mature.",
        "No maturity-adjusted precision is estimated.",
    ]
    if maturity_status == "unknown":
        assumptions.append(
            "Maturity is unknown. No mature-only window is claimed, and the remainder of the extract is not labeled mature."
        )
    if config.status == "window" and config.window_days:
        assumptions.append(
            f"Human or investigation assumption: the last {config.window_days} days may still be incomplete."
        )
    if config.status == "complete" and signal_days:
        assumptions.append(
            "Labels were marked complete, but lag signals still flag recent days. Those days stay excluded from mature-only metrics."
        )
    if dual:
        assumptions.append(
            "The ratio of a slower label to the canonical label fell in trailing weeks. "
            "That signal can remain visible while a growing attack lifts overall reported counts."
        )
    if background:
        assumptions.append(
            "Reported fraud fell in background traffic outside segments whose volume rose."
        )
    if collapse:
        assumptions.append(
            "The canonical reported rate collapsed on trailing days while volume stayed ordinary."
        )
    if report_assessment and report_assessment.get("method") == "report_timestamp":
        assumptions.extend(report_assessment.get("assumptions") or [])

    estimates = _excess_volume_estimates(con, schema, daily, elevated)
    mature_available = bool(immature) or maturity_status == "confirmed_complete"
    return {
        "method": method,
        "maturity_status": maturity_status,
        "maturity_config": config.model_dump(),
        "maturity_window_days": config.window_days,
        "immature_days": immature,
        "mature_metrics_available": mature_available,
        "remainder_certified_mature": maturity_status == "confirmed_complete",
        "signals": [
            {k: v for k, v in signal.items() if k != "weekly"}
            for signal in signals
        ],
        "elevated_segments": elevated,
        "excess_volume_estimates": estimates,
        "report_timestamp": report_ts,
        "lag_p90_days": None if not report_assessment else report_assessment.get("lag_p90_days"),
        "mature_through": None if immature else (daily[-1]["day"] if maturity_status == "confirmed_complete" else None),
        "label_rate_collapse": bool(collapse),
        "assumptions": assumptions,
        "raw_daily": daily,
        "unlabeled_traffic": unusual_unlabeled_traffic(daily, immature),
    }


def unusual_unlabeled_traffic(
    daily: list[dict[str, Any]], immature_days: list[str]
) -> list[dict[str, Any]]:
    """Flag recent days whose volume is ordinary but reported fraud is unusually low."""
    if not daily or not immature_days:
        return []
    mature = [row for row in daily if row["day"] not in set(immature_days)]
    if len(mature) < 7:
        return []
    base_n = sum(r["n"] for r in mature) / len(mature)
    base_fraud = sum(r["fraud_n"] for r in mature) / len(mature)
    if base_fraud < 1.0:
        return []
    base_rate = sum(r["fraud_n"] for r in mature) / max(sum(r["n"] for r in mature), 1)
    flagged = []
    for row in daily:
        if row["day"] not in set(immature_days):
            continue
        rate = (row["fraud_n"] / row["n"]) if row["n"] else 0.0
        if row["n"] >= 0.7 * base_n and base_rate > 0 and rate < 0.4 * base_rate:
            flagged.append(
                {
                    "day": row["day"],
                    "n": row["n"],
                    "reported_fraud_n": row["fraud_n"],
                    "reported_fraud_rate": rate,
                    "mature_baseline_rate": base_rate,
                }
            )
    return flagged


def dates_mentioned(text: str) -> list[str]:
    return sorted(set(DATE_RE.findall(text or "")))


def discovery_window_from_texts(texts: list[str]) -> dict[str, str] | None:
    dates: list[str] = []
    for text in texts:
        dates.extend(dates_mentioned(text))
    if not dates:
        return None
    return {"start": min(dates), "end": max(dates)}


def windows_overlap(a_start: str, a_end: str, b_start: str, b_end: str) -> bool:
    return a_start <= b_end and b_start <= a_end
