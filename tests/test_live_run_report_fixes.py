from __future__ import annotations

import json
import shutil
from pathlib import Path

from fraud_workbench.lookahead import detect_lookahead, infer_discovery_cutoff
from fraud_workbench.open_investigation import save_findings, save_plan, start_investigation
from tests.helpers import build_synthetic_warehouse, stable_days
from datetime import datetime

LIVE_RUN = Path(__file__).resolve().parent / "fixtures" / "openinv_live_run"


def test_missing_summary_is_rejected(tmp_path: Path) -> None:
    rows = stable_days(datetime(2026, 2, 1), 21, per_day=12, fraud_every=6)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    started = start_investigation("What is volume?", db, schema_path, runs_dir=tmp_path / "runs")
    save_plan(
        started["run_id"],
        {"hypotheses": [{"id": "H1", "statement": "Volume exists"}], "tasks": [{"id": "T1", "description": "Count"}]},
        runs_dir=tmp_path / "runs",
    )
    result = save_findings(
        started["run_id"],
        {
            "outcome": "answered",
            "claims": [],
            "hypotheses": [],
            "alternative_explanations": ["x"],
            "limitations": ["y"],
        },
        runs_dir=tmp_path / "runs",
    )
    assert result["ok"] is False
    assert any("summary" in err for err in result["errors"])


def test_live_run_lookahead_lists_both_pre_choice_queries() -> None:
    cutoff = infer_discovery_cutoff(LIVE_RUN, data_end="2026-12-31")
    assert cutoff == "2026-10-31"
    report = detect_lookahead(
        LIVE_RUN,
        cutoff=cutoff,
        conditions=[
            {"column": "merchant", "op": "eq", "value": "MERCH_12"},
            {"column": "card_country", "op": "eq", "value": "DE"},
        ],
    )
    ids = [item["query_id"] for item in report["queries"]]
    assert ids == ["q_001", "q_002"]


def test_report_separates_snapshot_metrics_from_forward_test(tmp_path: Path) -> None:
    from fraud_workbench.dataset1_generate import generate_dataset1, settings_for_version
    from fraud_workbench.workbench import onboard_dataset

    trx, _rows, _truth = generate_dataset1(settings_for_version("v2"))
    sample = trx.sample(n=6000, random_state=11).sort_values("ts")
    path = tmp_path / "transactions_v2.csv"
    out = sample.copy()
    out["ts"] = out["ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
    out.to_csv(path, index=False)
    onboarded = tmp_path / "wh"
    onboard_dataset(path, onboarded, dataset_name="cnp_v2", accept_proposal=True)
    runs = tmp_path / "runs"
    started = start_investigation(
        "Which rule catches the October increase?",
        onboarded / "warehouse.duckdb",
        onboarded / "schema_map.yaml",
        runs_dir=runs,
    )
    run_id = started["run_id"]
    save_plan(
        run_id,
        {"hypotheses": [{"id": "H1", "statement": "A segment rule"}], "tasks": [{"id": "T1", "description": "Test"}]},
        runs_dir=runs,
    )
    from fraud_workbench.open_investigation import run_investigation_sql, simulate_investigation_rule

    query = run_investigation_sql(
        run_id,
        "SELECT COUNT(*) AS n FROM fraud_events WHERE CAST(timestamp AS DATE) <= DATE '2026-10-31'",
        purpose="as of 2026-10-31 discovery count",
        runs_dir=runs,
    )
    later = run_investigation_sql(
        run_id,
        "SELECT strftime(timestamp, '%Y-%m') AS month, COUNT(*) AS n FROM fraud_events GROUP BY 1 ORDER BY 1",
        purpose="monthly totals including later months",
        runs_dir=runs,
    )
    simulate_investigation_rule(
        run_id,
        [{"column": "merchant", "op": "eq", "value": "MERCH_12"}],
        runs_dir=runs,
    )
    n = query["preview"][0]["n"]
    saved = save_findings(
        run_id,
        {
            "outcome": "answered",
            "summary": "A merchant rule was checked with an as-of discovery cutoff.",
            "claims": [
                {
                    "id": "c1",
                    "text": "Discovery window volume.",
                    "sample_size": n,
                    "denominator": n,
                    "numbers": [{"value": n, "query_id": query["query_id"], "column": "n", "row": 0}],
                }
            ],
            "hypotheses": [{"id": "H1", "status": "supported", "evidence_query_ids": [query["query_id"]]}],
            "alternative_explanations": ["The later months may differ."],
            "limitations": ["Synthetic sample."],
            "proposed_rule": {
                "conditions": [{"column": "merchant", "op": "eq", "value": "MERCH_12"}],
                "status": "needs_review",
            },
        },
        runs_dir=runs,
    )
    assert saved["ok"] is True
    report = (Path(started["run_dir"]) / "report.md").read_text(encoding="utf-8")
    assert "A merchant rule was checked" in report
    assert "(no summary)" not in report
    executive = json.loads((Path(started["run_dir"]) / "executive_report.json").read_text(encoding="utf-8"))
    assert executive["summary"]
    sim = json.loads((Path(started["run_dir"]) / "rule_simulation.json").read_text(encoding="utf-8"))
    if (sim.get("result") or {}).get("forward_test"):
        assert "not the forward test" in report
        assert "Forward test:" in report
    lookahead = json.loads((Path(started["run_dir"]) / "lookahead.json").read_text(encoding="utf-8"))
    assert later["query_id"] in [item["query_id"] for item in lookahead["queries"]]
    assert later["query_id"] in report
