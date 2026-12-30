"""Optional report dates, as-of labels, dual label columns, and added value."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import duckdb

from fraud_workbench.db import quote_ident
from fraud_workbench.metrics import FRAUD_TRUE_SQL, fraud_expr
from fraud_workbench.schema_map import SchemaMap

FRAUD_REPORTED_COLUMNS = ("fraud_reported",)
CHARGEBACK_COLUMNS = ("chargeback", "chargebacks", "is_chargeback")
FRAUD_REPORTED_AT = ("fraud_reported_at", "reported_at", "fraud_report_date", "label_reported_at")
CHARGEBACK_AT = ("chargeback_at", "chargeback_date", "chargeback_reported_at")
HANDLED_DECISIONS = ("deny", "denied", "reject", "rejected", "challenge", "challenged")


def _columns(con: duckdb.DuckDBPyConnection, relation: str) -> list[str]:
    return [str(r[0]) for r in con.execute(f"DESCRIBE {quote_ident(relation)}").fetchall()]


def _find_column(columns: list[str], aliases: tuple[str, ...]) -> str | None:
    lowered = {c.lower(): c for c in columns}
    for alias in aliases:
        if alias in lowered:
            return lowered[alias]
    return None


def discover_label_context(con: duckdb.DuckDBPyConnection, schema: SchemaMap) -> dict[str, Any]:
    try:
        columns = _columns(con, schema.view_name)
    except Exception:
        columns = _columns(con, schema.base_table)
    fraud_reported = _find_column(columns, FRAUD_REPORTED_COLUMNS)
    chargeback = _find_column(columns, CHARGEBACK_COLUMNS)
    fraud_reported_at = _find_column(columns, FRAUD_REPORTED_AT)
    chargeback_at = _find_column(columns, CHARGEBACK_AT)
    mapped = schema.fields.get("fraud_flag") or schema.fields.get("label")
    # The unified view drops a mapped source label and exposes it as fraud_flag.
    if fraud_reported is None and mapped is not None and mapped.column.lower() == "fraud_reported":
        if "fraud_flag" in columns:
            fraud_reported = "fraud_flag"
    labels = []
    if fraud_reported:
        labels.append(
            {
                "name": "fraud_reported",
                "column": fraud_reported,
                "report_date_column": fraud_reported_at,
                "role": "fast detection",
            }
        )
    if chargeback and chargeback != fraud_reported:
        labels.append(
            {
                "name": "chargeback",
                "column": chargeback,
                "report_date_column": chargeback_at,
                "role": "confirmed financial loss",
            }
        )
    if not labels and mapped is not None:
        labels.append(
            {
                "name": mapped.column,
                "column": "fraud_flag" if schema.fields.get("fraud_flag") is not None else "label",
                "report_date_column": fraud_reported_at or chargeback_at,
                "role": "canonical mapped label",
            }
        )
    return {
        "labels": labels,
        "fraud_reported": fraud_reported,
        "chargeback": chargeback,
        "fraud_reported_at": fraud_reported_at,
        "chargeback_at": chargeback_at,
        "decision_column": "decision" if "decision" in columns else None,
        "challenge_result_column": "challenge_result" if "challenge_result" in columns else None,
        "report_dates_available": bool(fraud_reported_at or chargeback_at),
    }


def choose_primary_label(
    context: dict[str, Any],
    *,
    requested: str | None = None,
    goal: str | None = None,
) -> str:
    names = [item["name"] for item in context.get("labels") or []]
    if requested:
        key = requested.strip().lower()
        if key not in names:
            raise ValueError(f"primary label {requested} is not available; have {names}")
        return key
    text = (goal or "").lower()
    if "chargeback" in names and any(tok in text for tok in ("chargeback", "financial loss", "confirmed loss")):
        return "chargeback"
    if "fraud_reported" in names:
        return "fraud_reported"
    return names[0] if names else "fraud_flag"


def label_sql(label: dict[str, Any], *, as_of: str | None = None) -> str:
    """Return a 0/1 SQL expression for one label, optionally as known on as_of."""
    flag = FRAUD_TRUE_SQL.format(flag=quote_ident(label["column"]))
    date_col = label.get("report_date_column")
    if as_of and date_col:
        ident = quote_ident(date_col)
        return (
            f"CASE WHEN {ident} IS NOT NULL AND CAST({ident} AS VARCHAR) <> '' "
            f"AND CAST({ident} AS DATE) <= DATE '{as_of}' THEN 1 ELSE 0 END"
        )
    return flag


def snapshot_date(con: duckdb.DuckDBPyConnection, schema: SchemaMap) -> str | None:
    view = quote_ident(schema.view_name)
    row = con.execute(f'SELECT MAX(CAST("timestamp" AS DATE)) FROM {view}').fetchone()
    if not row or row[0] is None:
        return None
    return str(row[0])[:10]


def measure_lag(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    label: dict[str, Any],
) -> dict[str, Any] | None:
    date_col = label.get("report_date_column")
    if not date_col:
        return None
    view = quote_ident(schema.view_name)
    ident = quote_ident(date_col)
    rows = con.execute(
        f"""
        SELECT DATE_DIFF('day', CAST("timestamp" AS DATE), CAST({ident} AS DATE)) AS lag_days
        FROM {view}
        WHERE {ident} IS NOT NULL AND CAST({ident} AS VARCHAR) <> '' AND "timestamp" IS NOT NULL
        """
    ).fetchall()
    lags = sorted(int(r[0]) for r in rows if r[0] is not None and int(r[0]) >= 0)
    if len(lags) < 5:
        return {"label": label["name"], "n": len(lags), "insufficient": True}
    def pct(p: float) -> int:
        return lags[int(p * (len(lags) - 1))]
    return {
        "label": label["name"],
        "report_date_column": date_col,
        "n": len(lags),
        "lag_p50_days": pct(0.50),
        "lag_p90_days": pct(0.90),
        "lag_max_days": lags[-1],
        "note": (
            "Lag is measured only on labels already reported by the snapshot. "
            "Unreported cases are right-censored, so the observed lag can understate the full delay."
        ),
    }


def plan_forward_test(
    *,
    start: str,
    end: str,
    report_dates_available: bool,
    cutoff: str | None = None,
) -> dict[str, Any] | None:
    if not report_dates_available:
        return None
    start_d = datetime.fromisoformat(start).date()
    end_d = datetime.fromisoformat(end).date()
    if (end_d - start_d).days < 120 and not cutoff:
        return None
    if cutoff:
        cutoff_d = datetime.fromisoformat(cutoff).date()
    else:
        cutoff_d = end_d - timedelta(days=61)
    if cutoff_d <= start_d or cutoff_d >= end_d:
        return None
    forward_start = cutoff_d + timedelta(days=1)
    if (end_d - forward_start).days < 27:
        return None
    return {
        "cutoff": cutoff_d.isoformat(),
        "discovery_start": start_d.isoformat(),
        "discovery_end": cutoff_d.isoformat(),
        "forward_start": forward_start.isoformat(),
        "forward_end": end_d.isoformat(),
        "discovery_labels_as_of": cutoff_d.isoformat(),
        "forward_labels_as_of": end_d.isoformat(),
        "independent": True,
        "note": (
            "The rule is evaluated on the forward window with labels known as of the snapshot. "
            "The forward window is after the discovery cutoff and is not used to choose the rule."
        ),
    }


def added_value_sql(
    pred: str,
    fraud_sql: str,
    *,
    decision_column: str | None,
) -> str | None:
    if not decision_column:
        return None
    decision = f"LOWER(CAST({quote_ident(decision_column)} AS VARCHAR))"
    handled = ", ".join(f"'{item}'" for item in HANDLED_DECISIONS)
    return f"""
        SELECT
          SUM(CASE WHEN {pred} AND {fraud_sql} = 1 THEN 1 ELSE 0 END) AS caught,
          SUM(CASE WHEN {pred} AND {fraud_sql} = 1 AND {decision} IN ('deny', 'denied', 'reject', 'rejected') THEN 1 ELSE 0 END) AS already_denied,
          SUM(CASE WHEN {pred} AND {fraud_sql} = 1 AND {decision} IN ('challenge', 'challenged') THEN 1 ELSE 0 END) AS already_challenged,
          SUM(CASE WHEN {pred} AND {fraud_sql} = 1 AND {decision} IN ({handled}) THEN 1 ELSE 0 END) AS already_handled,
          SUM(CASE WHEN {pred} AND {fraud_sql} = 1 AND {decision} NOT IN ({handled}) THEN 1 ELSE 0 END) AS incremental_tp,
          SUM(CASE WHEN {pred} AND {decision} NOT IN ({handled}) THEN 1 ELSE 0 END) AS incremental_flagged,
          SUM(CASE WHEN {pred} AND {fraud_sql} = 0 AND {decision} NOT IN ({handled}) THEN 1 ELSE 0 END) AS incremental_fp
        FROM {{view}}
        WHERE {{where}}
    """


def default_fraud_sql(schema: SchemaMap) -> str:
    return fraud_expr(schema)
