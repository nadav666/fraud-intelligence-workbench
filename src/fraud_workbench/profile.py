"""Automatic table profiling and candidate JOIN discovery."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import duckdb

from fraud_workbench.db import fetch_dicts, list_user_tables, quote_ident

NUMERIC_TYPES = {
    "TINYINT",
    "SMALLINT",
    "INTEGER",
    "BIGINT",
    "HUGEINT",
    "UTINYINT",
    "USMALLINT",
    "UINTEGER",
    "UBIGINT",
    "FLOAT",
    "DOUBLE",
    "DECIMAL",
    "REAL",
    "NUMERIC",
}
TEMPORAL_TYPES = {
    "DATE",
    "TIME",
    "TIMESTAMP",
    "TIMESTAMP WITH TIME ZONE",
    "TIMESTAMPTZ",
    "TIMESTAMP_NS",
    "TIMESTAMP_MS",
    "TIMESTAMP_S",
    "INTERVAL",
}


@dataclass
class ColumnProfile:
    name: str
    dtype: str
    null_count: int
    null_rate: float
    distinct_count: int
    uniqueness: float
    is_unique: bool
    min_value: Any = None
    max_value: Any = None
    mean_value: Any = None
    std_value: Any = None


@dataclass
class TableProfile:
    name: str
    row_count: int
    columns: list[ColumnProfile]
    candidate_primary_keys: list[str]
    duplicate_row_count: int
    describe_sql: str
    describe_rows: list[dict[str, Any]]


@dataclass
class JoinCandidate:
    left_table: str
    left_column: str
    right_table: str
    right_column: str
    left_distinct: int
    right_distinct: int
    overlap_distinct: int
    overlap_rate_left: float
    overlap_rate_right: float
    left_unique: bool
    right_unique: bool
    inferred_cardinality: str
    score: float
    evidence_sql: str


@dataclass
class DatasetProfile:
    tables: list[TableProfile]
    join_candidates: list[JoinCandidate] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tables": [
                {
                    **{k: v for k, v in asdict(t).items() if k != "columns"},
                    "columns": [asdict(c) for c in t.columns],
                }
                for t in self.tables
            ],
            "join_candidates": [asdict(j) for j in self.join_candidates],
        }


def _base_type(dtype: str) -> str:
    return dtype.split("(")[0].strip().upper()


def _is_numeric(dtype: str) -> bool:
    return _base_type(dtype) in NUMERIC_TYPES or _base_type(dtype).startswith("DECIMAL")


def _is_temporal(dtype: str) -> bool:
    base = _base_type(dtype)
    return base in TEMPORAL_TYPES or base.startswith("TIMESTAMP")


def _looks_like_key(name: str) -> bool:
    n = name.lower()
    tokens = (
        "id",
        "_id",
        "id_",
        "ref",
        "key",
        "acct",
        "account",
        "pan",
        "card",
        "iban",
        "uuid",
        "pk",
    )
    return n in {"id", "pk"} or any(tok in n for tok in tokens)


def profile_table(con: duckdb.DuckDBPyConnection, table: str) -> TableProfile:
    ident = quote_ident(table)
    describe_sql = f"DESCRIBE {ident}"
    describe_rows = fetch_dicts(con, describe_sql)
    row_count = int(con.execute(f"SELECT COUNT(*) FROM {ident}").fetchone()[0])

    columns: list[ColumnProfile] = []
    candidate_pks: list[str] = []
    for desc in describe_rows:
        col = str(desc["column_name"])
        dtype = str(desc["column_type"])
        cident = quote_ident(col)
        stats_sql = f"""
            SELECT
              COUNT(*) FILTER (WHERE {cident} IS NULL) AS null_count,
              COUNT(DISTINCT {cident}) AS distinct_count
            FROM {ident}
        """
        stats = fetch_dicts(con, stats_sql)[0]
        null_count = int(stats["null_count"] or 0)
        distinct_count = int(stats["distinct_count"] or 0)
        non_null = max(row_count - null_count, 0)
        uniqueness = (distinct_count / non_null) if non_null else 0.0
        is_unique = row_count > 0 and null_count == 0 and distinct_count == row_count
        if is_unique:
            candidate_pks.append(col)

        min_value = max_value = mean_value = std_value = None
        if row_count and (_is_numeric(dtype) or _is_temporal(dtype)):
            agg = fetch_dicts(
                con,
                f"""
                SELECT
                  MIN({cident}) AS min_value,
                  MAX({cident}) AS max_value
                  {", AVG(" + cident + ") AS mean_value, STDDEV_SAMP(" + cident + ") AS std_value" if _is_numeric(dtype) else ""}
                FROM {ident}
                """,
            )[0]
            min_value = agg.get("min_value")
            max_value = agg.get("max_value")
            mean_value = agg.get("mean_value")
            std_value = agg.get("std_value")

        columns.append(
            ColumnProfile(
                name=col,
                dtype=dtype,
                null_count=null_count,
                null_rate=(null_count / row_count) if row_count else 0.0,
                distinct_count=distinct_count,
                uniqueness=uniqueness,
                is_unique=is_unique,
                min_value=min_value,
                max_value=max_value,
                mean_value=mean_value,
                std_value=std_value,
            )
        )

    dup_sql = f"""
        SELECT COUNT(*) AS duplicate_row_count
        FROM (
          SELECT *, COUNT(*) AS _cnt
          FROM {ident}
          GROUP BY ALL
          HAVING COUNT(*) > 1
        )
    """
    try:
        duplicate_row_count = int(fetch_dicts(con, dup_sql)[0]["duplicate_row_count"] or 0)
    except Exception:
        duplicate_row_count = 0

    # Prefer identifier-like unique columns first.
    candidate_pks.sort(key=lambda c: (0 if _looks_like_key(c) else 1, c))
    return TableProfile(
        name=table,
        row_count=row_count,
        columns=columns,
        candidate_primary_keys=candidate_pks,
        duplicate_row_count=duplicate_row_count,
        describe_sql=describe_sql,
        describe_rows=describe_rows,
    )


def _cardinality(left_unique: bool, right_unique: bool) -> str:
    if left_unique and right_unique:
        return "one_to_one"
    if (not left_unique) and right_unique:
        return "many_to_one"
    if left_unique and (not right_unique):
        return "one_to_many"
    return "many_to_many"


def discover_joins(
    con: duckdb.DuckDBPyConnection, tables: list[TableProfile]
) -> list[JoinCandidate]:
    """Propose JOIN keys using shared names plus value-overlap / cardinality."""
    candidates: list[JoinCandidate] = []
    by_name = {t.name: t for t in tables}
    names = [t.name for t in tables]
    for i, left_name in enumerate(names):
        for right_name in names[i + 1 :]:
            left = by_name[left_name]
            right = by_name[right_name]
            right_cols = {c.name.lower(): c for c in right.columns}
            for lcol in left.columns:
                rcol = right_cols.get(lcol.name.lower())
                name_match = rcol is not None
                partners: list[ColumnProfile] = []
                if rcol is not None:
                    partners.append(rcol)
                elif _looks_like_key(lcol.name):
                    partners.extend(
                        c
                        for c in right.columns
                        if _looks_like_key(c.name)
                        and _base_type(c.dtype) == _base_type(lcol.dtype)
                    )
                for partner in partners:
                    evidence_sql = f"""
                        WITH l AS (
                          SELECT DISTINCT {quote_ident(lcol.name)} AS k
                          FROM {quote_ident(left.name)}
                          WHERE {quote_ident(lcol.name)} IS NOT NULL
                        ),
                        r AS (
                          SELECT DISTINCT {quote_ident(partner.name)} AS k
                          FROM {quote_ident(right.name)}
                          WHERE {quote_ident(partner.name)} IS NOT NULL
                        )
                        SELECT
                          (SELECT COUNT(*) FROM l) AS left_distinct,
                          (SELECT COUNT(*) FROM r) AS right_distinct,
                          (SELECT COUNT(*) FROM l INNER JOIN r USING (k)) AS overlap_distinct
                    """
                    stats = fetch_dicts(con, evidence_sql)[0]
                    left_distinct = int(stats["left_distinct"] or 0)
                    right_distinct = int(stats["right_distinct"] or 0)
                    overlap = int(stats["overlap_distinct"] or 0)
                    if overlap == 0:
                        continue
                    overlap_left = overlap / left_distinct if left_distinct else 0.0
                    overlap_right = overlap / right_distinct if right_distinct else 0.0
                    if not name_match and max(overlap_left, overlap_right) < 0.5:
                        continue
                    left_unique = lcol.is_unique
                    right_unique = partner.is_unique
                    card = _cardinality(left_unique, right_unique)
                    score = (
                        (0.45 if name_match else 0.15)
                        + 0.35 * max(overlap_left, overlap_right)
                        + (0.2 if card in {"many_to_one", "one_to_one", "one_to_many"} else 0.0)
                    )
                    candidates.append(
                        JoinCandidate(
                            left_table=left.name,
                            left_column=lcol.name,
                            right_table=right.name,
                            right_column=partner.name,
                            left_distinct=left_distinct,
                            right_distinct=right_distinct,
                            overlap_distinct=overlap,
                            overlap_rate_left=overlap_left,
                            overlap_rate_right=overlap_right,
                            left_unique=left_unique,
                            right_unique=right_unique,
                            inferred_cardinality=card,
                            score=round(score, 4),
                            evidence_sql=" ".join(evidence_sql.split()),
                        )
                    )
    candidates.sort(key=lambda j: j.score, reverse=True)
    return candidates


def profile_dataset(con: duckdb.DuckDBPyConnection) -> DatasetProfile:
    tables = [profile_table(con, name) for name in list_user_tables(con)]
    joins = discover_joins(con, tables) if len(tables) > 1 else []
    return DatasetProfile(tables=tables, join_candidates=joins)
