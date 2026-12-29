"""Bounded fix-and-retry harness for an audited investigation workflow."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from fraud_workbench.auditor import adversarial_challenges, audit_run, leakage_proposals
from fraud_workbench.llm.adapter import LLMCapError, get_analyst_adapter, get_auditor_adapter
from fraud_workbench.reports import human_approval_checklist, write_json, write_text
from fraud_workbench.paths import resolve_user_path
from fraud_workbench.rules import RuleCostConfig
from fraud_workbench.runs import new_run_id, schema_map_hash, utc_now
from fraud_workbench.schema_map import load_schema_map
from fraud_workbench.workbench import (
    integrity_dataset,
    investigate_dataset,
    recommend_rules_dataset,
)

DEFAULT_GOAL = (
    "Investigate fraud anomalies, propose holdout-validated rules, and produce an "
    "executive decision report that a human must approve before any rule is applied."
)


def _copy_run_artifacts(src: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("metadata.json", "findings.json", "queries.json", "report.md"):
        path = src / name
        if path.exists():
            shutil.copy2(path, dest / name)


def _combine_queries(*groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    combined: list[dict[str, Any]] = []
    seen: set[str] = set()
    for group in groups:
        for item in group or []:
            key = f"{item.get('name')}|{item.get('sql')}"
            if key in seen:
                continue
            seen.add(key)
            combined.append(item)
    return combined


def build_executive_report(findings: dict[str, Any]) -> str:
    """Deterministic executive report whose numbers all come from findings."""
    integrity = findings.get("integrity") or {}
    investigation = findings.get("investigation") or {}
    rules = findings.get("rules") or {}
    challenges = findings.get("adversarial_challenges") or []
    lines = [
        f"# Executive Decision Report — {findings.get('dataset_name')}",
        "",
        f"- Goal: {findings.get('goal')}",
        f"- Dataset: `{findings.get('dataset_name')}`",
        f"- Schema map hash: `{findings.get('schema_map_hash')}`",
        f"- Integrity status: **{integrity.get('overall_status')}**",
        f"- Anomalies flagged: **{len(investigation.get('anomalies') or [])}**",
        f"- Rule proposals awaiting review: **{len(rules.get('proposals') or [])}**",
        "",
        "## Integrity",
        "",
    ]
    for check in integrity.get("checks") or []:
        lines.append(f"- `{check.get('name')}`: {check.get('status')} — {check.get('summary')}")
    lines.extend(["", "## Partial-period flags", ""])
    flags = (investigation.get("partial_periods") or {}).get("flags") or []
    if flags:
        for flag in flags:
            lines.append(f"- {flag}")
        excluded = (investigation.get("partial_periods") or {}).get("exclude_from_scoring") or []
        if excluded:
            lines.append(f"- Excluded from anomaly scoring: {', '.join(excluded)}")
    else:
        lines.append("- None. Trailing periods look complete.")

    lines.extend(["", "## Investigation findings", ""])
    anomalies = investigation.get("anomalies") or []
    preview_limit = int((findings.get("report_meta") or {}).get("evidence_preview_limit") or 12)
    if not anomalies:
        lines.append("No period exceeded the two-baseline MAD z-score threshold.")
    ranked = sorted(
        anomalies,
        key=lambda row: max((abs(float(f.get("z") or 0)) for f in row.get("flags") or []), default=0.0),
        reverse=True,
    )
    shown = ranked[:preview_limit]
    if len(anomalies) > preview_limit:
        lines.append(
            f"Showing the {preview_limit} highest-z anomalies of {len(anomalies)}. "
            "The full anomaly list is in `findings.json`."
        )
        lines.append("")
    for anomaly in shown:
        lines.append(f"### {anomaly.get('period')}")
        lines.append("")
        for flag in anomaly.get("flags") or []:
            lines.append(
                f"- {flag['kind']} on `{flag['metric']}` vs {flag['baseline']} baseline: "
                f"value={flag['value']:.4g}, median={flag['baseline_median']:.4g}, z={flag['z']:.2f}"
            )
        lines.append("")

    lines.extend(["## Segment attribution", ""])
    for attr in (investigation.get("attributions") or [])[:8]:
        lines.append(
            f"- Period {attr.get('period')}: {attr.get('overall_pattern')} "
            f"(vs {attr.get('baseline_kind') or 'recent'} baseline)"
        )
        for dim in (attr.get("dimensions") or [])[:3]:
            lines.append(
                f"  - `{dim.get('dimension')}`: {dim.get('pattern')} "
                f"(top-3 excess fraud share {float(dim.get('top3_excess_fraud_share') or 0):.0%})"
            )

    lines.extend(["", "## Rule proposals awaiting human approval", ""])
    windows = rules.get("windows") or {}
    if windows:
        lines.append(
            f"- Train: {windows.get('train_start')} → {windows.get('train_end')}"
        )
        lines.append(
            f"- Holdout: {windows.get('holdout_start')} → {windows.get('holdout_end')}"
        )
        costs = rules.get("cost_config") or {}
        lines.append(f"- FP cost: {costs.get('fp_cost')}")
        lines.append(f"- Loss rate: {costs.get('loss_rate')}")
        lines.append("")
    proposals = rules.get("proposals") or []
    if not proposals:
        lines.append("No rule survived support, coverage, positive train Net Benefit, and holdout checks.")
        lines.append("")
        rejected = rules.get("rejected") or []
        economics = [p for p in rejected if p.get("status") == "rejected_economics" or (
            not p.get("overfit") and float((p.get("train") or {}).get("net_benefit") or 0) <= 0
        )]
        if economics:
            lines.append("Rejected for non-positive train Net Benefit:")
            for proposal in economics[:preview_limit]:
                train = proposal.get("train") or {}
                holdout = proposal.get("holdout") or {}
                lines.append(
                    f"- {proposal.get('rule_id')}: train NB ${float(train.get('net_benefit') or 0):.2f}, "
                    f"holdout NB ${float(holdout.get('net_benefit') or 0):.2f} "
                    f"(`{proposal.get('predicate_sql')}`)"
                )
            lines.append("")
    for proposal in proposals:
        train = proposal.get("train") or {}
        holdout = proposal.get("holdout") or {}
        lines.append(f"### {proposal.get('rule_id')} — {proposal.get('status')}")
        lines.append("")
        lines.append(f"- Predicate: `{proposal.get('predicate_sql')}`")
        lines.append(
            f"- Train precision {float(train.get('precision') or 0):.3f}, "
            f"recall {float(train.get('recall') or 0):.3f}, "
            f"flagged {train.get('flagged')}, FP {train.get('fp')}, FN {train.get('fn')}, "
            f"net benefit ${float(train.get('net_benefit') or 0):.2f}"
        )
        lines.append(
            f"- Holdout precision {float(holdout.get('precision') or 0):.3f}, "
            f"recall {float(holdout.get('recall') or 0):.3f}, "
            f"flagged {holdout.get('flagged')}, FP {holdout.get('fp')}, FN {holdout.get('fn')}, "
            f"net benefit ${float(holdout.get('net_benefit') or 0):.2f}"
        )
        if proposal.get("score_baseline_holdout"):
            base = proposal["score_baseline_holdout"]
            lines.append(
                f"- Same-volume score baseline holdout precision {float(base.get('precision') or 0):.3f}, "
                f"net benefit ${float(base.get('net_benefit') or 0):.2f}"
            )
        lines.append("")

    lines.extend(["## Adversarial caveats and limitations", ""])
    if not challenges:
        lines.append("- Residual uncertainty remains; a human must review the findings.")
    for challenge in challenges:
        lines.append(f"- **{challenge.get('id')}**: {challenge.get('summary')}")
        evidence = challenge.get("evidence") or []
        if challenge.get("id") == "target_decision_leakage":
            lines.append(
                "  - Leakage / circularity risk: a recommended rule relies on a post-decision "
                "status or decision column such as `status = rejected`. A human must review this "
                "before any approval."
            )
        for item in evidence[:6]:
            if isinstance(item, dict):
                label = item.get("rule_id") or item.get("predicate_sql") or item
                extra = item.get("predicate_sql")
                if extra and item.get("rule_id"):
                    lines.append(f"  - Evidence: `{item.get('rule_id')}` `{extra}`")
                else:
                    lines.append(f"  - Evidence: `{label}`")
            else:
                lines.append(f"  - Evidence: `{item}`")
    lines.extend(["", "## Evidence links", ""])
    preview_limit = int((findings.get("report_meta") or {}).get("evidence_preview_limit") or 12)
    evidence = findings.get("evidence") or []
    lines.append(
        f"Showing {min(preview_limit, len(evidence))} of {len(evidence)} queries. "
        "Full SQL, parameters, and outputs are in `queries.json`."
    )
    lines.append("")
    for item in evidence[:preview_limit]:
        lines.append(f"- `{item.get('name')}`")
    lines.extend(["", human_approval_checklist(), ""])
    return "\n".join(lines)


def _workflow_findings(
    *,
    goal: str,
    schema_map_path: Path,
    integrity: dict[str, Any],
    investigation: dict[str, Any],
    rules: dict[str, Any],
    schema_dataset: str,
) -> dict[str, Any]:
    challenges = adversarial_challenges(
        {
            "kind": "workflow",
            "investigation": investigation,
            "rules": rules,
        },
        integrity,
        load_schema_map(schema_map_path),
    )
    evidence = _combine_queries(
        [
            {"name": f"integrity_{c.get('name')}", "sql": (c.get("sql") or [""])[0], "result": c.get("result")}
            for c in integrity.get("checks") or []
            if c.get("sql")
        ],
        investigation.get("evidence") or [],
        rules.get("evidence") or [],
    )
    return {
        "kind": "workflow",
        "goal": goal,
        "dataset_name": schema_dataset,
        "schema_map_hash": schema_map_hash(schema_map_path),
        "parameters": {
            "investigation": investigation.get("parameters") or {},
            "rule_costs": rules.get("cost_config") or {},
        },
        "integrity": {
            "overall_status": integrity.get("overall_status"),
            "checks": [
                {
                    "name": c.get("name"),
                    "status": c.get("status"),
                    "summary": c.get("summary"),
                    "details": c.get("details") or {},
                    "sql": c.get("sql") or [],
                    "result": c.get("result"),
                }
                for c in integrity.get("checks") or []
            ],
        },
        "investigation": {
            k: investigation.get(k)
            for k in (
                "dataset_name",
                "view_name",
                "period",
                "parameters",
                "partial_periods",
                "series",
                "anomalies",
                "attributions",
            )
        },
        "rules": {
            k: rules.get(k)
            for k in (
                "dataset_name",
                "view_name",
                "windows",
                "partial_periods",
                "cost_config",
                "proposals",
                "rejected",
                "approval_required",
            )
        },
        "adversarial_challenges": challenges,
        "leakage_proposals": [
            {"rule_id": p.get("rule_id"), "predicate_sql": p.get("predicate_sql")}
            for p in leakage_proposals(rules)
        ],
        "evidence": evidence,
        "report_meta": {"evidence_preview_limit": 12},
        "approval_required": True,
    }


def _persist_workflow_snapshot(
    run_dir: Path,
    *,
    metadata: dict[str, Any],
    findings: dict[str, Any],
    markdown: str,
    integrity: dict[str, Any],
) -> None:
    write_json(run_dir / "metadata.json", metadata)
    write_json(run_dir / "findings.json", findings)
    write_json(run_dir / "queries.json", findings.get("evidence") or [])
    write_text(run_dir / "report.md", markdown)
    write_text(run_dir / "executive_report.md", markdown)
    write_json(
        run_dir / "executive_report.json",
        {
            "goal": findings.get("goal"),
            "dataset_name": findings.get("dataset_name"),
            "integrity_status": (findings.get("integrity") or {}).get("overall_status"),
            "anomaly_count": len((findings.get("investigation") or {}).get("anomalies") or []),
            "proposal_count": len((findings.get("rules") or {}).get("proposals") or []),
            "approval_required": True,
        },
    )
    write_json(run_dir / "integrity_report.json", integrity)
    write_text(run_dir / "goal.txt", str(findings.get("goal") or ""))


def _call_analyst(goal: str) -> dict[str, Any]:
    adapter = get_analyst_adapter()
    try:
        response = adapter.complete(
            [
                {
                    "role": "user",
                    "content": (
                        "You are the analyst for a deterministic fraud workbench. "
                        "Do not invent numbers. Goal: " + goal
                    ),
                }
            ]
        )
        return {
            "provider": response.provider,
            "model": response.model,
            "text": response.text,
            "cost_usd": response.cost_usd,
            "rounds_used": adapter.rounds_used,
            "tokens_used": adapter.tokens_used,
        }
    except LLMCapError as exc:
        return {"provider": adapter.provider, "error": str(exc), "capped": True}


def run_workflow(
    db_path: str | Path,
    schema_map_path: str | Path,
    *,
    goal: str = DEFAULT_GOAL,
    runs_dir: str | Path = "runs",
    max_retries: int = 2,
    period: str = "day",
    z_threshold: float = 3.5,
    costs: RuleCostConfig | None = None,
    inject_untraceable_number: bool = False,
) -> dict[str, Any]:
    """Run integrity, investigation, rules, audit, and bounded remediation."""
    costs = costs or RuleCostConfig()
    db_path = resolve_user_path(db_path)
    schema_map_path = resolve_user_path(schema_map_path)
    schema = load_schema_map(schema_map_path)
    root = resolve_user_path(runs_dir)
    root.mkdir(parents=True, exist_ok=True)
    run_id = new_run_id("workflow")
    run_dir = root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    attempts_dir = run_dir / "attempts"
    attempts_dir.mkdir(parents=True, exist_ok=True)

    analyst_adapter = get_analyst_adapter()
    auditor_adapter = get_auditor_adapter()
    analyst_note = _call_analyst(goal)

    integrity = integrity_dataset(db_path, schema_map_path, run_dir)
    write_integrity_report_payload = {
        k: integrity[k]
        for k in ("dataset_name", "view_name", "overall_status", "generated_at", "checks")
        if k in integrity
    }

    investigation = investigate_dataset(
        db_path,
        schema_map_path,
        runs_dir=attempts_dir / "engine_runs",
        period=period,
        z_threshold=z_threshold,
    )
    rules = recommend_rules_dataset(
        db_path,
        schema_map_path,
        runs_dir=attempts_dir / "engine_runs",
        costs=costs,
    )

    findings = _workflow_findings(
        goal=goal,
        schema_map_path=Path(schema_map_path),
        integrity=write_integrity_report_payload,
        investigation=investigation,
        rules=rules,
        schema_dataset=schema.dataset_name,
    )
    markdown = build_executive_report(findings)
    if inject_untraceable_number:
        markdown += "\nHallucinated fraud loss $9999999.\n"

    metadata = {
        "run_id": run_id,
        "kind": "workflow",
        "dataset_name": schema.dataset_name,
        "schema_map_path": str(schema_map_path),
        "schema_map_hash": schema_map_hash(schema_map_path),
        "timestamp": utc_now(),
        "provider": analyst_adapter.provider,
        "auditor_provider": auditor_adapter.provider,
        "auditor_model": auditor_adapter.model,
        "db_path": str(db_path),
        "goal": goal,
        "parameters": findings["parameters"],
        "max_retries": max_retries,
        "analyst_caps": {
            "max_tokens": analyst_adapter.max_tokens,
            "max_rounds": analyst_adapter.max_rounds,
            "max_cost_usd": analyst_adapter.max_cost_usd,
        },
        "auditor_caps": {
            "max_tokens": auditor_adapter.max_tokens,
            "max_rounds": auditor_adapter.max_rounds,
            "max_cost_usd": auditor_adapter.max_cost_usd,
        },
    }

    attempts: list[dict[str, Any]] = []
    final_audit: dict[str, Any] | None = None
    max_attempts = max(1, int(max_retries) + 1)

    for attempt_idx in range(1, max_attempts + 1):
        attempt_dir = attempts_dir / f"attempt_{attempt_idx:02d}"
        attempt_dir.mkdir(parents=True, exist_ok=True)
        _persist_workflow_snapshot(
            run_dir,
            metadata=metadata,
            findings=findings,
            markdown=markdown,
            integrity=write_integrity_report_payload,
        )
        write_text(attempt_dir / "draft_report.md", markdown)
        write_json(attempt_dir / "findings.json", findings)
        _copy_run_artifacts(Path(investigation["run"]["run_dir"]), attempt_dir / "investigate")
        _copy_run_artifacts(Path(rules["run"]["run_dir"]), attempt_dir / "recommend_rules")

        audit = audit_run(
            run_dir,
            goal=goal,
            schema_map_path=schema_map_path,
            db_path=db_path,
        )
        write_json(attempt_dir / "audit_report.json", audit)
        write_text(attempt_dir / "audit_report.md", (run_dir / "audit_report.md").read_text(encoding="utf-8"))
        attempt_record = {
            "attempt": attempt_idx,
            "verdict": audit["verdict"],
            "failed_assertions": audit.get("failed_assertions") or [],
            "fix_instructions": audit.get("fix_instructions") or [],
        }
        attempts.append(attempt_record)
        final_audit = audit
        if audit["verdict"] == "PASS":
            break
        if attempt_idx >= max_attempts:
            break

        failed_gates = {g["gate"] for g in audit.get("gates") or [] if g.get("status") == "FAIL"}
        remediation = {"failed_gates": sorted(failed_gates), "actions": []}
        if failed_gates & {"sql_validation", "reproducibility", "fraud_logic"}:
            investigation = investigate_dataset(
                db_path,
                schema_map_path,
                runs_dir=attempts_dir / "engine_runs",
                period=period,
                z_threshold=z_threshold,
            )
            rules = recommend_rules_dataset(
                db_path,
                schema_map_path,
                runs_dir=attempts_dir / "engine_runs",
                costs=costs,
            )
            findings = _workflow_findings(
                goal=goal,
                schema_map_path=Path(schema_map_path),
                integrity=write_integrity_report_payload,
                investigation=investigation,
                rules=rules,
                schema_dataset=schema.dataset_name,
            )
            remediation["actions"].append("re-ran investigation and rule engines")
        if failed_gates & {
            "evidence_traceability",
            "human_approval",
            "adversarial_review",
            "data_integrity",
        } or inject_untraceable_number:
            markdown = build_executive_report(findings)
            remediation["actions"].append("regenerated executive report from findings")
            inject_untraceable_number = False
        write_json(attempt_dir / "remediation.json", remediation)

    assert final_audit is not None
    write_json(run_dir / "attempts.json", attempts)
    write_json(
        run_dir / "workflow_summary.json",
        {
            "run_id": run_id,
            "verdict": final_audit["verdict"],
            "attempts": attempts,
            "analyst": analyst_note,
            "approval_required": True,
        },
    )
    return {
        "run_id": run_id,
        "run_dir": str(run_dir),
        "verdict": final_audit["verdict"],
        "attempts": attempts,
        "audit": final_audit,
        "findings": findings,
        "executive_report": markdown,
        "approval_required": True,
        "analyst": analyst_note,
    }
