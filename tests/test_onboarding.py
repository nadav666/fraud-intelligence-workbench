from __future__ import annotations

import sqlite3
from pathlib import Path

import duckdb
import pytest

from fraud_workbench.generate import generate_b2b_payments
from fraud_workbench.ingest import ingest_path
from fraud_workbench.profile import profile_dataset
from fraud_workbench.schema_map import load_schema_map, propose_schema_map
from fraud_workbench.workbench import onboard_dataset
from fraud_workbench.db import connect


def test_ingest_csv_and_profile(sample_csv: Path, tmp_path: Path) -> None:
    db = tmp_path / "wh.duckdb"
    result = ingest_path(sample_csv, db)
    assert result.table_names == ["transactions_sample"]
    con = connect(db, read_only=True)
    try:
        profile = profile_dataset(con)
    finally:
        con.close()
    table = profile.tables[0]
    assert table.row_count == 300
    col_names = {c.name for c in table.columns}
    assert {"trx_id", "ts", "amount_usd", "fraud_reported"} <= col_names
    assert "trx_id" in table.candidate_primary_keys


def test_schema_proposal_single_table(sample_csv: Path, tmp_path: Path) -> None:
    out = tmp_path / "onboard"
    result = onboard_dataset(sample_csv, out, dataset_name="cnp_sample")
    schema = load_schema_map(out / "schema_map.yaml")
    assert schema.base_table == "transactions_sample"
    assert schema.fields["timestamp"] is not None
    assert schema.fields["timestamp"].column == "ts"
    assert schema.fields["amount"].column == "amount_usd"
    assert schema.fields["transaction_id"].column == "trx_id"
    assert schema.fields["fraud_flag"].column in {"fraud_reported", "chargeback"}
    assert 3 <= len(schema.questions) <= 6
    assert any(q.id == "q_label_maturity" for q in schema.questions)
    assert (out / "questions.md").exists()
    assert (out / "profile.json").exists()
    assert result["view_created"] is False


def test_accept_proposal_creates_view(sample_csv: Path, tmp_path: Path) -> None:
    out = tmp_path / "onboard"
    result = onboard_dataset(
        sample_csv, out, dataset_name="cnp_sample", accept_proposal=True
    )
    assert result["view_created"] is True
    con = connect(out / "warehouse.duckdb", read_only=True)
    try:
        n = con.execute("SELECT COUNT(*) FROM fraud_events").fetchone()[0]
        amt = con.execute("SELECT SUM(amount) FROM fraud_events").fetchone()[0]
    finally:
        con.close()
    assert n == 300
    assert amt is not None


def test_multitable_joins_and_parquet_sqlite(tmp_path: Path) -> None:
    data_dir = tmp_path / "b2b"
    generate_b2b_payments(data_dir, seed=7, n_accounts=20, n_payments=120)
    # Also materialize parquet + sqlite copies of accounts to prove format support.
    con = duckdb.connect()
    con.execute(
        f"COPY (SELECT * FROM read_csv_auto('{(data_dir / 'accounts.csv').as_posix()}')) "
        f"TO '{(tmp_path / 'accounts.parquet').as_posix()}' (FORMAT PARQUET)"
    )
    con.close()
    sqlite_path = tmp_path / "devices.sqlite"
    src = sqlite3.connect(sqlite_path)
    src.execute(
        "CREATE TABLE devices (device_fp TEXT, acct_no TEXT, first_seen TEXT, last_seen TEXT, os_family TEXT)"
    )
    import csv

    with (data_dir / "devices.csv").open(encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        src.executemany(
            "INSERT INTO devices VALUES (?, ?, ?, ?, ?)",
            [
                (
                    r["device_fp"],
                    r["acct_no"],
                    r["first_seen"],
                    r["last_seen"],
                    r["os_family"],
                )
                for r in reader
            ],
        )
    src.commit()
    src.close()

    mixed = tmp_path / "mixed"
    mixed.mkdir()
    (mixed / "payments.csv").write_text((data_dir / "payments.csv").read_text(encoding="utf-8"), encoding="utf-8")
    (mixed / "disputes.csv").write_text((data_dir / "disputes.csv").read_text(encoding="utf-8"), encoding="utf-8")
    (mixed / "accounts.parquet").write_bytes((tmp_path / "accounts.parquet").read_bytes())
    (mixed / "devices.sqlite").write_bytes(sqlite_path.read_bytes())

    out = tmp_path / "onboard2"
    onboard_dataset(mixed, out, dataset_name="b2b", accept_proposal=True)
    schema = load_schema_map(out / "schema_map.yaml")
    assert schema.base_table == "payments"
    assert schema.fields["timestamp"].column == "booked_at"
    assert schema.fields["amount"].column == "gross_amt"
    assert schema.fields["transaction_id"].column == "pmt_ref"
    assert schema.joins, "expected multi-table join proposals"
    profile = profile_dataset(connect(out / "warehouse.duckdb", read_only=True))
    assert len(profile.tables) == 4
    assert profile.join_candidates
    cards = {j.inferred_cardinality for j in profile.join_candidates}
    assert "one_to_many" in cards or "many_to_one" in cards
