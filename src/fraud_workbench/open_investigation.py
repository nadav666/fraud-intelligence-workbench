"""Goal-driven, open-ended investigation sessions.

The analyst (Claude Code, a live adapter, or the scripted mock) writes a plan,
runs persisted read-only SQL, and saves findings whose numbers cite query ids.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from fraud_workbench.config import WorkbenchConfig
from fraud_workbench.db import connect, list_user_tables, quote_ident
from fraud_workbench.fanout import FanoutError, check_query_fanout
from fraud_workbench.integrity import run_integrity_gate, write_integrity_report
from fraud_workbench.paths import resolve_user_path
from fraud_workbench.reports import human_approval_checklist, write_json, write_text
from fraud_workbench.rules import RuleCostConfig
from fraud_workbench.runs import append_knowledge, new_run_id, schema_map_hash, utc_now
from fraud_workbench.schema_map import load_schema_map
from fraud_workbench.sql_guard import SqlGuardError, execute_readonly
from fraud_workbench.views import create_unified_view
from fraud_workbench.workbench import simulate_rule_dataset

KIND = "open_investigation"
VALID_OUTCOMES = {"answered", "cannot_answer", "premise_false"}
PREVIEW_ROWS = 12
FULL_PREVIEW_MAX = 60
SMALL_SAMPLE = 30
QUERY_ID_RE = re.compile(r"^q_[0-9]{3,}$")
SCRIPTED_BANNER = (
    "SCRIPTED_OUTPUT: this investigation was produced by the offline mock "
    "analyst, not a live model."
)

ALLOWED_INVESTIGATION_ARTIFACTS = {
    "metadata.json",
    "findings.json",
    "queries.json",
    "report.md",
    "executive_report.md",
    "executive_report.json",
    "integrity_report.json",
    "integrity_report.md",
    "goal.txt",
    "question.txt",
    "plan.json",
    "schema_snapshot.json",
    "auditor_queries.json",
    "rule_simulation.json",
    "audit_report.json",
    "audit_report.md",
    "attempts.json",
    "auditor_conclusion.json",
    "tool_events.jsonl",
    "label_maturity.json",
    "lookahead.json",
}

PLAN_SCHEMA = {
    "hypotheses": "non-empty list of objects {id, statement} ; a plain string is accepted and stored as statement",
    "tasks": "non-empty list of objects {id, description} ; a plain string is accepted and stored as description",
    "notes": "optional string",
}
FINDINGS_SCHEMA = {
    "outcome": "answered | cannot_answer | premise_false",
    "summary": "string",
    "claims": "list of objects {id, text, sample_size, denominator, numbers:[{value, query_id, column, row}]}",
    "hypotheses": "list of objects {id, status, statement, evidence_query_ids}",
    "alternative_explanations": "list of strings",
    "limitations": "list of strings",
    "proposed_rule": "optional object {conditions:[{column, op, value}], status:'needs_review'}",
}


class InvestigationError(ValueError):
    """Raised when an investigation action is invalid."""


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def run_dir_for(run_id: str, runs_dir: str | Path = "runs") -> Path:
    root = resolve_user_path(runs_dir)
    path = root / run_id
    if not path.exists():
        raise FileNotFoundError(f"Unknown investigation run_id: {run_id}")
    return path


def load_metadata(run_dir: Path) -> dict[str, Any]:
    return _read_json(run_dir / "metadata.json")


def compact_schema(
    db_path: str | Path,
    schema_map_path: str | Path,
) -> dict[str, Any]:
    """Compact table/column catalog for token-limited analyst and auditor calls."""
    schema = load_schema_map(resolve_user_path(schema_map_path))
    con = connect(resolve_user_path(db_path), read_only=True)
    try:
        tables = []
        names = list_user_tables(con)
        views = [
            r[0]
            for r in con.execute(
                """
                SELECT table_name FROM information_schema.tables
                WHERE table_schema = 'main' AND table_type = 'VIEW'
                ORDER BY table_name
                """
            ).fetchall()
        ]
        for name in names + views:
            cols = [
                {"name": r[0], "type": r[1]}
                for r in con.execute(f"DESCRIBE {quote_ident(name)}").fetchall()
            ]
            n = int(con.execute(f"SELECT COUNT(*) FROM {quote_ident(name)}").fetchone()[0])
            tables.append(
                {
                    "name": name,
                    "kind": "view" if name in views else "table",
                    "rows": n,
                    "columns": cols,
                }
            )
    finally:
        con.close()
    canonical = {}
    for field, mapping in schema.fields.items():
        canonical[field] = None if mapping is None else f"{mapping.table}.{mapping.column}"
    return {
        "dataset_name": schema.dataset_name,
        "base_table": schema.base_table,
        "view_name": schema.view_name,
        "canonical_fields": canonical,
        "joins": [
            {
                "left": f"{j.left_table}.{j.left_key}",
                "right": f"{j.right_table}.{j.right_key}",
                "cardinality": j.cardinality,
                "preserve_grain": j.preserve_grain,
            }
            for j in schema.joins
        ],
        "relations": tables,
        "sql_rules": (
            "Read-only SELECT/WITH only. Query base tables, related tables, and "
            f"{schema.view_name}. Aggregate one-to-many tables before joining to "
            "the fact grain. Every finding number must cite a saved query_id."
        ),
    }


def start_investigation(
    question: str,
    db_path: str | Path,
    schema_map_path: str | Path,
    *,
    runs_dir: str | Path = "runs",
    mode: str = "mcp",
    scripted: bool = False,
    maturity_window_days: int | None = None,
    maturity_status: str | None = None,
) -> dict[str, Any]:
    question = (question or "").strip()
    if not question:
        raise InvestigationError("question is required")
    db_path = resolve_user_path(db_path)
    schema_map_path = resolve_user_path(schema_map_path)
    schema = load_schema_map(schema_map_path)
    root = resolve_user_path(runs_dir)
    root.mkdir(parents=True, exist_ok=True)
    run_id = new_run_id("openinv")
    run_dir = root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "queries").mkdir(parents=True, exist_ok=True)

    con = connect(db_path)
    try:
        create_unified_view(con, schema)
        integrity = run_integrity_gate(con, schema)
        con.execute("CHECKPOINT")
    finally:
        con.close()
    write_integrity_report(integrity, run_dir)

    snapshot = compact_schema(db_path, schema_map_path)
    metadata = {
        "run_id": run_id,
        "kind": KIND,
        "dataset_name": schema.dataset_name,
        "schema_map_path": str(schema_map_path),
        "schema_map_hash": schema_map_hash(schema_map_path),
        "timestamp": utc_now(),
        "db_path": str(db_path),
        "goal": question,
        "question": question,
        "mode": mode,
        "scripted": bool(scripted),
        "provider": "scripted" if scripted else mode,
        "parameters": {
            "sql_row_limit": WorkbenchConfig.from_env().sql_row_limit,
            "sql_timeout_seconds": WorkbenchConfig.from_env().sql_timeout_seconds,
            "preview_rows": PREVIEW_ROWS,
            "maturity_window_days": maturity_window_days,
            "maturity_status": maturity_status,
        },
        "query_count": 0,
        "status": "started",
        "approval_required": True,
    }
    write_json(run_dir / "metadata.json", metadata)
    write_json(run_dir / "schema_snapshot.json", snapshot)
    write_json(run_dir / "queries.json", [])
    write_text(run_dir / "goal.txt", question)
    write_text(run_dir / "question.txt", question)
    return {
        "run_id": run_id,
        "run_dir": str(run_dir),
        "question": question,
        "dataset_name": schema.dataset_name,
        "integrity_status": integrity.overall_status,
        "scripted": bool(scripted),
        "schema": snapshot,
        "next_step": "save_investigation_plan",
    }


def _normalize_plan_items(items: Any, *, kind: str) -> list[dict[str, Any]]:
    if not isinstance(items, list) or not items:
        raise InvestigationError(
            f"plan.{kind} must be a non-empty list. Schema: {PLAN_SCHEMA[kind]}"
        )
    cleaned: list[dict[str, Any]] = []
    text_key = "statement" if kind == "hypotheses" else "description"
    prefix = "H" if kind == "hypotheses" else "T"
    for idx, item in enumerate(items, start=1):
        if isinstance(item, str) and item.strip():
            cleaned.append({"id": f"{prefix}{idx}", text_key: item.strip()})
            continue
        if isinstance(item, dict) and str(item.get(text_key) or item.get("text") or "").strip():
            cleaned.append(
                {
                    "id": str(item.get("id") or f"{prefix}{idx}"),
                    text_key: str(item.get(text_key) or item.get("text")).strip(),
                    **(
                        {"hypothesis_ids": item.get("hypothesis_ids")}
                        if kind == "tasks" and item.get("hypothesis_ids")
                        else {}
                    ),
                }
            )
            continue
        raise InvestigationError(
            f"plan.{kind}[{idx - 1}] must be a string or an object with '{text_key}'. "
            f"Schema: {PLAN_SCHEMA[kind]}"
        )
    return cleaned


def save_plan(run_id: str, plan: dict[str, Any] | str, *, runs_dir: str | Path = "runs") -> dict[str, Any]:
    run_dir = run_dir_for(run_id, runs_dir)
    try:
        payload = json.loads(plan) if isinstance(plan, str) else dict(plan)
    except json.JSONDecodeError as exc:
        raise InvestigationError(f"plan_json is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise InvestigationError(f"plan must be a JSON object. Schema: {PLAN_SCHEMA}")
    hypotheses = _normalize_plan_items(payload.get("hypotheses"), kind="hypotheses")
    tasks = _normalize_plan_items(payload.get("tasks"), kind="tasks")
    cleaned = {
        "question": payload.get("question") or load_metadata(run_dir).get("question"),
        "hypotheses": hypotheses,
        "tasks": tasks,
        "notes": payload.get("notes") or "",
        "saved_at": utc_now(),
    }
    plans_dir = run_dir / "plans"
    plans_dir.mkdir(parents=True, exist_ok=True)
    version = len(list(plans_dir.glob("plan_v*.json"))) + 1
    cleaned["version"] = version
    write_json(plans_dir / f"plan_v{version:03d}.json", cleaned)
    write_json(run_dir / "plan.json", cleaned)
    meta = load_metadata(run_dir)
    meta["status"] = "planned"
    write_json(run_dir / "metadata.json", meta)
    return {"ok": True, "run_id": run_id, "hypothesis_count": len(hypotheses), "task_count": len(tasks)}


def _query_is_retired(item: dict[str, Any] | None) -> bool:
    return bool(item) and str(item.get("status") or "").lower() == "retired"


def _next_query_id(run_dir: Path, queries: list[dict[str, Any]], *, prefix: str) -> str:
    """Allocate the next id without reusing or overwriting an existing query id."""
    max_n = 0
    ids = [str(item.get("query_id") or item.get("id") or "") for item in queries]
    qdir = run_dir / "queries"
    if qdir.exists():
        ids.extend(path.stem for path in qdir.glob(f"{prefix}_*.json"))
    for qid in ids:
        if qid.startswith(prefix + "_"):
            suffix = qid.split("_", 1)[1]
            if suffix.isdigit():
                max_n = max(max_n, int(suffix))
    return f"{prefix}_{max_n + 1:03d}"


def _preview(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    # Small aggregates are returned in full so a 30- to 45-row daily series is usable.
    if len(rows) <= FULL_PREVIEW_MAX:
        return rows, False
    return rows[:PREVIEW_ROWS], True


def run_investigation_sql(
    run_id: str,
    sql: str,
    *,
    purpose: str = "",
    role: str = "analyst",
    runs_dir: str | Path = "runs",
    row_limit: int | None = None,
) -> dict[str, Any]:
    run_dir = run_dir_for(run_id, runs_dir)
    meta = load_metadata(run_dir)
    cfg = WorkbenchConfig.from_env()
    limit = min(row_limit or cfg.sql_row_limit, cfg.sql_row_limit)
    schema = load_schema_map(meta["schema_map_path"])
    con = connect(meta["db_path"], read_only=True)
    try:
        fanout = check_query_fanout(con, sql, schema)
        result = execute_readonly(
            con,
            sql,
            row_limit=limit,
            timeout_seconds=cfg.sql_timeout_seconds,
        )
    except (SqlGuardError, FanoutError) as exc:
        return {"ok": False, "error": str(exc), "fanout_rejected": isinstance(exc, FanoutError)}
    except Exception as exc:  # noqa: BLE001 — return DuckDB errors to the analyst
        return {"ok": False, "error": str(exc), "fanout_rejected": False}
    finally:
        con.close()

    index_name = "auditor_queries.json" if role == "auditor" else "queries.json"
    index_path = run_dir / index_name
    queries = _read_json(index_path) if index_path.exists() else []
    query_id = _next_query_id(run_dir, queries, prefix="a" if role == "auditor" else "q")
    record = {
        "id": query_id,
        "query_id": query_id,
        "role": role,
        "status": "active",
        "purpose": purpose,
        "sql": result.sql,
        "executed_sql": result.executed_sql,
        "columns": result.columns,
        "row_count": result.row_count,
        "truncated": result.truncated,
        "rows": result.rows,
        "fanout": fanout,
        "saved_at": utc_now(),
    }
    query_path = run_dir / "queries" / f"{query_id}.json"
    if query_path.exists():
        raise InvestigationError(f"refusing to overwrite existing query id {query_id}")
    write_json(query_path, record)
    queries.append(
        {
            "id": query_id,
            "query_id": query_id,
            "name": query_id,
            "role": role,
            "status": "active",
            "purpose": purpose,
            "sql": result.sql,
            "row_count": result.row_count,
            "truncated": result.truncated,
            "result": result.rows,
        }
    )
    write_json(index_path, queries)
    if role != "auditor":
        meta["query_count"] = len(queries)
        meta["status"] = "querying"
        write_json(run_dir / "metadata.json", meta)

    preview, preview_truncated = _preview(result.rows)
    return {
        "ok": True,
        "query_id": query_id,
        "purpose": purpose,
        "columns": result.columns,
        "row_count": result.row_count,
        "truncated": result.truncated,
        "preview": preview,
        "preview_truncated": preview_truncated,
        "fanout_checked": bool(fanout.get("checked")),
    }


def retire_query(
    run_id: str,
    query_id: str,
    *,
    reason: str,
    superseded_by: str | None = None,
    runs_dir: str | Path = "runs",
) -> dict[str, Any]:
    """Retire a saved analyst query without deleting it or reusing its id."""
    run_dir = run_dir_for(run_id, runs_dir)
    query_id = str(query_id or "").strip()
    reason = str(reason or "").strip()
    if not query_id:
        raise InvestigationError("query_id is required")
    if not reason:
        raise InvestigationError("retire reason is required")
    if query_id == "rule_sim" or query_id.startswith("simulate_"):
        raise InvestigationError("rule simulation records cannot be retired through this tool")
    index_path = run_dir / "queries.json"
    queries = _read_json(index_path) if index_path.exists() else []
    target = None
    for item in queries:
        if (item.get("query_id") or item.get("id")) == query_id:
            target = item
            break
    if target is None:
        raise InvestigationError(f"unknown query_id {query_id}")
    if _query_is_retired(target):
        return {
            "ok": True,
            "query_id": query_id,
            "status": "retired",
            "already_retired": True,
        }
    if superseded_by:
        replacement = next(
            (
                item
                for item in queries
                if (item.get("query_id") or item.get("id")) == superseded_by
            ),
            None,
        )
        if replacement is None:
            raise InvestigationError(f"superseded_by query_id {superseded_by} does not exist")
        if _query_is_retired(replacement):
            raise InvestigationError("superseded_by must name an active query")
        if superseded_by == query_id:
            raise InvestigationError("a query cannot supersede itself")
    target["status"] = "retired"
    target["retired_at"] = utc_now()
    target["retire_reason"] = reason
    if superseded_by:
        target["superseded_by"] = superseded_by
    write_json(index_path, queries)
    detail_path = run_dir / "queries" / f"{query_id}.json"
    if detail_path.exists():
        detail = _read_json(detail_path)
        detail["status"] = "retired"
        detail["retired_at"] = target["retired_at"]
        detail["retire_reason"] = reason
        if superseded_by:
            detail["superseded_by"] = superseded_by
        write_json(detail_path, detail)
    return {
        "ok": True,
        "query_id": query_id,
        "status": "retired",
        "superseded_by": superseded_by,
        "reason": reason,
    }


def retire_active_queries(
    run_id: str,
    *,
    reason: str,
    runs_dir: str | Path = "runs",
) -> list[str]:
    run_dir = run_dir_for(run_id, runs_dir)
    queries = _read_json(run_dir / "queries.json") if (run_dir / "queries.json").exists() else []
    retired: list[str] = []
    for item in queries:
        qid = str(item.get("query_id") or item.get("id") or "")
        if not qid.startswith("q_") or _query_is_retired(item):
            continue
        retire_query(run_id, qid, reason=reason, runs_dir=runs_dir)
        retired.append(qid)
    return retired


def get_query(
    run_id: str,
    query_id: str,
    *,
    runs_dir: str | Path = "runs",
    role: str = "analyst",
) -> dict[str, Any]:
    run_dir = run_dir_for(run_id, runs_dir)
    path = run_dir / "queries" / f"{query_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Unknown query_id {query_id} in {run_id}")
    record = _read_json(path)
    if role == "analyst" and record.get("role") == "auditor":
        raise InvestigationError("analyst tools cannot read auditor check queries")
    preview, preview_truncated = _preview(record.get("rows") or [])
    return {
        "query_id": record.get("query_id"),
        "purpose": record.get("purpose"),
        "sql": record.get("sql"),
        "columns": record.get("columns"),
        "row_count": record.get("row_count"),
        "truncated": record.get("truncated"),
        "preview": preview,
        "preview_truncated": preview_truncated,
    }


def _safe_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    text = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(1e-6, 1e-4 * max(abs(a), abs(b), 1.0))


def lookup_query_value(record: dict[str, Any], column: str, row: int = 0) -> Any:
    rows = record.get("rows")
    if rows is None:
        rows = record.get("result") or []
    if row < 0 or row >= len(rows):
        raise InvestigationError(f"row {row} is out of range for {record.get('query_id')}")
    payload = rows[row]
    if column not in payload:
        raise InvestigationError(
            f"column {column!r} not in query {record.get('query_id')} columns {list(payload)}"
        )
    return payload[column]


def values_match(claimed: Any, actual: Any) -> bool:
    left = _safe_float(claimed)
    right = _safe_float(actual)
    if left is not None and right is not None:
        if _close(left, right):
            return True
        # Allow 12.3% to match 0.123 stored as a fraction, or the reverse.
        if _close(left, right * 100.0) or _close(left * 100.0, right):
            return True
        return False
    return str(claimed) == str(actual)


def _query_index(run_dir: Path) -> dict[str, dict[str, Any]]:
    queries = _read_json(run_dir / "queries.json") if (run_dir / "queries.json").exists() else []
    by_id = {}
    for item in queries:
        qid = item.get("query_id") or item.get("id")
        detail_path = run_dir / "queries" / f"{qid}.json"
        by_id[qid] = _read_json(detail_path) if detail_path.exists() else item
    sim_path = run_dir / "rule_simulation.json"
    if sim_path.exists():
        sim = _read_json(sim_path)
        by_id[sim.get("query_id") or "rule_sim"] = sim
    return by_id


def _findings_shape_errors(findings: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    claims = findings.get("claims")
    if claims is not None and not isinstance(claims, list):
        errors.append(f"claims must be a list of objects. Schema: {FINDINGS_SCHEMA['claims']}")
    for idx, claim in enumerate(claims or []):
        if not isinstance(claim, dict):
            errors.append(
                f"claims[{idx}] must be an object with text and numbers, not {type(claim).__name__}. "
                f"Schema: {FINDINGS_SCHEMA['claims']}"
            )
            continue
        numbers = claim.get("numbers") or []
        if not isinstance(numbers, list):
            errors.append(f"claims[{idx}].numbers must be a list of objects")
            continue
        for n_idx, item in enumerate(numbers):
            if not isinstance(item, dict):
                errors.append(
                    f"claims[{idx}].numbers[{n_idx}] must be an object "
                    "{value, query_id, column, row}"
                )
    for idx, hyp in enumerate(findings.get("hypotheses") or []):
        if not isinstance(hyp, dict):
            errors.append(
                f"hypotheses[{idx}] must be an object {{id, status, statement, evidence_query_ids}}, "
                f"not {type(hyp).__name__}"
            )
    for field in ("alternative_explanations", "limitations"):
        value = findings.get(field)
        if value is None:
            continue
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            errors.append(f"{field} must be a list of strings")
    proposal = findings.get("proposed_rule")
    if proposal is not None and not isinstance(proposal, dict):
        errors.append("proposed_rule must be an object with conditions")
    return errors


def validate_findings_numbers(findings: dict[str, Any], queries: dict[str, dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    claims = findings.get("claims") or []
    if findings.get("outcome") not in VALID_OUTCOMES:
        errors.append(
            "outcome must be answered, cannot_answer, or premise_false"
        )
    if not str(findings.get("summary") or "").strip():
        errors.append("summary is required and must be a non-empty string")
    if not claims:
        errors.append("findings must include at least one claim")
    for hyp in findings.get("hypotheses") or []:
        for qid in hyp.get("evidence_query_ids") or []:
            if qid in queries and _query_is_retired(queries[qid]):
                errors.append(f"hypothesis {hyp.get('id')} cites retired query_id {qid}")
    for idx, claim in enumerate(claims):
        numbers = claim.get("numbers") or []
        if not numbers and findings.get("outcome") == "answered":
            errors.append(f"claim {idx} has no linked numbers")
        for n_idx, item in enumerate(numbers):
            qid = item.get("query_id")
            column = item.get("column")
            row = int(item.get("row") or 0)
            if not qid or qid not in queries:
                errors.append(f"claim {idx} number {n_idx} cites unknown query_id {qid}")
                continue
            if _query_is_retired(queries[qid]):
                errors.append(f"claim {idx} number {n_idx} cites retired query_id {qid}")
                continue
            if not column:
                errors.append(f"claim {idx} number {n_idx} is missing column")
                continue
            try:
                actual = lookup_query_value(queries[qid], column, row)
            except InvestigationError as exc:
                errors.append(str(exc))
                continue
            if "value" not in item:
                errors.append(f"claim {idx} number {n_idx} is missing value")
                continue
            if not values_match(item.get("value"), actual):
                errors.append(
                    f"claim {idx} number {n_idx} value {item.get('value')} "
                    f"does not match {qid}.{column}[{row}]={actual}"
                )
    return errors


def _inferred_cutoff(run_dir: Path) -> str | None:
    from fraud_workbench.lookahead import infer_discovery_cutoff

    return infer_discovery_cutoff(run_dir)


def _holdout_discovery_overlap(run_dir: Path, windows: dict[str, Any]) -> dict[str, Any]:
    from fraud_workbench.label_maturity import discovery_window_from_texts, windows_overlap

    texts = [load_metadata(run_dir).get("question") or ""]
    queries = _read_json(run_dir / "queries.json") if (run_dir / "queries.json").exists() else []
    for item in queries:
        if str(item.get("status") or "") == "retired":
            continue
        texts.append(str(item.get("sql") or ""))
        texts.append(str(item.get("purpose") or ""))
    discovery = discovery_window_from_texts(texts)
    holdout_start = str(windows.get("holdout_start") or "")
    holdout_end = str(windows.get("holdout_end") or "")
    overlap = bool(
        discovery
        and holdout_start
        and holdout_end
        and windows_overlap(discovery["start"], discovery["end"], holdout_start, holdout_end)
    )
    return {
        "overlap": overlap,
        "discovery_window": discovery,
        "holdout_start": holdout_start,
        "holdout_end": holdout_end,
        "note": (
            "The holdout window overlaps dates that appear in the investigation question or analyst SQL. "
            "Holdout metrics are not an independent discovery check."
            if overlap
            else "No date overlap was found between the holdout window and dates named in the investigation."
        ),
    }


def simulate_investigation_rule(
    run_id: str,
    conditions: list[dict[str, Any]] | str,
    *,
    runs_dir: str | Path = "runs",
    costs: RuleCostConfig | None = None,
    maturity_window_days: int | None = None,
    maturity_status: str | None = None,
) -> dict[str, Any]:
    run_dir = run_dir_for(run_id, runs_dir)
    meta = load_metadata(run_dir)
    params = meta.get("parameters") or {}
    parsed = json.loads(conditions) if isinstance(conditions, str) else list(conditions)
    result = simulate_rule_dataset(
        meta["db_path"],
        meta["schema_map_path"],
        parsed,
        costs=costs,
        maturity_window_days=maturity_window_days
        if maturity_window_days is not None
        else params.get("maturity_window_days"),
        maturity_status=maturity_status or params.get("maturity_status"),
        primary_label=params.get("primary_label"),
        goal=meta.get("goal") or meta.get("question"),
        forward_cutoff=params.get("forward_cutoff") or _inferred_cutoff(run_dir),
    )
    result["holdout_discovery_overlap"] = _holdout_discovery_overlap(run_dir, result.get("windows") or {})
    write_json(run_dir / "label_maturity.json", result.get("label_maturity") or {})
    query_id = "rule_sim"
    payload = {
        "query_id": query_id,
        "id": query_id,
        "role": "analyst",
        "purpose": "rule_simulation",
        "sql": result.get("predicate_sql"),
        "columns": ["precision", "recall", "fp", "fn", "flagged", "net_benefit"],
        "rows": [
            {
                "split": "train",
                **{k: (result.get("train") or {}).get(k) for k in ("precision", "recall", "fp", "fn", "tp", "flagged", "net_benefit")},
            },
            {
                "split": "holdout",
                **{k: (result.get("holdout") or {}).get(k) for k in ("precision", "recall", "fp", "fn", "tp", "flagged", "net_benefit")},
            },
        ],
        "row_count": 2,
        "result": result,
        "status": "needs_review",
        "approval_required": True,
    }
    write_json(run_dir / "rule_simulation.json", payload)
    # Flatten simulation metrics into queries.json so the auditor can trace them.
    queries = _read_json(run_dir / "queries.json")
    queries = [q for q in queries if (q.get("query_id") or q.get("id")) != query_id]
    queries.append(
        {
            "id": query_id,
            "query_id": query_id,
            "name": query_id,
            "role": "analyst",
            "purpose": "rule_simulation",
            "sql": result.get("predicate_sql"),
            "row_count": 2,
            "truncated": False,
            "result": payload["rows"],
            "simulation": {
                "conditions": result.get("conditions"),
                "windows": result.get("windows"),
                "train": result.get("train"),
                "holdout": result.get("holdout"),
                "status": "needs_review",
            },
        }
    )
    # Also persist the engine evidence queries so re-execution is possible.
    for item in result.get("evidence") or []:
        queries.append(
            {
                "id": item.get("name"),
                "query_id": item.get("name"),
                "name": item.get("name"),
                "role": "analyst",
                "purpose": "rule_simulation_evidence",
                "sql": item.get("sql"),
                "result": item.get("result"),
            }
        )
    write_json(run_dir / "queries.json", queries)
    compact = {
        "ok": True,
        "query_id": query_id,
        "status": "needs_review",
        "approval_required": True,
        "predicate_sql": result.get("predicate_sql"),
        "windows": result.get("windows"),
        "train": {
            k: (result.get("train") or {}).get(k)
            for k in ("precision", "recall", "fp", "fn", "flagged", "net_benefit")
        },
        "holdout": {
            k: (result.get("holdout") or {}).get(k)
            for k in ("precision", "recall", "fp", "fn", "flagged", "net_benefit")
        },
    }
    return compact


def _fmt(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return str(value)
    if abs(number - round(number)) < 1e-9:
        return str(int(round(number)))
    return f"{number:.6g}"


def build_investigation_report(
    *,
    question: str,
    plan: dict[str, Any] | None,
    findings: dict[str, Any],
    integrity: dict[str, Any] | None,
    scripted: bool,
    rule_simulation: dict[str, Any] | None = None,
    lookahead: dict[str, Any] | None = None,
) -> str:
    lines = [
        f"# Open investigation — {findings.get('outcome')}",
        "",
    ]
    if scripted:
        lines.extend([SCRIPTED_BANNER, ""])
    lines.extend(
        [
            f"- Question: {question}",
            f"- Outcome: **{findings.get('outcome')}**",
            f"- Integrity status: **{(integrity or {}).get('overall_status', 'unknown')}**",
            "",
            "## Summary",
            "",
            str(findings.get("summary") or "").strip() or "(no summary)",
            "",
        ]
    )
    if plan:
        lines.extend(["## Plan", ""])
        for hyp in plan.get("hypotheses") or []:
            if isinstance(hyp, dict):
                lines.append(f"- Hypothesis `{hyp.get('id')}`: {hyp.get('statement')}")
            else:
                lines.append(f"- Hypothesis: {hyp}")
        for task in plan.get("tasks") or []:
            if isinstance(task, dict):
                lines.append(f"- Task `{task.get('id')}`: {task.get('description')}")
            else:
                lines.append(f"- Task: {task}")
        lines.append("")

    flags = []
    for check in (integrity or {}).get("checks") or []:
        if check.get("name") == "timestamp_range_and_partial_period":
            flags = (check.get("details") or {}).get("flags") or []
    lines.extend(["## Partial-period flags", ""])
    if flags:
        for flag in flags:
            lines.append(f"- {flag}")
        lines.append("- Incomplete trailing periods were treated as partial, not as a full comparison window.")
    else:
        lines.append("- None recorded.")
    lines.append("")

    lines.extend(["## Claims", ""])
    for claim in findings.get("claims") or []:
        lines.append(f"### {claim.get('id') or 'claim'}")
        lines.append("")
        lines.append(str(claim.get("text") or ""))
        lines.append("")
        for item in claim.get("numbers") or []:
            lines.append(
                f"- {_fmt(item.get('value'))} from `{item.get('query_id')}`."
                f"{item.get('column')} row {int(item.get('row') or 0)}"
            )
        if claim.get("denominator") is not None:
            lines.append(f"- Denominator: {_fmt(claim.get('denominator'))}")
        if claim.get("sample_size") is not None:
            size = int(claim.get("sample_size") or 0)
            note = " (small sample)" if size < SMALL_SAMPLE else ""
            lines.append(f"- Sample size: {size}{note}")
        lines.append("")

    lines.extend(["## Hypotheses", ""])
    for hyp in findings.get("hypotheses") or []:
        evidence = ", ".join(hyp.get("evidence_query_ids") or []) or "none"
        lines.append(
            f"- `{hyp.get('id')}` {hyp.get('status')}: {hyp.get('statement') or ''} "
            f"(evidence: {evidence})"
        )
    lines.append("")

    lines.extend(["## Alternative explanations and limitations", ""])
    alts = findings.get("alternative_explanations") or []
    limits = findings.get("limitations") or []
    if not alts and not limits:
        lines.append("- Residual uncertainty remains; a human must review the findings.")
    for item in alts:
        lines.append(f"- Alternative: {item}")
    for item in limits:
        lines.append(f"- Limitation: {item}")
    lines.append("")

    proposal = findings.get("proposed_rule")
    lines.extend(["## Rule proposal", ""])
    if not proposal:
        lines.append("No rule was proposed.")
        lines.append("")
    else:
        lines.append(f"- Status: `{proposal.get('status') or 'needs_review'}`")
        lines.append(f"- Conditions: `{json.dumps(proposal.get('conditions') or [], default=str)}`")
        if rule_simulation:
            sim_head = (rule_simulation.get("result") or rule_simulation)
            forward_head = sim_head.get("forward_test") or {}
            if forward_head:
                lines.append(
                    "- Automatic `rule_sim` snapshot train/holdout metrics are not the forward test. "
                    "The forward test below uses as-of labels and a later window that was not used to choose the rule."
                )
            else:
                train = sim_head.get("train") or {}
                holdout = sim_head.get("holdout") or {}
                if train:
                    lines.append(
                        f"- Train precision {_fmt(train.get('precision'))}, recall {_fmt(train.get('recall'))}, "
                        f"flagged {_fmt(train.get('flagged'))}, FP {_fmt(train.get('fp'))}, "
                        f"FN {_fmt(train.get('fn'))}, net benefit {_fmt(train.get('net_benefit'))} "
                        f"from `rule_sim`"
                    )
                if holdout:
                    lines.append(
                        f"- Holdout precision {_fmt(holdout.get('precision'))}, recall {_fmt(holdout.get('recall'))}, "
                        f"flagged {_fmt(holdout.get('flagged'))}, FP {_fmt(holdout.get('fp'))}, "
                        f"FN {_fmt(holdout.get('fn'))}, net benefit {_fmt(holdout.get('net_benefit'))} "
                        f"from `rule_sim`"
                    )
        maturity = (rule_simulation or {}).get("result", {}).get("label_maturity") or (rule_simulation or {}).get("label_maturity") or {}
        if maturity:
            lines.append(
                f"- Label maturity status: `{maturity.get('maturity_status') or 'unknown'}`. "
                f"Method: `{maturity.get('method')}`. "
                f"Likely immature days: {', '.join(maturity.get('immature_days') or []) or 'none'}."
            )
            if not maturity.get("remainder_certified_mature"):
                lines.append(
                    "- Days outside the likely immature window are not certified mature."
                )
            for assumption in maturity.get("assumptions") or []:
                lines.append(f"- Maturity assumption: {assumption}")
            mature_holdout = (rule_simulation.get("result") or {}).get("mature_holdout") or {}
            forward_present = bool((rule_simulation.get("result") or {}).get("forward_test"))
            if mature_holdout and forward_present:
                lines.append(
                    f"- Snapshot mature-only holdout precision {_fmt(mature_holdout.get('precision'))}, "
                    f"recall {_fmt(mature_holdout.get('recall'))}, "
                    f"flagged {_fmt(mature_holdout.get('flagged'))}. "
                    "This snapshot mature-only holdout is not the forward test."
                )
            elif mature_holdout:
                lines.append(
                    f"- Mature-only holdout precision {_fmt(mature_holdout.get('precision'))}, "
                    f"recall {_fmt(mature_holdout.get('recall'))}, "
                    f"flagged {_fmt(mature_holdout.get('flagged'))}, "
                    f"FP {_fmt(mature_holdout.get('fp'))}, FN {_fmt(mature_holdout.get('fn'))}. "
                    "Raw reported holdout metrics above are unchanged."
                )
            for estimate in maturity.get("excess_volume_estimates") or []:
                lines.append(
                    f"- Assumption-labeled excess-volume estimate for "
                    f"{estimate.get('column')}={estimate.get('segment')}: "
                    f"excess volume {_fmt(estimate.get('excess_volume'))}, "
                    f"assumption likely fraud {_fmt(estimate.get('assumption_likely_fraud'))}. "
                    f"{estimate.get('assumption')}"
                )
            lines.append(
                "- No maturity-adjusted precision is estimated."
            )
        sim_result = (rule_simulation or {}).get("result") or rule_simulation or {}
        if sim_result.get("primary_label"):
            lines.append(
                f"- Primary label: `{sim_result.get('primary_label')}`. "
                f"Label method: `{sim_result.get('label_method') or 'inferred'}`."
            )
        comparison = sim_result.get("label_comparison") or {}
        for name, block in comparison.items():
            full = block.get("full") or {}
            lines.append(
                f"- Label `{name}` full-period precision {_fmt(full.get('precision'))}, "
                f"recall {_fmt(full.get('recall'))}, flagged {_fmt(full.get('flagged'))}, "
                f"TP {_fmt(full.get('tp'))}. This number uses `{name}` only."
            )
            added = block.get("added_value_full") or {}
            if added:
                lines.append(
                    f"- Added value for `{name}`: caught {_fmt(added.get('caught'))}, "
                    f"already denied {_fmt(added.get('already_denied'))}, "
                    f"already challenged {_fmt(added.get('already_challenged'))}, "
                    f"incremental TP {_fmt(added.get('incremental_tp'))}, "
                    f"incremental precision {_fmt(added.get('incremental_precision'))}."
                )
        lag = sim_result.get("measured_lag") or {}
        for name, measured in lag.items():
            if measured.get("lag_p90_days") is not None:
                lines.append(
                    f"- Measured {name} lag from `{measured.get('report_date_column')}`: "
                    f"p50 {_fmt(measured.get('lag_p50_days'))} days, "
                    f"p90 {_fmt(measured.get('lag_p90_days'))} days, "
                    f"n {_fmt(measured.get('n'))}."
                )
        forward = sim_result.get("forward_test") or {}
        if forward:
            plan = forward.get("plan") or {}
            lines.append(
                f"- Forward test: discovery through {plan.get('discovery_end')} with labels as of "
                f"{plan.get('discovery_labels_as_of')}; forward window {plan.get('forward_start')} to "
                f"{plan.get('forward_end')} with labels as of {plan.get('forward_labels_as_of')}. "
                "The forward window was not used to choose the rule."
            )
            for name, block in (forward.get("labels") or {}).items():
                later = block.get("forward") or {}
                lines.append(
                    f"- Forward `{name}` precision {_fmt(later.get('precision'))}, "
                    f"recall {_fmt(later.get('recall'))}, flagged {_fmt(later.get('flagged'))}, "
                    f"TP {_fmt(later.get('tp'))}. {block.get('maturity_statement') or ''}"
                )
                mature_forward = block.get("forward_mature") or {}
                if mature_forward:
                    lines.append(
                        f"- Mature forward `{name}` precision {_fmt(mature_forward.get('precision'))}, "
                        f"recall {_fmt(mature_forward.get('recall'))}, flagged {_fmt(mature_forward.get('flagged'))}, "
                        f"TP {_fmt(mature_forward.get('tp'))}."
                    )
        overlap = (rule_simulation or {}).get("result", {}).get("holdout_discovery_overlap") or {}
        forward_plan = ((rule_simulation or {}).get("result") or {}).get("forward_test") or {}
        if overlap.get("overlap") and not forward_plan:
            lines.append(
                "- Holdout overlap: the holdout window overlaps the period used to discover this rule. "
                + str(overlap.get("note") or "")
            )
        elif overlap.get("overlap") and forward_plan:
            lines.append(
                "- Snapshot holdout overlap: the automatic snapshot holdout overlaps dates named in the investigation. "
                "That snapshot holdout is not the forward test."
            )
        if proposal.get("leakage_risk"):
            lines.append(
                "- Leakage / circularity risk: the proposal uses a status or decision field. "
                "A human must review this before any approval."
            )
        lines.append("- No rule has been applied.")
        lines.append("")

    if lookahead and (lookahead.get("queries") or lookahead.get("cutoff")):
        lines.extend(["## Look-ahead disclosure", ""])
        lines.append(f"- Discovery cutoff: {lookahead.get('cutoff') or 'not identified'}.")
        lines.append(f"- {lookahead.get('note')}")
        for item in lookahead.get("queries") or []:
            lines.append(
                f"- `{item.get('query_id')}` touched data after the discovery cutoff before the rule was chosen."
            )
        lines.append("")

    lines.extend(["## Evidence links", ""])
    cited = []
    for claim in findings.get("claims") or []:
        for item in claim.get("numbers") or []:
            qid = item.get("query_id")
            if qid and qid not in cited:
                cited.append(qid)
    if not cited:
        lines.append("- No numeric evidence cited.")
    for qid in cited:
        lines.append(f"- `{qid}`")
    lines.extend(["", human_approval_checklist(), ""])
    return "\n".join(lines)


def save_findings(
    run_id: str,
    findings: dict[str, Any] | str,
    *,
    runs_dir: str | Path = "runs",
    strict: bool = True,
) -> dict[str, Any]:
    run_dir = run_dir_for(run_id, runs_dir)
    meta = load_metadata(run_dir)
    try:
        payload = json.loads(findings) if isinstance(findings, str) else dict(findings)
    except json.JSONDecodeError as exc:
        return {"ok": False, "errors": [f"findings_json is not valid JSON: {exc}"], "schema": FINDINGS_SCHEMA}
    if not isinstance(payload, dict):
        return {"ok": False, "errors": ["findings must be a JSON object"], "schema": FINDINGS_SCHEMA}
    shape_errors = _findings_shape_errors(payload)
    if shape_errors:
        return {"ok": False, "errors": shape_errors, "schema": FINDINGS_SCHEMA}
    queries = _query_index(run_dir)
    errors = validate_findings_numbers(payload, queries)
    if strict and errors:
        return {"ok": False, "errors": errors}

    proposal = payload.get("proposed_rule")
    rule_simulation = None
    if proposal and proposal.get("conditions") and not (run_dir / "rule_simulation.json").exists():
        simulate_investigation_rule(run_id, proposal["conditions"], runs_dir=runs_dir)
    if (run_dir / "rule_simulation.json").exists():
        rule_simulation = _read_json(run_dir / "rule_simulation.json")
    lookahead = None
    if proposal and proposal.get("conditions"):
        from fraud_workbench.lookahead import detect_lookahead, infer_discovery_cutoff, lookahead_limitation

        forward = ((rule_simulation or {}).get("result") or {}).get("forward_test") or {}
        cutoff_day = (forward.get("plan") or {}).get("cutoff") or infer_discovery_cutoff(run_dir)
        lookahead = detect_lookahead(
            run_dir,
            cutoff=cutoff_day,
            conditions=proposal.get("conditions") or [],
        )
        write_json(run_dir / "lookahead.json", lookahead)
        note = lookahead_limitation(lookahead)
        limits = list(payload.get("limitations") or [])
        if note and note not in limits:
            limits.append(note)
            payload["limitations"] = limits
    if rule_simulation:
        if proposal is None:
            payload["proposed_rule"] = {
                "conditions": (rule_simulation.get("result") or {}).get("conditions"),
                "status": "needs_review",
            }
        else:
            payload["proposed_rule"]["status"] = "needs_review"
            columns = {str(c.get("column")) for c in (proposal.get("conditions") or [])}
            if columns & {"status", "decision"}:
                payload["proposed_rule"]["leakage_risk"] = True

    payload["approval_required"] = True
    payload["saved_at"] = utc_now()
    if meta.get("scripted"):
        payload["scripted"] = True
        payload["scripted_label"] = SCRIPTED_BANNER
    write_json(run_dir / "findings.json", payload)

    plan = _read_json(run_dir / "plan.json") if (run_dir / "plan.json").exists() else None
    integrity = (
        _read_json(run_dir / "integrity_report.json")
        if (run_dir / "integrity_report.json").exists()
        else None
    )
    markdown = build_investigation_report(
        question=meta.get("question") or meta.get("goal") or "",
        plan=plan,
        findings=payload,
        integrity=integrity,
        scripted=bool(meta.get("scripted")),
        rule_simulation=rule_simulation,
        lookahead=lookahead,
    )
    write_text(run_dir / "report.md", markdown)
    write_text(run_dir / "executive_report.md", markdown)
    write_json(
        run_dir / "executive_report.json",
        {
            "question": meta.get("question"),
            "outcome": payload.get("outcome"),
            "summary": payload.get("summary"),
            "approval_required": True,
            "scripted": bool(meta.get("scripted")),
        },
    )
    meta["status"] = "findings_saved"
    meta["outcome"] = payload.get("outcome")
    write_json(run_dir / "metadata.json", meta)
    append_knowledge(
        {
            "ts": utc_now(),
            "run_id": run_id,
            "kind": KIND,
            "dataset": meta.get("dataset_name"),
            "decision": "needs_review",
            "payload": {
                "question": meta.get("question"),
                "outcome": payload.get("outcome"),
                "summary": payload.get("summary"),
                "scripted": bool(meta.get("scripted")),
            },
        },
        resolve_user_path(runs_dir),
    )
    return {
        "ok": True,
        "run_id": run_id,
        "outcome": payload.get("outcome"),
        "claim_count": len(payload.get("claims") or []),
        "approval_required": True,
        "report_path": str(run_dir / "report.md"),
        "number_errors": errors,
    }


def log_tool_event(
    run_id: str | None,
    tool: str,
    *,
    ok: bool,
    error: str | None = None,
    runs_dir: str | Path = "runs",
    caller: str | None = None,
) -> None:
    """Append a tool event. MCP cannot prove which agent made the call."""
    if not run_id:
        return
    try:
        run_dir = run_dir_for(run_id, runs_dir)
    except FileNotFoundError:
        return
    entry = {
        "ts": utc_now(),
        "tool": tool,
        "ok": ok,
        "error": error,
        "caller": caller or "unattributed",
        "caller_proof": (
            "The MCP server records the tool call, not the calling agent. "
            "A caller label is stored only when the client supplies one."
        ),
    }
    path = run_dir / "tool_events.jsonl"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, default=str) + "\n")


def investigation_status(run_id: str, *, runs_dir: str | Path = "runs") -> dict[str, Any]:
    run_dir = run_dir_for(run_id, runs_dir)
    meta = load_metadata(run_dir)
    queries = _read_json(run_dir / "queries.json") if (run_dir / "queries.json").exists() else []
    return {
        "run_id": run_id,
        "status": meta.get("status"),
        "question": meta.get("question"),
        "query_ids": [q.get("query_id") or q.get("id") for q in queries],
        "active_query_ids": [
            q.get("query_id") or q.get("id") for q in queries if not _query_is_retired(q)
        ],
        "retired_query_ids": [
            q.get("query_id") or q.get("id") for q in queries if _query_is_retired(q)
        ],
        "has_plan": (run_dir / "plan.json").exists(),
        "has_findings": (run_dir / "findings.json").exists(),
        "scripted": bool(meta.get("scripted")),
        "approval_required": True,
    }
