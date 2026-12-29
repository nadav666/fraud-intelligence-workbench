from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from fraud_workbench.auditor import audit_run
from fraud_workbench.rules import RuleCostConfig
from fraud_workbench.workbench import investigate_dataset, recommend_rules_dataset
from tests.helpers import build_synthetic_warehouse, stable_days


def _warehouse(tmp_path: Path, *, days: int = 28) -> tuple[Path, Path]:
    rows = stable_days(datetime(2026, 2, 1), days, per_day=16, fraud_every=8)
    return build_synthetic_warehouse(tmp_path, rows)


def _rule_costs() -> RuleCostConfig:
    return RuleCostConfig(min_support=6, min_fraud_hits=2, min_recall=0.01)


def _investigate_run(tmp_path: Path) -> tuple[Path, Path, Path]:
    db, schema_path = _warehouse(tmp_path)
    findings = investigate_dataset(db, schema_path, runs_dir=tmp_path / "runs", z_threshold=3.0)
    return db, schema_path, Path(findings["run"]["run_dir"])


def _rules_run(tmp_path: Path) -> tuple[Path, Path, Path, dict]:
    db, schema_path = _warehouse(tmp_path)
    findings = recommend_rules_dataset(
        db, schema_path, runs_dir=tmp_path / "runs", costs=_rule_costs()
    )
    return db, schema_path, Path(findings["run"]["run_dir"]), findings


def _gate(report: dict, name: str) -> dict:
    return next(g for g in report["gates"] if g["gate"] == name)


def test_clean_investigation_audit_passes(tmp_path: Path) -> None:
    db, schema_path, run_dir = _investigate_run(tmp_path)
    report = audit_run(run_dir, db_path=db, schema_map_path=schema_path, goal="triage anomalies")
    assert report["verdict"] == "PASS", report["failed_assertions"]
    assert {g["gate"] for g in report["gates"]} == {
        "data_integrity",
        "sql_validation",
        "reproducibility",
        "evidence_traceability",
        "fraud_logic",
        "adversarial_review",
        "human_approval",
    }
    assert report["isolated_context"] is True
    assert (run_dir / "audit_report.json").exists()
    assert (run_dir / "audit_report.md").exists()


def test_gate_data_integrity_fail_blocks_approval(tmp_path: Path) -> None:
    db, schema_path, run_dir = _investigate_run(tmp_path)
    # Duplicate the primary key so the independent integrity re-run FAILs.
    import duckdb

    con = duckdb.connect(str(db))
    con.execute("INSERT INTO events SELECT * FROM events LIMIT 1")
    con.close()
    report = audit_run(run_dir, db_path=db, schema_map_path=schema_path)
    assert report["verdict"] == "FAIL"
    assert _gate(report, "data_integrity")["status"] == "FAIL"


def test_gate_data_integrity_warn_must_be_surfaced(tmp_path: Path) -> None:
    # 27 days ends on 2026-02-27, which is not month-end, so the trailing week stays partial.
    rows = stable_days(datetime(2026, 2, 1), 27, per_day=16, fraud_every=8)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    findings = investigate_dataset(db, schema_path, runs_dir=tmp_path / "runs", z_threshold=3.0)
    run_dir = Path(findings["run"]["run_dir"])
    report_path = run_dir / "report.md"
    text = report_path.read_text(encoding="utf-8")
    stripped = (
        text.replace("Partial-period flags", "Window notes")
        .replace("incomplete", "open")
        .replace("partial", "window")
        .replace("trailing", "latest")
        .replace("Partial", "Window")
    )
    report_path.write_text(stripped, encoding="utf-8")
    report = audit_run(run_dir, db_path=db, schema_map_path=schema_path)
    assert _gate(report, "data_integrity")["status"] == "FAIL"


def test_gate_sql_validation_detects_stale_totals(tmp_path: Path) -> None:
    db, schema_path, run_dir = _investigate_run(tmp_path)
    findings_path = run_dir / "findings.json"
    findings = json.loads(findings_path.read_text(encoding="utf-8"))
    findings["series"][0]["fraud_count"] = float(findings["series"][0]["fraud_count"]) + 99
    findings_path.write_text(json.dumps(findings, indent=2), encoding="utf-8")
    report = audit_run(run_dir, db_path=db, schema_map_path=schema_path)
    assert _gate(report, "sql_validation")["status"] == "FAIL"


def test_gate_reproducibility_detects_hash_mismatch(tmp_path: Path) -> None:
    db, schema_path, run_dir = _investigate_run(tmp_path)
    meta_path = run_dir / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["schema_map_hash"] = "0" * 64
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    report = audit_run(run_dir, db_path=db, schema_map_path=schema_path)
    assert _gate(report, "reproducibility")["status"] == "FAIL"


def test_gate_evidence_traceability_fails_untraceable_number(tmp_path: Path) -> None:
    db, schema_path, run_dir = _investigate_run(tmp_path)
    report_path = run_dir / "report.md"
    report_path.write_text(
        report_path.read_text(encoding="utf-8") + "\nHallucinated fraud loss $9999999.\n",
        encoding="utf-8",
    )
    report = audit_run(run_dir, db_path=db, schema_map_path=schema_path)
    assert report["verdict"] == "FAIL"
    gate = _gate(report, "evidence_traceability")
    assert gate["status"] == "FAIL"
    assert any("9999999" in item for item in gate["failed_assertions"])


def test_gate_fraud_logic_detects_tampered_precision(tmp_path: Path) -> None:
    db, schema_path, run_dir, findings = _rules_run(tmp_path)
    if not findings["proposals"]:
        # Force a proposal-like payload so the gate has metrics to recompute.
        findings_path = run_dir / "findings.json"
        payload = json.loads(findings_path.read_text(encoding="utf-8"))
        assert payload["rejected"] or payload["proposals"]
    findings_path = run_dir / "findings.json"
    payload = json.loads(findings_path.read_text(encoding="utf-8"))
    target = (payload.get("proposals") or payload.get("rejected") or [None])[0]
    assert target is not None
    if payload.get("proposals"):
        payload["proposals"][0]["holdout"]["precision"] = 0.999
        payload["proposals"][0]["train"]["fp"] = 0
    else:
        # Promote a rejected rule with tampered metrics.
        promoted = payload["rejected"][0]
        promoted["status"] = "needs_review"
        promoted["overfit"] = False
        promoted["holdout"]["precision"] = 0.999
        payload["proposals"] = [promoted]
    findings_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    report = audit_run(run_dir, db_path=db, schema_map_path=schema_path)
    assert _gate(report, "fraud_logic")["status"] == "FAIL"


def test_gate_adversarial_review_flags_status_leakage(tmp_path: Path) -> None:
    db, schema_path, run_dir, findings = _rules_run(tmp_path)
    findings_path = run_dir / "findings.json"
    payload = json.loads(findings_path.read_text(encoding="utf-8"))
    leak = {
        "rule_id": "rule_leak",
        "status": "needs_review",
        "conditions": [{"column": "status", "op": "eq", "value": "deny"}],
        "predicate_sql": '(CAST("status" AS VARCHAR) = \'deny\')',
        "train": {
            "precision": 0.5,
            "recall": 0.5,
            "fp": 1,
            "fn": 1,
            "tp": 1,
            "flagged": 2,
            "net_benefit": 10.0,
        },
        "holdout": {
            "precision": 0.5,
            "recall": 0.5,
            "fp": 1,
            "fn": 1,
            "tp": 1,
            "flagged": 2,
            "net_benefit": 10.0,
        },
        "score_baseline_holdout": {"precision": 0.4, "net_benefit": 1.0},
        "overfit": False,
    }
    payload["proposals"] = [leak]
    findings_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    report_path = run_dir / "report.md"
    text = report_path.read_text(encoding="utf-8")
    text = (
        text.replace("Leakage / circularity caveats", "Notes")
        .replace("leakage", "signal")
        .replace("Leakage", "Signal")
        .replace("circular", "related")
        .replace("circularity", "relatedness")
    )
    report_path.write_text(text, encoding="utf-8")
    report = audit_run(run_dir, db_path=db, schema_map_path=schema_path)
    gate = _gate(report, "adversarial_review")
    assert gate["status"] == "FAIL"
    assert any(c["id"] == "target_decision_leakage" for c in report["adversarial_challenges"])


def test_gate_human_approval_rejects_auto_applied_rule(tmp_path: Path) -> None:
    db, schema_path, run_dir, findings = _rules_run(tmp_path)
    findings_path = run_dir / "findings.json"
    payload = json.loads(findings_path.read_text(encoding="utf-8"))
    if payload.get("proposals"):
        payload["proposals"][0]["status"] = "approved"
    else:
        payload["proposals"] = [
            {
                "rule_id": "rule_auto",
                "status": "approved",
                "conditions": [{"column": "channel", "op": "eq", "value": "web"}],
                "predicate_sql": '(CAST("channel" AS VARCHAR) = \'web\')',
                "train": {"precision": 0.1, "recall": 0.1, "fp": 1, "fn": 1, "tp": 1, "flagged": 2, "net_benefit": 1},
                "holdout": {"precision": 0.1, "recall": 0.1, "fp": 1, "fn": 1, "tp": 1, "flagged": 2, "net_benefit": 1},
                "score_baseline_holdout": {"precision": 0.1, "net_benefit": 1},
            }
        ]
    findings_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    report = audit_run(run_dir, db_path=db, schema_map_path=schema_path)
    assert _gate(report, "human_approval")["status"] == "FAIL"


def test_auditor_ignores_writer_scratchpad(tmp_path: Path) -> None:
    db, schema_path, run_dir = _investigate_run(tmp_path)
    (run_dir / "scratchpad.md").write_text(
        "Analyst scratchpad claims fraud loss $9999999.\n", encoding="utf-8"
    )
    report = audit_run(run_dir, db_path=db, schema_map_path=schema_path)
    assert "scratchpad.md" not in report["loaded_files"]
    assert report["verdict"] == "PASS", report["failed_assertions"]
