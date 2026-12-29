from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from fraud_workbench.db import connect
from fraud_workbench.investigate import run_investigation, score_period_anomalies
from fraud_workbench.metrics import detect_partial_periods, mad, median, robust_z
from fraud_workbench.schema_map import load_schema_map
from tests.helpers import build_synthetic_warehouse, stable_days


def test_mad_and_guarded_z() -> None:
    values = [10, 11, 9, 10, 12, 10]
    assert median(values) == 10
    assert mad(values) == 0.5
    scored = robust_z(10, values, floor=1.0)
    assert scored["z"] == 0
    spike = robust_z(40, values, floor=1.0)
    assert spike["z"] > 3.5
    # Sparse zeros must not explode the z-score once the series floor is applied.
    sparse = robust_z(10000, [0, 0, 0, 0, 0, 8000], floor=2800)
    assert sparse["z"] < 3.5
    # MAD of zeros must not explode.
    flat = robust_z(1, [0, 0, 0, 0, 0], floor=0.5)
    assert flat["mad_guarded"] >= 0.5


def test_two_baseline_spike_and_drift() -> None:
    series = []
    start = datetime(2026, 1, 1)
    for i in range(40):
        series.append(
            {
                "period": (start + timedelta(days=i)).date().isoformat(),
                "volume": 100,
                "amount": 1000,
                "fraud_count": 4,
                "fraud_amount": 200,
            }
        )
    # Sudden spike on the last day.
    series[-1]["fraud_count"] = 30
    series[-1]["fraud_amount"] = 2000
    scored = score_period_anomalies(series, z_threshold=3.5)
    last = scored[-1]
    assert last["is_anomaly"]
    assert any(f["baseline"] == "recent" and f["kind"] == "spike" for f in last["flags"])

    drift = []
    for i in range(40):
        fraud = 4 if i < 25 else 12
        drift.append(
            {
                "period": (start + timedelta(days=i)).date().isoformat(),
                "volume": 100,
                "amount": 1000,
                "fraud_count": fraud,
                "fraud_amount": fraud * 50,
            }
        )
    drift_scored = score_period_anomalies(drift, recent_window=7, older_window=20, z_threshold=3.0)
    assert any(
        any(f["baseline"] == "older" and f["kind"] == "drift" for f in row["flags"])
        for row in drift_scored[-7:]
    )


def test_partial_day_excluded_and_segment_patterns(tmp_path: Path) -> None:
    start = datetime(2026, 3, 1)
    rows = stable_days(start, 36, per_day=16, fraud_every=16)
    # Concentrated spike on a complete day.
    spike_day = start + timedelta(days=34)
    for i in range(12):
        rows.append(
            {
                "event_id": f"SPIKE{i}",
                "event_ts": spike_day.replace(hour=15, minute=i).strftime("%Y-%m-%d %H:%M:%S"),
                "amt": 400.0,
                "actor": "ATTACKER",
                "peer": "P0",
                "channel": "web",
                "is_bad": 1,
                "risk": 0.95,
                "outcome": "deny",
            }
        )
    # Incomplete trailing day: morning only, low volume.
    last = start + timedelta(days=35)
    rows = [r for r in rows if not str(r["event_ts"]).startswith(last.date().isoformat())]
    for i in range(3):
        rows.append(
            {
                "event_id": f"PART{i}",
                "event_ts": last.replace(hour=8, minute=i).strftime("%Y-%m-%d %H:%M:%S"),
                "amt": 20.0,
                "actor": "A00",
                "peer": "P1",
                "channel": "app",
                "is_bad": 0,
                "risk": 0.1,
                "outcome": "ok",
            }
        )
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    schema = load_schema_map(schema_path)
    con = connect(db)
    try:
        findings = run_investigation(con, schema, z_threshold=3.0)
    finally:
        con.close()
    excluded = findings["partial_periods"]["exclude_from_scoring"]
    assert last.date().isoformat() in excluded
    assert all(a["period"] != last.date().isoformat() for a in findings["anomalies"])
    spike = spike_day.date().isoformat()
    assert any(a["period"] == spike for a in findings["anomalies"])
    attr = next(a for a in findings["attributions"] if a["period"] == spike)
    entity = next(d for d in attr["dimensions"] if d["dimension"] in {"entity", "account", "actor"})
    assert entity["top_segments"][0]["segment"] == "ATTACKER"
    assert entity["pattern"] == "concentrated"
    assert findings["evidence"]
    assert any(q["sql"] for q in findings["evidence"])
    spike_attr = next(a for a in findings["attributions"] if a["period"] == spike)
    assert spike_attr["baseline_kind"] == "recent"


def test_weekly_incomplete_period_excluded() -> None:
    series = []
    start = datetime(2026, 1, 5)  # Monday
    for i in range(5):
        series.append(
            {
                "period": (start + timedelta(days=7 * i)).date().isoformat(),
                "volume": 700,
                "amount": 7000,
                "fraud_count": 14,
                "fraud_amount": 700,
                "max_ts": (start + timedelta(days=7 * i + 6, hours=22)).strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),
            }
        )
    # Last week ends on Wednesday.
    series[-1]["max_ts"] = "2026-02-04 18:00:00"
    series[-1]["period"] = "2026-02-02"
    partial = detect_partial_periods(series, period="week")
    assert "2026-02-02" in partial["exclude_from_scoring"]
    assert any("trailing week is incomplete" in flag for flag in partial["flags"])


def test_drift_attribution_uses_older_baseline(tmp_path: Path) -> None:
    start = datetime(2026, 3, 1)
    rows = []
    seq = 0
    for d in range(40):
        day = start + timedelta(days=d)
        fraud_n = 1 if d < 25 else 8
        for i in range(16):
            is_bad = 1 if i < fraud_n else 0
            actor = "DRIFT" if is_bad and d >= 25 else f"A{i:02d}"
            rows.append(
                {
                    "event_id": f"D{seq}",
                    "event_ts": day.replace(hour=23, minute=i).strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "amt": 80.0 if is_bad else 25.0,
                    "actor": actor,
                    "peer": "P0" if actor == "DRIFT" else f"P{i % 4}",
                    "channel": "web",
                    "is_bad": is_bad,
                    "risk": 0.9 if is_bad else 0.1,
                    "outcome": "deny" if is_bad else "ok",
                }
            )
            seq += 1
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    schema = load_schema_map(schema_path)
    con = connect(db)
    try:
        findings = run_investigation(con, schema, z_threshold=3.0, older_window=20)
    finally:
        con.close()
    drift_attrs = [a for a in findings["attributions"] if a.get("baseline_kind") == "older"]
    assert drift_attrs, "expected at least one drift attribution against the older baseline"
    entity = next(
        d
        for d in drift_attrs[-1]["dimensions"]
        if d["dimension"] in {"entity", "account", "actor"}
    )
    assert entity["top_segments"][0]["segment"] == "DRIFT"
    assert entity["pattern"] == "concentrated"
