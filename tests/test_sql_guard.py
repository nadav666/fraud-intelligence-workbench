from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from fraud_workbench.sql_guard import SqlGuardError, execute_readonly, validate_readonly_sql


@pytest.fixture
def con(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    db = duckdb.connect(str(tmp_path / "t.duckdb"))
    db.execute("CREATE TABLE payments AS SELECT 1 AS id, 10.5 AS amount UNION ALL SELECT 2, 3.0")
    return db


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM payments",
        "WITH x AS (SELECT * FROM payments) SELECT * FROM x",
        "DESCRIBE payments",
        "SUMMARIZE payments",
        "SHOW TABLES",
        "select id from payments where amount > 1",
        'SELECT COUNT(*) AS n FROM "payments"',
    ],
)
def test_allows_readonly(sql: str) -> None:
    assert validate_readonly_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE payments",
        "INSERT INTO payments VALUES (3, 1)",
        "UPDATE payments SET amount = 0",
        "DELETE FROM payments",
        "CREATE TABLE x AS SELECT 1",
        "COPY payments TO 'out.csv'",
        "ATTACH 'other.duckdb' AS other",
        "INSTALL httpfs",
        "LOAD httpfs",
        "SELECT * FROM payments; DROP TABLE payments",
        "SELECT * FROM read_csv_auto('/etc/passwd')",
        "SELECT * FROM read_parquet('x.parquet')",
        "SELECT * FROM 'secrets.csv'",
        "PRAGMA database_list",
        "/* hide */ DELETE FROM payments",
    ],
)
def test_rejects_unsafe(sql: str) -> None:
    with pytest.raises(SqlGuardError):
        validate_readonly_sql(sql)


def test_row_limit_and_results(con: duckdb.DuckDBPyConnection) -> None:
    result = execute_readonly(con, "SELECT * FROM payments ORDER BY id", row_limit=1)
    assert result.row_count == 1
    assert result.truncated is True
    assert result.rows[0]["id"] == 1


def test_execute_rejects_write(con: duckdb.DuckDBPyConnection) -> None:
    with pytest.raises(SqlGuardError):
        execute_readonly(con, "DELETE FROM payments")
    n = con.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
    assert n == 2


def test_string_filters_are_preserved(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("CREATE TABLE labeled AS SELECT 1 AS id, 'rejected' AS status UNION ALL SELECT 2, 'released'")
    result = execute_readonly(
        con, "SELECT COUNT(*) AS n FROM labeled WHERE status = 'rejected'"
    )
    assert result.rows[0]["n"] == 1
    quoted = execute_readonly(con, 'SELECT COUNT(*) AS n FROM "labeled"')
    assert quoted.rows[0]["n"] == 2
