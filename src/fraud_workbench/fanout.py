"""Detect JOIN fan-out in analyst-written investigation SQL.

A query that starts from the fact grain and joins a one-to-many table without
aggregating the many side first inflates row counts and double-counts amounts.
Investigation SQL is rejected when the unaggregated FROM/JOIN cardinality
exceeds the grain of the driving table.
"""

from __future__ import annotations

import re
from typing import Any

import duckdb

from fraud_workbench.db import fetch_dicts, list_user_tables, quote_ident
from fraud_workbench.schema_map import SchemaMap
from fraud_workbench.sql_guard import SqlGuardError, strip_comments, validate_readonly_sql

_STRING_LITERAL = re.compile(r"('([^']|'')*')|(\"([^\"]|\"\")*\")")
_IDENT = re.compile(r'"([^"]+)"|([A-Za-z_][A-Za-z0-9_]*)')
_JOIN = re.compile(r"\bJOIN\b", re.IGNORECASE)
_FROM = re.compile(r"\bFROM\b", re.IGNORECASE)
_CLAUSE_END = re.compile(
    r"\b(GROUP\s+BY|HAVING|ORDER\s+BY|LIMIT|QUALIFY|WINDOW|UNION|EXCEPT|INTERSECT)\b",
    re.IGNORECASE,
)
_TABLE_REF = re.compile(
    r"\b(?:FROM|JOIN)\s+(?:ONLY\s+)?(?:\"([^\"]+)\"|([A-Za-z_][A-Za-z0-9_]*))",
    re.IGNORECASE,
)


class FanoutError(SqlGuardError):
    """Raised when a query inflates the driving table grain."""


def _mask_strings(sql: str) -> str:
    return _STRING_LITERAL.sub(lambda m: "'" + ("x" * max(len(m.group(0)) - 2, 0)) + "'", sql)


def referenced_tables(sql: str) -> list[str]:
    masked = _mask_strings(strip_comments(sql))
    names: list[str] = []
    for match in _TABLE_REF.finditer(masked):
        name = match.group(1) or match.group(2)
        if name and name.lower() not in {"select", "with"} and name not in names:
            names.append(name)
    return names


def _skip_with_clause(masked: str) -> int:
    """Return the index of the outer SELECT after an optional WITH clause."""
    text = masked.lstrip()
    offset = len(masked) - len(text)
    if not text.upper().startswith("WITH"):
        return 0
    i = offset + 4
    depth = 0
    while i < len(masked):
        ch = masked[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(depth - 1, 0)
        elif depth == 0 and masked[i : i + 6].upper() == "SELECT" and (
            i == 0 or not (masked[i - 1].isalnum() or masked[i - 1] == "_")
        ):
            return i
        i += 1
    return 0


def extract_from_clause(sql: str) -> str | None:
    """Return the outer FROM/JOIN/WHERE clause used for a grain-count check."""
    cleaned = strip_comments(sql).strip().rstrip(";")
    masked = _mask_strings(cleaned)
    start = _skip_with_clause(masked)
    depth = 0
    from_at = None
    i = start
    while i < len(masked):
        ch = masked[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(depth - 1, 0)
        elif depth == 0:
            if _FROM.match(masked, i) and (i == 0 or not (masked[i - 1].isalnum() or masked[i - 1] == "_")):
                from_at = i
                break
        i += 1
    if from_at is None:
        return None
    depth = 0
    j = from_at
    end = len(cleaned)
    while j < len(masked):
        ch = masked[j]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(depth - 1, 0)
        elif depth == 0 and j > from_at:
            match = _CLAUSE_END.match(masked, j)
            if match and (j == 0 or not (masked[j - 1].isalnum() or masked[j - 1] == "_")):
                end = j
                break
        j += 1
    return cleaned[from_at:end].strip()


def _first_from_table(from_clause: str) -> str | None:
    masked = _mask_strings(from_clause)
    match = _TABLE_REF.search(masked)
    if not match:
        return None
    return match.group(1) or match.group(2)


def _table_count(con: duckdb.DuckDBPyConnection, name: str) -> int | None:
    try:
        row = con.execute(f"SELECT COUNT(*) FROM {quote_ident(name)}").fetchone()
    except Exception:
        return None
    return int(row[0]) if row else None


def _available_relations(con: duckdb.DuckDBPyConnection) -> set[str]:
    tables = set(list_user_tables(con))
    views = {
        r[0]
        for r in con.execute(
            """
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = 'main' AND table_type = 'VIEW'
            """
        ).fetchall()
    }
    return tables | views


def check_query_fanout(
    con: duckdb.DuckDBPyConnection,
    sql: str,
    schema: SchemaMap,
) -> dict[str, Any]:
    """Return a fan-out report. Raises FanoutError when grain is inflated."""
    validated = validate_readonly_sql(sql)
    masked = _mask_strings(strip_comments(validated))
    if not _JOIN.search(masked):
        return {"checked": False, "reason": "no_join", "fanout": False}

    from_clause = extract_from_clause(validated)
    if not from_clause:
        raise FanoutError(
            "JOIN query grain could not be verified. Rewrite as a single "
            "SELECT/WITH with an explicit FROM/JOIN and aggregate one-to-many "
            "tables before joining them to the fact grain."
        )

    count_sql = f"SELECT COUNT(*) AS n FROM (SELECT 1 AS _fanout_probe {from_clause}) AS _fanout_q"
    # The probe keeps the original FROM/JOIN/WHERE. WITH queries need the CTE prefix.
    outer_start = _skip_with_clause(masked)
    prefix = validated[:outer_start].strip()
    if prefix:
        count_sql = (
            f"{prefix} SELECT COUNT(*) AS n FROM "
            f"(SELECT 1 AS _fanout_probe {from_clause}) AS _fanout_q"
        )

    try:
        join_n = int(fetch_dicts(con, count_sql)[0]["n"])
    except Exception as exc:  # noqa: BLE001
        raise FanoutError(f"JOIN grain check failed: {exc}") from exc

    relations = _available_relations(con)
    tables = [t for t in referenced_tables(validated) if t in relations]
    driving = _first_from_table(from_clause)
    grain_name = None
    grain_n = None
    if schema.view_name in tables or schema.base_table in tables:
        grain_name = schema.base_table
        grain_n = _table_count(con, schema.base_table)
    elif driving and driving in relations:
        grain_name = driving
        grain_n = _table_count(con, driving)
    elif tables:
        grain_name = tables[0]
        grain_n = _table_count(con, tables[0])

    report = {
        "checked": True,
        "fanout": False,
        "join_rows": join_n,
        "grain_table": grain_name,
        "grain_rows": grain_n,
        "tables": tables,
        "from_clause": from_clause,
        "count_sql": count_sql,
    }
    if grain_n is not None and join_n > grain_n:
        report["fanout"] = True
        raise FanoutError(
            f"JOIN fan-out detected: unaggregated join produced {join_n} rows, "
            f"but grain table {grain_name} has {grain_n} rows. Aggregate the "
            "many side first (for example COUNT per key) and then join, or query "
            "the many-side table on its own grain."
        )
    return report
