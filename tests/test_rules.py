from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from fraud_workbench.db import connect
from fraud_workbench.rules import RuleCostConfig, compute_net_benefit, recommend_rules, simulate_rule
from fraud_workbench.schema_map import load_schema_map
from tests.helpers import build_synthetic_warehouse, stable_days


def test_net_benefit_math() -> None:
    # 2 fraud hits * $100 * 1.0 loss rate - 3 false positives * $5 = 185
    assert compute_net_benefit(tp_amount=200, fp_count=3, fp_cost=5, loss_rate=1.0) == 185
    assert compute_net_benefit(tp_amount=200, fp_count=3, fp_cost=5, loss_rate=0.5) == 85


def _costs() -> RuleCostConfig:
    return RuleCostConfig(
        fp_cost=5.0,
        loss_rate=1.0,
        min_support=8,
        min_fraud_hits=3,
        min_recall=0.05,
        holdout_fraction=0.3,
    )


def test_multicondition_search_and_score_baseline(tmp_path: Path) -> None:
    start = datetime(2026, 4, 1)
    rows = stable_days(start, 30, per_day=18, fraud_every=18, amount=40)
    # Make a high-risk pocket: actor BAD + high amount + high score is almost always fraud.
    seq = 9000
    for d in range(30):
        day = start + timedelta(days=d)
        for i in range(4):
            rows.append(
                {
                    "event_id": f"R{seq}",
                    "event_ts": day.replace(hour=18, minute=i).strftime("%Y-%m-%d %H:%M:%S"),
                    "amt": 300.0,
                    "actor": "BAD",
                    "peer": "P9",
                    "channel": "web",
                    "is_bad": 1,
                    "risk": 0.97,
                    "outcome": "deny",
                }
            )
            seq += 1
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    schema = load_schema_map(schema_path)
    con = connect(db)
    try:
        findings = recommend_rules(con, schema, costs=_costs())
        sim = simulate_rule(
            con,
            schema,
            [{"column": "entity", "op": "eq", "value": "BAD"}],
            costs=_costs(),
        )
    finally:
        con.close()
    assert findings["windows"]["train_end"] < findings["windows"]["holdout_start"]
    assert findings["proposals"] or findings["rejected"]
    survivors = findings["proposals"]
    assert survivors, "expected at least one holdout-stable proposal"
    assert any(len(p["conditions"]) >= 1 for p in survivors)
    assert any(p["score_baseline_train"] is not None for p in survivors)
    assert all(p["approval_required"] is True for p in survivors)
    assert all(p["status"] == "needs_review" for p in survivors)
    assert all(p["train"]["net_benefit"] > 0 for p in survivors)
    assert all(
        cond["column"] not in {"entity", "account", "card"}
        for p in survivors
        for cond in p["conditions"]
    )
    assert sim["train"]["tp"] >= 3
    assert sim["score_baseline_train"] is not None
    assert "sql" in sim["train"]
    # Same-volume baseline should flag a comparable number of rows.
    base = sim["score_baseline_train"]
    assert base["flagged"] > 0


def test_holdout_rejects_overfit_rule(tmp_path: Path) -> None:
    start = datetime(2026, 5, 1)
    rows = stable_days(start, 30, per_day=16, fraud_every=16, amount=30)
    # Transient pattern: actor GHOST is fraud only in the first 18 days.
    seq = 5000
    for d in range(18):
        day = start + timedelta(days=d)
        for i in range(5):
            rows.append(
                {
                    "event_id": f"G{seq}",
                    "event_ts": day.replace(hour=16, minute=i).strftime("%Y-%m-%d %H:%M:%S"),
                    "amt": 220.0,
                    "actor": "GHOST",
                    "peer": "P8",
                    "channel": "app",
                    "is_bad": 1,
                    "risk": 0.2,
                    "outcome": "ok",
                }
            )
            seq += 1
    for d in range(18, 30):
        day = start + timedelta(days=d)
        for i in range(5):
            rows.append(
                {
                    "event_id": f"G{seq}",
                    "event_ts": day.replace(hour=16, minute=i).strftime("%Y-%m-%d %H:%M:%S"),
                    "amt": 220.0,
                    "actor": "GHOST",
                    "peer": "P8",
                    "channel": "app",
                    "is_bad": 0,
                    "risk": 0.2,
                    "outcome": "ok",
                }
            )
            seq += 1
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    schema = load_schema_map(schema_path)
    con = connect(db)
    try:
        findings = recommend_rules(con, schema, costs=_costs())
        ghost = simulate_rule(
            con,
            schema,
            [{"column": "entity", "op": "eq", "value": "GHOST"}],
            costs=_costs(),
        )
    finally:
        con.close()
    assert ghost["train"]["precision"] > 0.8
    assert ghost["holdout"]["precision"] < ghost["train"]["precision"] * 0.7
    rejected_text = " ".join(
        str(p["conditions"]) + " " + " ".join(p["reject_reasons"]) for p in findings["rejected"]
    )
    surviving_text = " ".join(str(p["conditions"]) for p in findings["proposals"])
    assert "GHOST" in rejected_text or "GHOST" not in surviving_text
    assert all(p["train"]["net_benefit"] > 0 for p in findings["proposals"])
