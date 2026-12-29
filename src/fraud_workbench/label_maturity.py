"""Schema-agnostic label maturity assessment.

Fraud labels often arrive late. Recent periods can look safer than they are.
This module detects likely immature periods without inventing precision.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from typing import Any

import duckdb

from fraud_workbench.db import quote_ident
from fraud_workbench.metrics import fraud_expr
from fraud_workbench.schema_map import SchemaMap

REPORT_TS_ALIASES = (
    "reported_at",
    "fraud_reported_at",
    "label_ts",
    "label_timestamp",
    "report_ts",
    "report_timestamp",
    "chargeback_at",
    "chargeback_ts",
    "dispute_opened_at",
    "labeled_at",
)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def maturity_window_days() -> int:
    raw = os.environ.get("FRAUD_LABEL_MATURITY_DAYS", "").strip()
    if not raw:
        return 14
    return max(1, int(raw))


def _columns(con: duckdb.DuckDBPyConnection, relation: str) -> list[str]:
    return [str(r[0]) for r in con.execute(f"DESCRIBE {quote_ident(relation)}").fetchall()]


def find_report_timestamp(con: duckdb.DuckDBPyConnection, schema: SchemaMap) -> dict[str, str] | None:
    relations = [schema.view_name, schema.base_table]
    for join in schema.joins:
        relations.extend([join.left_table, join.right_table])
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
        for alias in REPORT_TS_ALIASES:
            if alias in lowered:
                return {"table": relation, "column": lowered[alias]}
    return None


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


def _assess_from_report_timestamp(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    report_ts: dict[str, str],
    daily: list[dict[str, Any]],
) -> dict[str, Any]:
    table = quote_ident(report_ts["table"])
    col = quote_ident(report_ts["column"])
    # Delay is measured only where both event time and report time exist.
    ts_col = quote_ident(schema.fields["timestamp"].column) if report_ts["table"] == schema.base_table else '"timestamp"'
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
            "Precision is not scaled up. Mature-only metrics exclude immature days.",
        ],
    }


def _assess_heuristic(daily: list[dict[str, Any]]) -> dict[str, Any]:
    window = maturity_window_days()
    if len(daily) < window + 7:
        return {
            "method": "configured_window",
            "maturity_window_days": window,
            "immature_days": [row["day"] for row in daily[-window:]],
            "assumptions": [
                f"No label report timestamp was found. The last {window} days are treated as a configurable maturity window.",
                "This is a heuristic, not a measured reporting delay.",
                "No maturity-adjusted precision is estimated.",
            ],
        }

    recent = daily[-window:]
    prior = daily[-(window + 14) : -window] or daily[:-window]
    base_n = sum(r["n"] for r in prior) or 1
    base_rate = sum(r["fraud_n"] for r in prior) / base_n
    base_volume = base_n / max(len(prior), 1)
    recent_n = sum(r["n"] for r in recent) or 1
    recent_rate = sum(r["fraud_n"] for r in recent) / recent_n
    recent_volume = recent_n / max(len(recent), 1)

    immature: list[str] = []
    # Walk back from the extract date while reported fraud stays depressed and volume does not.
    for row in reversed(daily):
        day_rate = (row["fraud_n"] / row["n"]) if row["n"] else 0.0
        if (
            base_rate > 0
            and day_rate < 0.4 * base_rate
            and row["n"] >= 0.7 * base_volume
            and len(immature) < window
        ):
            immature.append(row["day"])
        elif immature:
            break
    immature.reverse()
    collapse = bool(immature)
    if not immature:
        immature = [row["day"] for row in recent]
        recent_rate = recent_rate
        recent_volume = recent_volume

    return {
        "method": "heuristic_label_collapse" if collapse else "configured_window",
        "maturity_window_days": window,
        "baseline_fraud_rate": base_rate,
        "recent_fraud_rate": recent_rate,
        "label_rate_collapse": collapse,
        "immature_days": immature,
        "assumptions": [
            "No label report timestamp was found.",
            (
                "Trailing days kept ordinary volume while reported fraud fell well below the prior period, "
                "so those days are treated as likely label immaturity."
                if collapse
                else f"The last {window} days are treated as a configurable maturity window."
            ),
            "This heuristic can also fire on a real fraud decline. Raw reported numbers stay visible.",
            "No maturity-adjusted precision is estimated.",
        ],
    }


def assess_label_maturity(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
) -> dict[str, Any]:
    daily = _daily_labels(con, schema)
    if not daily:
        return {
            "method": "unavailable",
            "immature_days": [],
            "assumptions": ["No timestamps were available for a maturity assessment."],
            "raw_daily": [],
        }
    report_ts = find_report_timestamp(con, schema)
    if report_ts and schema.fields.get("timestamp") is not None:
        assessment = _assess_from_report_timestamp(con, schema, report_ts, daily)
        if assessment["method"] == "report_timestamp":
            assessment["raw_daily"] = daily
            assessment["unlabeled_traffic"] = unusual_unlabeled_traffic(daily, assessment["immature_days"])
            return assessment
    assessment = _assess_heuristic(daily)
    assessment["report_timestamp"] = report_ts
    assessment["raw_daily"] = daily
    assessment["unlabeled_traffic"] = unusual_unlabeled_traffic(daily, assessment["immature_days"])
    return assessment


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
