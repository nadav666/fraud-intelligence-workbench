"""High-level onboarding and integrity workflows."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fraud_workbench.db import connect
from fraud_workbench.ingest import ingest_path
from fraud_workbench.paths import resolve_user_path
from fraud_workbench.integrity import run_integrity_gate, write_integrity_report
from fraud_workbench.profile import profile_dataset
from fraud_workbench.reports import questions_markdown, write_json, write_text
from fraud_workbench.schema_map import (
    SchemaMap,
    dump_schema_map,
    load_schema_map,
    propose_schema_map,
    schema_map_to_dict,
)
from fraud_workbench.investigate import investigation_markdown, run_investigation
from fraud_workbench.rules import (
    RuleCostConfig,
    recommend_rules,
    rules_markdown,
    simulate_rule,
)
from fraud_workbench.runs import write_run
from fraud_workbench.views import create_unified_view


def onboard_dataset(
    source: str | Path,
    output_dir: str | Path,
    *,
    dataset_name: str | None = None,
    schema_map_path: str | Path | None = None,
    accept_proposal: bool = False,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Ingest, profile, propose or load a schema map, and optionally create the view."""
    source_path = resolve_user_path(source)
    out = resolve_user_path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    warehouse = resolve_user_path(db_path) if db_path else out / "warehouse.duckdb"
    name = dataset_name or source_path.stem.replace(".csv", "")

    ingest = ingest_path(source_path, warehouse, replace=True)
    con = connect(warehouse)
    try:
        profile = profile_dataset(con)
        write_json(out / "profile.json", profile.to_dict())

        if schema_map_path:
            schema = load_schema_map(resolve_user_path(schema_map_path))
        else:
            schema = propose_schema_map(profile, dataset_name=name)
            dump_schema_map(schema, out / "schema_map.proposed.yaml")

        write_json(out / "questions.json", [q.model_dump() for q in schema.questions])
        write_text(
            out / "questions.md",
            questions_markdown([q.model_dump() for q in schema.questions]),
        )

        view_sql = None
        approved_path = out / "schema_map.yaml"
        if schema_map_path or accept_proposal:
            schema.approved = True
            from fraud_workbench.label_maturity import parse_maturity_answer

            for question in schema.questions:
                if question.id == "q_label_maturity" and question.answer:
                    parsed = parse_maturity_answer(question.answer)
                    if parsed:
                        schema.label_maturity = parsed
            dump_schema_map(schema, approved_path)
            view_sql = create_unified_view(con, schema)
            write_text(out / "unified_view.sql", view_sql)
        else:
            dump_schema_map(schema, approved_path)

        con.execute("CHECKPOINT")
    finally:
        con.close()

    return {
        "dataset_name": name,
        "source": str(source_path),
        "output_dir": str(out),
        "db_path": str(warehouse),
        "tables": [
            {
                "name": t.name,
                "source_path": t.source_path,
                "source_format": t.source_format,
                "row_count": t.row_count,
            }
            for t in ingest.tables
        ],
        "schema_map": schema_map_to_dict(schema),
        "schema_map_path": str(out / "schema_map.yaml"),
        "proposed_schema_map_path": str(out / "schema_map.proposed.yaml")
        if not schema_map_path
        else None,
        "view_created": bool(view_sql),
        "view_sql": view_sql,
        "questions": [q.model_dump() for q in schema.questions],
    }


def integrity_dataset(
    db_path: str | Path,
    schema_map_path: str | Path,
    output_dir: str | Path,
) -> dict[str, Any]:
    schema = load_schema_map(resolve_user_path(schema_map_path))
    con = connect(resolve_user_path(db_path))
    try:
        # Recreate the view from the approved map so integrity always matches YAML.
        create_unified_view(con, schema)
        report = run_integrity_gate(con, schema)
    finally:
        con.close()
    paths = write_integrity_report(report, resolve_user_path(output_dir))
    payload = report.to_dict()
    payload["artifacts"] = paths
    return payload


def apply_schema_map(
    db_path: str | Path, schema_map_path: str | Path, output_dir: str | Path | None = None
) -> SchemaMap:
    schema = load_schema_map(resolve_user_path(schema_map_path))
    schema.approved = True
    con = connect(resolve_user_path(db_path))
    try:
        sql = create_unified_view(con, schema)
        con.execute("CHECKPOINT")
    finally:
        con.close()
    if output_dir:
        out = resolve_user_path(output_dir)
        dump_schema_map(schema, out / "schema_map.yaml")
        write_text(out / "unified_view.sql", sql)
    return schema


def investigate_dataset(
    db_path: str | Path,
    schema_map_path: str | Path,
    *,
    runs_dir: str | Path = "runs",
    period: str = "day",
    recent_window: int = 7,
    older_window: int = 28,
    z_threshold: float = 3.5,
) -> dict[str, Any]:
    db_path = resolve_user_path(db_path)
    schema_map_path = resolve_user_path(schema_map_path)
    schema = load_schema_map(schema_map_path)
    con = connect(db_path)
    try:
        findings = run_investigation(
            con,
            schema,
            period=period,
            recent_window=recent_window,
            older_window=older_window,
            z_threshold=z_threshold,
        )
    finally:
        con.close()
    markdown = investigation_markdown(findings)
    run = write_run(
        kind="investigate",
        dataset_name=schema.dataset_name,
        schema_map_path=schema_map_path,
        findings=findings,
        markdown=markdown,
        runs_dir=runs_dir,
        extra_metadata={
            "db_path": str(db_path),
            "parameters": findings.get("parameters") or {},
            "query_count": len(findings.get("evidence") or []),
        },
    )
    findings["run"] = run
    findings["report_markdown"] = markdown
    return findings


def recommend_rules_dataset(
    db_path: str | Path,
    schema_map_path: str | Path,
    *,
    runs_dir: str | Path = "runs",
    costs: RuleCostConfig | None = None,
) -> dict[str, Any]:
    db_path = resolve_user_path(db_path)
    schema_map_path = resolve_user_path(schema_map_path)
    schema = load_schema_map(schema_map_path)
    con = connect(db_path)
    try:
        findings = recommend_rules(con, schema, costs=costs)
    finally:
        con.close()
    markdown = rules_markdown(findings)
    run = write_run(
        kind="recommend-rules",
        dataset_name=schema.dataset_name,
        schema_map_path=schema_map_path,
        findings=findings,
        markdown=markdown,
        runs_dir=runs_dir,
        extra_metadata={
            "db_path": str(db_path),
            "parameters": findings.get("cost_config") or {},
            "query_count": len(findings.get("evidence") or []),
        },
    )
    findings["run"] = run
    findings["report_markdown"] = markdown
    return findings


def simulate_rule_dataset(
    db_path: str | Path,
    schema_map_path: str | Path,
    conditions: list[dict[str, Any]],
    *,
    costs: RuleCostConfig | None = None,
    maturity_window_days: int | None = None,
    maturity_status: str | None = None,
    primary_label: str | None = None,
    goal: str | None = None,
    forward_cutoff: str | None = None,
) -> dict[str, Any]:
    schema = load_schema_map(resolve_user_path(schema_map_path))
    con = connect(resolve_user_path(db_path))
    try:
        return simulate_rule(
            con,
            schema,
            conditions,
            costs=costs,
            maturity_window_days=maturity_window_days,
            maturity_status=maturity_status,
            primary_label=primary_label,
            goal=goal,
            forward_cutoff=forward_cutoff,
        )
    finally:
        con.close()
