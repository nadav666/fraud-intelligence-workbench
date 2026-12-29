from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import yaml

from fraud_workbench.schema_map import load_schema_map
from fraud_workbench.views import create_unified_view


def write_schema(path: Path, **overrides) -> Path:
    payload = {
        "version": 1,
        "dataset_name": overrides.get("dataset_name", "synthetic"),
        "base_table": "events",
        "approved": True,
        "fields": {
            "timestamp": {"table": "events", "column": "event_ts", "confidence": 1, "reason": "test"},
            "amount": {"table": "events", "column": "amt", "confidence": 1, "reason": "test"},
            "transaction_id": {"table": "events", "column": "event_id", "confidence": 1, "reason": "test"},
            "entity": {"table": "events", "column": "actor", "confidence": 1, "reason": "test"},
            "account": {"table": "events", "column": "actor", "confidence": 1, "reason": "test"},
            "card": None,
            "counterparty": {"table": "events", "column": "peer", "confidence": 1, "reason": "test"},
            "merchant": {"table": "events", "column": "peer", "confidence": 1, "reason": "test"},
            "label": {"table": "events", "column": "is_bad", "confidence": 1, "reason": "test"},
            "fraud_flag": {"table": "events", "column": "is_bad", "confidence": 1, "reason": "test"},
            "score": {"table": "events", "column": "risk", "confidence": 1, "reason": "test"}
            if overrides.get("with_score", True)
            else None,
            "status": {"table": "events", "column": "outcome", "confidence": 1, "reason": "test"},
            "decision": {"table": "events", "column": "outcome", "confidence": 1, "reason": "test"},
        },
        "joins": [],
        "questions": [],
        "view_name": "fraud_events",
        "notes": "test",
    }
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def build_synthetic_warehouse(
    tmp_path: Path,
    rows: list[dict],
    *,
    with_score: bool = True,
) -> tuple[Path, Path]:
    db = tmp_path / "wh.duckdb"
    schema_path = tmp_path / "schema_map.yaml"
    write_schema(schema_path, with_score=with_score)
    con = duckdb.connect(str(db))
    con.execute(
        """
        CREATE TABLE events (
          event_id VARCHAR,
          event_ts TIMESTAMP,
          amt DOUBLE,
          actor VARCHAR,
          peer VARCHAR,
          channel VARCHAR,
          is_bad INTEGER,
          risk DOUBLE,
          outcome VARCHAR
        )
        """
    )
    con.executemany(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                r["event_id"],
                r["event_ts"],
                r["amt"],
                r["actor"],
                r["peer"],
                r.get("channel", "web"),
                r["is_bad"],
                r.get("risk", 0.1),
                r.get("outcome", "ok"),
            )
            for r in rows
        ],
    )
    schema = load_schema_map(schema_path)
    create_unified_view(con, schema)
    con.close()
    return db, schema_path


def stable_days(
    start: datetime,
    n_days: int,
    *,
    per_day: int = 20,
    fraud_every: int = 20,
    amount: float = 50.0,
) -> list[dict]:
    rows = []
    seq = 0
    for d in range(n_days):
        day = start + timedelta(days=d)
        for i in range(per_day):
            ts = day.replace(hour=10, minute=i % 60, second=0)
            # keep last event late enough that the day is complete
            if i == per_day - 1:
                ts = day.replace(hour=23, minute=30, second=0)
            fraud = 1 if (seq % fraud_every == 0) else 0
            rows.append(
                {
                    "event_id": f"E{seq:05d}",
                    "event_ts": ts.strftime("%Y-%m-%d %H:%M:%S"),
                    "amt": amount + (seq % 7),
                    "actor": f"A{seq % 15:02d}",
                    "peer": f"P{seq % 6}",
                    "channel": "web" if seq % 2 == 0 else "app",
                    "is_bad": fraud,
                    "risk": 0.9 if fraud else 0.2,
                    "outcome": "deny" if fraud else "ok",
                }
            )
            seq += 1
    return rows
