"""Smoke-check that MCP tools can open the demo warehouse."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fraud_workbench.mcp_server import list_tables, mcp, run_readonly_sql
from fraud_workbench.paths import resolve_user_path


def main() -> int:
    names = {tool.name for tool in mcp._tool_manager.list_tools()}  # type: ignore[attr-defined]
    required = {
        "list_tables",
        "run_readonly_sql",
        "run_investigation",
        "recommend_rules",
        "audit_run",
        "run_audited_workflow",
        "start_open_investigation",
        "run_investigation_sql",
        "retire_investigation_query",
        "audit_open_investigation",
        "run_open_investigation_loop",
    }
    missing = sorted(required - names)
    if missing:
        print(json.dumps({"ok": False, "missing_tools": missing}, indent=2))
        return 1

    db = resolve_user_path("output/demo/warehouse.duckdb")
    if not db.exists():
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": f"Demo warehouse not found: {db}. Run scripts/demo.ps1 first.",
                },
                indent=2,
            )
        )
        return 1

    tables = json.loads(list_tables(db_path=str(db)))
    query = json.loads(
        run_readonly_sql(
            "SELECT COUNT(*) AS n FROM fraud_events",
            db_path=str(db),
        )
    )
    payload = {
        "ok": bool(query.get("ok")),
        "tools": sorted(names),
        "db_path": str(db),
        "tables": tables.get("tables"),
        "views": tables.get("views"),
        "fraud_events_rows": (query.get("rows") or [{}])[0].get("n"),
    }
    print(json.dumps(payload, indent=2))
    return 0 if payload["ok"] and payload["fraud_events_rows"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
