"""Create a unified analytical view from an approved schema map."""

from __future__ import annotations

import duckdb

from fraud_workbench.db import IdentifierError, quote_ident, sanitize_table_name
from fraud_workbench.schema_map import JoinMapping, SchemaMap

CANONICAL_SELECT_ORDER = (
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
    "score",
    "status",
    "decision",
    "fraud_reported_at",
    "chargeback_at",
)


def _col(table_alias: str, column: str) -> str:
    return f"{quote_ident(table_alias)}.{quote_ident(column)}"


def _safe_alias(name: str) -> str:
    try:
        quote_ident(name)
        return name
    except IdentifierError:
        return sanitize_table_name(name)


def _aggregate_many_side(join: JoinMapping, alias: str) -> str:
    """Collapse a 1-to-many table to one row per join key."""
    right = quote_ident(join.right_table)
    key = quote_ident(join.right_key)
    count_col = quote_ident(_safe_alias(f"{join.right_table}_row_count"))
    return (
        f"(SELECT {key} AS {key}, COUNT(*) AS {count_col} "
        f"FROM {right} GROUP BY {key}) AS {quote_ident(alias)}"
    )


def _describe_columns(con: duckdb.DuckDBPyConnection, relation_sql: str) -> list[str]:
    rows = con.execute(f"DESCRIBE SELECT * FROM {relation_sql}").fetchall()
    return [str(r[0]) for r in rows]


def _joined_dimension_selects(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    joined_aliases: dict[str, str],
    aggregated_tables: set[str],
) -> list[str]:
    """Expose joined dimension attributes without changing grain."""
    extras: list[str] = []
    for table, alias in joined_aliases.items():
        if table == schema.base_table:
            continue
        if table in aggregated_tables:
            columns = [
                schema_join.right_key
                for schema_join in schema.joins
                if schema_join.right_table == table
            ][:1] + [_safe_alias(f"{table}_row_count")]
        else:
            columns = _describe_columns(con, quote_ident(table))
        for column in columns:
            safe_col = _safe_alias(column)
            out_name = _safe_alias(f"{table}__{safe_col}")
            extras.append(f"{_col(alias, safe_col)} AS {quote_ident(out_name)}")
    return extras


def build_view_sql(
    schema: SchemaMap,
    *,
    extra_selects: list[str] | None = None,
    aggregated_tables: set[str] | None = None,
) -> str:
    """Return CREATE VIEW SQL for the unified fraud_events view."""
    base = schema.base_table
    base_alias = "base"
    select_parts: list[str] = []
    for field in CANONICAL_SELECT_ORDER:
        mapping = schema.fields.get(field)
        if mapping is None:
            continue
        alias = base_alias if mapping.table == base else mapping.table
        select_parts.append(f"{_col(alias, mapping.column)} AS {quote_ident(field)}")

    exclude_cols: list[str] = []
    seen_exclude: set[str] = set()
    for field in CANONICAL_SELECT_ORDER:
        mapping = schema.fields.get(field)
        if mapping is None or mapping.table != base:
            continue
        # Drop the raw source column so the canonical alias is the only copy.
        if mapping.column not in seen_exclude:
            exclude_cols.append(mapping.column)
            seen_exclude.add(mapping.column)
    if exclude_cols:
        excluded = ", ".join(quote_ident(c) for c in exclude_cols)
        select_parts.append(f"{quote_ident(base_alias)}.* EXCLUDE ({excluded})")
    else:
        select_parts.append(f"{quote_ident(base_alias)}.*")

    from_sql = f"{quote_ident(base)} AS {quote_ident(base_alias)}"
    join_sql: list[str] = []
    joined_aliases = {base: base_alias}
    aggregated = aggregated_tables if aggregated_tables is not None else set()

    pending = list(schema.joins)
    safety = 0
    while pending and safety < 20:
        safety += 1
        progress = False
        remaining: list[JoinMapping] = []
        for join in pending:
            left_ready = join.left_table in joined_aliases
            right_ready = join.right_table in joined_aliases
            if not left_ready and not right_ready:
                remaining.append(join)
                continue
            if left_ready and not right_ready:
                left_alias = joined_aliases[join.left_table]
                right_alias = join.right_table
                how = "LEFT" if join.how == "left" else "INNER"
                if join.preserve_grain and join.cardinality in {
                    "one_to_many",
                    "many_to_many",
                }:
                    right_rel = _aggregate_many_side(join, right_alias)
                    aggregated.add(join.right_table)
                else:
                    right_rel = f"{quote_ident(join.right_table)} AS {quote_ident(right_alias)}"
                join_sql.append(
                    f"{how} JOIN {right_rel} ON {_col(left_alias, join.left_key)} = {_col(right_alias, join.right_key)}"
                )
                joined_aliases[join.right_table] = right_alias
                progress = True
            elif right_ready and not left_ready:
                right_alias = joined_aliases[join.right_table]
                left_alias = join.left_table
                how = "LEFT" if join.how == "left" else "INNER"
                join_sql.append(
                    f"{how} JOIN {quote_ident(join.left_table)} AS {quote_ident(left_alias)} "
                    f"ON {_col(left_alias, join.left_key)} = {_col(right_alias, join.right_key)}"
                )
                joined_aliases[join.left_table] = left_alias
                progress = True
            else:
                progress = True
        if not progress:
            break
        pending = remaining

    if extra_selects:
        select_parts.extend(extra_selects)

    select_sql = ",\n  ".join(select_parts) if select_parts else f"{quote_ident(base_alias)}.*"
    joins = "\n".join(join_sql)
    view = quote_ident(schema.view_name)
    return (
        f"CREATE OR REPLACE VIEW {view} AS\n"
        f"SELECT\n  {select_sql}\n"
        f"FROM {from_sql}\n"
        f"{joins}"
    ).strip()


def create_unified_view(con: duckdb.DuckDBPyConnection, schema: SchemaMap) -> str:
    # First pass resolves join aliases / aggregations; second pass adds dimension columns.
    aggregated: set[str] = set()
    build_view_sql(schema, aggregated_tables=aggregated)
    joined_aliases = {schema.base_table: "base"}
    for join in schema.joins:
        joined_aliases.setdefault(join.left_table, join.left_table)
        joined_aliases.setdefault(join.right_table, join.right_table)
    extras = _joined_dimension_selects(con, schema, joined_aliases, aggregated)
    sql = build_view_sql(schema, extra_selects=extras, aggregated_tables=aggregated)
    con.execute(sql)
    return sql
