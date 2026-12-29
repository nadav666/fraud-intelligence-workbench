"""Persistent run directories and cross-run knowledge log."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fraud_workbench.paths import resolve_user_path
from fraud_workbench.reports import write_json, write_text

VALID_DECISIONS = {"approved", "rejected", "needs_review"}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def schema_map_hash(path: str | Path) -> str:
    data = Path(path).read_bytes()
    return hashlib.sha256(data).hexdigest()


def new_run_id(kind: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{kind}_{stamp}_{uuid4().hex[:8]}"


def runs_root(path: str | Path | None = None) -> Path:
    root = resolve_user_path(path or "runs")
    root.mkdir(parents=True, exist_ok=True)
    return root


def write_run(
    *,
    kind: str,
    dataset_name: str,
    schema_map_path: str | Path,
    findings: dict[str, Any],
    markdown: str,
    runs_dir: str | Path | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root = runs_root(runs_dir)
    run_id = new_run_id(kind)
    run_dir = root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    metadata = {
        "run_id": run_id,
        "kind": kind,
        "dataset_name": dataset_name,
        "schema_map_path": str(schema_map_path),
        "schema_map_hash": schema_map_hash(schema_map_path),
        "timestamp": utc_now(),
        "provider": os.environ.get("FRAUD_LLM_PROVIDER", "mock"),
    }
    if extra_metadata:
        metadata.update(extra_metadata)
    write_json(run_dir / "metadata.json", metadata)
    write_json(run_dir / "findings.json", findings)
    write_json(run_dir / "queries.json", findings.get("evidence") or [])
    write_text(run_dir / "report.md", markdown)
    _append_knowledge_from_findings(root, metadata, findings)
    return {"run_id": run_id, "run_dir": str(run_dir), "metadata": metadata}


def knowledge_path(runs_dir: str | Path | None = None) -> Path:
    return runs_root(runs_dir) / "knowledge_log.jsonl"


def append_knowledge(entry: dict[str, Any], runs_dir: str | Path | None = None) -> Path:
    path = knowledge_path(runs_dir)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, default=str) + "\n")
    return path


def _append_knowledge_from_findings(
    root: Path, metadata: dict[str, Any], findings: dict[str, Any]
) -> None:
    if metadata["kind"] == "investigate":
        for anomaly in findings.get("anomalies") or []:
            append_knowledge(
                {
                    "ts": metadata["timestamp"],
                    "run_id": metadata["run_id"],
                    "kind": "anomaly",
                    "dataset": metadata["dataset_name"],
                    "decision": "needs_review",
                    "payload": {
                        "period": anomaly.get("period"),
                        "flags": anomaly.get("flags"),
                    },
                },
                root,
            )
    if metadata["kind"] == "recommend-rules":
        for proposal in (findings.get("proposals") or []) + (findings.get("rejected") or []):
            append_knowledge(
                {
                    "ts": metadata["timestamp"],
                    "run_id": metadata["run_id"],
                    "kind": "rule_proposal",
                    "dataset": metadata["dataset_name"],
                    "decision": proposal.get("status", "needs_review"),
                    "payload": {
                        "rule_id": proposal.get("rule_id"),
                        "conditions": proposal.get("conditions"),
                        "holdout_net_benefit": (proposal.get("holdout") or {}).get("net_benefit"),
                    },
                },
                root,
            )


def list_past_runs(
    runs_dir: str | Path | None = None, dataset: str | None = None
) -> list[dict[str, Any]]:
    root = runs_root(runs_dir)
    rows: list[dict[str, Any]] = []
    for child in sorted(root.iterdir()):
        meta_path = child / "metadata.json"
        if not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if dataset and meta.get("dataset_name") != dataset:
            continue
        rows.append(meta)
    return rows


def read_knowledge(
    runs_dir: str | Path | None = None,
    *,
    dataset: str | None = None,
    kind: str | None = None,
) -> list[dict[str, Any]]:
    path = knowledge_path(runs_dir)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if dataset and item.get("dataset") != dataset:
            continue
        if kind and item.get("kind") != kind:
            continue
        rows.append(item)
    return rows


def record_decision(
    *,
    run_id: str,
    decision: str,
    rationale: str,
    item_id: str | None = None,
    runs_dir: str | Path | None = None,
) -> dict[str, Any]:
    if decision not in VALID_DECISIONS:
        raise ValueError(f"decision must be one of {sorted(VALID_DECISIONS)}")
    root = runs_root(runs_dir)
    run_dir = root / run_id
    if not run_dir.exists():
        raise FileNotFoundError(f"Unknown run_id: {run_id}")
    meta = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    entry = {
        "ts": utc_now(),
        "run_id": run_id,
        "kind": "decision",
        "dataset": meta.get("dataset_name"),
        "item_id": item_id,
        "decision": decision,
        "rationale": rationale,
    }
    append_knowledge(entry, root)
    decisions_path = run_dir / "decisions.jsonl"
    with decisions_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, default=str) + "\n")
    return entry
