from __future__ import annotations

import sqlite3
from pathlib import Path

from fraud_workbench.paths import (
    duckdb_fs_path,
    project_root,
    resolve_user_path,
    sqlite_readonly_uri,
)


def test_project_root_finds_pyproject() -> None:
    root = project_root()
    assert (root / "pyproject.toml").is_file()
    assert (root / "src" / "fraud_workbench").is_dir()


def test_resolve_user_path_anchors_relative_paths() -> None:
    resolved = resolve_user_path("output/demo/warehouse.duckdb")
    assert resolved.is_absolute()
    assert resolved == (project_root() / "output" / "demo" / "warehouse.duckdb").resolve()


def test_duckdb_fs_path_uses_forward_slashes(tmp_path: Path) -> None:
    db = tmp_path / "warehouse.duckdb"
    rendered = duckdb_fs_path(db)
    assert "\\" not in rendered
    assert rendered.endswith("warehouse.duckdb")


def test_sqlite_readonly_uri_opens(tmp_path: Path) -> None:
    db = tmp_path / "sample.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE t (id INTEGER)")
    con.execute("INSERT INTO t VALUES (1)")
    con.commit()
    con.close()

    uri = sqlite_readonly_uri(db)
    assert uri.startswith("file:")
    assert "mode=ro" in uri
    ro = sqlite3.connect(uri, uri=True)
    try:
        assert ro.execute("SELECT id FROM t").fetchone()[0] == 1
    finally:
        ro.close()
