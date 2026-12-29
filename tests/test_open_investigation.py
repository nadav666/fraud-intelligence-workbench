from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import duckdb

from fraud_workbench.fanout import FanoutError, check_query_fanout
from fraud_workbench.investigation_audit import audit_open_investigation
from fraud_workbench.investigation_loop import run_open_investigation
from fraud_workbench.mcp_server import (
    audit_open_investigation_tool,
    mcp,
    run_investigation_sql_tool,
    save_investigation_findings_tool,
    save_investigation_plan_tool,
    start_open_investigation_tool,
)
from fraud_workbench.open_investigation import (
    run_investigation_sql,
    save_findings,
    save_plan,
    start_investigation,
)
from fraud_workbench.schema_map import load_schema_map
from tests.helpers import build_synthetic_warehouse, stable_days


def _warehouse(tmp_path: Path) -> tuple[Path, Path]:
    rows = stable_days(datetime(2026, 2, 1), 28, per_day=16, fraud_every=8)
    return build_synthetic_warehouse(tmp_path, rows)


def _plan() -> dict:
    return {
        "hypotheses": [
            {"id": "h1", "statement": "Fraud rate is stable."},
            {"id": "h2", "statement": "A channel mix shift explains any change."},
        ],
        "tasks": [
            {"id": "t1", "description": "Measure overall fraud rate."},
            {"id": "t2", "description": "Compare channels."},
        ],
    }


def test_fanout_join_is_rejected(tmp_path: Path) -> None:
    db = tmp_path / "fan.duckdb"
    schema_path = tmp_path / "schema_map.yaml"
    rows = stable_days(datetime(2026, 2, 1), 8, per_day=4, fraud_every=4)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    con = duckdb.connect(str(db))
    con.execute("CREATE TABLE devices (actor VARCHAR, device_fp VARCHAR)")
    con.execute("INSERT INTO devices SELECT actor, actor || '-d1' FROM events")
    con.execute("INSERT INTO devices SELECT actor, actor || '-d2' FROM events")
    schema = load_schema_map(schema_path)
    try:
        check_query_fanout(
            con,
            'SELECT SUM(amt) AS amt FROM events e JOIN devices d ON e.actor = d.actor',
            schema,
        )
        raise AssertionError("fan-out join should have been rejected")
    except FanoutError as exc:
        assert "fan-out" in str(exc).lower()
    ok = check_query_fanout(
        con,
        """
        SELECT e.actor, SUM(e.amt) AS amt, MAX(d.n_dev) AS n_dev
        FROM events e
        JOIN (SELECT actor, COUNT(*) AS n_dev FROM devices GROUP BY 1) d
          ON e.actor = d.actor
        GROUP BY 1
        """,
        schema,
    )
    assert ok["fanout"] is False
    con.close()

    started = start_investigation(
        "Does a raw devices join inflate event counts?",
        db,
        schema_path,
        runs_dir=tmp_path / "runs",
    )
    rejected = run_investigation_sql(
        started["run_id"],
        "SELECT COUNT(*) AS n FROM events e JOIN devices d ON e.actor = d.actor",
        purpose="naive fan-out",
        runs_dir=tmp_path / "runs",
    )
    assert rejected["ok"] is False
    assert rejected["fanout_rejected"] is True


def test_fabricated_number_fails_audit(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    runs_dir = tmp_path / "runs"
    started = start_investigation(
        "What is the overall fraud rate?",
        db,
        schema_path,
        runs_dir=runs_dir,
    )
    run_id = started["run_id"]
    save_plan(run_id, _plan(), runs_dir=runs_dir)
    query = run_investigation_sql(
        run_id,
        'SELECT COUNT(*) AS n, SUM(CASE WHEN fraud_flag = 1 THEN 1 ELSE 0 END) AS fraud_n FROM fraud_events',
        purpose="overall",
        runs_dir=runs_dir,
    )
    assert query["ok"] is True
    n = query["preview"][0]["n"]
    fraud_n = query["preview"][0]["fraud_n"]
    findings = {
        "outcome": "answered",
        "summary": "Overall counts from the saved query, plus a fabricated loss figure.",
        "claims": [
            {
                "id": "c1",
                "text": "Overall volume and a fabricated loss.",
                "sample_size": n,
                "denominator": n,
                "numbers": [
                    {"value": n, "query_id": query["query_id"], "column": "n", "row": 0},
                    {"value": fraud_n, "query_id": query["query_id"], "column": "fraud_n", "row": 0},
                    {"value": 9999999, "query_id": query["query_id"], "column": "n", "row": 0},
                ],
            }
        ],
        "hypotheses": [{"id": "h1", "status": "supported", "evidence_query_ids": [query["query_id"]]}],
        "alternative_explanations": ["A partial period could still distort the rate."],
        "limitations": ["Single aggregate only."],
    }
    saved = save_findings(run_id, findings, runs_dir=runs_dir, strict=False)
    assert saved["ok"] is True
    report = audit_open_investigation(Path(started["run_dir"]))
    assert report["verdict"] == "FAIL"
    blob = " ".join(report["failed_assertions"])
    assert "9999999" in blob or "does not match" in blob


def test_fail_then_fix_retry(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    result = run_open_investigation(
        "What is the overall fraud rate and did it change over time?",
        db,
        schema_path,
        runs_dir=tmp_path / "runs",
        max_retries=2,
        scripted=True,
        inject_fabricated_number=True,
    )
    assert result["attempts"][0]["verdict"] == "FAIL"
    assert any("9999999" in item or "does not match" in item for item in result["attempts"][0]["failed_assertions"])
    assert result["verdict"] == "PASS", result["attempts"][-1]["failed_assertions"]
    assert result["scripted"] is True
    report = Path(result["run_dir"], "report.md").read_text(encoding="utf-8")
    assert "SCRIPTED_OUTPUT" in report
    assert "9999999" not in report
    assert "Human approval checklist" in report
    knowledge = (tmp_path / "runs" / "knowledge_log.jsonl").read_text(encoding="utf-8")
    assert "open_investigation" in knowledge


def test_scripted_loop_clean_pass(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    result = run_open_investigation(
        "What is the overall fraud rate?",
        db,
        schema_path,
        runs_dir=tmp_path / "runs",
        scripted=True,
    )
    assert result["verdict"] == "PASS", result["audit"]["failed_assertions"]
    assert result["scripted"] is True
    assert {g["gate"] for g in result["audit"]["gates"]} == {
        "data_integrity",
        "sql_validation",
        "reproducibility",
        "evidence_traceability",
        "fraud_logic",
        "adversarial_review",
        "human_approval",
    }


def test_premise_false_and_cannot_answer_are_valid(tmp_path: Path) -> None:
    db, schema_path = _warehouse(tmp_path)
    runs_dir = tmp_path / "runs"
    started = start_investigation(
        "Did the fraud rate rise among new customers?",
        db,
        schema_path,
        runs_dir=runs_dir,
    )
    run_id = started["run_id"]
    save_plan(run_id, _plan(), runs_dir=runs_dir)
    query = run_investigation_sql(
        run_id,
        'SELECT COUNT(*) AS n, SUM(CASE WHEN fraud_flag = 1 THEN 1 ELSE 0 END) AS fraud_n FROM fraud_events',
        purpose="overall",
        runs_dir=runs_dir,
    )
    n = query["preview"][0]["n"]
    fraud_n = query["preview"][0]["fraud_n"]
    saved = save_findings(
        run_id,
        {
            "outcome": "premise_false",
            "summary": "The warehouse has no customer-tenure field, and the observed fraud count does not support a new-customer spike narrative.",
            "claims": [
                {
                    "id": "c1",
                    "text": "Observed fraud count and volume.",
                    "sample_size": n,
                    "denominator": n,
                    "numbers": [
                        {"value": n, "query_id": query["query_id"], "column": "n", "row": 0},
                        {"value": fraud_n, "query_id": query["query_id"], "column": "fraud_n", "row": 0},
                    ],
                }
            ],
            "hypotheses": [{"id": "h1", "status": "rejected", "evidence_query_ids": [query["query_id"]]}],
            "alternative_explanations": ["The question assumes a new-customer field that is not mapped."],
            "limitations": ["No customer open date is available."],
        },
        runs_dir=runs_dir,
    )
    assert saved["ok"] is True
    report = audit_open_investigation(Path(started["run_dir"]))
    assert report["verdict"] == "PASS", report["failed_assertions"]

    started2 = start_investigation(
        "Is the increase related to shared devices?",
        db,
        schema_path,
        runs_dir=runs_dir,
    )
    save_plan(started2["run_id"], _plan(), runs_dir=runs_dir)
    query2 = run_investigation_sql(
        started2["run_id"],
        "SELECT COUNT(*) AS n FROM fraud_events",
        purpose="volume only",
        runs_dir=runs_dir,
    )
    saved2 = save_findings(
        started2["run_id"],
        {
            "outcome": "cannot_answer",
            "summary": "The schema has no device identifier, so shared-device concentration cannot be tested.",
            "claims": [
                {
                    "id": "c1",
                    "text": "Only event volume is available.",
                    "sample_size": query2["preview"][0]["n"],
                    "denominator": query2["preview"][0]["n"],
                    "numbers": [
                        {
                            "value": query2["preview"][0]["n"],
                            "query_id": query2["query_id"],
                            "column": "n",
                            "row": 0,
                        }
                    ],
                }
            ],
            "hypotheses": [{"id": "h2", "status": "inconclusive", "evidence_query_ids": [query2["query_id"]]}],
            "alternative_explanations": ["Device type is not a device fingerprint."],
            "limitations": ["No device id or devices table."],
        },
        runs_dir=runs_dir,
    )
    assert saved2["ok"] is True
    report2 = audit_open_investigation(Path(started2["run_dir"]))
    assert report2["verdict"] == "PASS", report2["failed_assertions"]


def test_mcp_open_investigation_tools(tmp_path: Path) -> None:
    names = {t.name for t in mcp._tool_manager.list_tools()}  # type: ignore[attr-defined]
    assert {
        "start_open_investigation",
        "investigation_schema",
        "save_investigation_plan",
        "run_investigation_sql",
        "save_investigation_findings",
        "audit_open_investigation",
        "run_auditor_sql",
        "run_open_investigation_loop",
    } <= names
    db, schema_path = _warehouse(tmp_path)
    started = json.loads(
        start_open_investigation_tool(
            "What is the overall fraud rate?",
            str(db),
            str(schema_path),
            runs_dir=str(tmp_path / "runs"),
        )
    )
    run_id = started["run_id"]
    plan = json.loads(
        save_investigation_plan_tool(run_id, json.dumps(_plan()), runs_dir=str(tmp_path / "runs"))
    )
    assert plan["ok"] is True
    query = json.loads(
        run_investigation_sql_tool(
            run_id,
            "SELECT COUNT(*) AS n FROM fraud_events",
            purpose="volume",
            runs_dir=str(tmp_path / "runs"),
        )
    )
    assert query["ok"] is True
    n = query["preview"][0]["n"]
    saved = json.loads(
        save_investigation_findings_tool(
            run_id,
            json.dumps(
                {
                    "outcome": "answered",
                    "summary": "Volume is taken from the saved query.",
                    "claims": [
                        {
                            "id": "c1",
                            "text": "Event volume.",
                            "sample_size": n,
                            "denominator": n,
                            "numbers": [
                                {"value": n, "query_id": query["query_id"], "column": "n", "row": 0}
                            ],
                        }
                    ],
                    "hypotheses": [{"id": "h1", "status": "supported", "evidence_query_ids": [query["query_id"]]}],
                    "alternative_explanations": ["A later period filter could change the count."],
                    "limitations": ["Volume only."],
                }
            ),
            runs_dir=str(tmp_path / "runs"),
        )
    )
    assert saved["ok"] is True
    audit = json.loads(audit_open_investigation_tool(run_id, runs_dir=str(tmp_path / "runs")))
    assert audit["verdict"] == "PASS", audit["failed_assertions"]
    assert audit["isolated_context"] is True
