"""Discover schema-agnostic segment and rule dimensions from the unified view."""

from __future__ import annotations

from typing import Any

import duckdb

from fraud_workbench.db import IdentifierError, quote_ident
from fraud_workbench.schema_map import SchemaMap

MAPPED_DIMENSION_FIELDS = (
    "entity",
    "account",
    "card",
    "counterparty",
    "merchant",
    "status",
    "decision",
    "score",
)

SKIP_COLUMNS = {
    "transaction_id",
    "timestamp",
    "amount",
    "label",
    "fraud_flag",
}


def describe_view(con: duckdb.DuckDBPyConnection, schema: SchemaMap) -> list[dict[str, Any]]:
    return [
        {"name": r[0], "dtype": r[1]}
        for r in con.execute(f"DESCRIBE {quote_ident(schema.view_name)}").fetchall()
    ]


def _is_numeric(dtype: str) -> bool:
    base = dtype.split("(")[0].strip().upper()
    return base in {
        "TINYINT",
        "SMALLINT",
        "INTEGER",
        "BIGINT",
        "HUGEINT",
        "FLOAT",
        "DOUBLE",
        "DECIMAL",
        "REAL",
        "NUMERIC",
        "UTINYINT",
        "USMALLINT",
        "UINTEGER",
        "UBIGINT",
    } or base.startswith("DECIMAL")


def discover_dimensions(
    con: duckdb.DuckDBPyConnection,
    schema: SchemaMap,
    *,
    max_cardinality: int = 250,
    min_cardinality: int = 2,
) -> dict[str, list[str]]:
    """Return categorical and numeric columns usable for attribution and rules."""
    columns = describe_view(con, schema)
    view = quote_ident(schema.view_name)
    categorical: list[str] = []
    numeric: list[str] = []
    seen: set[str] = set()

    preferred = []
    mapped_sources: dict[str, str] = {}
    duplicate_canonical: set[str] = set()
    for field in MAPPED_DIMENSION_FIELDS:
        mapping = schema.fields.get(field)
        if mapping is None:
            continue
        source = f"{mapping.table}.{mapping.column}"
        # Keep one canonical alias when two fields point at the same source column.
        if source in mapped_sources:
            duplicate_canonical.add(field)
            continue
        mapped_sources[source] = field
        preferred.append(field)
    if schema.fields.get("amount") is not None:
        numeric.append("amount")
        seen.add("amount")

    # Keep mapped categoricals even when they are high-cardinality entity keys.
    for name in preferred:
        categorical.append(name)
        seen.add(name)
    seen.update(duplicate_canonical)
    for mapping in schema.fields.values():
        if mapping is None:
            continue
        seen.add(mapping.column)
        seen.add(f"{mapping.table}__{mapping.column}")

    for col in columns:
        name = str(col["name"])
        try:
            quote_ident(name)
        except IdentifierError:
            continue
        if name in SKIP_COLUMNS or name in seen:
            continue
        dtype = str(col["dtype"])
        n_distinct = int(
            con.execute(
                f"SELECT COUNT(DISTINCT {quote_ident(name)}) FROM {view}"
            ).fetchone()[0]
            or 0
        )
        n_rows = int(con.execute(f"SELECT COUNT(*) FROM {view}").fetchone()[0] or 0)
        if _is_numeric(dtype) and name not in preferred:
            if name.endswith("_row_count") or n_distinct > min_cardinality:
                numeric.append(name)
                seen.add(name)
            continue
        if min_cardinality <= n_distinct <= max_cardinality and n_distinct < n_rows:
            categorical.append(name)
            seen.add(name)

    # Keep mapped categoricals first, then discovered ones.
    ordered_cat = [c for c in preferred if c in categorical] + [
        c for c in categorical if c not in preferred
    ]
    return {"categorical": ordered_cat, "numeric": numeric}
