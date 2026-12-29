from __future__ import annotations

import json
from pathlib import Path

import duckdb

from fraud_workbench.db import connect
from fraud_workbench.investigation_audit import audit_open_investigation
from fraud_workbench.open_investigation import (
    run_investigation_sql,
    save_findings,
    save_plan,
    start_investigation,
)
from fraud_workbench.query_stability import compare_saved_query, parse_limit_offset, parse_order_by
from tests.helpers import build_synthetic_warehouse, stable_days
from datetime import datetime


def _tied_warehouse(tmp_path: Path) -> tuple[Path, Path]:
    rows = stable_days(datetime(2026, 2, 1), 12, per_day=8, fraud_every=8)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    con = duckdb.connect(str(db))
    # Two peers with the same fraud count so LIMIT without a tie-breaker is unstable.
    con.execute("UPDATE events SET peer = 'MERCH_A' WHERE event_id IN (SELECT event_id FROM events WHERE is_bad = 1 LIMIT 3)")
    con.execute(
        """
        UPDATE events SET peer = 'MERCH_B'
        WHERE event_id IN (
          SELECT event_id FROM events WHERE is_bad = 1 AND peer <> 'MERCH_A' LIMIT 3
        )
        """
    )
    con.close()
    return db, schema_path


def test_parse_limit_and_order_by() -> None:
    sql = "SELECT segment, fraud_n FROM fraud_events GROUP BY 1 ORDER BY fraud_n DESC LIMIT 8"
    assert parse_limit_offset(sql) == (8, 0)
    assert parse_order_by(sql) == [("fraud_n", "DESC")]


def test_tied_limit_accepts_either_valid_row(tmp_path: Path) -> None:
    db, schema_path = _tied_warehouse(tmp_path)
    con = connect(db, read_only=True)
    sql = """
        SELECT CAST(peer AS VARCHAR) AS segment, SUM(is_bad) AS fraud_n, COUNT(*) AS n
        FROM events
        GROUP BY 1
        ORDER BY fraud_n DESC
        LIMIT 2
    """
    live_a = [
        {"segment": "MERCH_A", "fraud_n": 3, "n": 3},
        {"segment": "MERCH_B", "fraud_n": 3, "n": 3},
    ]
    # Either tied merchant may occupy the page; both are valid evaluations only
    # if LIMIT 2 and both have the top fraud_n. Build recorded pages from live data.
    unlimited = con.execute(
        """
        SELECT CAST(peer AS VARCHAR) AS segment, SUM(is_bad) AS fraud_n, COUNT(*) AS n
        FROM events GROUP BY 1 ORDER BY fraud_n DESC, segment
        """
    ).fetchall()
    top = [{"segment": r[0], "fraud_n": r[1], "n": r[2]} for r in unlimited[:2]]
    swapped = list(reversed(top))
    assert compare_saved_query(con, sql, top) is None
    assert compare_saved_query(con, sql, swapped) is None
    # A lower-ranked merchant is not a valid LIMIT page.
    worse = [top[0], {"segment": "NOPE", "fraud_n": 0, "n": 1}]
    assert compare_saved_query(con, sql, worse) is not None
    # A fabricated metric on a real segment must fail.
    tampered = [dict(top[0]), dict(top[1])]
    tampered[0]["fraud_n"] = 9999999
    assert compare_saved_query(con, sql, tampered) is not None
    con.close()


def test_no_order_by_accepts_reordered_rows(tmp_path: Path) -> None:
    db, _schema = _tied_warehouse(tmp_path)
    con = connect(db, read_only=True)
    sql = "SELECT CAST(peer AS VARCHAR) AS segment, COUNT(*) AS n FROM events GROUP BY 1"
    rows = [
        {"segment": r[0], "n": r[1]}
        for r in con.execute(sql).fetchall()
    ]
    assert compare_saved_query(con, sql, list(reversed(rows))) is None
    bad = list(rows)
    bad[0] = {"segment": rows[0]["segment"], "n": int(rows[0]["n"]) + 7}
    assert compare_saved_query(con, sql, bad) is not None
    con.close()


def test_cited_row_stays_tied_to_saved_result(tmp_path: Path) -> None:
    db, schema_path = _tied_warehouse(tmp_path)
    runs_dir = tmp_path / "runs"
    started = start_investigation(
        "Which segment leads fraud?",
        db,
        schema_path,
        runs_dir=runs_dir,
    )
    run_id = started["run_id"]
    save_plan(
        run_id,
        {
            "hypotheses": [{"id": "h1", "statement": "One segment leads."}],
            "tasks": [{"id": "t1", "description": "Rank segments."}],
        },
        runs_dir=runs_dir,
    )
    query = run_investigation_sql(
        run_id,
        """
        SELECT CAST(peer AS VARCHAR) AS segment, SUM(is_bad) AS fraud_n, COUNT(*) AS n
        FROM events
        GROUP BY 1
        ORDER BY fraud_n DESC
        LIMIT 2
        """,
        purpose="top segments with ties",
        runs_dir=runs_dir,
    )
    assert query["ok"] is True
    saved = json.loads((Path(started["run_dir"]) / "queries" / f"{query['query_id']}.json").read_text())
    top = saved["rows"][0]
    findings = {
        "outcome": "answered",
        "summary": "The saved top row is cited by query id and row index.",
        "claims": [
            {
                "id": "c1",
                "text": "Top saved segment.",
                "sample_size": top["n"],
                "denominator": top["n"],
                "numbers": [
                    {"value": top["fraud_n"], "query_id": query["query_id"], "column": "fraud_n", "row": 0},
                    {"value": top["n"], "query_id": query["query_id"], "column": "n", "row": 0},
                ],
            }
        ],
        "hypotheses": [{"id": "h1", "status": "supported", "evidence_query_ids": [query["query_id"]]}],
        "alternative_explanations": ["Tied fraud counts can swap which segment appears in a LIMIT page."],
        "limitations": ["The ranking query has no unique tie-breaker."],
    }
    assert save_findings(run_id, findings, runs_dir=runs_dir)["ok"] is True
    report = audit_open_investigation(Path(started["run_dir"]))
    assert report["verdict"] == "PASS", report["failed_assertions"]
    # Cited lookup still uses the saved row, not a later re-execution.
    cited = json.loads((Path(started["run_dir"]) / "findings.json").read_text())
    assert cited["claims"][0]["numbers"][0]["value"] == top["fraud_n"]
