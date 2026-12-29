from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from fraud_workbench.cli import main
from fraud_workbench.harness import run_workflow
from fraud_workbench.llm.adapter import LLMCapError, get_analyst_adapter, get_auditor_adapter
from fraud_workbench.mcp_server import audit_run_tool, run_audited_workflow_tool
from fraud_workbench.rules import RuleCostConfig
from tests.helpers import build_synthetic_warehouse, stable_days


def _warehouse(tmp_path: Path) -> tuple[Path, Path]:
    rows = stable_days(datetime(2026, 2, 1), 28, per_day=16, fraud_every=8)
    return build_synthetic_warehouse(tmp_path, rows)


def _costs() -> RuleCostConfig:
    return RuleCostConfig(min_support=6, min_fraud_hits=2, min_recall=0.01)


def test_defect_fail_retry_pass(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    result = run_workflow(
        db,
        schema_path,
        runs_dir=tmp_path / "runs",
        costs=_costs(),
        inject_untraceable_number=True,
        goal="Audit synthetic warehouse and propose rules for human review.",
    )
    assert result["attempts"][0]["verdict"] == "FAIL"
    assert any("9999999" in item for item in result["attempts"][0]["failed_assertions"])
    assert result["verdict"] == "PASS"
    assert result["attempts"][-1]["verdict"] == "PASS"
    run_dir = Path(result["run_dir"])
    assert (run_dir / "executive_report.md").exists()
    assert (run_dir / "attempts" / "attempt_01" / "audit_report.json").exists()
    assert (run_dir / "attempts" / "attempt_02" / "audit_report.json").exists()
    executive = (run_dir / "executive_report.md").read_text(encoding="utf-8")
    assert "9999999" not in executive
    assert "Human approval checklist" in executive
    assert "Awaiting human approval" in executive


def test_workflow_clean_pass_and_needs_review(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    result = run_workflow(
        db,
        schema_path,
        runs_dir=tmp_path / "runs",
        costs=_costs(),
    )
    assert result["verdict"] == "PASS", result["audit"]["failed_assertions"]
    for proposal in result["findings"]["rules"]["proposals"]:
        assert proposal["status"] == "needs_review"
    executive = Path(result["run_dir"], "executive_report.md").read_text(encoding="utf-8")
    assert executive.strip().endswith("No rule has been applied.")


def test_analyst_and_auditor_adapters_are_independent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRAUD_LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("FRAUD_LLM_MODEL", "claude-sonnet-4-5")
    monkeypatch.setenv("AUDITOR_LLM_PROVIDER", "openai")
    monkeypatch.setenv("AUDITOR_LLM_MODEL", "gpt-4.1-mini")
    analyst = get_analyst_adapter()
    auditor = get_auditor_adapter()
    assert analyst.provider == "anthropic"
    assert analyst.model == "claude-sonnet-4-5"
    assert auditor.provider == "openai"
    assert auditor.model == "gpt-4.1-mini"


def test_auditor_defaults_to_mock_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRAUD_LLM_PROVIDER", "gemini")
    monkeypatch.delenv("AUDITOR_LLM_PROVIDER", raising=False)
    auditor = get_auditor_adapter()
    assert auditor.provider == "mock"
    resp = auditor.complete([{"role": "user", "content": "audit this run"}])
    assert "MOCK_RESPONSE" in resp.text


def test_auditor_cost_cap_blocks_live_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUDITOR_LLM_PROVIDER", "openai")
    monkeypatch.setenv("AUDITOR_LLM_MAX_COST_USD", "0.0000001")
    auditor = get_auditor_adapter(api_key="not-a-real-key")
    with pytest.raises(LLMCapError):
        auditor.complete([{"role": "user", "content": "hello world " * 50}])


def test_mcp_audit_and_workflow_tools(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    workflow = json.loads(
        run_audited_workflow_tool(
            db_path=str(db),
            schema_map_path=str(schema_path),
            runs_dir=str(tmp_path / "runs"),
            goal="MCP audited workflow",
        )
    )
    assert workflow["verdict"] == "PASS"
    assert workflow["approval_required"] is True
    audit = json.loads(audit_run_tool(run_dir=workflow["run_dir"], goal="MCP audited workflow"))
    assert audit["verdict"] == "PASS"
    assert audit["isolated_context"] is True
    assert len(audit["gates"]) == 7


def test_dataset2_status_rejected_leakage_caveat() -> None:
    warehouse = Path("output/dataset2/warehouse.duckdb")
    schema_map = Path("output/dataset2/schema_map.yaml")
    if not warehouse.exists() or not schema_map.exists():
        pytest.skip("Dataset 2 warehouse is not available")
    from fraud_workbench.auditor import audit_run
    from fraud_workbench.workbench import recommend_rules_dataset

    runs_dir = Path("runs") / "phase3_dataset2_leakage_test"
    findings = recommend_rules_dataset(warehouse, schema_map, runs_dir=runs_dir)
    run_dir = Path(findings["run"]["run_dir"])
    report = audit_run(run_dir, db_path=warehouse, schema_map_path=schema_map)
    leak_rules = [
        p
        for p in findings["proposals"]
        if any(c.get("column") in {"status", "decision"} for c in p.get("conditions") or [])
    ]
    assert leak_rules, "Dataset 2 should propose at least one status/decision rule"
    assert any(c["id"] == "target_decision_leakage" for c in report["adversarial_challenges"])
    text = (run_dir / "report.md").read_text(encoding="utf-8").lower()
    assert "leakage" in text or "circular" in text
    assert "status" in text and "rejected" in text
    gate = next(g for g in report["gates"] if g["gate"] == "adversarial_review")
    assert gate["status"] == "PASS"
    assert report["verdict"] == "PASS", report["failed_assertions"]


def test_cli_audit_and_run_workflow(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    runs_dir = tmp_path / "runs"
    rc = main(
        [
            "run-workflow",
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
    assert rc == 0
    run_dirs = [p for p in runs_dir.iterdir() if p.is_dir() and (p / "metadata.json").exists()]
    workflow_dirs = []
    for path in run_dirs:
        meta = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
        if meta.get("kind") == "workflow":
            workflow_dirs.append(path)
    assert workflow_dirs
    rc = main(["audit", "--run-dir", str(workflow_dirs[0])])
    assert rc == 0
