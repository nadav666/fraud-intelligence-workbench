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
    version="0.3.1",
)


def _cfg() -> WorkbenchConfig:
    return WorkbenchConfig.from_env()


def _json(payload: Any) -> str:
    return json.dumps(payload, indent=2, default=str)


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
) -> str:
    conditions = json.loads(conditions_json)
    result = simulate_rule_dataset(
        db_path,
        schema_map_path,
        conditions,
        costs=RuleCostConfig(fp_cost=fp_cost, loss_rate=loss_rate),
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


def serve() -> None:
    """Run the MCP server over stdio. Do not write logs to stdout."""
    os.chdir(project_root())
    mcp.run(transport="stdio")
