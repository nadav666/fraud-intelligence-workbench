from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from fraud_workbench.cli import main
from fraud_workbench.mcp_server import (
    list_past_runs_tool,
    mcp,
    recommend_rules_tool,
    record_decision_tool,
    run_investigation_tool,
    simulate_rule_tool,
)
from fraud_workbench.runs import read_knowledge
from fraud_workbench.workbench import investigate_dataset, recommend_rules_dataset
from tests.helpers import build_synthetic_warehouse, stable_days
from fraud_workbench.rules import RuleCostConfig


def test_runs_persistence_and_decisions(tmp_path: Path) -> None:
    rows = stable_days(datetime(2026, 2, 1), 28, per_day=12, fraud_every=12)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    runs_dir = tmp_path / "runs"
    findings = investigate_dataset(db, schema_path, runs_dir=runs_dir, z_threshold=3.0)
    run_dir = Path(findings["run"]["run_dir"])
    assert (run_dir / "metadata.json").exists()
    assert (run_dir / "findings.json").exists()
    assert (run_dir / "queries.json").exists()
    assert (run_dir / "report.md").exists()
    meta = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    assert meta["schema_map_hash"]
    assert meta["provider"]
    rec = recommend_rules_dataset(
        db,
        schema_path,
        runs_dir=runs_dir,
        costs=RuleCostConfig(min_support=6, min_fraud_hits=2, min_recall=0.01),
    )
    assert Path(rec["run"]["run_dir"]).exists()
    rc = main(
        [
            "record-decision",
            "--run-id",
            rec["run"]["run_id"],
            "--decision",
            "needs_review",
            "--rationale",
            "Holdout looks stable but FP cost needs a business owner.",
            "--runs-dir",
            str(runs_dir),
        ]
    )
    assert rc == 0
    log = read_knowledge(runs_dir)
    assert any(item["kind"] == "decision" and item["decision"] == "needs_review" for item in log)
    assert (runs_dir / "knowledge_log.jsonl").exists()


def test_phase2_mcp_tools(tmp_path: Path) -> None:
    names = {t.name for t in mcp._tool_manager.list_tools()}  # type: ignore[attr-defined]
    assert {
        "run_investigation",
        "recommend_rules",
        "simulate_rule",
        "list_past_runs",
        "record_decision",
    } <= names
    rows = stable_days(datetime(2026, 2, 1), 28, per_day=12, fraud_every=12)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    runs_dir = tmp_path / "runs"
    inv = json.loads(
        run_investigation_tool(str(db), str(schema_path), runs_dir=str(runs_dir), z_threshold=3.0)
    )
    assert inv["run"]["run_id"]
    rec = json.loads(
        recommend_rules_tool(str(db), str(schema_path), runs_dir=str(runs_dir))
    )
    assert rec["approval_required"] is True
    sim = json.loads(
        simulate_rule_tool(
            str(db),
            str(schema_path),
            json.dumps([{"column": "channel", "op": "eq", "value": "web"}]),
        )
    )
    assert "net_benefit" in sim["full"]
    listed = json.loads(list_past_runs_tool(runs_dir=str(runs_dir)))
    assert listed["runs"]
    decision = json.loads(
        record_decision_tool(
            rec["run"]["run_id"],
            "rejected",
            "Precision is too low for the current review capacity.",
            runs_dir=str(runs_dir),
        )
    )
    assert decision["decision"] == "rejected"


def test_cli_investigate_and_recommend(tmp_path: Path) -> None:
    rows = stable_days(datetime(2026, 2, 1), 28, per_day=12, fraud_every=12)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    runs_dir = tmp_path / "runs"
    assert (
        main(
            [
                "investigate",
                "--db",
                str(db),
                "--schema-map",
                str(schema_path),
                "--runs-dir",
                str(runs_dir),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "recommend-rules",
                "--db",
                str(db),
                "--schema-map",
                str(schema_path),
                "--runs-dir",
                str(runs_dir),
                "--min-support",
                "6",
                "--min-fraud-hits",
                "2",
                "--min-recall",
                "0.01",
            ]
        )
        == 0
    )
