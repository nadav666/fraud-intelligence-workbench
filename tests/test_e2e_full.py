from __future__ import annotations

from pathlib import Path

import pytest

from fraud_workbench.generate import generate_b2b_payments
from fraud_workbench.schema_map import load_schema_map
from fraud_workbench.workbench import integrity_dataset, onboard_dataset


def test_dataset2_end_to_end(tmp_path: Path) -> None:
    data_dir = tmp_path / "b2b"
    generate_b2b_payments(data_dir, seed=42)
    out = tmp_path / "dataset2"
    onboard_dataset(data_dir, out, dataset_name="b2b_payments", accept_proposal=True)
    schema = load_schema_map(out / "schema_map.yaml")
    assert schema.approved is True
    assert schema.base_table == "payments"
    report = integrity_dataset(out / "warehouse.duckdb", out / "schema_map.yaml", out)
    assert report["overall_status"] != "FAIL"
    join = next(c for c in report["checks"] if c["name"] == "join_reconciliation_fanout")
    assert join["status"] == "PASS"


def test_dataset1_full_attached_file(dataset1_full: Path | None, tmp_path: Path) -> None:
    if dataset1_full is None:
        pytest.skip("Full Dataset 1 CSV.gz is not present in this environment")
    out = tmp_path / "dataset1"
    onboard_dataset(
        dataset1_full, out, dataset_name="cnp_3ds", accept_proposal=True
    )
    schema = load_schema_map(out / "schema_map.yaml")
    assert schema.fields["transaction_id"].column == "trx_id"
    assert schema.fields["amount"].column == "amount_usd"
    report = integrity_dataset(out / "warehouse.duckdb", out / "schema_map.yaml", out)
    assert report["overall_status"] != "FAIL"
    pk = next(c for c in report["checks"] if c["name"] == "primary_key_uniqueness")
    join = next(c for c in report["checks"] if c["name"] == "join_reconciliation_fanout")
    assert pk["status"] == "PASS"
    assert join["status"] == "PASS"
    counts = next(
        c for c in report["checks"] if c["name"] == "row_counts_and_schema_conformance"
    )
    assert counts["result"]["row_counts"]["transactions"] == 398403
