"""Local MCP server exposing deterministic, read-only workbench tools."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from fraud_workbench.config import WorkbenchConfig
from fraud_workbench.db import connect, list_user_tables
from fraud_workbench.paths import project_root, resolve_user_path
from fraud_workbench.profile import profile_dataset, profile_table
from fraud_workbench.sql_guard import SqlGuardError, execute_readonly
from fraud_workbench.rules import RuleCostConfig
from fraud_workbench.runs import list_past_runs, read_knowledge, record_decision
from fraud_workbench.auditor import audit_run
from fraud_workbench.harness import DEFAULT_GOAL, run_workflow
from fraud_workbench.workbench import (
    integrity_dataset,
    investigate_dataset,
    onboard_dataset,
    recommend_rules_dataset,
    simulate_rule_dataset,
)

mcp = MCPServer(
    name="fraud-workbench",
    title="AI Fraud Intelligence Workbench",
    description=(
        "Deterministic DuckDB tools for schema onboarding, integrity checks, "
        "investigation, rule proposals, independent audit, and read-only SQL. "
        "No write SQL is accepted from the model. Rule proposals always require "
        "human approval. The writer must never self-approve."
    ),
    version="0.4.0",
)


def _cfg() -> WorkbenchConfig:
    return WorkbenchConfig.from_env()


def _json(payload: Any) -> str:
    return json.dumps(payload, indent=2, default=str)


def _compact(payload: Any) -> str:
    return json.dumps(payload, separators=(",", ":"), default=str)


@mcp.tool(
    name="list_tables",
    description="List tables and views in a DuckDB warehouse.",
)
def list_tables(db_path: str | None = None) -> str:
    path = resolve_user_path(db_path) if db_path else _cfg().db_path
    con = connect(path, read_only=True)
    try:
        tables = list_user_tables(con)
        views = [
            r[0]
            for r in con.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'main' AND table_type = 'VIEW'
                ORDER BY table_name
                """
            ).fetchall()
        ]
        counts = {}
        for name in tables + views:
            counts[name] = int(con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
    finally:
        con.close()
    return _json(
        {"db_path": str(path), "tables": tables, "views": views, "row_counts": counts}
    )


@mcp.tool(
    name="describe_schema",
    description="Profile one table or the full warehouse, including candidate joins.",
)
def describe_schema(db_path: str | None = None, table: str | None = None) -> str:
    path = resolve_user_path(db_path) if db_path else _cfg().db_path
    con = connect(path, read_only=True)
    try:
        if table:
            payload = profile_table(con, table)
            data = {
                "table": payload.name,
                "row_count": payload.row_count,
                "candidate_primary_keys": payload.candidate_primary_keys,
                "columns": [c.__dict__ for c in payload.columns],
                "describe_sql": payload.describe_sql,
            }
        else:
            data = profile_dataset(con).to_dict()
    finally:
        con.close()
    return _json(data)


@mcp.tool(
    name="onboard_dataset",
    description=(
        "Load CSV/CSV.gz/Parquet/SQLite into DuckDB, profile tables, propose "
        "schema_map.yaml, and emit clarifying questions. Pass accept_proposal=true "
        "only after a human has reviewed the mapping, or supply an approved schema_map_path."
    ),
)
def onboard_dataset_tool(
    path: str,
    output_dir: str = "output/onboard",
    schema_map_path: str | None = None,
    accept_proposal: bool = False,
    dataset_name: str | None = None,
) -> str:
    result = onboard_dataset(
        path,
        output_dir,
        dataset_name=dataset_name,
        schema_map_path=schema_map_path,
        accept_proposal=accept_proposal,
    )
    return _json(result)


@mcp.tool(
    name="run_integrity_gate",
    description=(
        "Run the evidence-traceable integrity gate and write JSON + Markdown reports."
    ),
)
def run_integrity_gate_tool(
    db_path: str,
    schema_map_path: str,
    output_dir: str = "output/integrity",
) -> str:
    report = integrity_dataset(db_path, schema_map_path, output_dir)
    return _json(report)


@mcp.tool(
    name="run_readonly_sql",
    description=(
        "Execute a read-only SQL query. Only SELECT, WITH, DESCRIBE, SUMMARIZE, "
        "and SHOW are allowed. DDL/DML/COPY/ATTACH/INSTALL/LOAD and file reads are rejected. "
        "Row limits and timeouts are enforced."
    ),
)
def run_readonly_sql(
    sql: str,
    db_path: str | None = None,
    row_limit: int | None = None,
) -> str:
    cfg = _cfg()
    path = resolve_user_path(db_path) if db_path else cfg.db_path
    limit = min(row_limit or cfg.sql_row_limit, cfg.sql_row_limit)
    con = connect(path, read_only=True)
    try:
        result = execute_readonly(
            con,
            sql,
            row_limit=limit,
            timeout_seconds=cfg.sql_timeout_seconds,
        )
    except SqlGuardError as exc:
        return _json({"ok": False, "error": str(exc)})
    finally:
        con.close()
    return _json(
        {
            "ok": True,
            "sql": result.sql,
            "executed_sql": result.executed_sql,
            "columns": result.columns,
            "row_count": result.row_count,
            "truncated": result.truncated,
            "rows": result.rows,
        }
    )


@mcp.tool(
    name="run_investigation",
    description=(
        "Run two-baseline anomaly triage and segment attribution on an onboarded "
        "warehouse. Writes a reproducible runs/<run_id>/ directory."
    ),
)
def run_investigation_tool(
    db_path: str,
    schema_map_path: str,
    runs_dir: str = "runs",
    period: str = "day",
    z_threshold: float = 3.5,
) -> str:
    findings = investigate_dataset(
        db_path,
        schema_map_path,
        runs_dir=runs_dir,
        period=period,
        z_threshold=z_threshold,
    )
    return _json(
        {
            "run": findings["run"],
            "anomaly_count": len(findings["anomalies"]),
            "partial_periods": findings["partial_periods"],
            "anomalies": findings["anomalies"],
            "attributions": findings["attributions"],
        }
    )


@mcp.tool(
    name="recommend_rules",
    description=(
        "Search stepwise candidate rules with time-based holdout validation, "
        "same-volume score baseline comparison, and Net Benefit. Proposals require "
        "human approval and are never auto-applied."
    ),
)
def recommend_rules_tool(
    db_path: str,
    schema_map_path: str,
    runs_dir: str = "runs",
    fp_cost: float = 5.0,
    loss_rate: float = 1.0,
) -> str:
    findings = recommend_rules_dataset(
        db_path,
        schema_map_path,
        runs_dir=runs_dir,
        costs=RuleCostConfig(fp_cost=fp_cost, loss_rate=loss_rate),
    )
    return _json(
        {
            "run": findings["run"],
            "windows": findings["windows"],
            "proposals": findings["proposals"],
            "rejected": findings["rejected"],
            "approval_required": True,
        }
    )


@mcp.tool(
    name="simulate_rule",
    description=(
        "Simulate one candidate rule as JSON conditions. Returns train/holdout "
        "precision, recall, FP/FN, volume, score baseline, and Net Benefit."
    ),
)
def simulate_rule_tool(
    db_path: str,
    schema_map_path: str,
    conditions_json: str,
    fp_cost: float = 5.0,
    loss_rate: float = 1.0,
    maturity_window_days: int | None = None,
    maturity_status: str | None = None,
    primary_label: str | None = None,
    goal: str | None = None,
    forward_cutoff: str | None = None,
) -> str:
    conditions = json.loads(conditions_json)
    result = simulate_rule_dataset(
        db_path,
        schema_map_path,
        conditions,
        costs=RuleCostConfig(fp_cost=fp_cost, loss_rate=loss_rate),
        maturity_window_days=maturity_window_days,
        maturity_status=maturity_status,
        primary_label=primary_label,
        goal=goal,
        forward_cutoff=forward_cutoff,
    )
    return _json(result)


@mcp.tool(
    name="list_past_runs",
    description="List persisted runs and optionally the cross-run knowledge log.",
)
def list_past_runs_tool(
    runs_dir: str = "runs",
    dataset: str | None = None,
    include_knowledge: bool = True,
) -> str:
    payload: dict[str, Any] = {"runs": list_past_runs(runs_dir, dataset=dataset)}
    if include_knowledge:
        payload["knowledge"] = read_knowledge(runs_dir, dataset=dataset)
    return _json(payload)


@mcp.tool(
    name="record_decision",
    description=(
        "Record an analyst decision for a run or rule proposal: "
        "approved, rejected, or needs_review, with rationale."
    ),
)
def record_decision_tool(
    run_id: str,
    decision: str,
    rationale: str,
    item_id: str | None = None,
    runs_dir: str = "runs",
) -> str:
    return _json(
        record_decision(
            run_id=run_id,
            decision=decision,
            rationale=rationale,
            item_id=item_id,
            runs_dir=runs_dir,
        )
    )


@mcp.tool(
    name="audit_run",
    description=(
        "Independently audit a saved runs/<run_id>/ directory. The auditor sees "
        "only the goal, schema_map.yaml, DuckDB path, and saved artifacts — never "
        "the analyst conversation. Returns PASS/FAIL across seven quality gates."
    ),
)
def audit_run_tool(
    run_dir: str,
    goal: str | None = None,
    db_path: str | None = None,
    schema_map_path: str | None = None,
) -> str:
    report = audit_run(
        run_dir,
        goal=goal,
        schema_map_path=schema_map_path,
        db_path=db_path,
    )
    return _json(
        {
            "verdict": report["verdict"],
            "run_id": report["run_id"],
            "gates": report["gates"],
            "failed_assertions": report["failed_assertions"],
            "adversarial_challenges": report["adversarial_challenges"],
            "fix_instructions": report["fix_instructions"],
            "isolated_context": True,
        }
    )


@mcp.tool(
    name="run_audited_workflow",
    description=(
        "Run integrity, investigation, rule proposals, independent audit, and a "
        "bounded fix-and-retry loop. Emits an executive report that still requires "
        "human approval. Default max_retries is 2."
    ),
)
def run_audited_workflow_tool(
    db_path: str,
    schema_map_path: str,
    goal: str = DEFAULT_GOAL,
    runs_dir: str = "runs",
    max_retries: int = 2,
    fp_cost: float = 5.0,
    loss_rate: float = 1.0,
) -> str:
    result = run_workflow(
        db_path,
        schema_map_path,
        goal=goal,
        runs_dir=runs_dir,
        max_retries=max_retries,
        costs=RuleCostConfig(fp_cost=fp_cost, loss_rate=loss_rate),
    )
    return _json(
        {
            "run_id": result["run_id"],
            "run_dir": result["run_dir"],
            "verdict": result["verdict"],
            "attempts": result["attempts"],
            "approval_required": True,
            "executive_report_path": str(Path(result["run_dir"]) / "executive_report.md"),
        }
    )


@mcp.tool(
    name="start_open_investigation",
    description=(
        "Start a goal-driven investigation for one analyst question. Returns a "
        "run_id, integrity status, and a compact schema of tables, columns, and joins."
    ),
)
def start_open_investigation_tool(
    question: str,
    db_path: str,
    schema_map_path: str,
    runs_dir: str = "runs",
    maturity_window_days: int | None = None,
    maturity_status: str | None = None,
) -> str:
    from fraud_workbench.open_investigation import start_investigation

    return _compact(
        start_investigation(
            question,
            db_path,
            schema_map_path,
            runs_dir=runs_dir,
            mode="mcp",
            maturity_window_days=maturity_window_days,
            maturity_status=maturity_status,
        )
    )


@mcp.tool(
    name="investigation_schema",
    description=(
        "Compact schema for an open investigation: tables, columns, row counts, "
        "canonical mappings, and joins. Prefer this over describe_schema to save tokens."
    ),
)
def investigation_schema_tool(
    db_path: str | None = None,
    schema_map_path: str | None = None,
    run_id: str | None = None,
    runs_dir: str = "runs",
) -> str:
    from fraud_workbench.open_investigation import compact_schema, load_metadata, run_dir_for

    if run_id:
        meta = load_metadata(run_dir_for(run_id, runs_dir))
        db_path = db_path or meta["db_path"]
        schema_map_path = schema_map_path or meta["schema_map_path"]
    if not db_path or not schema_map_path:
        return _compact({"ok": False, "error": "db_path and schema_map_path or run_id are required"})
    return _compact(compact_schema(db_path, schema_map_path))


@mcp.tool(
    name="save_investigation_plan",
    description=(
        "Save a short investigation plan. Schema: hypotheses and tasks are non-empty lists. "
        "Each item may be a string or an object {id, statement} / {id, description}. "
        "Invalid items return a validation error immediately. Previous plan versions are kept."
    ),
)
def save_investigation_plan_tool(
    run_id: str,
    plan_json: str,
    runs_dir: str = "runs",
) -> str:
    from fraud_workbench.open_investigation import InvestigationError, save_plan

    try:
        return _compact(save_plan(run_id, plan_json, runs_dir=runs_dir))
    except (InvestigationError, json.JSONDecodeError, FileNotFoundError) as exc:
        return _compact({"ok": False, "error": str(exc)})


@mcp.tool(
    name="run_investigation_sql",
    description=(
        "Run persisted read-only SQL for an open investigation. Returns a query_id "
        "and a short preview. Rejects write SQL, timeouts, row-limit overflow, and JOIN fan-out. "
        "Query base tables, related tables, and fraud_events."
    ),
)
def run_investigation_sql_tool(
    run_id: str,
    sql: str,
    purpose: str = "",
    runs_dir: str = "runs",
) -> str:
    from fraud_workbench.open_investigation import log_tool_event, run_investigation_sql

    result = run_investigation_sql(run_id, sql, purpose=purpose, role="analyst", runs_dir=runs_dir)
    log_tool_event(
        run_id,
        "run_investigation_sql",
        ok=bool(result.get("ok")),
        error=None if result.get("ok") else str(result.get("error")),
        runs_dir=runs_dir,
    )
    return _compact(result)


@mcp.tool(
    name="retire_investigation_query",
    description=(
        "Retire a saved investigation query after a genuine audit failure. The query "
        "stays on record, its id is never reused, and later findings must not cite it. "
        "Run a replacement query after retiring the failed one."
    ),
)
def retire_investigation_query_tool(
    run_id: str,
    query_id: str,
    reason: str,
    superseded_by: str | None = None,
    runs_dir: str = "runs",
) -> str:
    from fraud_workbench.open_investigation import InvestigationError, retire_query

    try:
        return _compact(
            retire_query(
                run_id,
                query_id,
                reason=reason,
                superseded_by=superseded_by,
                runs_dir=runs_dir,
            )
        )
    except (InvestigationError, FileNotFoundError) as exc:
        return _compact({"ok": False, "error": str(exc)})


@mcp.tool(
    name="get_investigation_query",
    description="Fetch a compact preview of a saved investigation query by query_id.",
)
def get_investigation_query_tool(
    run_id: str,
    query_id: str,
    runs_dir: str = "runs",
) -> str:
    from fraud_workbench.open_investigation import get_query

    try:
        return _compact(get_query(run_id, query_id, runs_dir=runs_dir, role="analyst"))
    except (FileNotFoundError, ValueError) as exc:
        return _compact({"ok": False, "error": str(exc)})


@mcp.tool(
    name="simulate_investigation_rule",
    description=(
        "Evaluate a candidate rule with the existing holdout simulation and persist "
        "the metrics as query_id rule_sim. Status stays needs_review."
    ),
)
def simulate_investigation_rule_tool(
    run_id: str,
    conditions_json: str,
    runs_dir: str = "runs",
    maturity_window_days: int | None = None,
    maturity_status: str | None = None,
) -> str:
    from fraud_workbench.open_investigation import simulate_investigation_rule

    try:
        return _compact(
            simulate_investigation_rule(
                run_id,
                conditions_json,
                runs_dir=runs_dir,
                maturity_window_days=maturity_window_days,
                maturity_status=maturity_status,
            )
        )
    except Exception as exc:  # noqa: BLE001
        return _compact({"ok": False, "error": str(exc)})


@mcp.tool(
    name="save_investigation_findings",
    description=(
        "Save findings. Schema: outcome answered|cannot_answer|premise_false; "
        "claims[{id,text,sample_size,denominator,numbers[{value,query_id,column,row}]}]; "
        "hypotheses[{id,status,statement,evidence_query_ids}]; "
        "alternative_explanations and limitations are lists of strings. "
        "Invalid shapes return a validation error immediately. Every number cites a query_id."
    ),
)
def save_investigation_findings_tool(
    run_id: str,
    findings_json: str,
    runs_dir: str = "runs",
) -> str:
    from fraud_workbench.open_investigation import log_tool_event, save_findings

    try:
        result = save_findings(run_id, findings_json, runs_dir=runs_dir, strict=True)
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "error": str(exc)}
    log_tool_event(
        run_id,
        "save_investigation_findings",
        ok=bool(result.get("ok")),
        error=None if result.get("ok") else str(result.get("error") or result.get("errors")),
        runs_dir=runs_dir,
    )
    return _compact(result)


@mcp.tool(
    name="run_auditor_sql",
    description=(
        "Independent auditor check query. Isolated from the analyst conversation. "
        "Persists as a_00N and uses the same read-only, timeout, and fan-out guards."
    ),
)
def run_auditor_sql_tool(
    run_id: str,
    sql: str,
    purpose: str = "",
    runs_dir: str = "runs",
) -> str:
    from fraud_workbench.open_investigation import run_investigation_sql

    return _compact(
        run_investigation_sql(run_id, sql, purpose=purpose, role="auditor", runs_dir=runs_dir)
    )


@mcp.tool(
    name="record_auditor_conclusion",
    description=(
        "Persist the independent auditor model's own summary and concerns. "
        "A serious objection can block a deterministic PASS. It cannot override a deterministic FAIL. "
        "The server cannot prove which agent submitted the conclusion."
    ),
)
def record_auditor_conclusion_tool(
    run_id: str,
    summary: str,
    concerns_json: str = "[]",
    serious_objection: bool = False,
    runs_dir: str = "runs",
) -> str:
    from fraud_workbench.investigation_audit import record_auditor_conclusion
    from fraud_workbench.open_investigation import log_tool_event, run_dir_for

    try:
        concerns = json.loads(concerns_json) if concerns_json else []
        if not isinstance(concerns, list):
            raise ValueError("concerns_json must be a JSON list of strings")
        payload = record_auditor_conclusion(
            run_dir_for(run_id, runs_dir),
            summary=summary,
            concerns=[str(item) for item in concerns],
            serious_objection=serious_objection,
        )
        log_tool_event(run_id, "record_auditor_conclusion", ok=True, runs_dir=runs_dir)
        return _compact({"ok": True, **payload})
    except Exception as exc:  # noqa: BLE001
        log_tool_event(
            run_id,
            "record_auditor_conclusion",
            ok=False,
            error=str(exc),
            runs_dir=runs_dir,
        )
        return _compact({"ok": False, "error": str(exc)})


@mcp.tool(
    name="audit_open_investigation",
    description=(
        "Independently audit an open investigation. Re-executes saved queries, checks "
        "cited numbers, and applies the seven quality gates. Isolated context only."
    ),
)
def audit_open_investigation_tool(
    run_id: str,
    runs_dir: str = "runs",
    goal: str | None = None,
) -> str:
    from fraud_workbench.investigation_audit import audit_open_investigation
    from fraud_workbench.open_investigation import log_tool_event, run_dir_for

    report = audit_open_investigation(run_dir_for(run_id, runs_dir), goal=goal)
    log_tool_event(run_id, "audit_open_investigation", ok=True, runs_dir=runs_dir)
    return _compact(
        {
            "verdict": report["verdict"],
            "run_id": report["run_id"],
            "gates": [
                {"gate": g["gate"], "status": g["status"], "failed_assertions": g["failed_assertions"]}
                for g in report["gates"]
            ],
            "failed_assertions": report["failed_assertions"],
            "fix_instructions": report["fix_instructions"],
            "adversarial_challenges": report["adversarial_challenges"],
            "isolated_context": True,
            "scripted": report.get("scripted"),
        }
    )


@mcp.tool(
    name="run_open_investigation_loop",
    description=(
        "Headless investigation loop. Mock/offline mode is scripted and labeled "
        "SCRIPTED_OUTPUT. Live providers use separate analyst and auditor adapters "
        "with token, round, and cost caps. Final report still needs human approval."
    ),
)
def run_open_investigation_loop_tool(
    question: str,
    db_path: str,
    schema_map_path: str,
    runs_dir: str = "runs",
    max_retries: int = 2,
) -> str:
    from fraud_workbench.investigation_loop import run_open_investigation

    result = run_open_investigation(
        question,
        db_path,
        schema_map_path,
        runs_dir=runs_dir,
        max_retries=max_retries,
    )
    return _compact(
        {
            "run_id": result["run_id"],
            "run_dir": result["run_dir"],
            "verdict": result["verdict"],
            "outcome": result.get("outcome"),
            "attempts": [
                {"attempt": a["attempt"], "verdict": a["verdict"], "failed_assertions": a["failed_assertions"]}
                for a in result["attempts"]
            ],
            "approval_required": True,
            "scripted": result.get("scripted"),
            "scripted_label": result.get("scripted_label"),
        }
    )


def serve() -> None:
    """Run the MCP server over stdio. Do not write logs to stdout."""
    os.chdir(project_root())
    mcp.run(transport="stdio")
