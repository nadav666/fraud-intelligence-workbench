"""Project-root and filesystem helpers that stay portable on Windows."""

from __future__ import annotations

import os
from pathlib import Path


def project_root() -> Path:
    """Return the workbench root, even if the process cwd is elsewhere."""
    for key in ("FRAUD_WORKBENCH_ROOT", "CLAUDE_PROJECT_DIR"):
        env = os.environ.get(key, "").strip()
        if env and "${" not in env:
            candidate = Path(env).expanduser().resolve()
            if (candidate / "pyproject.toml").is_file():
                return candidate

    cwd = Path.cwd().resolve()
    for candidate in (cwd, *cwd.parents):
        if (candidate / "pyproject.toml").is_file() and (
            candidate / "src" / "fraud_workbench"
        ).is_dir():
            return candidate

    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "pyproject.toml").is_file() and (
            candidate / "src" / "fraud_workbench"
        ).is_dir():
            return candidate
    return cwd


def resolve_user_path(path: str | Path | None, *, default: str | Path | None = None) -> Path:
    """Resolve a user path. Relative paths are anchored at the project root."""
    raw = path if path not in (None, "") else default
    if raw in (None, ""):
        raise ValueError("path is required")
    candidate = Path(str(raw)).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    return (project_root() / candidate).resolve()


def sqlite_readonly_uri(path: str | Path) -> str:
    """Build a SQLite read-only URI that works with Windows drive letters."""
    return Path(path).expanduser().resolve().as_uri() + "?mode=ro"


def duckdb_fs_path(path: str | Path) -> str:
    """Return a DuckDB-friendly filesystem path (forward slashes on Windows)."""
    return Path(path).expanduser().resolve().as_posix()
