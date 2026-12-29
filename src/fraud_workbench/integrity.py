"""Deterministic, evidence-traceable data integrity gate."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import duckdb

from fraud_workbench.db import fetch_dicts, list_user_tables, quote_ident
from fraud_workbench.reports import write_json, write_text
from fraud_workbench.schema_map import SchemaMap

Status = Literal["PASS", "WARN", "FAIL"]

CRITICAL_FIELDS = ("transaction_id", "timestamp", "amount", "entity")
NULL_RATE_FAIL = 0.01


@dataclass
class CheckResult:
    name: str
    status: Status
    summary: str
    sql: list[str]
    result: Any
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class IntegrityReport:
    dataset_name: str
    view_name: str
    overall_status: Status
    checks: list[CheckResult]
    generated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_name": self.dataset_name,
            "view_name": self.view_name,
            "overall_status": self.overall_status,
            "generated_at": self.generated_at,
            "checks": [asdict(c) for c in self.checks],
        }


def _overall(checks: list[CheckResult]) -> Status:
    if any(c.status == "FAIL" for c in checks):
        return "FAIL"
    if any(c.status == "WARN" for c in checks):
        return "WARN"
    return "PASS"


def _run(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    return fetch_dicts(con, sql)


def check_row_counts_and_schema(
    con: duckdb.DuckDBPyConnection, schema: SchemaMap
) -> CheckResult:
    tables = list_user_tables(con)
    sqls = [
        "SELECT table_name, table_type FROM information_schema.tables WHERE table_schema = 'main' ORDER BY table_name"
    ]
    objects = _run(con, sqls[0])
    counts: dict[str, int] = {}
    missing: list[str] = []
    if schema.base_table not in tables:
        missing.append(schema.base_table)
    described: dict[str, set[str]] = {}
    for mapping in schema.fields.values():
        if mapping is None:
            continue
        if mapping.table not in tables:
            missing.append(mapping.table)
            continue
        if mapping.table not in described:
            describe_sql = f"DESCRIBE {quote_ident(mapping.table)}"
            sqls.append(describe_sql)
            described[mapping.table] = {
                r["column_name"] for r in _run(con, describe_sql)
            }
        if mapping.column not in described[mapping.table]:
            missing.append(f"{mapping.table}.{mapping.column}")
    for table in tables:
        if table == schema.view_name:
            continue
        count_sql = f"SELECT COUNT(*) AS n FROM {quote_ident(table)}"
        sqls.append(count_sql)
        counts[table] = int(_run(con, count_sql)[0]["n"])

    status: Status = "FAIL" if missing or counts.get(schema.base_table, 0) == 0 else "PASS"
    summary = (
        f"Missing objects: {missing}"
        if missing
        else f"Base table {schema.base_table} has {counts.get(schema.base_table, 0)} rows; schema columns resolved."
    )
    return CheckResult(
        name="row_counts_and_schema_conformance",
        status=status,
        summary=summary,
        sql=sqls,
        result={"objects": objects, "row_counts": counts, "missing": missing},
    )


def check_primary_key(
    con: duckdb.DuckDBPyConnection, schema: SchemaMap
) -> CheckResult:
    mapping = schema.fields.get("transaction_id")
    if mapping is None:
        sql = f"SELECT COUNT(*) AS n FROM {quote_ident(schema.base_table)}"
        n = int(_run(con, sql)[0]["n"])
        return CheckResult(
            name="primary_key_uniqueness",
            status="WARN",
            summary="No transaction_id mapping; uniqueness could not be proven.",
            sql=[sql],
            result={"row_count": n},
        )
    ident_t = quote_ident(mapping.table)
    ident_c = quote_ident(mapping.column)
    sql_dup = f"""
        SELECT {ident_c} AS pk, COUNT(*) AS n
        FROM {ident_t}
        GROUP BY {ident_c}
        HAVING COUNT(*) > 1
        ORDER BY n DESC
        LIMIT 20
    """
    sql_stats = f"""
        SELECT
          COUNT(*) AS row_count,
          COUNT(DISTINCT {ident_c}) AS distinct_pk,
          COUNT(*) FILTER (WHERE {ident_c} IS NULL) AS null_pk
        FROM {ident_t}
    """
    dups = _run(con, sql_dup)
    stats = _run(con, sql_stats)[0]
    fail = bool(dups) or int(stats["null_pk"] or 0) > 0 or int(stats["distinct_pk"]) != int(stats["row_count"])
    return CheckResult(
        name="primary_key_uniqueness",
        status="FAIL" if fail else "PASS",
        summary=(
            f"Duplicate or null primary keys found on {mapping.table}.{mapping.column}."
            if fail
            else f"{mapping.table}.{mapping.column} is unique across {stats['row_count']} rows."
        ),
        sql=[sql_stats.strip(), sql_dup.strip()],
        result={"stats": stats, "duplicate_examples": dups},
    )


def check_null_rates(
    con: duckdb.DuckDBPyConnection, schema: SchemaMap
) -> CheckResult:
    sqls: list[str] = []
    rates: dict[str, Any] = {}
    failures: list[str] = []
    warnings: list[str] = []
    for field in (
        "transaction_id",
        "timestamp",
        "amount",
        "entity",
        "account",
        "card",
        "counterparty",
        "merchant",
        "label",
        "fraud_flag",
        "status",
        "decision",
        "score",
    ):
        mapping = schema.fields.get(field)
        if mapping is None:
            continue
        sql = f"""
            SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE {quote_ident(mapping.column)} IS NULL) AS null_count
            FROM {quote_ident(mapping.table)}
        """
        sqls.append(sql.strip())
        stats = _run(con, sql)[0]
        row_count = int(stats["row_count"] or 0)
        null_count = int(stats["null_count"] or 0)
        rate = (null_count / row_count) if row_count else 0.0
        rates[field] = {
            "table": mapping.table,
            "column": mapping.column,
            "null_count": null_count,
            "null_rate": rate,
        }
        if field in CRITICAL_FIELDS and rate > NULL_RATE_FAIL:
            failures.append(f"{field} null_rate={rate:.2%}")
        elif rate > 0.5:
            warnings.append(f"{field} null_rate={rate:.2%}")
    if failures:
        status: Status = "FAIL"
        summary = "Critical mapped fields exceed NULL threshold: " + ", ".join(failures)
    elif warnings:
        status = "WARN"
        summary = "Non-critical mapped fields are sparsely populated: " + ", ".join(warnings)
    else:
        status = "PASS"
        summary = "NULL rates on mapped fields are within tolerance."
    return CheckResult(
        name="null_rates_critical_fields",
        status=status,
        summary=summary,
        sql=sqls,
        result=rates,
    )


def _parse_ts(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value)
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(text[:19], fmt) if " " in fmt or "T" in fmt else datetime.strptime(text[:10], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def check_timestamp_range_and_partial_period(
    con: duckdb.DuckDBPyConnection, schema: SchemaMap
) -> CheckResult:
    mapping = schema.fields.get("timestamp")
    if mapping is None:
        return CheckResult(
            name="timestamp_range_and_partial_period",
            status="WARN",
            summary="No timestamp mapping; period completeness could not be assessed.",
            sql=[],
            result={},
        )
    table = quote_ident(mapping.table)
    col = quote_ident(mapping.column)
    range_sql = f"""
        SELECT
          MIN({col}) AS min_ts,
          MAX({col}) AS max_ts,
          COUNT(*) AS row_count,
          COUNT(*) FILTER (WHERE {col} IS NULL) AS null_ts
        FROM {table}
    """
    daily_sql = f"""
        SELECT
          CAST({col} AS DATE) AS event_date,
          COUNT(*) AS n,
          MIN({col}) AS min_ts,
          MAX({col}) AS max_ts
        FROM {table}
        WHERE {col} IS NOT NULL
        GROUP BY 1
        ORDER BY 1
    """
    range_row = _run(con, range_sql)[0]
    daily = _run(con, daily_sql)
    flags: list[str] = []
    details: dict[str, Any] = {"range": range_row, "daily": daily}

    if not daily:
        return CheckResult(
            name="timestamp_range_and_partial_period",
            status="FAIL",
            summary="No usable timestamps found.",
            sql=[range_sql.strip(), daily_sql.strip()],
            result=details,
        )

    last = daily[-1]
    last_max = _parse_ts(last["max_ts"])
    last_date = _parse_ts(str(last["event_date"])[:10])
    counts = [int(r["n"]) for r in daily]
    median = sorted(counts)[len(counts) // 2] if counts else 0
    details["median_daily_count"] = median

    if last_max and last_max.hour < 23:
        flags.append(
            f"trailing day {last['event_date']} ends at {last_max.isoformat()} (before 23:00)"
        )
    if median and int(last["n"]) < 0.5 * median:
        flags.append(
            f"trailing day volume {last['n']} is below 50% of median daily volume {median}"
        )

    if last_date:
        # ISO week ends on Sunday.
        month_complete = (last_date + timedelta(days=1)).month != last_date.month
        day_complete = bool(last_max and last_max.hour >= 23)
        # A finished month-end day is not a partial month just because it falls mid-week.
        if last_date.weekday() != 6 and not (month_complete and day_complete):
            flags.append(
                f"trailing week is incomplete: last date {last_date.date().isoformat()} is not Sunday"
            )
        next_day = last_date + timedelta(days=1)
        if next_day.month == last_date.month:
            flags.append(
                f"trailing month is incomplete: last date {last_date.date().isoformat()} is not month-end"
            )

    status: Status = "WARN" if flags else "PASS"
    summary = (
        "Partial trailing period detected: " + "; ".join(flags)
        if flags
        else f"Timestamp range {range_row['min_ts']} → {range_row['max_ts']} looks complete at day/month grain."
    )
    return CheckResult(
        name="timestamp_range_and_partial_period",
        status=status,
        summary=summary,
        sql=[range_sql.strip(), daily_sql.strip()],
        result=details,
        details={"flags": flags},
    )


def check_join_reconciliation(
    con: duckdb.DuckDBPyConnection, schema: SchemaMap
) -> CheckResult:
    amount = schema.fields.get("amount")
    base_amount_expr = (
        f"SUM(TRY_CAST({quote_ident(amount.column)} AS DOUBLE))"
        if amount and amount.table == schema.base_table
        else "NULL"
    )
    view_amount_expr = "SUM(TRY_CAST(amount AS DOUBLE))" if amount else "NULL"
    base_sql = f"""
        SELECT COUNT(*) AS n, {base_amount_expr} AS total_amount
        FROM {quote_ident(schema.base_table)}
    """
    view_exists_sql = f"""
        SELECT COUNT(*) AS n
        FROM information_schema.tables
        WHERE table_schema = 'main' AND table_name = '{schema.view_name}'
    """
    exists = int(_run(con, view_exists_sql)[0]["n"])
    if not exists:
        return CheckResult(
            name="join_reconciliation_fanout",
            status="FAIL",
            summary=f"Unified view {schema.view_name} does not exist.",
            sql=[view_exists_sql.strip(), base_sql.strip()],
            result={},
        )
    view_sql = f"""
        SELECT COUNT(*) AS n, {view_amount_expr} AS total_amount
        FROM {quote_ident(schema.view_name)}
    """
    base = _run(con, base_sql)[0]
    view = _run(con, view_sql)[0]
    base_n = int(base["n"])
    view_n = int(view["n"])
    base_amt = base["total_amount"]
    view_amt = view["total_amount"]
    amount_mismatch = False
    if base_amt is not None and view_amt is not None:
        amount_mismatch = abs(float(base_amt) - float(view_amt)) > 1e-6
    fanout = view_n != base_n or amount_mismatch
    if not schema.joins:
        summary = (
            f"Single-table view preserves {view_n} rows"
            + (f" and amount {view_amt}." if view_amt is not None else ".")
        )
        status: Status = "FAIL" if fanout else "PASS"
    elif fanout:
        status = "FAIL"
        summary = (
            f"JOIN fan-out / leakage detected: base {schema.base_table} has {base_n} rows "
            f"and amount {base_amt}; view {schema.view_name} has {view_n} rows and amount {view_amt}."
        )
    else:
        status = "PASS"
        summary = (
            f"Joined view preserves base grain: {view_n} rows and amount {view_amt} "
            f"match {schema.base_table}."
        )
    return CheckResult(
        name="join_reconciliation_fanout",
        status=status,
        summary=summary,
        sql=[view_exists_sql.strip(), base_sql.strip(), view_sql.strip()],
        result={"base": base, "view": view, "joins": [j.model_dump() for j in schema.joins]},
    )


def run_integrity_gate(
    con: duckdb.DuckDBPyConnection, schema: SchemaMap
) -> IntegrityReport:
    checks = [
        check_row_counts_and_schema(con, schema),
        check_primary_key(con, schema),
        check_null_rates(con, schema),
        check_timestamp_range_and_partial_period(con, schema),
        check_join_reconciliation(con, schema),
    ]
    return IntegrityReport(
        dataset_name=schema.dataset_name,
        view_name=schema.view_name,
        overall_status=_overall(checks),
        checks=checks,
        generated_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    )


def integrity_markdown(report: IntegrityReport) -> str:
    lines = [
        f"# Integrity gate — {report.dataset_name}",
        "",
        f"- Overall status: **{report.overall_status}**",
        f"- Unified view: `{report.view_name}`",
        f"- Generated at: {report.generated_at}",
        "",
    ]
    for check in report.checks:
        lines.append(f"## {check.name} — {check.status}")
        lines.append("")
        lines.append(check.summary)
        lines.append("")
        lines.append("Evidence SQL:")
        lines.append("")
        for sql in check.sql:
            lines.append("```sql")
            lines.append(sql)
            lines.append("```")
            lines.append("")
        lines.append("Result:")
        lines.append("")
        lines.append("```json")
        import json

        payload = json.dumps(check.result, indent=2, default=str)
        if len(payload) > 8000:
            payload = payload[:8000] + "\n... truncated ..."
        lines.append(payload)
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def write_integrity_report(report: IntegrityReport, output_dir: str | Path) -> dict[str, str]:
    out = Path(output_dir)
    json_path = write_json(out / "integrity_report.json", report.to_dict())
    md_path = write_text(out / "integrity_report.md", integrity_markdown(report))
    return {"json": str(json_path), "markdown": str(md_path)}
