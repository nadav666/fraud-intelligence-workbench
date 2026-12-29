"""DuckDB helpers: connections, identifier quoting, and JSON-safe rows."""

from __future__ import annotations

import datetime as dt
import decimal
import re
import time
from pathlib import Path
from typing import Any

import duckdb

from fraud_workbench.paths import duckdb_fs_path, resolve_user_path

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class IdentifierError(ValueError):
    """Raised when a table or column name is not a safe SQL identifier."""


def quote_ident(name: str) -> str:
    """Quote a SQL identifier after validating it is a simple unquoted name."""
    if not _IDENT_RE.fullmatch(name):
        raise IdentifierError(f"Unsafe SQL identifier: {name!r}")
    return f'"{name}"'


def sanitize_table_name(raw: str) -> str:
    """Turn a file stem into a safe DuckDB table name."""
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", raw.strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    if not cleaned:
        cleaned = "table"
    if cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned.lower()


def _is_lock_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return any(
        token in text
        for token in (
            "lock",
            "being used by another process",
            "resource temporarily unavailable",
            "io error",
        )
    )


def connect(
    db_path: str | Path,
    *,
    read_only: bool = False,
    retries: int = 8,
) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB database, retrying briefly if Windows still holds the file lock."""
    path = resolve_user_path(db_path)
    if not read_only:
        path.parent.mkdir(parents=True, exist_ok=True)
    last_error: BaseException | None = None
    for attempt in range(max(1, retries)):
        try:
            return duckdb.connect(duckdb_fs_path(path), read_only=read_only)
        except Exception as exc:  # noqa: BLE001 — retry only lock/IO races
            last_error = exc
            if not _is_lock_error(exc) or attempt == retries - 1:
                raise
            time.sleep(0.15 * (attempt + 1))
    assert last_error is not None
    raise last_error


def json_safe(value: Any) -> Any:
    """Convert DuckDB / Python values into JSON-serializable objects."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    return str(value)


def fetch_dicts(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    """Execute SQL and return rows as dictionaries with JSON-safe values."""
    result = con.execute(sql)
    columns = [d[0] for d in result.description]
    rows = result.fetchall()
    return [{col: json_safe(val) for col, val in zip(columns, row)} for row in rows]


def list_user_tables(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Return base tables and views in the main schema, excluding internals."""
    rows = con.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'main'
          AND table_type = 'BASE TABLE'
        ORDER BY table_name
        """
    ).fetchall()
    return [r[0] for r in rows]
