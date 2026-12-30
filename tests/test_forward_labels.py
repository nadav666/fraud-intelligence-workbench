from __future__ import annotations

from pathlib import Path

import duckdb

from fraud_workbench.dataset1_generate import generate_dataset1, settings_for_version
from fraud_workbench.db import connect
from fraud_workbench.label_context import choose_primary_label, discover_label_context, label_sql
from fraud_workbench.schema_map import load_schema_map
from fraud_workbench.workbench import onboard_dataset, simulate_rule_dataset
from tests.helpers import build_synthetic_warehouse, stable_days
from datetime import datetime


def test_dataset1_v1_settings_match_original_window() -> None:
    settings = settings_for_version("v1")
    assert settings.days == 153
    assert settings.include_report_dates is False
    trx, _rows, truth = generate_dataset1(settings)
    assert str(trx["ts"].min().date()) == "2026-06-01"
    assert str(trx["ts"].max().date()) == "2026-10-31"
    assert "fraud_reported_at" not in trx.columns
    assert truth["dataset_version"] == "v1"
    assert int(trx["fraud_reported"].sum()) == 977


def test_dataset1_v2_report_dates_match_snapshot_labels() -> None:
    trx, _rows, truth = generate_dataset1(settings_for_version("v2"))
    assert str(trx["ts"].max().date()) == "2026-12-31"
    assert truth["data_as_of"] == "2026-12-31"
    reported = trx["fraud_reported"] == 1
    assert (trx.loc[reported, "fraud_reported_at"].astype(str) != "").all()
    assert (trx.loc[~reported, "fraud_reported_at"].astype(str) == "").all()
    charged = trx["chargeback"] == 1
    assert (trx.loc[charged, "chargeback_at"].astype(str) != "").all()
    assert (trx.loc[reported, "fraud_reported_at"] <= "2026-12-31").all()


def _v2_warehouse(tmp_path: Path) -> tuple[Path, Path]:
    trx, _rows, _truth = generate_dataset1(settings_for_version("v2"))
    # Keep the test warehouse small but preserve label/date columns and the Nov-Dec tail.
    sample = trx.sample(n=8000, random_state=11).sort_values("ts")
    path = tmp_path / "transactions_v2.csv"
    out = sample.copy()
    out["ts"] = out["ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
    out.to_csv(path, index=False)
    onboarded = tmp_path / "wh"
    onboard_dataset(path, onboarded, dataset_name="cnp_v2", accept_proposal=True)
    return onboarded / "warehouse.duckdb", onboarded / "schema_map.yaml"


def test_as_of_labels_dual_metrics_forward_test_and_added_value(tmp_path: Path) -> None:
    db, schema_path = _v2_warehouse(tmp_path)
    schema = load_schema_map(schema_path)
    con = connect(db)
    try:
        context = discover_label_context(con, schema)
        assert context["report_dates_available"] is True
        assert choose_primary_label(context, goal="confirmed financial loss") == "chargeback"
        assert choose_primary_label(context, goal="fast detection") == "fraud_reported"
        sql = label_sql(context["labels"][0], as_of="2026-10-31")
        known = con.execute(f"SELECT SUM({sql}) FROM fraud_events").fetchone()[0]
        snapshot = con.execute("SELECT SUM(fraud_flag) FROM fraud_events").fetchone()[0]
        assert int(known or 0) <= int(snapshot or 0)
    finally:
        con.close()

    sim = simulate_rule_dataset(
        db,
        schema_path,
        [
            {"column": "merchant", "op": "eq", "value": "MERCH_12"},
            {"column": "card_country", "op": "eq", "value": "DE"},
        ],
        forward_cutoff="2026-10-31",
        goal="fast detection",
    )
    assert sim["primary_label"] == "fraud_reported"
    assert sim["holdout"]["label_name"] == "fraud_reported"
    assert "fraud_reported" in sim["label_comparison"]
    assert "chargeback" in sim["label_comparison"]
    assert sim["label_comparison"]["chargeback"]["full"]["label_name"] == "chargeback"
    assert sim["measured_lag"]["fraud_reported"]["lag_p90_days"] >= 1
    forward = sim["forward_test"]
    assert forward["plan"]["independent"] is True
    assert forward["plan"]["discovery_end"] == "2026-10-31"
    assert forward["plan"]["forward_start"] == "2026-11-01"
    added = sim["label_comparison"]["fraud_reported"]["added_value_full"]
    assert added["already_denied"] >= 0
    assert added["incremental_tp"] <= added["caught"]
    assert sim["label_method"] == "report_dates"
    assert sim["label_maturity"]["method"] == "report_timestamp"
    options = []
    schema_after = load_schema_map(schema_path)
    for question in schema_after.questions:
        if question.id == "q_label":
            options = question.options
    assert all(not opt.endswith("fraud_reported_at") for opt in options)


def test_legacy_extract_keeps_inferred_maturity(tmp_path: Path) -> None:
    rows = stable_days(datetime(2026, 2, 1), 28, per_day=12, fraud_every=6)
    db, schema_path = build_synthetic_warehouse(tmp_path, rows)
    sim = simulate_rule_dataset(db, schema_path, [{"column": "channel", "op": "eq", "value": "web"}])
    assert sim["label_method"] == "inferred"
    assert sim["forward_test"] is None
    assert sim["label_maturity"]["method"]
