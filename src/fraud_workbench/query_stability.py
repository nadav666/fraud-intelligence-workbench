"""Compare saved investigation query results with a live re-execution.

SQL without a unique ORDER BY is allowed. Ties, LIMIT, and missing ORDER BY
can change row order or which tied rows appear. The auditor accepts any live
result that is a valid evaluation of the saved SQL, and still rejects rows
that the warehouse does not support.
"""

from __future__ import annotations

import re
from typing import Any

import duckdb

from fraud_workbench.auditor import _compare_rows, _row_mismatch
from fraud_workbench.db import quote_ident
from fraud_workbench.sql_guard import execute_readonly, strip_comments, validate_readonly_sql

_STRING_LITERAL = re.compile(r"('([^']|'')*')|(\"([^\"]|\"\")*\")")
_LIMIT_TAIL = re.compile(
    r"\bLIMIT\s+(\d+)(?:\s+OFFSET\s+(\d+))?\s*$",
    re.IGNORECASE,
)
_OFFSET_LIMIT_TAIL = re.compile(
    r"\bOFFSET\s+(\d+)\s+LIMIT\s+(\d+)\s*$",
    re.IGNORECASE,
)
_ORDER_BY = re.compile(r"\bORDER\s+BY\b", re.IGNORECASE)


def _mask_strings(sql: str) -> str:
    def repl(match: re.Match[str]) -> str:
        text = match.group(0)
        if len(text) < 2:
            return text
        return text[0] + ("x" * (len(text) - 2)) + text[-1]

    return _STRING_LITERAL.sub(repl, sql)


def _depth_at(masked: str) -> list[int]:
    depth = 0
    depths = []
    for ch in masked:
        if ch == "(":
            depths.append(depth)
            depth += 1
        elif ch == ")":
            depth = max(depth - 1, 0)
            depths.append(depth)
        else:
            depths.append(depth)
    return depths


def parse_limit_offset(sql: str) -> tuple[int | None, int]:
    cleaned = strip_comments(sql).strip().rstrip(";")
    masked = _mask_strings(cleaned)
    depths = _depth_at(masked)
    match = _LIMIT_TAIL.search(masked)
    if match and depths[match.start()] == 0:
        limit_n = int(match.group(1))
        offset_n = int(match.group(2) or 0)
        return limit_n, offset_n
    match = _OFFSET_LIMIT_TAIL.search(masked)
    if match and depths[match.start()] == 0:
        return int(match.group(2)), int(match.group(1))
    return None, 0


def strip_limit_offset(sql: str) -> str:
    cleaned = validate_readonly_sql(sql)
    masked = _mask_strings(cleaned)
    depths = _depth_at(masked)
    match = _LIMIT_TAIL.search(masked)
    if match and depths[match.start()] == 0:
        return cleaned[: match.start()].strip()
    match = _OFFSET_LIMIT_TAIL.search(masked)
    if match and depths[match.start()] == 0:
        return cleaned[: match.start()].strip()
    return cleaned


def parse_order_by(sql: str) -> list[tuple[str, str]] | None:
    """Return [(expr, ASC|DESC), ...] for the outer ORDER BY, or None if absent."""
    cleaned = strip_limit_offset(sql)
    masked = _mask_strings(cleaned)
    depths = _depth_at(masked)
    order_at = None
    for match in _ORDER_BY.finditer(masked):
        if depths[match.start()] == 0:
            order_at = match.end()
    if order_at is None:
        return None
    clause = cleaned[order_at:].strip()
    if not clause:
        return None
    items: list[tuple[str, str]] = []
    buf: list[str] = []
    depth = 0
    masked_clause = _mask_strings(clause)
    for idx, ch in enumerate(masked_clause):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(depth - 1, 0)
        if ch == "," and depth == 0:
            items.append(_parse_order_item("".join(buf).strip()))
            buf = []
            continue
        buf.append(clause[idx])
    tail = "".join(buf).strip()
    if tail:
        items.append(_parse_order_item(tail))
    return items or None


def _parse_order_item(item: str) -> tuple[str, str]:
    direction = "ASC"
    expr = item.strip()
    upper = expr.upper()
    if upper.endswith(" DESC"):
        direction = "DESC"
        expr = expr[: -len(" DESC")].strip()
    elif upper.endswith(" ASC"):
        expr = expr[: -len(" ASC")].strip()
    if upper.endswith(" NULLS LAST") or upper.endswith(" NULLS FIRST"):
        expr = expr.rsplit(None, 2)[0].strip()
    return expr, direction


def _order_value(row: dict[str, Any], expr: str, columns: list[str]) -> Any:
    token = expr.strip().strip('"')
    if token.isdigit():
        idx = int(token) - 1
        if 0 <= idx < len(columns):
            return row.get(columns[idx])
        return None
    if token in row:
        return row[token]
    lowered = {str(k).lower(): k for k in row}
    if token.lower() in lowered:
        return row[lowered[token.lower()]]
    return None


def _order_key(row: dict[str, Any], order_by: list[tuple[str, str]], columns: list[str]) -> tuple:
    key = []
    for expr, direction in order_by:
        value = _order_value(row, expr, columns)
        number = None
        if value is not None and not isinstance(value, bool):
            try:
                number = float(value)
            except (TypeError, ValueError):
                number = None
        comparable: Any
        if number is not None:
            comparable = number
        elif value is None:
            comparable = None
        else:
            comparable = str(value)
        # DESC sorts larger values first.
        if direction == "DESC":
            if isinstance(comparable, (int, float)):
                comparable = -comparable
            elif comparable is None:
                comparable = ""
            else:
                comparable = "".join(chr(255 - ord(ch)) for ch in str(comparable)[:64])
        key.append((comparable is None, comparable))
    return tuple(key)


def _row_in(row: dict[str, Any], candidates: list[dict[str, Any]]) -> bool:
    return any(_row_mismatch(row, candidate) is None for candidate in candidates)


def _expected_count(unlimited_n: int, limit_n: int | None, offset_n: int) -> int:
    remaining = max(unlimited_n - offset_n, 0)
    if limit_n is None:
        return remaining
    return min(limit_n, remaining)


def _valid_ordered_page(
    recorded: list[dict[str, Any]],
    unlimited: list[dict[str, Any]],
    order_by: list[tuple[str, str]],
    limit_n: int | None,
    offset_n: int,
) -> str | None:
    columns = list(unlimited[0].keys()) if unlimited else (list(recorded[0].keys()) if recorded else [])
    ordered = sorted(unlimited, key=lambda row: _order_key(row, order_by, columns))
    page_end = offset_n + (limit_n if limit_n is not None else len(ordered))
    page = ordered[offset_n:page_end]
    if not recorded and not page:
        return None
    if not page:
        return "ordered page is empty but recorded rows were saved"
    cutoff = _order_key(page[-1], order_by, columns)
    start_key = _order_key(page[0], order_by, columns)
    for row in recorded:
        key = _order_key(row, order_by, columns)
        if key > cutoff:
            return "recorded row is outside the requested ORDER BY / LIMIT page"
        if offset_n and key < start_key:
            return "recorded row is before the requested OFFSET"
    # Every unlimited row strictly better than the cutoff must be present,
    # except rows skipped by OFFSET.
    recorded_keys = [_order_key(row, order_by, columns) for row in recorded]
    for row in ordered[:page_end]:
        key = _order_key(row, order_by, columns)
        if offset_n and key < start_key:
            continue
        if key < cutoff and recorded_keys.count(key) < sum(
            1 for other in ordered if _order_key(other, order_by, columns) == key
        ):
            # A strictly better key than the cutoff cannot be omitted.
            if not _row_in(row, recorded):
                return "a higher-ranked row required by ORDER BY / LIMIT is missing from the saved result"
    return None


def _row_exists_sql(unlimited_sql: str, row: dict[str, Any]) -> str:
    predicates = []
    for key, value in row.items():
        ident = quote_ident(str(key))
        if value is None:
            predicates.append(f"{ident} IS NULL")
        elif isinstance(value, bool):
            predicates.append(f"{ident} IS {'TRUE' if value else 'FALSE'}")
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            predicates.append(f"TRY_CAST({ident} AS DOUBLE) = {float(value)}")
        else:
            escaped = str(value).replace("'", "''")
            predicates.append(f"CAST({ident} AS VARCHAR) = '{escaped}'")
    where = " AND ".join(predicates) if predicates else "TRUE"
    return f"SELECT COUNT(*) AS n FROM ({unlimited_sql}) AS _audit_u WHERE {where}"


def compare_saved_query(
    con: duckdb.DuckDBPyConnection,
    sql: str,
    recorded: Any,
    *,
    row_limit: int = 1000,
    timeout_seconds: float = 15.0,
) -> str | None:
    """Return a mismatch reason, or None if the saved result is a valid evaluation."""
    if not isinstance(recorded, list):
        live = execute_readonly(con, sql, row_limit=row_limit, timeout_seconds=timeout_seconds)
        return _compare_rows(recorded, live.rows)

    live = execute_readonly(con, sql, row_limit=max(row_limit, len(recorded) + 5), timeout_seconds=timeout_seconds)
    exact = _compare_rows(recorded, live.rows)
    if exact is None:
        return None

    limit_n, offset_n = parse_limit_offset(sql)
    order_by = parse_order_by(sql)
    # Without LIMIT, the full result set must match. Order may differ.
    if limit_n is None and offset_n == 0:
        return exact

    unlimited_sql = strip_limit_offset(sql)
    unlimited = execute_readonly(
        con,
        unlimited_sql,
        row_limit=max(row_limit, 1000),
        timeout_seconds=timeout_seconds,
    )
    unlimited_rows = unlimited.rows
    unlimited_truncated = unlimited.truncated

    if len(recorded) != _expected_count(
        unlimited.row_count if not unlimited_truncated else max(unlimited.row_count, len(recorded)),
        limit_n,
        offset_n,
    ) and not unlimited_truncated:
        return (
            f"saved row count {len(recorded)} is not a valid LIMIT/OFFSET page "
            f"of {unlimited.row_count} rows"
        )

    for row in recorded:
        if _row_in(row, unlimited_rows):
            continue
        if unlimited_truncated:
            exists = execute_readonly(
                con,
                _row_exists_sql(unlimited_sql, row),
                row_limit=5,
                timeout_seconds=timeout_seconds,
            )
            if int((exists.rows or [{}])[0].get("n") or 0) > 0:
                continue
        return f"saved row is not in the live query result: {row}"

    if order_by and not unlimited_truncated:
        page_error = _valid_ordered_page(recorded, unlimited_rows, order_by, limit_n, offset_n)
        if page_error:
            return page_error
    return None
