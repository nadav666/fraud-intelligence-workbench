from __future__ import annotations

from pathlib import Path

from fraud_workbench.db import connect
from fraud_workbench.generate import generate_b2b_payments
from fraud_workbench.schema_map import dump_schema_map, load_schema_map
from fraud_workbench.views import create_unified_view
from fraud_workbench.workbench import integrity_dataset, onboard_dataset


def test_integrity_sample_single_table(sample_csv: Path, tmp_path: Path) -> None:
    out = tmp_path / "d1"
    onboard_dataset(sample_csv, out, dataset_name="cnp_sample", accept_proposal=True)
    report = integrity_dataset(out / "warehouse.duckdb", out / "schema_map.yaml", out)
    names = {c["name"] for c in report["checks"]}
    assert names == {
        "row_counts_and_schema_conformance",
        "primary_key_uniqueness",
        "null_rates_critical_fields",
        "timestamp_range_and_partial_period",
        "join_reconciliation_fanout",
    }
    for check in report["checks"]:
        assert check["sql"], f"{check['name']} missing evidence SQL"
        assert check["status"] in {"PASS", "WARN", "FAIL"}
    pk = next(c for c in report["checks"] if c["name"] == "primary_key_uniqueness")
    join = next(c for c in report["checks"] if c["name"] == "join_reconciliation_fanout")
    assert pk["status"] == "PASS"
    assert join["status"] == "PASS"
    assert (out / "integrity_report.json").exists()
    assert (out / "integrity_report.md").exists()
    md = (out / "integrity_report.md").read_text(encoding="utf-8")
    assert "Evidence SQL" in md
    assert report["overall_status"] in {"PASS", "WARN"}


def test_partial_period_and_fanout(tmp_path: Path) -> None:
    data_dir = tmp_path / "b2b"
    generate_b2b_payments(data_dir, seed=42, n_accounts=30, n_payments=200)
    out = tmp_path / "d2"
    onboard_dataset(data_dir, out, dataset_name="b2b", accept_proposal=True)
    report = integrity_dataset(out / "warehouse.duckdb", out / "schema_map.yaml", out)
    period = next(
        c for c in report["checks"] if c["name"] == "timestamp_range_and_partial_period"
    )
    join = next(c for c in report["checks"] if c["name"] == "join_reconciliation_fanout")
    assert period["status"] == "WARN"
    assert "Partial trailing period" in period["summary"]
    assert join["status"] == "PASS", join["summary"]
    assert report["overall_status"] in {"WARN", "PASS"}

    # Force a naive 1-to-many join to prove fan-out detection.
    schema = load_schema_map(out / "schema_map.yaml")
    for item in schema.joins:
        if item.right_table == "devices" or item.left_table == "devices":
            item.preserve_grain = False
            item.cardinality = "one_to_many"
    bad_map = out / "schema_map.fanout.yaml"
    dump_schema_map(schema, bad_map)
    con = connect(out / "warehouse.duckdb")
    try:
        create_unified_view(con, schema)
        base_n = con.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
        view_n = con.execute("SELECT COUNT(*) FROM fraud_events").fetchone()[0]
    finally:
        con.close()
    assert view_n > base_n
    bad_report = integrity_dataset(out / "warehouse.duckdb", bad_map, out / "fanout")
    bad_join = next(
        c for c in bad_report["checks"] if c["name"] == "join_reconciliation_fanout"
    )
    assert bad_join["status"] == "FAIL"
    assert bad_report["overall_status"] == "FAIL"
