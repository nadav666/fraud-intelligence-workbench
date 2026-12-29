from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from fraud_workbench.investigation_audit import audit_open_investigation
from fraud_workbench.mcp_server import retire_investigation_query_tool
from fraud_workbench.open_investigation import (
    retire_query,
    run_investigation_sql,
    save_findings,
    save_plan,
    start_investigation,
)
from tests.helpers import build_synthetic_warehouse, stable_days


def _plan() -> dict:
    return {
        "hypotheses": [{"id": "h1", "statement": "Volume is measurable."}],
        "tasks": [{"id": "t1", "description": "Count events."}],
    }


def _findings(query_id: str, n: int) -> dict:
    return {
        "outcome": "answered",
        "summary": "Volume comes from the active saved query.",
        "claims": [
            {
                "id": "c1",
                "text": "Event volume.",
                "sample_size": n,
                "denominator": n,
                "numbers": [{"value": n, "query_id": query_id, "column": "n", "row": 0}],
            }
        ],
        "hypotheses": [{"id": "h1", "status": "supported", "evidence_query_ids": [query_id]}],
        "alternative_explanations": ["A later filter could change the count."],
        "limitations": ["Volume only."],
    }


def test_failed_query_blocks_retry_until_retired(tmp_path: Path) -> None:
    rows = stable_days(datetime(2026, 2, 1), 12, per_day=8, fraud_every=8)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    runs_dir = tmp_path / "runs"
    started = start_investigation(
        "What is the event volume?",
        db,
        schema_path,
        runs_dir=runs_dir,
    )
    run_id = started["run_id"]
    save_plan(run_id, _plan(), runs_dir=runs_dir)
    first = run_investigation_sql(
        run_id,
        "SELECT COUNT(*) AS n FROM fraud_events",
        purpose="volume",
        runs_dir=runs_dir,
    )
    assert first["query_id"] == "q_001"
    n = first["preview"][0]["n"]
    assert save_findings(run_id, _findings("q_001", n), runs_dir=runs_dir)["ok"] is True

    # Tamper the saved result so re-execution genuinely fails.
    run_dir = Path(started["run_dir"])
    queries = json.loads((run_dir / "queries.json").read_text(encoding="utf-8"))
    queries[0]["result"][0]["n"] = 9999999
    (run_dir / "queries.json").write_text(json.dumps(queries, indent=2), encoding="utf-8")
    detail = json.loads((run_dir / "queries" / "q_001.json").read_text(encoding="utf-8"))
    detail["rows"][0]["n"] = 9999999
    (run_dir / "queries" / "q_001.json").write_text(json.dumps(detail, indent=2), encoding="utf-8")

    failed = audit_open_investigation(run_dir)
    assert failed["verdict"] == "FAIL"
    assert any("q_001" in item for item in failed["failed_assertions"])

    # A replacement query alone cannot recover: the failed query is still audited.
    replacement = run_investigation_sql(
        run_id,
        "SELECT COUNT(*) AS n FROM fraud_events",
        purpose="replacement volume",
        runs_dir=runs_dir,
    )
    assert replacement["query_id"] == "q_002"
    still_failed = audit_open_investigation(run_dir)
    assert still_failed["verdict"] == "FAIL"
    assert any("q_001" in item for item in still_failed["failed_assertions"])

    retired = json.loads(
        retire_investigation_query_tool(
            run_id,
            "q_001",
            "saved result no longer matches re-execution",
            superseded_by="q_002",
            runs_dir=str(runs_dir),
        )
    )
    assert retired["ok"] is True
    assert retired["status"] == "retired"

    # Findings cannot cite the retired query.
    blocked = save_findings(run_id, _findings("q_001", n), runs_dir=runs_dir)
    assert blocked["ok"] is False
    assert any("retired" in err for err in blocked["errors"])

    assert save_findings(run_id, _findings("q_002", n), runs_dir=runs_dir)["ok"] is True
    recovered = audit_open_investigation(run_dir)
    assert recovered["verdict"] == "PASS", recovered["failed_assertions"]

    # Retired record remains, and the next query id is not reused.
    saved_queries = json.loads((run_dir / "queries.json").read_text(encoding="utf-8"))
    retired_row = next(item for item in saved_queries if item["query_id"] == "q_001")
    assert retired_row["status"] == "retired"
    assert (run_dir / "queries" / "q_001.json").exists()
    third = run_investigation_sql(
        run_id,
        "SELECT COUNT(*) AS n FROM fraud_events",
        purpose="another count",
        runs_dir=runs_dir,
    )
    assert third["query_id"] == "q_003"

    # Direct helper also refuses to overwrite.
    again = retire_query(
        run_id,
        "q_001",
        reason="already retired",
        runs_dir=runs_dir,
    )
    assert again["already_retired"] is True
