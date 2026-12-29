"""Read-only SQL guardrails for LLM- and MCP-facing query execution.

Only SELECT / WITH / DESCRIBE / SUMMARIZE / SHOW are allowed. DDL, DML,
COPY, ATTACH, INSTALL, LOAD, and file-reading table functions are rejected.
Every accepted query is wrapped with a hard row limit and a timeout.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Any

import duckdb

from fraud_workbench.db import fetch_dicts, json_safe

ALLOWED_START = frozenset(
    {"SELECT", "WITH", "DESCRIBE", "DESC", "SUMMARIZE", "SHOW", "PIVOT", "UNPIVOT"}
)

FORBIDDEN_KEYWORDS = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "CREATE",
        "ALTER",
        "TRUNCATE",
        "COPY",
        "ATTACH",
        "DETACH",
        "INSTALL",
        "LOAD",
        "EXPORT",
        "IMPORT",
        "PRAGMA",
        "CALL",
        "SET",
        "RESET",
        "VACUUM",
        "CHECKPOINT",
        "GRANT",
        "REVOKE",
        "MERGE",
        "REPLACE",
        "UPSERT",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
        "PREPARE",
        "EXECUTE",
        "DEALLOCATE",
        "ANALYZE",
        "COMMENT",
        "USE",
    }
)

FORBIDDEN_FUNCTIONS = frozenset(
    {
        "read_csv",
        "read_csv_auto",
        "read_parquet",
        "parquet_scan",
        "read_json",
        "read_json_auto",
        "read_ndjson",
        "read_ndjson_auto",
        "read_text",
        "read_blob",
        "glob",
        "sniff_csv",
        "iceberg_scan",
        "delta_scan",
        "sqlite_scan",
        "postgres_scan",
        "mysql_scan",
        "query",
        "query_table",
        "getenv",
        "current_setting",
    }
)

_LINE_COMMENT = re.compile(r"--[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_STRING_LITERAL = re.compile(r"('([^']|'')*')|(\"([^\"]|\"\")*\")")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# Single-quoted literals after FROM/JOIN are file reads. Double-quoted names are identifiers.
_FROM_STRING = re.compile(
    r"\b(FROM|JOIN)\s+'([^']|'')*'",
    re.IGNORECASE,
)
_FILE_LIKE = re.compile(
    r"\.(csv|tsv|txt|parquet|json|gz|db|sqlite|xlsx)(\.gz)?$",
    re.IGNORECASE,
)


class SqlGuardError(ValueError):
    """Raised when a query is rejected by the read-only guard."""


@dataclass(frozen=True)
class QueryResult:
    sql: str
    executed_sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool
    timeout_seconds: float
    row_limit: int


def strip_comments(sql: str) -> str:
    without_block = _BLOCK_COMMENT.sub(" ", sql)
    return _LINE_COMMENT.sub(" ", without_block)


def _mask_strings(sql: str) -> str:
    """Replace quoted literals with same-length placeholders, keeping indexes aligned."""

    def repl(match: re.Match[str]) -> str:
        text = match.group(0)
        if len(text) < 2:
            return text
        return text[0] + ("x" * (len(text) - 2)) + text[-1]

    return _STRING_LITERAL.sub(repl, sql)


def _split_statements(sql: str) -> list[str]:
    masked = _mask_strings(sql)
    parts: list[str] = []
    start = 0
    for idx, ch in enumerate(masked):
        if ch == ";":
            stmt = sql[start:idx].strip()
            if stmt:
                parts.append(stmt)
            start = idx + 1
    tail = sql[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def validate_readonly_sql(sql: str) -> str:
    """Return a normalized single statement or raise SqlGuardError."""
    if sql is None or not str(sql).strip():
        raise SqlGuardError("Empty SQL is not allowed.")

    cleaned = strip_comments(str(sql)).strip()
    if not cleaned:
        raise SqlGuardError("SQL contains only comments.")

    statements = _split_statements(cleaned)
    if len(statements) != 1:
        raise SqlGuardError("Only a single SQL statement is allowed.")

    statement = statements[0]
    masked = _mask_strings(statement)
    words = [w.upper() for w in _WORD.findall(masked)]
    if not words:
        raise SqlGuardError("SQL does not contain a valid statement keyword.")

    start = words[0]
    if start not in ALLOWED_START:
        raise SqlGuardError(
            f"Statement type {start!r} is not allowed. "
            "Use SELECT, WITH, DESCRIBE, SUMMARIZE, or SHOW."
        )

    forbidden_hit = sorted(set(words) & FORBIDDEN_KEYWORDS)
    if forbidden_hit:
        raise SqlGuardError(
            "Forbidden keyword(s) in SQL: " + ", ".join(forbidden_hit)
        )

    lowered_words = {w.lower() for w in _WORD.findall(masked)}
    func_hit = sorted(lowered_words & FORBIDDEN_FUNCTIONS)
    if func_hit:
        raise SqlGuardError(
            "Forbidden file or system function(s): " + ", ".join(func_hit)
        )

    if _FROM_STRING.search(statement):
        raise SqlGuardError("Reading tables from file path literals is not allowed.")

    for match in _STRING_LITERAL.finditer(statement):
        token = match.group(0)
        if token.startswith('"'):
            # Double-quoted tokens are identifiers, not file paths.
            continue
        literal = token[1:-1]
        if _FILE_LIKE.search(literal) or "/" in literal or "\\" in literal:
            raise SqlGuardError(
                "File-path string literals are not allowed in read-only SQL."
            )

    return statement.rstrip(";").strip()


def apply_row_limit(sql: str, row_limit: int) -> str:
    """Wrap SELECT/WITH queries so the caller cannot exceed the row cap."""
    start = _WORD.findall(_mask_strings(sql))[0].upper()
    if start in {"SELECT", "WITH", "PIVOT", "UNPIVOT"}:
        return f"SELECT * FROM ({sql}) AS _readonly_q LIMIT {int(row_limit)}"
    return sql


def execute_readonly(
    con: duckdb.DuckDBPyConnection,
    sql: str,
    *,
    row_limit: int = 1000,
    timeout_seconds: float = 15.0,
) -> QueryResult:
    """Validate and execute a read-only query with timeout and row limits."""
    if row_limit < 1:
        raise SqlGuardError("row_limit must be >= 1.")
    if timeout_seconds <= 0:
        raise SqlGuardError("timeout_seconds must be > 0.")

    validated = validate_readonly_sql(sql)
    executed = apply_row_limit(validated, row_limit)

    timer = threading.Timer(timeout_seconds, con.interrupt)
    timer.daemon = True
    timer.start()
    try:
        result = con.execute(executed)
        columns = [d[0] for d in result.description] if result.description else []
        raw_rows = result.fetchall()
    except duckdb.InterruptException as exc:
        raise SqlGuardError(
            f"Query exceeded timeout of {timeout_seconds} seconds."
        ) from exc
    except Exception as exc:  # noqa: BLE001 — surface DuckDB errors to the caller
        message = str(exc)
        if "INTERRUPT" in message.upper() or "interrupted" in message.lower():
            raise SqlGuardError(
                f"Query exceeded timeout of {timeout_seconds} seconds."
            ) from exc
        raise
    finally:
        timer.cancel()

    rows = [
        {col: json_safe(val) for col, val in zip(columns, row)} for row in raw_rows
    ]
    truncated = len(rows) >= row_limit and _WORD.findall(_mask_strings(validated))[
        0
    ].upper() in {"SELECT", "WITH"}
    return QueryResult(
        sql=validated,
        executed_sql=executed,
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
        timeout_seconds=timeout_seconds,
        row_limit=row_limit,
    )


def execute_internal(
    con: duckdb.DuckDBPyConnection, sql: str
) -> list[dict[str, Any]]:
    """Run trusted workbench SQL (profiling / integrity). Not for LLM input."""
    return fetch_dicts(con, sql)
