"""Command-line interface for the fraud workbench."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from fraud_workbench.config import WorkbenchConfig
from fraud_workbench.db import connect
from fraud_workbench.paths import resolve_user_path
from fraud_workbench.dataset1_generate import write_dataset1
from fraud_workbench.generate import generate_b2b_payments
from fraud_workbench.rules import RuleCostConfig
from fraud_workbench.runs import list_past_runs, read_knowledge, record_decision
from fraud_workbench.sql_guard import SqlGuardError, execute_readonly
from fraud_workbench.auditor import audit_run
from fraud_workbench.harness import DEFAULT_GOAL, run_workflow
from fraud_workbench.workbench import (
    integrity_dataset,
    investigate_dataset,
    onboard_dataset,
    recommend_rules_dataset,
    simulate_rule_dataset,
)


def _configure_stdio() -> None:
    """Force UTF-8 console output so Windows cp1252 does not crash on reports."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8")
            except Exception:
                pass


def _print(payload: object) -> None:
    if isinstance(payload, str):
        print(payload)
    else:
        print(json.dumps(payload, indent=2, default=str))


def _add_rule_cost_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--fp-cost", type=float, default=5.0)
    parser.add_argument("--loss-rate", type=float, default=1.0)
    parser.add_argument("--min-support", type=int, default=20)
    parser.add_argument("--min-fraud-hits", type=int, default=3)
    parser.add_argument("--min-recall", type=float, default=0.05)


def _costs_from_args(args: argparse.Namespace) -> RuleCostConfig:
    return RuleCostConfig(
        fp_cost=args.fp_cost,
        loss_rate=args.loss_rate,
        min_support=args.min_support,
        min_fraud_hits=args.min_fraud_hits,
        min_recall=args.min_recall,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fraud-workbench",
        description="AI Fraud Intelligence Workbench — Phase 3 CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    onboard = sub.add_parser("onboard", help="Ingest, profile, and propose a schema map")
    onboard.add_argument("--path", required=True, help="File or directory to ingest")
    onboard.add_argument("--output", required=True, help="Output directory for artifacts")
    onboard.add_argument("--dataset-name", default=None)
    onboard.add_argument("--schema-map", default=None, help="Approved schema_map.yaml")
    onboard.add_argument(
        "--accept-proposal",
        action="store_true",
        help="Create the unified view from the automatic proposal (use after review)",
    )
    onboard.add_argument("--db", default=None, help="Optional DuckDB path")

    integrity = sub.add_parser("integrity", help="Run the integrity gate")
    integrity.add_argument("--db", required=True)
    integrity.add_argument("--schema-map", required=True)
    integrity.add_argument("--output", required=True)

    query = sub.add_parser("query", help="Run a guarded read-only SQL query")
    query.add_argument("--db", required=True)
    query.add_argument("--sql", required=True)
    query.add_argument("--limit", type=int, default=None)

    sub.add_parser("mcp-serve", help="Start the local MCP server over stdio")

    gen = sub.add_parser(
        "generate-dataset2",
        help="Write the deterministic multi-table B2B payments dataset",
    )
    gen.add_argument("--output", default="data/generated/b2b_payments")
    gen.add_argument("--seed", type=int, default=42)

    gen1 = sub.add_parser(
        "generate-dataset1",
        help="Write a seeded synthetic Dataset 1 extract. v1 matches the original June-October file.",
    )
    gen1.add_argument("--version", choices=["v1", "v2"], default="v2")
    gen1.add_argument("--output", default=None)
    gen1.add_argument("--seed", type=int, default=11)
    gen1.add_argument(
        "--evaluation-dir",
        default=None,
        help="Evaluation-only ground truth directory. Not used by investigation tools.",
    )

    investigate = sub.add_parser("investigate", help="Run anomaly triage and segment attribution")
    investigate.add_argument("--db", required=True)
    investigate.add_argument("--schema-map", required=True)
    investigate.add_argument("--runs-dir", default="runs")
    investigate.add_argument("--period", default="day", choices=["day", "week", "month"])
    investigate.add_argument("--recent-window", type=int, default=7)
    investigate.add_argument("--older-window", type=int, default=28)
    investigate.add_argument("--z-threshold", type=float, default=3.5)

    recommend = sub.add_parser("recommend-rules", help="Propose holdout-validated rules")
    recommend.add_argument("--db", required=True)
    recommend.add_argument("--schema-map", required=True)
    recommend.add_argument("--runs-dir", default="runs")
    _add_rule_cost_args(recommend)

    simulate = sub.add_parser("simulate-rule", help="Simulate one candidate rule")
    simulate.add_argument("--db", required=True)
    simulate.add_argument("--schema-map", required=True)
    simulate.add_argument(
        "--conditions",
        required=True,
        help='JSON list of conditions, e.g. [{"column":"score","op":"eq","value":"high"}]',
    )
    simulate.add_argument("--maturity-window-days", type=int, default=None)
    simulate.add_argument(
        "--maturity-status",
        choices=["unknown", "window", "complete"],
        default=None,
        help="Override the schema maturity assumption for this simulation",
    )
    simulate.add_argument("--primary-label", default=None, help="fraud_reported or chargeback")
    simulate.add_argument("--forward-cutoff", default=None, help="Discovery cutoff date YYYY-MM-DD")
    simulate.add_argument("--goal", default=None, help="Optional goal text used to choose the primary label")
    _add_rule_cost_args(simulate)

    runs = sub.add_parser("list-runs", help="List persisted investigation / rule runs")
    runs.add_argument("--runs-dir", default="runs")
    runs.add_argument("--dataset", default=None)

    knowledge = sub.add_parser("knowledge", help="Read the cross-run knowledge log")
    knowledge.add_argument("--runs-dir", default="runs")
    knowledge.add_argument("--dataset", default=None)
    knowledge.add_argument("--kind", default=None)

    decision = sub.add_parser("record-decision", help="Record an analyst decision")
    decision.add_argument("--run-id", required=True)
    decision.add_argument("--decision", required=True, choices=["approved", "rejected", "needs_review"])
    decision.add_argument("--rationale", required=True)
    decision.add_argument("--item-id", default=None)
    decision.add_argument("--runs-dir", default="runs")

    audit = sub.add_parser("audit", help="Run the independent auditor on a saved run")
    audit.add_argument("--run-dir", required=True)
    audit.add_argument("--goal", default=None)
    audit.add_argument("--db", default=None)
    audit.add_argument("--schema-map", default=None)

    open_inv = sub.add_parser(
        "investigate-question",
        help="Goal-driven open investigation with independent audit and bounded retry",
    )
    open_inv.add_argument("--question", required=True)
    open_inv.add_argument("--db", required=True)
    open_inv.add_argument("--schema-map", required=True)
    open_inv.add_argument("--runs-dir", default="runs")
    open_inv.add_argument("--max-retries", type=int, default=2)
    open_inv.add_argument(
        "--scripted",
        action="store_true",
        help="Force offline scripted analyst/auditor even if a live provider is configured",
    )
    open_inv.add_argument("--maturity-window-days", type=int, default=None)
    open_inv.add_argument(
        "--maturity-status",
        choices=["unknown", "window", "complete"],
        default=None,
        help="Override the schema maturity assumption for this investigation",
    )

    workflow = sub.add_parser(
        "run-workflow",
        help="Integrity, investigation, rules, independent audit, and bounded retry",
    )
    workflow.add_argument("--db", required=True)
    workflow.add_argument("--schema-map", required=True)
    workflow.add_argument("--goal", default=DEFAULT_GOAL)
    workflow.add_argument("--runs-dir", default="runs")
    workflow.add_argument("--max-retries", type=int, default=2)
    workflow.add_argument("--period", default="day", choices=["day", "week", "month"])
    workflow.add_argument("--z-threshold", type=float, default=3.5)
    _add_rule_cost_args(workflow)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = WorkbenchConfig.from_env()

    if args.command == "onboard":
        result = onboard_dataset(
            args.path,
            args.output,
            dataset_name=args.dataset_name,
            schema_map_path=args.schema_map,
            accept_proposal=args.accept_proposal,
            db_path=args.db,
        )
        _print(
            {
                "dataset_name": result["dataset_name"],
                "db_path": result["db_path"],
                "tables": result["tables"],
                "schema_map_path": result["schema_map_path"],
                "view_created": result["view_created"],
                "questions": result["questions"],
            }
        )
        return 0

    if args.command == "integrity":
        report = integrity_dataset(args.db, args.schema_map, args.output)
        _print(
            {
                "overall_status": report["overall_status"],
                "checks": [
                    {"name": c["name"], "status": c["status"], "summary": c["summary"]}
                    for c in report["checks"]
                ],
                "artifacts": report["artifacts"],
            }
        )
        return 0 if report["overall_status"] != "FAIL" else 2

    if args.command == "query":
        con = connect(resolve_user_path(args.db), read_only=True)
        try:
            result = execute_readonly(
                con,
                args.sql,
                row_limit=args.limit or cfg.sql_row_limit,
                timeout_seconds=cfg.sql_timeout_seconds,
            )
        except SqlGuardError as exc:
            print(f"SQL rejected: {exc}", file=sys.stderr)
            return 1
        finally:
            con.close()
        _print(
            {
                "columns": result.columns,
                "row_count": result.row_count,
                "truncated": result.truncated,
                "rows": result.rows,
            }
        )
        return 0

    if args.command == "mcp-serve":
        from fraud_workbench.mcp_server import serve

        serve()
        return 0

    if args.command == "generate-dataset2":
        written = generate_b2b_payments(args.output, seed=args.seed)
        _print({"written": written})
        return 0

    if args.command == "generate-dataset1":
        output = args.output or (
            "data/external/transactions.csv.gz"
            if args.version == "v1"
            else "data/external/transactions_v2.csv.gz"
        )
        evaluation = args.evaluation_dir or f"data/evaluation/dataset1_{args.version}"
        _print(write_dataset1(output, version=args.version, seed=args.seed, evaluation_dir=evaluation))
        return 0

    if args.command == "investigate":
        findings = investigate_dataset(
            args.db,
            args.schema_map,
            runs_dir=args.runs_dir,
            period=args.period,
            recent_window=args.recent_window,
            older_window=args.older_window,
            z_threshold=args.z_threshold,
        )
        _print(
            {
                "run_id": findings["run"]["run_id"],
                "anomaly_count": len(findings["anomalies"]),
                "partial_periods": findings["partial_periods"],
                "anomalies": [
                    {"period": a["period"], "flags": a["flags"]} for a in findings["anomalies"]
                ],
                "run_dir": findings["run"]["run_dir"],
            }
        )
        return 0

    if args.command == "recommend-rules":
        findings = recommend_rules_dataset(
            args.db,
            args.schema_map,
            runs_dir=args.runs_dir,
            costs=_costs_from_args(args),
        )
        _print(
            {
                "run_id": findings["run"]["run_id"],
                "proposal_count": len(findings["proposals"]),
                "rejected_count": len(findings["rejected"]),
                "windows": findings["windows"],
                "proposals": [
                    {
                        "rule_id": p["rule_id"],
                        "status": p["status"],
                        "conditions": p["conditions"],
                        "holdout_precision": p["holdout"]["precision"],
                        "holdout_net_benefit": p["holdout"]["net_benefit"],
                    }
                    for p in findings["proposals"]
                ],
                "run_dir": findings["run"]["run_dir"],
            }
        )
        return 0

    if args.command == "simulate-rule":
        conditions = json.loads(args.conditions)
        result = simulate_rule_dataset(
            args.db,
            args.schema_map,
            conditions,
            costs=_costs_from_args(args),
            maturity_window_days=args.maturity_window_days,
            maturity_status=args.maturity_status,
            primary_label=args.primary_label,
            goal=args.goal,
            forward_cutoff=args.forward_cutoff,
        )
        _print(result)
        return 0

    if args.command == "list-runs":
        _print(list_past_runs(args.runs_dir, dataset=args.dataset))
        return 0

    if args.command == "knowledge":
        _print(read_knowledge(args.runs_dir, dataset=args.dataset, kind=args.kind))
        return 0

    if args.command == "record-decision":
        _print(
            record_decision(
                run_id=args.run_id,
                decision=args.decision,
                rationale=args.rationale,
                item_id=args.item_id,
                runs_dir=args.runs_dir,
            )
        )
        return 0

    if args.command == "audit":
        report = audit_run(
            args.run_dir,
            goal=args.goal,
            schema_map_path=args.schema_map,
            db_path=args.db,
        )
        _print(
            {
                "verdict": report["verdict"],
                "run_id": report["run_id"],
                "gates": [
                    {"gate": g["gate"], "status": g["status"], "failed_assertions": g["failed_assertions"]}
                    for g in report["gates"]
                ],
                "fix_instructions": report["fix_instructions"],
                "audit_report": str(resolve_user_path(args.run_dir) / "audit_report.json"),
            }
        )
        return 0 if report["verdict"] == "PASS" else 2

    if args.command == "investigate-question":
        from fraud_workbench.investigation_loop import run_open_investigation

        result = run_open_investigation(
            args.question,
            args.db,
            args.schema_map,
            runs_dir=args.runs_dir,
            max_retries=args.max_retries,
            scripted=True if args.scripted else None,
            maturity_window_days=args.maturity_window_days,
            maturity_status=args.maturity_status,
        )
        _print(
            {
                "run_id": result["run_id"],
                "run_dir": result["run_dir"],
                "verdict": result["verdict"],
                "outcome": result.get("outcome"),
                "attempts": result["attempts"],
                "approval_required": True,
                "scripted": result.get("scripted"),
                "scripted_label": result.get("scripted_label"),
                "report": str(Path(result["run_dir"]) / "report.md"),
            }
        )
        return 0 if result["verdict"] == "PASS" else 2

    if args.command == "run-workflow":
        result = run_workflow(
            args.db,
            args.schema_map,
            goal=args.goal,
            runs_dir=args.runs_dir,
            max_retries=args.max_retries,
            period=args.period,
            z_threshold=args.z_threshold,
            costs=_costs_from_args(args),
        )
        _print(
            {
                "run_id": result["run_id"],
                "run_dir": result["run_dir"],
                "verdict": result["verdict"],
                "attempts": result["attempts"],
                "approval_required": True,
                "executive_report": str(Path(result["run_dir"]) / "executive_report.md"),
            }
        )
        return 0 if result["verdict"] == "PASS" else 2

    parser.error(f"Unknown command {args.command}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
