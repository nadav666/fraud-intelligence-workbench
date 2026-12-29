from __future__ import annotations

import json
from pathlib import Path

from fraud_workbench.cli import main
from fraud_workbench.mcp_server import (
    describe_schema,
    list_tables,
    mcp,
    onboard_dataset_tool,
    run_integrity_gate_tool,
    run_readonly_sql,
)
from fraud_workbench.workbench import onboard_dataset


def test_mcp_tools_registered() -> None:
    names = {t.name for t in mcp._tool_manager.list_tools()}  # type: ignore[attr-defined]
    # Fallback if the private manager shape differs.
    if not names:
        import anyio

        tools = anyio.run(mcp.list_tools)
        names = {t.name for t in tools}
    assert {
        "list_tables",
        "describe_schema",
        "onboard_dataset",
        "run_integrity_gate",
        "run_readonly_sql",
        "run_investigation",
        "recommend_rules",
        "simulate_rule",
        "list_past_runs",
        "record_decision",
        "audit_run",
        "run_audited_workflow",
        "start_open_investigation",
        "run_investigation_sql",
        "retire_investigation_query",
        "audit_open_investigation",
        "run_open_investigation_loop",
    } <= names


def test_mcp_tool_functions(sample_csv: Path, tmp_path: Path) -> None:
    out = tmp_path / "mcp"
    onboard = json.loads(
        onboard_dataset_tool(
            path=str(sample_csv),
            output_dir=str(out),
            accept_proposal=True,
            dataset_name="mcp_sample",
        )
    )
    db = onboard["db_path"]
    tables = json.loads(list_tables(db_path=db))
    assert "transactions_sample" in tables["tables"]
    schema = json.loads(describe_schema(db_path=db, table="transactions_sample"))
    assert schema["row_count"] == 300
    integrity = json.loads(
        run_integrity_gate_tool(
            db_path=db,
            schema_map_path=str(out / "schema_map.yaml"),
            output_dir=str(out),
        )
    )
    assert integrity["overall_status"] in {"PASS", "WARN"}
    ok = json.loads(
        run_readonly_sql("SELECT COUNT(*) AS n FROM fraud_events", db_path=db)
    )
    assert ok["ok"] is True
    assert ok["rows"][0]["n"] == 300
    blocked = json.loads(run_readonly_sql("DROP TABLE fraud_events", db_path=db))
    assert blocked["ok"] is False


def test_cli_onboard_integrity_query(sample_csv: Path, tmp_path: Path, capsys) -> None:
    out = tmp_path / "cli"
    rc = main(
        [
            "onboard",
            "--path",
            str(sample_csv),
            "--output",
            str(out),
            "--accept-proposal",
            "--dataset-name",
            "cli_sample",
        ]
    )
    assert rc == 0
    rc = main(
        [
            "integrity",
            "--db",
            str(out / "warehouse.duckdb"),
            "--schema-map",
            str(out / "schema_map.yaml"),
            "--output",
            str(out),
        ]
    )
    assert rc == 0
    rc = main(
        [
            "query",
            "--db",
            str(out / "warehouse.duckdb"),
            "--sql",
            "SELECT COUNT(*) AS n FROM fraud_events",
        ]
    )
    assert rc == 0
    captured = capsys.readouterr()
    assert '"n": 300' in captured.out
    rc = main(
        [
            "query",
            "--db",
            str(out / "warehouse.duckdb"),
            "--sql",
            "DELETE FROM transactions_sample",
        ]
    )
    assert rc == 1


def test_cli_generate_dataset2(tmp_path: Path) -> None:
    out = tmp_path / "gen"
    rc = main(["generate-dataset2", "--output", str(out), "--seed", "1"])
    assert rc == 0
    for name in ("payments.csv", "accounts.csv", "disputes.csv", "devices.csv"):
        assert (out / name).exists()
