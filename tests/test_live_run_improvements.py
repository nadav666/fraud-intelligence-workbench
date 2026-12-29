from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import duckdb

from fraud_workbench.db import connect
from fraud_workbench.investigation_audit import audit_open_investigation, record_auditor_conclusion
from fraud_workbench.label_maturity import assess_label_maturity
from fraud_workbench.mcp_server import (
    run_investigation_sql_tool,
    save_investigation_findings_tool,
    save_investigation_plan_tool,
)
from fraud_workbench.metrics import detect_partial_periods
from fraud_workbench.open_investigation import (
    run_investigation_sql,
    save_findings,
    save_plan,
    simulate_investigation_rule,
    start_investigation,
)
from fraud_workbench.schema_map import load_schema_map
from fraud_workbench.sql_guard import validate_readonly_sql
from fraud_workbench.workbench import simulate_rule_dataset
from tests.helpers import build_synthetic_warehouse, stable_days


def _warehouse(tmp_path: Path) -> tuple[Path, Path]:
    rows = stable_days(datetime(2026, 2, 1), 28, per_day=16, fraud_every=8)
    return build_synthetic_warehouse(tmp_path, rows)


def test_pivot_unpivot_qualify_are_allowed() -> None:
    assert validate_readonly_sql("SELECT * FROM payments UNPIVOT (v FOR k IN (id, amount))")
    assert validate_readonly_sql("PIVOT payments ON id USING COUNT(*)")
    assert validate_readonly_sql("SELECT id FROM payments QUALIFY ROW_NUMBER() OVER (ORDER BY id) = 1")


def test_plan_accepts_strings_and_findings_reject_bad_shapes(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    started = start_investigation("What is volume?", db, schema_path, runs_dir=tmp_path / "runs")
    run_id = started["run_id"]
    saved = json.loads(
        save_investigation_plan_tool(
            run_id,
            json.dumps({"hypotheses": ["Volume is stable"], "tasks": ["Count rows"]}),
            runs_dir=str(tmp_path / "runs"),
        )
    )
    assert saved["ok"] is True
    plan = json.loads((Path(started["run_dir"]) / "plan.json").read_text(encoding="utf-8"))
    assert plan["hypotheses"][0]["statement"] == "Volume is stable"
    assert (Path(started["run_dir"]) / "plans" / "plan_v001.json").exists()
    save_plan(
        run_id,
        {"hypotheses": [{"id": "H1", "statement": "Revised"}], "tasks": [{"id": "T1", "description": "Recount"}]},
        runs_dir=tmp_path / "runs",
    )
    assert (Path(started["run_dir"]) / "plans" / "plan_v002.json").exists()

    bad = json.loads(
        save_investigation_findings_tool(
            run_id,
            json.dumps(
                {
                    "outcome": "answered",
                    "summary": "bad shape",
                    "claims": ["not an object"],
                    "hypotheses": [],
                    "alternative_explanations": ["x"],
                    "limitations": ["y"],
                }
            ),
            runs_dir=str(tmp_path / "runs"),
        )
    )
    assert bad["ok"] is False
    assert any("claims[0]" in err for err in bad["errors"])
    events = (Path(started["run_dir"]) / "tool_events.jsonl").read_text(encoding="utf-8")
    assert "save_investigation_findings" in events
    assert '"ok": false' in events


def test_month_end_midweek_is_not_partial_month_week_flag() -> None:
    # 2026-10-31 is a Saturday and a complete month-end day.
    partial = detect_partial_periods(
        [
            {
                "period": "2026-10-31",
                "volume": 100,
                "max_ts": "2026-10-31 23:59:00",
            }
        ],
        period="day",
    )
    assert not any("trailing week is incomplete" in flag for flag in partial["flags"])
    assert not any("trailing month is incomplete" in flag for flag in partial["flags"])


def test_maturity_heuristic_and_mature_rule_metrics(tmp_path: Path) -> None:
    rows = stable_days(datetime(2026, 2, 1), 40, per_day=20, fraud_every=5)
    # Collapse reported fraud in the last 8 days while volume stays the same.
    for row in rows:
        if row["event_ts"] >= "2026-03-05":
            row["is_bad"] = 0
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    schema = load_schema_map(schema_path)
    con = connect(db)
    try:
        assessment = assess_label_maturity(con, schema)
    finally:
        con.close()
    assert assessment["immature_days"]
    assert assessment["maturity_status"] == "signal_detected"
    assert assessment["remainder_certified_mature"] is False
    assert any("No maturity-adjusted precision" in item for item in assessment["assumptions"])

    sim = simulate_rule_dataset(
        db,
        schema_path,
        [{"column": "channel", "op": "eq", "value": "web"}],
    )
    assert "precision" in sim["holdout"]
    assert "precision" in sim["mature_holdout"]
    assert sim["maturity_adjusted"] is None


def test_unknown_maturity_does_not_certify_remainder(tmp_path: Path) -> None:
    rows = stable_days(datetime(2026, 2, 1), 40, per_day=20, fraud_every=5)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    schema = load_schema_map(schema_path)
    con = connect(db)
    try:
        assessment = assess_label_maturity(con, schema)
    finally:
        con.close()
    assert assessment["maturity_status"] == "unknown"
    assert assessment["immature_days"] == []
    assert assessment["remainder_certified_mature"] is False
    sim = simulate_rule_dataset(db, schema_path, [{"column": "channel", "op": "eq", "value": "web"}])
    assert sim["mature_holdout"] is None
    assert sim["label_maturity"]["maturity_status"] == "unknown"


def test_confirmed_window_and_legacy_schema_map(tmp_path: Path) -> None:
    rows = stable_days(datetime(2026, 2, 1), 40, per_day=20, fraud_every=5)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    schema = load_schema_map(schema_path)
    assert schema.label_maturity.status == "unknown"
    con = connect(db)
    try:
        assessment = assess_label_maturity(con, schema, window_days=10, status="window")
    finally:
        con.close()
    assert assessment["maturity_status"] == "assumed_window"
    assert len(assessment["immature_days"]) == 10
    assert assessment["remainder_certified_mature"] is False


def test_audit_history_live_commentary_and_serious_objection(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    runs_dir = tmp_path / "runs"
    started = start_investigation(
        "What is volume?",
        db,
        schema_path,
        runs_dir=runs_dir,
        mode="mcp",
        scripted=False,
    )
    run_id = started["run_id"]
    save_plan(
        run_id,
        {"hypotheses": [{"id": "H1", "statement": "Volume exists"}], "tasks": [{"id": "T1", "description": "Count"}]},
        runs_dir=runs_dir,
    )
    query = run_investigation_sql(
        run_id,
        "SELECT COUNT(*) AS n FROM fraud_events",
        purpose="volume",
        runs_dir=runs_dir,
    )
    n = query["preview"][0]["n"]
    save_findings(
        run_id,
        {
            "outcome": "answered",
            "summary": "Volume is taken from the saved query.",
            "claims": [
                {
                    "id": "c1",
                    "text": "Event volume.",
                    "sample_size": n,
                    "denominator": n,
                    "numbers": [{"value": n, "query_id": query["query_id"], "column": "n", "row": 0}],
                }
            ],
            "hypotheses": [{"id": "H1", "status": "supported", "evidence_query_ids": [query["query_id"]]}],
            "alternative_explanations": ["A filter could change the count."],
            "limitations": ["Volume only."],
        },
        runs_dir=runs_dir,
    )
    first = audit_open_investigation(Path(started["run_dir"]))
    assert first["verdict"] == "PASS", first["failed_assertions"]
    assert first["auditor_commentary"]["provider"] != "scripted"
    assert "SCRIPTED_OUTPUT" not in str(first["auditor_commentary"].get("text"))
    record_auditor_conclusion(
        started["run_dir"],
        summary="Serious objection: the volume claim ignores a second table.",
        concerns=["second table not checked"],
        serious_objection=True,
    )
    second = audit_open_investigation(Path(started["run_dir"]))
    assert second["deterministic_verdict"] == "PASS"
    assert second["verdict"] == "FAIL"
    assert (Path(started["run_dir"]) / "audits" / "audit_v001.json").exists()
    assert (Path(started["run_dir"]) / "audits" / "audit_v002.json").exists()
    assert (Path(started["run_dir"]) / "auditor_conclusion.json").exists()


def test_holdout_overlap_is_flagged(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    runs_dir = tmp_path / "runs"
    started = start_investigation(
        "Did fraud rise after 2026-02-20?",
        db,
        schema_path,
        runs_dir=runs_dir,
    )
    run_id = started["run_id"]
    save_plan(
        run_id,
        {"hypotheses": [{"id": "H1", "statement": "Rate rose"}], "tasks": [{"id": "T1", "description": "Check"}]},
        runs_dir=runs_dir,
    )
    run_investigation_sql(
        run_id,
        "SELECT COUNT(*) AS n FROM fraud_events WHERE CAST(timestamp AS DATE) >= DATE '2026-02-22'",
        purpose="recent window",
        runs_dir=runs_dir,
    )
    sim = simulate_investigation_rule(
        run_id,
        [{"column": "channel", "op": "eq", "value": "web"}],
        runs_dir=runs_dir,
    )
    saved = json.loads((Path(started["run_dir"]) / "rule_simulation.json").read_text(encoding="utf-8"))
    overlap = saved["result"]["holdout_discovery_overlap"]
    assert overlap["overlap"] is True
    assert sim["ok"] is True
