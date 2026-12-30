"""Stepwise rule search, time-based holdout, score baseline, and Net Benefit."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import duckdb

from fraud_workbench.db import quote_ident
from fraud_workbench.dimensions import discover_dimensions

IDENTITY_FIELDS = {"entity", "account", "card"}
from fraud_workbench.evidence import EvidenceLog
from fraud_workbench.label_maturity import assess_label_maturity
from fraud_workbench.metrics import amount_expr, detect_partial_periods, fraud_expr
from fraud_workbench.reports import human_approval_checklist
from fraud_workbench.schema_map import SchemaMap
from fraud_workbench.views import create_unified_view

ORDINAL_SCORES = {
    "low": 1,
    "medium": 2,
    "med": 2,
    "high": 3,
    "very_high": 4,
    "critical": 5,
}


@dataclass
class RuleCostConfig:
    fp_cost: float = 5.0
    loss_rate: float = 1.0
    min_support: int = 20
    min_fraud_hits: int = 3
    min_recall: float = 0.05
    holdout_fraction: float = 0.3
    max_conditions: int = 3
    precision_lift: float = 0.01
    overfit_precision_ratio: float = 0.7


def condition_sql(condition: dict[str, Any]) -> str:
    col = quote_ident(condition["column"])
    op = condition["op"]
    value = condition["value"]
    if op == "eq":
        if value is None:
            return f"{col} IS NULL"
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f"TRY_CAST({col} AS DOUBLE) = {float(value)}"
        escaped = str(value).replace("'", "''")
        return f"CAST({col} AS VARCHAR) = '{escaped}'"
    if op == "gte":
        return f"TRY_CAST({col} AS DOUBLE) >= {float(value)}"
    if op == "lte":
        return f"TRY_CAST({col} AS DOUBLE) <= {float(value)}"
    if op == "in":
        values = ", ".join("'" + str(v).replace("'", "''") + "'" for v in value)
        return f"CAST({col} AS VARCHAR) IN ({values})"
    raise ValueError(f"Unsupported operator: {op}")


def rule_predicate(conditions: list[dict[str, Any]]) -> str:
    if not conditions:
        return "TRUE"
    return " AND ".join(f"({condition_sql(c)})" for c in conditions)


def compute_net_benefit(
    *,
    tp_amount: float,
    fp_count: int,
    fp_cost: float,
    loss_rate: float,
) -> float:
    """Fraud loss prevented minus false-positive review / friction cost."""
    return float(tp_amount) * float(loss_rate) - float(fp_count) * float(fp_cost)


def _split_windows(
    daily: list[dict[str, Any]], holdout_fraction: float
) -> tuple[str, str, str]:
    if len(daily) < 6:
        raise ValueError("Need at least 6 complete periods for a time-based holdout.")
    cut = max(3, int(round(len(daily) * (1.0 - holdout_fraction))))
    cut = min(cut, len(daily) - 2)
    train_end = str(daily[cut - 1]["period"])[:10]
    holdout_start = str(daily[cut]["period"])[:10]
    holdout_end = str(daily[-1]["period"])[:10]
    return train_end, holdout_start, holdout_end


def evaluate_rule(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    evidence: EvidenceLog,
    conditions: list[dict[str, Any]],
    *,
    start: str | None,
    end: str | None,
    costs: RuleCostConfig,
    label: str,
    exclude_dates: list[str] | None = None,
    fraud_sql: str | None = None,
) -> dict[str, Any]:
    fraud = fraud_sql or fraud_expr(schema)
    amt = amount_expr()
    pred = rule_predicate(conditions)
    view = quote_ident(schema.view_name)
    filters = ['"timestamp" IS NOT NULL']
    if start:
        filters.append(f'CAST("timestamp" AS DATE) >= DATE \'{start}\'')
    if end:
        filters.append(f'CAST("timestamp" AS DATE) <= DATE \'{end}\'')
    if exclude_dates:
        excluded = ", ".join(f"DATE '{day}'" for day in exclude_dates)
        filters.append(f'CAST("timestamp" AS DATE) NOT IN ({excluded})')
    where = " AND ".join(filters)
    sql = f"""
        SELECT
          COUNT(*) AS n,
          SUM(CASE WHEN {pred} THEN 1 ELSE 0 END) AS flagged,
          SUM({fraud}) AS fraud_total,
          SUM(CASE WHEN {pred} AND {fraud} = 1 THEN 1 ELSE 0 END) AS tp,
          SUM(CASE WHEN {pred} AND {fraud} = 0 THEN 1 ELSE 0 END) AS fp,
          SUM(CASE WHEN NOT ({pred}) AND {fraud} = 1 THEN 1 ELSE 0 END) AS fn,
          SUM(CASE WHEN NOT ({pred}) AND {fraud} = 0 THEN 1 ELSE 0 END) AS tn,
          SUM(CASE WHEN {pred} AND {fraud} = 1 THEN {amt} ELSE 0 END) AS tp_amount,
          SUM(CASE WHEN {pred} AND {fraud} = 0 THEN {amt} ELSE 0 END) AS fp_amount,
          SUM(CASE WHEN {fraud} = 1 THEN {amt} ELSE 0 END) AS fraud_amount
        FROM {view}
        WHERE {where}
    """
    row = evidence.run(
        con,
        label,
        sql,
        {"conditions": conditions, "start": start, "end": end},
    )[0]
    flagged = int(row["flagged"] or 0)
    tp = int(row["tp"] or 0)
    fp = int(row["fp"] or 0)
    fn = int(row["fn"] or 0)
    fraud_total = int(row["fraud_total"] or 0)
    precision = (tp / flagged) if flagged else 0.0
    recall = (tp / fraud_total) if fraud_total else 0.0
    net = compute_net_benefit(
        tp_amount=float(row["tp_amount"] or 0),
        fp_count=fp,
        fp_cost=costs.fp_cost,
        loss_rate=costs.loss_rate,
    )
    return {
        "n": int(row["n"] or 0),
        "flagged": flagged,
        "fraud_total": fraud_total,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": int(row["tn"] or 0),
        "tp_amount": float(row["tp_amount"] or 0),
        "fp_amount": float(row["fp_amount"] or 0),
        "fraud_amount": float(row["fraud_amount"] or 0),
        "precision": precision,
        "recall": recall,
        "net_benefit": net,
        "sql": " ".join(sql.split()),
        "parameters": {
            "conditions": conditions,
            "start": start,
            "end": end,
            "exclude_dates": exclude_dates or [],
        },
    }


def _candidate_conditions(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    evidence: EvidenceLog,
    dims: dict[str, list[str]],
    train_end: str,
) -> list[dict[str, Any]]:
    view = quote_ident(schema.view_name)
    fraud = fraud_expr(schema)
    conditions: list[dict[str, Any]] = []
    for column in dims["categorical"][:10]:
        sql = f"""
            SELECT CAST({quote_ident(column)} AS VARCHAR) AS value,
                   COUNT(*) AS n,
                   SUM({fraud}) AS fraud_n
            FROM {view}
            WHERE "timestamp" IS NOT NULL
              AND CAST("timestamp" AS DATE) <= DATE '{train_end}'
            GROUP BY 1
            HAVING COUNT(*) >= 10
            ORDER BY (SUM({fraud}) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC, value
            LIMIT 8
        """
        rows = evidence.run(
            con,
            f"candidate_values_{column}",
            sql,
            {"column": column, "train_end": train_end},
        )
        for row in rows:
            if row["value"] is None:
                continue
            conditions.append({"column": column, "op": "eq", "value": row["value"]})

    for column in dims["numeric"][:6]:
        sql = f"""
            SELECT
              QUANTILE_CONT(TRY_CAST({quote_ident(column)} AS DOUBLE), 0.5) AS p50,
              QUANTILE_CONT(TRY_CAST({quote_ident(column)} AS DOUBLE), 0.75) AS p75,
              QUANTILE_CONT(TRY_CAST({quote_ident(column)} AS DOUBLE), 0.9) AS p90
            FROM {view}
            WHERE "timestamp" IS NOT NULL
              AND CAST("timestamp" AS DATE) <= DATE '{train_end}'
        """
        row = evidence.run(
            con,
            f"candidate_thresholds_{column}",
            sql,
            {"column": column, "train_end": train_end},
        )[0]
        for key in ("p50", "p75", "p90"):
            if row.get(key) is None:
                continue
            conditions.append({"column": column, "op": "gte", "value": float(row[key])})
    return conditions


def _score_baseline(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    evidence: EvidenceLog,
    *,
    target_flagged: int,
    start: str | None,
    end: str | None,
    costs: RuleCostConfig,
    label: str,
) -> dict[str, Any] | None:
    if schema.fields.get("score") is None:
        return None
    view = quote_ident(schema.view_name)
    fraud = fraud_expr(schema)
    filters = ['"timestamp" IS NOT NULL', '"score" IS NOT NULL']
    if start:
        filters.append(f'CAST("timestamp" AS DATE) >= DATE \'{start}\'')
    if end:
        filters.append(f'CAST("timestamp" AS DATE) <= DATE \'{end}\'')
    where = " AND ".join(filters)
    dtype = str(
        con.execute(f"DESCRIBE SELECT \"score\" FROM {view}").fetchone()[1]
    ).upper()
    numeric = any(tok in dtype for tok in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "REAL"))
    if numeric:
        sql = f"""
            SELECT TRY_CAST("score" AS DOUBLE) AS score
            FROM {view}
            WHERE {where}
            ORDER BY 1 DESC
        """
        rows = evidence.run(con, f"{label}_score_values", sql, {"start": start, "end": end})
        if not rows:
            return None
        idx = min(max(target_flagged, 1), len(rows)) - 1
        threshold = float(rows[idx]["score"])
        conditions = [{"column": "score", "op": "gte", "value": threshold}]
    else:
        sql = f"""
            SELECT CAST("score" AS VARCHAR) AS score,
                   COUNT(*) AS n,
                   SUM({fraud}) * 1.0 / COUNT(*) AS fraud_rate
            FROM {view}
            WHERE {where}
            GROUP BY 1
            ORDER BY fraud_rate DESC, n DESC, score
        """
        rows = evidence.run(con, f"{label}_score_rates", sql, {"start": start, "end": end})
        chosen: list[str] = []
        flagged = 0
        for row in rows:
            chosen.append(str(row["score"]))
            flagged += int(row["n"] or 0)
            if flagged >= max(target_flagged, 1):
                break
        conditions = [{"column": "score", "op": "in", "value": chosen}]
    metrics = evaluate_rule(
        con,
        schema,
        evidence,
        conditions,
        start=start,
        end=end,
        costs=costs,
        label=f"{label}_score_baseline",
    )
    metrics["conditions"] = conditions
    metrics["target_flagged"] = target_flagged
    return metrics


def _passes_support(metrics: dict[str, Any], costs: RuleCostConfig) -> bool:
    return (
        metrics["flagged"] >= costs.min_support
        and metrics["tp"] >= costs.min_fraud_hits
        and metrics["recall"] >= costs.min_recall
    )


def recommend_rules(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    *,
    costs: RuleCostConfig | None = None,
    max_proposals: int = 8,
) -> dict[str, Any]:
    costs = costs or RuleCostConfig()
    create_unified_view(con, schema)
    evidence = EvidenceLog()
    daily_sql = f"""
        SELECT CAST("timestamp" AS DATE) AS period,
               COUNT(*) AS volume,
               MAX("timestamp") AS max_ts
        FROM {quote_ident(schema.view_name)}
        WHERE "timestamp" IS NOT NULL
        GROUP BY 1
        ORDER BY 1
    """
    daily = evidence.run(con, "rule_daily_periods", daily_sql, {})
    partial = detect_partial_periods(daily, period="day")
    complete = [
        row
        for row in daily
        if str(row["period"])[:10] not in set(partial["exclude_from_scoring"])
    ]
    train_end, holdout_start, holdout_end = _split_windows(complete, costs.holdout_fraction)
    train_start = str(complete[0]["period"])[:10]
    dims = discover_dimensions(con, schema)
    rule_dims = {
        "categorical": [c for c in dims["categorical"] if c not in IDENTITY_FIELDS],
        "numeric": dims["numeric"],
    }
    candidates = _candidate_conditions(con, schema, evidence, rule_dims, train_end)

    scored: list[dict[str, Any]] = []
    for condition in candidates:
        metrics = evaluate_rule(
            con,
            schema,
            evidence,
            [condition],
            start=train_start,
            end=train_end,
            costs=costs,
            label="train_single",
        )
        if _passes_support(metrics, costs) and metrics["precision"] > 0:
            # Keep weaker singles as seeds so stepwise search can still add a
            # second condition that lifts precision and Net Benefit.
            scored.append({"conditions": [condition], "train": metrics})

    scored.sort(key=lambda r: (r["train"]["net_benefit"], r["train"]["precision"]), reverse=True)
    frontier = scored[:25]

    # Stepwise: add a condition only when precision improves and coverage/support hold.
    grown: list[dict[str, Any]] = list(frontier)
    current_layer = frontier[:12]
    for _depth in range(2, costs.max_conditions + 1):
        next_layer: list[dict[str, Any]] = []
        for base in current_layer:
            used = {c["column"] for c in base["conditions"]}
            for condition in candidates:
                if condition["column"] in used:
                    continue
                combo = base["conditions"] + [condition]
                metrics = evaluate_rule(
                    con,
                    schema,
                    evidence,
                    combo,
                    start=train_start,
                    end=train_end,
                    costs=costs,
                    label="train_stepwise",
                )
                if not _passes_support(metrics, costs):
                    continue
                if metrics["precision"] < base["train"]["precision"] + costs.precision_lift:
                    continue
                if metrics["recall"] < costs.min_recall:
                    continue
                next_layer.append({"conditions": combo, "train": metrics})
        next_layer.sort(
            key=lambda r: (r["train"]["net_benefit"], r["train"]["precision"]), reverse=True
        )
        grown.extend(next_layer[:15])
        current_layer = next_layer[:8]
        if not current_layer:
            break

    proposals: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen: set[str] = set()
    grown.sort(key=lambda r: (r["train"]["net_benefit"], r["train"]["precision"]), reverse=True)
    for item in grown:
        key = json.dumps(
            sorted(item["conditions"], key=lambda c: (c["column"], c["op"], str(c["value"]))),
            sort_keys=True,
            default=str,
        )
        if key in seen:
            continue
        seen.add(key)
        holdout = evaluate_rule(
            con,
            schema,
            evidence,
            item["conditions"],
            start=holdout_start,
            end=holdout_end,
            costs=costs,
            label="holdout_rule",
        )
        train = item["train"]
        overfit = False
        reasons: list[str] = []
        if holdout["fraud_total"] >= costs.min_fraud_hits:
            if train["precision"] > 0 and holdout["precision"] < train["precision"] * costs.overfit_precision_ratio:
                overfit = True
                reasons.append("holdout precision degraded versus train")
            if holdout["recall"] < train["recall"] * 0.5:
                overfit = True
                reasons.append("holdout recall collapsed versus train")
            if holdout["net_benefit"] <= 0:
                overfit = True
                reasons.append("holdout net benefit is non-positive")
        score_train = _score_baseline(
            con,
            schema,
            evidence,
            target_flagged=train["flagged"],
            start=train_start,
            end=train_end,
            costs=costs,
            label="train",
        )
        score_holdout = _score_baseline(
            con,
            schema,
            evidence,
            target_flagged=holdout["flagged"] or train["flagged"],
            start=holdout_start,
            end=holdout_end,
            costs=costs,
            label="holdout",
        )
        proposal = {
            "rule_id": f"rule_{len(proposals) + len(rejected) + 1:03d}",
            "conditions": item["conditions"],
            "predicate_sql": rule_predicate(item["conditions"]),
            "status": "needs_review",
            "train": train,
            "holdout": holdout,
            "score_baseline_train": score_train,
            "score_baseline_holdout": score_holdout,
            "overfit": overfit,
            "reject_reasons": reasons,
            "approval_required": True,
        }
        notes: list[str] = []
        if (
            train["precision"] > 0
            and holdout["precision"] >= train["precision"] * 2
            and holdout["recall"] >= train["recall"]
        ):
            notes.append(
                "holdout precision is much higher than train; later window may reflect a new attack pattern"
            )
        proposal["notes"] = notes
        if overfit:
            proposal["status"] = "rejected_overfit"
            rejected.append(proposal)
        elif train["net_benefit"] <= 0:
            proposal["status"] = "rejected_economics"
            proposal["reject_reasons"] = ["train net benefit is non-positive"]
            rejected.append(proposal)
        else:
            proposals.append(proposal)
        if len(proposals) >= max_proposals:
            break

    return {
        "dataset_name": schema.dataset_name,
        "view_name": schema.view_name,
        "windows": {
            "train_start": train_start,
            "train_end": train_end,
            "holdout_start": holdout_start,
            "holdout_end": holdout_end,
        },
        "partial_periods": partial,
        "cost_config": costs.__dict__,
        "dimensions": dims,
        "proposals": proposals,
        "rejected": rejected,
        "evidence": evidence.to_list(),
        "approval_required": True,
    }


def simulate_rule(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    conditions: list[dict[str, Any]],
    *,
    costs: RuleCostConfig | None = None,
    maturity_window_days: int | None = None,
    maturity_status: str | None = None,
    primary_label: str | None = None,
    goal: str | None = None,
    forward_cutoff: str | None = None,
) -> dict[str, Any]:
    costs = costs or RuleCostConfig()
    create_unified_view(con, schema)
    evidence = EvidenceLog()
    daily_sql = f"""
        SELECT CAST("timestamp" AS DATE) AS period,
               COUNT(*) AS volume,
               MAX("timestamp") AS max_ts
        FROM {quote_ident(schema.view_name)}
        WHERE "timestamp" IS NOT NULL
        GROUP BY 1
        ORDER BY 1
    """
    daily = evidence.run(con, "simulate_daily_periods", daily_sql, {})
    partial = detect_partial_periods(daily, period="day")
    complete = [
        row
        for row in daily
        if str(row["period"])[:10] not in set(partial["exclude_from_scoring"])
    ]
    train_end, holdout_start, holdout_end = _split_windows(complete, costs.holdout_fraction)
    train_start = str(complete[0]["period"])[:10]
    from fraud_workbench.label_context import choose_primary_label, discover_label_context, label_sql

    label_context = discover_label_context(con, schema)
    primary = choose_primary_label(label_context, requested=primary_label, goal=goal)
    primary_spec = next((item for item in label_context["labels"] if item["name"] == primary), None)
    primary_sql = label_sql(primary_spec) if primary_spec else None
    train = evaluate_rule(
        con, schema, evidence, conditions, start=train_start, end=train_end, costs=costs, label="simulate_train", fraud_sql=primary_sql
    )
    holdout = evaluate_rule(
        con,
        schema,
        evidence,
        conditions,
        start=holdout_start,
        end=holdout_end,
        costs=costs,
        label="simulate_holdout",
        fraud_sql=primary_sql,
    )
    full = evaluate_rule(
        con, schema, evidence, conditions, start=None, end=None, costs=costs, label="simulate_full", fraud_sql=primary_sql
    )
    for block in (train, holdout, full):
        block["label_name"] = primary
        block["label_sql"] = primary_sql or fraud_expr(schema)
    maturity = assess_label_maturity(
        con,
        schema,
        window_days=maturity_window_days,
        status=maturity_status,
    )
    immature = list(maturity.get("immature_days") or [])
    mature_available = bool(maturity.get("mature_metrics_available"))
    mature_train = None
    mature_holdout = None
    if mature_available:
        mature_train = evaluate_rule(
            con,
            schema,
            evidence,
            conditions,
            start=train_start,
            end=train_end,
            costs=costs,
            label="simulate_train_mature",
            exclude_dates=immature,
            fraud_sql=primary_sql,
        )
        mature_holdout = evaluate_rule(
            con,
            schema,
            evidence,
            conditions,
            start=holdout_start,
            end=holdout_end,
            costs=costs,
            label="simulate_holdout_mature",
            exclude_dates=immature,
            fraud_sql=primary_sql,
        )
        mature_train["label_name"] = primary
        mature_holdout["label_name"] = primary
    result = {
        "conditions": conditions,
        "predicate_sql": rule_predicate(conditions),
        "status": "needs_review",
        "approval_required": True,
        "windows": {
            "train_start": train_start,
            "train_end": train_end,
            "holdout_start": holdout_start,
            "holdout_end": holdout_end,
        },
        "train": train,
        "holdout": holdout,
        "full": full,
        "mature_train": mature_train,
        "mature_holdout": mature_holdout,
        "label_maturity": {
            k: maturity.get(k)
            for k in (
                "method",
                "maturity_status",
                "maturity_config",
                "maturity_window_days",
                "immature_days",
                "mature_metrics_available",
                "remainder_certified_mature",
                "assumptions",
                "signals",
                "elevated_segments",
                "excess_volume_estimates",
                "label_rate_collapse",
                "report_timestamp",
                "lag_p90_days",
                "mature_through",
                "unlabeled_traffic",
            )
        },
        "maturity_adjusted": None,
        "maturity_adjusted_note": (
            "No maturity-adjusted precision is estimated. Raw reported metrics stay visible. "
            "Mature-only metrics are shown only when a confirmed window or a lag signal exists. "
            "Days outside that window are not certified mature unless labels were confirmed complete."
        ),
        "score_baseline_train": _score_baseline(
            con,
            schema,
            evidence,
            target_flagged=train["flagged"],
            start=train_start,
            end=train_end,
            costs=costs,
            label="simulate_train",
        ),
        "score_baseline_holdout": _score_baseline(
            con,
            schema,
            evidence,
            target_flagged=holdout["flagged"] or train["flagged"],
            start=holdout_start,
            end=holdout_end,
            costs=costs,
            label="simulate_holdout",
        ),
        "cost_config": costs.__dict__,
        "evidence": evidence.to_list(),
        "primary_label": primary,
    }
    result.update(
        _label_validation_block(
            con,
            schema,
            evidence,
            conditions,
            costs=costs,
            primary_label=primary_label,
            goal=goal,
            forward_cutoff=forward_cutoff,
            snapshot_metrics={"train": train, "holdout": holdout, "full": full},
        )
    )
    return result


def _metric_for_label(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    evidence: EvidenceLog,
    conditions: list[dict[str, Any]],
    *,
    start: str | None,
    end: str | None,
    costs: RuleCostConfig,
    label_name: str,
    fraud_sql: str,
    tag: str,
) -> dict[str, Any]:
    metrics = evaluate_rule(
        con,
        schema,
        evidence,
        conditions,
        start=start,
        end=end,
        costs=costs,
        label=tag,
        fraud_sql=fraud_sql,
    )
    metrics["label_name"] = label_name
    metrics["label_sql"] = fraud_sql
    return metrics


def _added_value(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    evidence: EvidenceLog,
    conditions: list[dict[str, Any]],
    *,
    start: str | None,
    end: str | None,
    fraud_sql: str,
    label_name: str,
    decision_column: str | None,
    tag: str,
) -> dict[str, Any] | None:
    from fraud_workbench.label_context import added_value_sql

    template = added_value_sql(rule_predicate(conditions), fraud_sql, decision_column=decision_column)
    if not template:
        return None
    filters = ['"timestamp" IS NOT NULL']
    if start:
        filters.append(f'CAST("timestamp" AS DATE) >= DATE \'{start}\'')
    if end:
        filters.append(f'CAST("timestamp" AS DATE) <= DATE \'{end}\'')
    sql = template.format(view=quote_ident(schema.view_name), where=" AND ".join(filters))
    row = evidence.run(con, tag, sql, {"label": label_name, "start": start, "end": end})[0]
    incremental_flagged = int(row["incremental_flagged"] or 0)
    incremental_tp = int(row["incremental_tp"] or 0)
    return {
        "label_name": label_name,
        "caught": int(row["caught"] or 0),
        "already_denied": int(row["already_denied"] or 0),
        "already_challenged": int(row["already_challenged"] or 0),
        "already_handled": int(row["already_handled"] or 0),
        "incremental_tp": incremental_tp,
        "incremental_fp": int(row["incremental_fp"] or 0),
        "incremental_flagged": incremental_flagged,
        "incremental_precision": (incremental_tp / incremental_flagged) if incremental_flagged else 0.0,
        "note": (
            "Already denied or already challenged catches are not treated as new value. "
            "Incremental precision uses only rows existing controls did not already deny or challenge."
        ),
    }


def _label_validation_block(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    evidence: EvidenceLog,
    conditions: list[dict[str, Any]],
    *,
    costs: RuleCostConfig,
    primary_label: str | None,
    goal: str | None,
    forward_cutoff: str | None,
    snapshot_metrics: dict[str, Any],
) -> dict[str, Any]:
    from fraud_workbench.label_context import (
        choose_primary_label,
        discover_label_context,
        label_sql,
        measure_lag,
        plan_forward_test,
        snapshot_date,
    )

    context = discover_label_context(con, schema)
    primary = choose_primary_label(context, requested=primary_label, goal=goal)
    labels = {item["name"]: item for item in context["labels"]}
    snap = snapshot_date(con, schema)
    bounds = con.execute(
        f'SELECT MIN(CAST("timestamp" AS DATE)), MAX(CAST("timestamp" AS DATE)) FROM {quote_ident(schema.view_name)}'
    ).fetchone()
    start = str(bounds[0])[:10] if bounds and bounds[0] is not None else None
    end = str(bounds[1])[:10] if bounds and bounds[1] is not None else None
    lag = {}
    for item in context["labels"]:
        measured = measure_lag(con, schema, item)
        if measured:
            lag[item["name"]] = measured

    by_label: dict[str, Any] = {}
    for name, item in labels.items():
        sql = label_sql(item, as_of=None)
        by_label[name] = {
            "label_name": name,
            "label_column": item["column"],
            "report_date_column": item.get("report_date_column"),
            "role": item.get("role"),
            "snapshot_holdout": None,
        }

    forward = None
    if start and end:
        forward = plan_forward_test(
            start=start,
            end=end,
            report_dates_available=bool(context["report_dates_available"]),
            cutoff=forward_cutoff,
        )
    forward_results = None
    if forward:
        forward_results = {"plan": forward, "labels": {}}
        for name, item in labels.items():
            discovery_sql = label_sql(item, as_of=forward["discovery_labels_as_of"])
            forward_sql = label_sql(item, as_of=forward["forward_labels_as_of"])
            discovery = _metric_for_label(
                con, schema, evidence, conditions,
                start=forward["discovery_start"], end=forward["discovery_end"],
                costs=costs, label_name=name, fraud_sql=discovery_sql, tag=f"forward_discovery_{name}",
            )
            later = _metric_for_label(
                con, schema, evidence, conditions,
                start=forward["forward_start"], end=forward["forward_end"],
                costs=costs, label_name=name, fraud_sql=forward_sql, tag=f"forward_eval_{name}",
            )
            measured = lag.get(name) or {}
            p90 = measured.get("lag_p90_days")
            maturity_note = (
                f"Forward labels are as known on {forward['forward_labels_as_of']}."
            )
            if p90 is not None:
                maturity_note += (
                    f" Measured {name} lag p90 is {p90} days. "
                    "Later forward days can still be immature if the snapshot is sooner than that lag."
                )
            else:
                maturity_note += " No report-date lag was measured for this label."
            mature_forward = None
            if p90 is not None:
                mature_end = (
                    datetime.fromisoformat(forward["forward_labels_as_of"]) - timedelta(days=int(p90))
                ).date().isoformat()
                if mature_end >= forward["forward_start"]:
                    mature_forward = _metric_for_label(
                        con, schema, evidence, conditions,
                        start=forward["forward_start"], end=mature_end,
                        costs=costs, label_name=name, fraud_sql=forward_sql, tag=f"forward_mature_{name}",
                    )
                    maturity_note += (
                        f" Forward days through {mature_end} are at least {p90} days before the snapshot."
                    )
            forward_results["labels"][name] = {
                "label_name": name,
                "discovery": discovery,
                "forward": later,
                "forward_mature": mature_forward,
                "maturity_statement": maturity_note,
                "added_value_forward": _added_value(
                    con, schema, evidence, conditions,
                    start=forward["forward_start"], end=forward["forward_end"],
                    fraud_sql=forward_sql, label_name=name,
                    decision_column=context.get("decision_column"),
                    tag=f"forward_added_value_{name}",
                ),
            }

    # Snapshot side-by-side metrics for every available label, using the stored snapshot flags.
    holdout_start = snapshot_metrics["holdout"] and None
    label_comparison = {}
    windows_holdout = None
    # Reuse the already computed primary snapshot holdout window from the caller via evidence is unnecessary.
    # Compute comparison on the same holdout window encoded in snapshot holdout SQL dates if present.
    # The caller stores train/holdout separately; comparison is filled by simulate_rule after this helper
    # if needed. Here we compute full-period comparison so both labels are always visible.
    for name, item in labels.items():
        sql = label_sql(item)
        label_comparison[name] = {
            "label_name": name,
            "label_column": item["column"],
            "full": _metric_for_label(
                con, schema, evidence, conditions,
                start=None, end=None, costs=costs, label_name=name, fraud_sql=sql, tag=f"label_full_{name}",
            ),
            "added_value_full": _added_value(
                con, schema, evidence, conditions,
                start=None, end=None, fraud_sql=sql, label_name=name,
                decision_column=context.get("decision_column"),
                tag=f"added_value_full_{name}",
            ),
        }

    method = "report_dates" if context["report_dates_available"] else "inferred"
    return {
        "primary_label": primary,
        "label_method": method,
        "label_context": context,
        "measured_lag": lag,
        "label_comparison": label_comparison,
        "forward_test": forward_results,
        "snapshot_as_of": snap,
    }


def _proposal_uses_decision_field(proposal: dict[str, Any]) -> bool:
    columns = {str(c.get("column")) for c in proposal.get("conditions") or []}
    predicate = str(proposal.get("predicate_sql") or "")
    return bool(columns & {"status", "decision"} or '"status"' in predicate or '"decision"' in predicate)


def rules_markdown(findings: dict[str, Any]) -> str:
    findings.setdefault("report_meta", {})["evidence_preview_limit"] = 12
    lines = [
        f"# Rule proposals — {findings['dataset_name']}",
        "",
        "All rules are proposals only and require explicit human approval.",
        "",
        f"- Train: {findings['windows']['train_start']} → {findings['windows']['train_end']}",
        f"- Holdout: {findings['windows']['holdout_start']} → {findings['windows']['holdout_end']}",
        f"- FP cost: {findings['cost_config']['fp_cost']}",
        f"- Loss rate: {findings['cost_config']['loss_rate']}",
        "",
        "## Proposals",
        "",
    ]
    if not findings["proposals"]:
        lines.append(
            "No rule survived support, coverage, positive train Net Benefit, and holdout checks."
        )
        lines.append("")
    for proposal in findings["proposals"]:
        train = proposal["train"]
        holdout = proposal["holdout"]
        lines.append(f"### {proposal['rule_id']} — {proposal['status']}")
        lines.append("")
        lines.append(f"- Predicate: `{proposal['predicate_sql']}`")
        lines.append(
            f"- Train precision {train['precision']:.3f}, recall {train['recall']:.3f}, "
            f"flagged {train['flagged']}, FP {train['fp']}, FN {train['fn']}, "
            f"net benefit ${train['net_benefit']:.2f}"
        )
        lines.append(
            f"- Holdout precision {holdout['precision']:.3f}, recall {holdout['recall']:.3f}, "
            f"flagged {holdout['flagged']}, FP {holdout['fp']}, FN {holdout['fn']}, "
            f"net benefit ${holdout['net_benefit']:.2f}"
        )
        if proposal.get("score_baseline_holdout"):
            base = proposal["score_baseline_holdout"]
            lines.append(
                f"- Same-volume score baseline holdout precision {base['precision']:.3f}, "
                f"net benefit ${base['net_benefit']:.2f}"
            )
        else:
            lines.append("- No score column is mapped, so no same-volume score baseline.")
        for note in proposal.get("notes") or []:
            lines.append(f"- Note: {note}")
        lines.append("")
    overfit = [p for p in findings.get("rejected") or [] if p.get("overfit")]
    economics = [p for p in findings.get("rejected") or [] if not p.get("overfit")]
    if overfit:
        lines.extend(["## Rejected as overfit / transient", ""])
        for proposal in overfit[:10]:
            lines.append(
                f"- {proposal['rule_id']}: {', '.join(proposal['reject_reasons'])} "
                f"(`{proposal['predicate_sql']}`)"
            )
        lines.append("")
    if economics:
        lines.extend(["## Rejected for non-positive train Net Benefit", ""])
        for proposal in economics[:10]:
            lines.append(
                f"- {proposal['rule_id']}: train NB ${proposal['train']['net_benefit']:.2f}, "
                f"holdout NB ${proposal['holdout']['net_benefit']:.2f} "
                f"(`{proposal['predicate_sql']}`)"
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
    leaked = [p for p in findings.get("proposals") or [] if _proposal_uses_decision_field(p)]
    if leaked:
        lines.extend(["## Leakage / circularity caveats", ""])
        lines.append(
            "A recommended rule relies on a post-decision status or decision column. "
            "Values such as `status = rejected` can leak the outcome and create a circular rule. "
            "A human must review this leakage risk before any approval."
        )
        lines.append("")
        for proposal in leaked:
            lines.append(f"- {proposal['rule_id']}: `{proposal['predicate_sql']}`")
        lines.append("")
    lines.extend(["", human_approval_checklist(), ""])
    return "\n".join(lines)
