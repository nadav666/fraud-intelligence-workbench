"""Load CSV, CSV.gz, Parquet, and SQLite sources into DuckDB."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from fraud_workbench.db import IdentifierError, connect, quote_ident, sanitize_table_name
from fraud_workbench.paths import duckdb_fs_path, resolve_user_path, sqlite_readonly_uri


@dataclass
class LoadedTable:
    name: str
    source_path: str
    source_format: str
    row_count: int


@dataclass
class IngestResult:
    db_path: str
    tables: list[LoadedTable] = field(default_factory=list)

    @property
    def table_names(self) -> list[str]:
        return [t.name for t in self.tables]


def detect_format(path: Path) -> str:
    name = path.name.lower()
    if name.endswith(".csv.gz") or name.endswith(".tsv.gz"):
        return "csv.gz"
    if name.endswith(".csv") or name.endswith(".tsv"):
        return "csv"
    if name.endswith(".parquet") or name.endswith(".pq"):
        return "parquet"
    if name.endswith((".sqlite", ".sqlite3", ".db")):
        return "sqlite"
    raise ValueError(f"Unsupported dataset format: {path}")


def discover_sources(path: Path) -> list[Path]:
    """Return dataset files from a file or a directory of files."""
    path = path.expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Dataset path not found: {path}")
    if path.is_file():
        detect_format(path)
        return [path]
    files: list[Path] = []
    for child in sorted(path.iterdir()):
        if not child.is_file():
            continue
        try:
            detect_format(child)
        except ValueError:
            continue
        files.append(child)
    if not files:
        raise FileNotFoundError(
            f"No CSV, CSV.gz, Parquet, or SQLite files found in {path}"
        )
    return files


def _unique_table_name(base: str, used: set[str]) -> str:
    name = base
    i = 2
    while name in used:
        name = f"{base}_{i}"
        i += 1
    used.add(name)
    return name


def _safe_column(name: str) -> str:
    try:
        quote_ident(name)
        return name
    except IdentifierError:
        return sanitize_table_name(name)


def _load_csv(con: duckdb.DuckDBPyConnection, table: str, path: Path) -> int:
    ident = quote_ident(table)
    con.execute(
        """
        CREATE OR REPLACE TABLE {ident} AS
        SELECT * FROM read_csv_auto(?, header=true, sample_size=-1)
        """.format(ident=ident),
        [duckdb_fs_path(path)],
    )
    return int(con.execute(f"SELECT COUNT(*) FROM {ident}").fetchone()[0])


def _load_parquet(con: duckdb.DuckDBPyConnection, table: str, path: Path) -> int:
    ident = quote_ident(table)
    con.execute(
        f"CREATE OR REPLACE TABLE {ident} AS SELECT * FROM read_parquet(?)",
        [duckdb_fs_path(path)],
    )
    return int(con.execute(f"SELECT COUNT(*) FROM {ident}").fetchone()[0])


def _sqlite_tables(path: Path) -> list[str]:
    con = sqlite3.connect(sqlite_readonly_uri(path), uri=True)
    try:
        rows = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        con.close()


def _load_sqlite_table(
    duck: duckdb.DuckDBPyConnection, table: str, sqlite_path: Path, sqlite_table: str
) -> int:
    src = sqlite3.connect(sqlite_readonly_uri(sqlite_path), uri=True)
    try:
        info = src.execute(f'PRAGMA table_info("{sqlite_table}")').fetchall()
        if not info:
            raise ValueError(f"SQLite table {sqlite_table!r} has no columns")
        raw_columns = [row[1] for row in info]
        safe_columns = [_safe_column(c) for c in raw_columns]
        ident = quote_ident(table)
        col_defs = ", ".join(f"{quote_ident(c)} VARCHAR" for c in safe_columns)
        duck.execute(f"CREATE OR REPLACE TABLE {ident} ({col_defs})")
        placeholders = ", ".join(["?"] * len(safe_columns))
        insert_sql = f"INSERT INTO {ident} VALUES ({placeholders})"
        quoted_src_cols = ", ".join(
            '"' + c.replace('"', '""') + '"' for c in raw_columns
        )
        src_ident = '"' + sqlite_table.replace('"', '""') + '"'
        cursor = src.execute(f"SELECT {quoted_src_cols} FROM {src_ident}")
        count = 0
        while True:
            rows = cursor.fetchmany(1000)
            if not rows:
                break
            batch = [tuple(None if v is None else str(v) for v in row) for row in rows]
            duck.executemany(insert_sql, batch)
            count += len(batch)
        return count
    finally:
        src.close()


def _stem_for_table(file_path: Path) -> str:
    stem = file_path.name
    for suffix in (".csv.gz", ".tsv.gz", ".csv", ".tsv", ".parquet", ".pq"):
        if stem.lower().endswith(suffix):
            return stem[: -len(suffix)]
    return file_path.stem


def _unlink_with_retry(path: Path, *, retries: int = 8) -> None:
    """Delete a warehouse file, retrying if Windows still holds the lock."""
    last_error: OSError | None = None
    for attempt in range(max(1, retries)):
        try:
            if path.exists():
                path.unlink()
            return
        except OSError as exc:
            last_error = exc
            time.sleep(0.15 * (attempt + 1))
    if last_error is not None:
        raise last_error


def ingest_path(
    source: str | Path,
    db_path: str | Path,
    *,
    replace: bool = True,
) -> IngestResult:
    """Load one file or a directory of files into a DuckDB database."""
    source_path = resolve_user_path(source)
    if "ground_truth" in source_path.name.lower() or source_path.name.lower().startswith("evaluation"):
        raise ValueError("Evaluation ground truth is not an investigation input")
    db = resolve_user_path(db_path)
    db.parent.mkdir(parents=True, exist_ok=True)
    if replace and db.exists():
        _unlink_with_retry(db)
        _unlink_with_retry(Path(str(db) + ".wal"))

    files = discover_sources(source_path)
    con = connect(db)
    used: set[str] = set()
    loaded: list[LoadedTable] = []
    try:
        for file_path in files:
            fmt = detect_format(file_path)
            if fmt == "sqlite":
                for sqlite_table in _sqlite_tables(file_path):
                    table = _unique_table_name(sanitize_table_name(sqlite_table), used)
                    n = _load_sqlite_table(con, table, file_path, sqlite_table)
                    loaded.append(
                        LoadedTable(table, str(file_path), "sqlite", n)
                    )
                continue

            table = _unique_table_name(sanitize_table_name(_stem_for_table(file_path)), used)
            if fmt in {"csv", "csv.gz"}:
                n = _load_csv(con, table, file_path)
            else:
                n = _load_parquet(con, table, file_path)
            loaded.append(LoadedTable(table, str(file_path), fmt, n))
        con.execute("CHECKPOINT")
    finally:
        con.close()

    return IngestResult(db_path=str(db), tables=loaded)
