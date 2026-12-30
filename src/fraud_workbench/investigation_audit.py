"""Independent auditor for open-ended investigation runs.

The auditor sees only the question, schema_map.yaml, DuckDB path, and saved
run artifacts. It re-executes analyst SQL, checks cited numbers, and applies
the seven quality gates with investigation-specific fraud-logic checks.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fraud_workbench.auditor import (
    GATE_IDS,
    IGNORED_WRITER_FILES,
    GateResult,
    _close,
    audit_markdown,
    collect_traceable_numbers,
    extract_report_dates,
    extract_report_numbers,
)
from fraud_workbench.query_stability import compare_saved_query
from fraud_workbench.db import connect, quote_ident
from fraud_workbench.fanout import FanoutError, check_query_fanout
from fraud_workbench.integrity import run_integrity_gate
from fraud_workbench.llm.adapter import LLMCapError, LLMConfigError, get_auditor_adapter
from fraud_workbench.open_investigation import (
    ALLOWED_INVESTIGATION_ARTIFACTS,
    KIND,
    SMALL_SAMPLE,
    lookup_query_value,
    validate_findings_numbers,
    values_match,
)
from fraud_workbench.paths import resolve_user_path
from fraud_workbench.reports import write_json, write_text
from fraud_workbench.rules import RuleCostConfig, evaluate_rule, rule_predicate
from fraud_workbench.runs import schema_map_hash, utc_now
from fraud_workbench.schema_map import load_schema_map
from fraud_workbench.views import create_unified_view
from fraud_workbench.evidence import EvidenceLog

REQUIRED_METADATA = (
    "run_id",
    "kind",
    "dataset_name",
    "schema_map_path",
    "schema_map_hash",
    "timestamp",
    "db_path",
    "parameters",
)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_investigation_context(
    run_dir: str | Path,
    *,
    goal: str | None = None,
    schema_map_path: str | Path | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    root = resolve_user_path(run_dir)
    loaded: list[str] = []

    def load_if(name: str) -> Path | None:
        path = root / name
        if path.exists() and name in ALLOWED_INVESTIGATION_ARTIFACTS:
            loaded.append(name)
            return path
        return None

    meta_path = load_if("metadata.json")
    if meta_path is None:
        raise FileNotFoundError(f"metadata.json missing in {root}")
    metadata = _read_json(meta_path)
    findings = _read_json(load_if("findings.json")) if (root / "findings.json").exists() else {}
    if (root / "findings.json").exists() and "findings.json" not in loaded:
        loaded.append("findings.json")
    queries = _read_json(root / "queries.json") if (root / "queries.json").exists() else []
    if (root / "queries.json").exists():
        loaded.append("queries.json")
    report_path = root / "executive_report.md"
    if not report_path.exists():
        report_path = root / "report.md"
    report_markdown = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
    if report_path.exists():
        loaded.append(report_path.name)
    integrity = _read_json(root / "integrity_report.json") if (root / "integrity_report.json").exists() else None
    if integrity is not None:
        loaded.append("integrity_report.json")
    plan = _read_json(root / "plan.json") if (root / "plan.json").exists() else None
    if plan is not None:
        loaded.append("plan.json")
    question_path = root / "question.txt"
    question = goal or (
        question_path.read_text(encoding="utf-8").strip()
        if question_path.exists()
        else metadata.get("question") or metadata.get("goal") or ""
    )
    if question_path.exists():
        loaded.append("question.txt")
    schema_path = resolve_user_path(schema_map_path or metadata.get("schema_map_path") or "")
    db = resolve_user_path(db_path or metadata.get("db_path") or "")
    for ignored in IGNORED_WRITER_FILES:
        _ = (root / ignored).exists()
    query_records = {}
    qdir = root / "queries"
    if qdir.exists():
        for path in sorted(qdir.glob("q_*.json")):
            query_records[path.stem] = _read_json(path)
    if (root / "rule_simulation.json").exists():
        query_records["rule_sim"] = _read_json(root / "rule_simulation.json")
        loaded.append("rule_simulation.json")
    return {
        "run_dir": root,
        "metadata": metadata,
        "findings": findings,
        "queries": queries if isinstance(queries, list) else [],
        "query_records": query_records,
        "report_markdown": report_markdown,
        "integrity_report": integrity,
        "plan": plan,
        "question": question,
        "schema_map_path": schema_path,
        "db_path": db,
        "schema": load_schema_map(schema_path),
        "loaded_files": loaded,
    }


def _query_records_for_validation(ctx: dict[str, Any]) -> dict[str, dict[str, Any]]:
    records = dict(ctx["query_records"])
    for item in ctx["queries"]:
        qid = item.get("query_id") or item.get("id") or item.get("name")
        if qid and qid not in records:
            records[qid] = {
                "query_id": qid,
                "rows": item.get("result") if isinstance(item.get("result"), list) else [],
                "result": item.get("result"),
                "sql": item.get("sql"),
            }
    return records


def gate_data_integrity(ctx: dict[str, Any], live_integrity: dict[str, Any]) -> GateResult:
    failed: list[str] = []
    if live_integrity.get("overall_status") == "FAIL":
        failed.append("integrity gate overall_status is FAIL; approval is blocked")
    report = ctx["report_markdown"].lower()
    warn_checks = [c for c in live_integrity.get("checks") or [] if c.get("status") == "WARN"]
    if warn_checks and not any(token in report for token in ("partial", "incomplete", "warn", "trailing")):
        failed.append("integrity WARNs such as partial periods are not surfaced in the report")
    for check in warn_checks:
        if check.get("name") == "timestamp_range_and_partial_period":
            flags = (check.get("details") or {}).get("flags") or []
            if flags and not any(token in report for token in ("partial", "incomplete", "trailing")):
                failed.append("partial-period WARN flags are not surfaced in the report")
    status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="data_integrity",
        status=status,
        summary=(
            "Integrity gate ran independently; WARNs are surfaced."
            if status == "PASS"
            else "Integrity gate failed or WARNs were not surfaced."
        ),
        failed_assertions=failed,
        details={"live_overall_status": live_integrity.get("overall_status")},
    )


def gate_sql_validation(ctx: dict[str, Any], con) -> GateResult:
    failed: list[str] = []
    schema = ctx["schema"]
    base_n = int(con.execute(f"SELECT COUNT(*) FROM {quote_ident(schema.base_table)}").fetchone()[0])
    view_n = int(con.execute(f"SELECT COUNT(*) FROM {quote_ident(schema.view_name)}").fetchone()[0])
    if base_n != view_n:
        failed.append(f"JOIN fan-out or double-counting: base rows {base_n} != view rows {view_n}")

    reexecuted = 0
    for item in ctx["queries"]:
        sql = str(item.get("sql") or "").strip()
        qid = item.get("query_id") or item.get("id") or item.get("name")
        if str(item.get("status") or "").lower() == "retired":
            continue
        if not sql or str(qid).startswith("simulate_") or qid == "rule_sim":
            continue
        start = sql.split(None, 1)[0].upper()
        if start not in {"SELECT", "WITH"}:
            continue
        try:
            check_query_fanout(con, sql, schema)
        except FanoutError as exc:
            failed.append(f"query {qid} fan-out: {exc}")
        try:
            mismatch = compare_saved_query(
                con,
                sql,
                item.get("result"),
                row_limit=max(int(item.get("row_count") or 1), 1) + 5,
            )
        except Exception as exc:  # noqa: BLE001
            failed.append(f"could not re-execute query {qid}: {exc}")
            continue
        if mismatch:
            failed.append(f"query {qid} stale or mismatched: {mismatch}")
        reexecuted += 1

    if reexecuted == 0:
        failed.append("no recorded analyst SQL query could be re-executed")
    status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="sql_validation",
        status=status,
        summary=(
            "Independent SQL re-execution matched recorded investigation queries."
            if status == "PASS"
            else "SQL validation found stale figures, fan-out, or mismatched query results."
        ),
        failed_assertions=failed,
        details={"base_rows": base_n, "view_rows": view_n, "queries_reexecuted": reexecuted},
    )


def gate_reproducibility(ctx: dict[str, Any]) -> GateResult:
    failed: list[str] = []
    meta = ctx["metadata"]
    for key in REQUIRED_METADATA:
        if not meta.get(key) and meta.get(key) != 0:
            failed.append(f"metadata missing {key}")
    if not ctx["queries"]:
        failed.append("query list is empty")
    if ctx["plan"] is None:
        failed.append("investigation plan.json is missing")
    live_hash = schema_map_hash(ctx["schema_map_path"])
    if meta.get("schema_map_hash") and meta.get("schema_map_hash") != live_hash:
        failed.append("schema_map.yaml hash does not match metadata")
    status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="reproducibility",
        status=status,
        summary=(
            "Investigation metadata, plan, and query list are complete."
            if status == "PASS"
            else "Investigation metadata is incomplete."
        ),
        failed_assertions=failed,
        details={"schema_map_hash": live_hash, "query_count": len(ctx["queries"])},
    )


def gate_evidence_traceability(ctx: dict[str, Any]) -> GateResult:
    failed: list[str] = []
    records = _query_records_for_validation(ctx)
    number_errors = validate_findings_numbers(ctx["findings"], records)
    failed.extend(number_errors)

    artifacts = {
        "findings": ctx["findings"],
        "queries": ctx["queries"],
        "query_records": ctx["query_records"],
        "metadata": ctx["metadata"],
        "integrity": ctx["integrity_report"] or {},
        "plan": ctx["plan"] or {},
        "question": ctx["question"],
        "rule_simulation": records.get("rule_sim") or {},
    }
    numbers, dates = collect_traceable_numbers(artifacts)
    untraceable_dates = []
    for raw in extract_report_dates(ctx["report_markdown"]):
        day = raw[:10]
        if day not in dates and raw not in dates:
            untraceable_dates.append(raw)
    if untraceable_dates:
        failed.append("untraceable dates in report: " + ", ".join(sorted(set(untraceable_dates))[:12]))

    untraceable_numbers = []
    for raw, value in extract_report_numbers(ctx["report_markdown"]):
        if not any(_close(value, candidate) for candidate in numbers):
            untraceable_numbers.append(raw)
    if untraceable_numbers:
        unique = []
        for item in untraceable_numbers:
            if item not in unique:
                unique.append(item)
        failed.append("untraceable numbers in report: " + ", ".join(unique[:20]))

    # Cited claim values must also appear in the saved query result, not only in findings.
    for claim in ctx["findings"].get("claims") or []:
        for item in claim.get("numbers") or []:
            qid = item.get("query_id")
            if qid not in records:
                continue
            try:
                actual = lookup_query_value(records[qid], item.get("column"), int(item.get("row") or 0))
            except Exception:
                continue
            if not values_match(item.get("value"), actual):
                failed.append(
                    f"fabricated or mismatched number {item.get('value')} "
                    f"does not match {qid}.{item.get('column')}"
                )

    status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="evidence_traceability",
        status=status,
        summary=(
            "Every finding number traces to a saved query result."
            if status == "PASS"
            else "Number audit found figures that do not trace to saved query results."
        ),
        failed_assertions=failed,
        details={"untraceable_numbers": untraceable_numbers[:20], "claim_errors": number_errors[:20]},
    )


def gate_fraud_logic(ctx: dict[str, Any], con) -> GateResult:
    failed: list[str] = []
    findings = ctx["findings"]
    outcome = findings.get("outcome")
    if outcome not in {"answered", "cannot_answer", "premise_false"}:
        failed.append("findings outcome must be answered, cannot_answer, or premise_false")
    report = ctx["report_markdown"].lower()
    records = _query_records_for_validation(ctx)

    for claim in findings.get("claims") or []:
        sample = claim.get("sample_size")
        rate_like = False
        for item in claim.get("numbers") or []:
            column = str(item.get("column") or "").lower()
            if any(token in column for token in ("rate", "pct", "percent", "share", "ratio")):
                rate_like = True
        if rate_like and claim.get("denominator") is None and sample is None:
            # Accept if the cited query row itself contains a count-like column.
            has_denom = False
            for item in claim.get("numbers") or []:
                rec = records.get(item.get("query_id") or "")
                if not rec:
                    continue
                try:
                    row = (rec.get("rows") or rec.get("result") or [])[int(item.get("row") or 0)]
                except Exception:
                    continue
                if any(
                    str(k).lower() in {"n", "volume", "count", "denom", "denominator", "payments", "rows"}
                    or str(k).lower().endswith("_n")
                    or str(k).lower().endswith("_count")
                    for k in row
                ):
                    has_denom = True
            if not has_denom:
                failed.append(
                    f"claim {claim.get('id')} reports a rate without a denominator or sample size"
                )
        if sample is not None and int(sample) < SMALL_SAMPLE:
            if "small sample" not in report and "small-sample" not in report:
                failed.append(
                    f"claim {claim.get('id')} uses a small sample of {sample} without flagging it"
                )

    proposal = findings.get("proposed_rule") or {}
    sim = None
    sim_path = ctx["run_dir"] / "rule_simulation.json"
    if sim_path.exists():
        sim_payload = _read_json(sim_path)
        sim = sim_payload.get("result") or {}
        report_l = ctx["report_markdown"].lower()
        maturity = sim.get("label_maturity") or {}
        if maturity.get("immature_days") and "matur" not in report_l:
            failed.append("likely immature label periods are not discussed in the report")
        if maturity.get("maturity_status") == "unknown" and "unknown" not in report_l:
            failed.append("unknown label maturity is not stated in the report")
        if sim.get("mature_holdout") and "mature-only" not in report_l and "mature only" not in report_l:
            failed.append("mature-only rule metrics are not shown beside the raw reported metrics")
        overlap = sim.get("holdout_discovery_overlap") or {}
        if overlap.get("overlap") and "overlap" not in report_l and "discover" not in report_l:
            failed.append("holdout overlap with the discovery period is not flagged in the report")
        if sim.get("primary_label") and str(sim.get("primary_label")).lower() not in report_l:
            failed.append("the report does not state which label the rule metrics use")
        if sim.get("label_method") and str(sim.get("label_method")).replace("_", " ") not in report_l and str(sim.get("label_method")) not in report_l:
            failed.append("the report does not state the label maturity method")
        if maturity.get("method") and str(maturity.get("method")).replace("_", " ") not in report_l and "matur" not in report_l:
            failed.append("the report does not state the maturity method")
        comparison = sim.get("label_comparison") or {}
        if len(comparison) > 1:
            for name in comparison:
                if name.lower() not in report_l:
                    failed.append(f"side-by-side label {name} is not named in the report")
        if sim.get("forward_test"):
            if "forward" not in report_l:
                failed.append("forward-test results are not discussed in the report")
            plan = (sim.get("forward_test") or {}).get("plan") or {}
            if plan.get("independent") and "not used" not in report_l and "independent" not in report_l:
                failed.append("forward-test independence is not stated in the report")
        added_blocks = [
            (block or {}).get("added_value_full")
            for block in comparison.values()
        ]
        if any(added_blocks) and "added value" not in report_l and "incremental" not in report_l:
            failed.append("added value versus existing controls is not reported")
        if sim.get("forward_test") and "not the forward test" not in report_l:
            failed.append("automatic snapshot rule metrics are not separated from the forward test")
    lookahead_path = ctx["run_dir"] / "lookahead.json"
    if lookahead_path.exists():
        lookahead = _read_json(lookahead_path)
        report_l = ctx["report_markdown"].lower()
        missing = [
            str(item.get("query_id"))
            for item in lookahead.get("queries") or []
            if str(item.get("query_id") or "").lower() not in report_l
        ]
        if missing:
            failed.append(
                "look-ahead queries are not disclosed in the report: " + ", ".join(missing)
            )
        if lookahead.get("queries") and "look-ahead" not in report_l and "lookahead" not in report_l:
            failed.append("look-ahead disclosure is missing from the report")
    if proposal:
        if proposal.get("status") not in {None, "needs_review"}:
            failed.append("proposed rule must remain needs_review")
        conditions = proposal.get("conditions") or (sim or {}).get("conditions") or []
        if conditions:
            windows = (sim or {}).get("windows") or {}
            costs_raw = (sim or {}).get("cost_config") or {}
            costs = RuleCostConfig(
                fp_cost=float(costs_raw.get("fp_cost", 5.0)),
                loss_rate=float(costs_raw.get("loss_rate", 1.0)),
            )
            evidence = EvidenceLog()
            try:
                live_holdout = evaluate_rule(
                    con,
                    ctx["schema"],
                    evidence,
                    conditions,
                    start=windows.get("holdout_start"),
                    end=windows.get("holdout_end"),
                    costs=costs,
                    label="audit_open_holdout",
                    fraud_sql=((sim or {}).get("holdout") or {}).get("label_sql"),
                )
            except Exception as exc:  # noqa: BLE001
                failed.append(f"proposed rule could not be recomputed: {exc}")
            else:
                recorded = (sim or {}).get("holdout") or {}
                if recorded:
                    for key in ("fp", "fn", "tp", "flagged", "precision", "recall"):
                        if key in recorded and abs(float(recorded.get(key) or 0) - float(live_holdout.get(key) or 0)) > 1e-4:
                            failed.append(
                                f"rule holdout {key} recorded {recorded.get(key)} != recomputed {live_holdout.get(key)}"
                            )
                recorded_pred = (sim or {}).get("predicate_sql")
                if recorded_pred and recorded_pred != rule_predicate(conditions):
                    failed.append("rule predicate_sql does not match conditions")

    status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="fraud_logic",
        status=status,
        summary=(
            "Investigation outcomes, denominators, sample sizes, and any rule metrics check out."
            if status == "PASS"
            else "Fraud logic validation found missing denominators, small-sample issues, or bad rule metrics."
        ),
        failed_assertions=failed,
        details={"outcome": outcome, "rule_proposed": bool(proposal)},
    )


def _deterministic_challenges(ctx: dict[str, Any], live_integrity: dict[str, Any]) -> list[dict[str, Any]]:
    challenges: list[dict[str, Any]] = []
    flags = []
    for check in live_integrity.get("checks") or []:
        if check.get("name") == "timestamp_range_and_partial_period":
            flags = (check.get("details") or {}).get("flags") or []
    if flags or live_integrity.get("overall_status") == "WARN":
        challenges.append(
            {
                "id": "partial_period_distortion",
                "severity": "review",
                "summary": "Partial trailing periods can distort rates. Confirm they were flagged.",
                "evidence": flags,
            }
        )
    proposal = (ctx["findings"].get("proposed_rule") or {})
    columns = {str(c.get("column")) for c in proposal.get("conditions") or []}
    if columns & {"status", "decision"} or proposal.get("leakage_risk"):
        challenges.append(
            {
                "id": "target_decision_leakage",
                "severity": "review",
                "summary": "A proposed rule uses a status or decision column and may leak the outcome.",
                "evidence": proposal,
            }
        )
    if ctx["findings"].get("outcome") == "answered" and not (ctx["findings"].get("alternative_explanations") or []):
        challenges.append(
            {
                "id": "missing_alternative_explanation",
                "severity": "review",
                "summary": "Answered findings should record at least one alternative explanation.",
                "evidence": [],
            }
        )
    if not challenges:
        challenges.append(
            {
                "id": "residual_uncertainty",
                "severity": "note",
                "summary": "No automatic trigger fired. A human must still review residual uncertainty.",
                "evidence": [],
            }
        )
    return challenges


def gate_adversarial_review(ctx: dict[str, Any], live_integrity: dict[str, Any]) -> tuple[GateResult, list[dict[str, Any]]]:
    challenges = _deterministic_challenges(ctx, live_integrity)
    failed: list[str] = []
    report = ctx["report_markdown"].lower()
    if any(c["id"] == "partial_period_distortion" for c in challenges):
        if not any(token in report for token in ("partial", "incomplete", "trailing")):
            failed.append("partial-period distortion risk is not discussed in the report")
    if any(c["id"] == "target_decision_leakage" for c in challenges):
        if "leakage" not in report and "circular" not in report:
            failed.append("status/decision leakage is not flagged for human review")
    if any(c["id"] == "missing_alternative_explanation" for c in challenges):
        failed.append("answered findings do not record an alternative explanation")
    status = "FAIL" if failed else "PASS"
    return (
        GateResult(
            gate="adversarial_review",
            status=status,
            summary=(
                "Adversarial review recorded alternative explanations and leakage caveats."
                if status == "PASS"
                else "Adversarial review found an unsurfaced confirmation-bias or leakage risk."
            ),
            failed_assertions=failed,
            details={"challenge_ids": [c["id"] for c in challenges]},
        ),
        challenges,
    )


def gate_human_approval(ctx: dict[str, Any]) -> GateResult:
    failed: list[str] = []
    report = ctx["report_markdown"]
    tail = "\n".join(report.strip().splitlines()[-40:]).lower()
    if "human approval checklist" not in report.lower():
        failed.append("final report does not contain an explicit human-approval checklist")
    if "awaiting human approval" not in tail and "human approval checklist" not in tail:
        failed.append("final report does not end with the human-approval checklist")
    proposal = ctx["findings"].get("proposed_rule")
    if proposal:
        if proposal.get("status") not in {None, "needs_review"}:
            failed.append("proposed rule is not needs_review")
        if "no rule has been applied" not in report.lower():
            failed.append("final report does not state that no rule has been applied")
    if ctx["findings"].get("approval_required") is False:
        failed.append("findings do not require human approval")
    status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="human_approval",
        status=status,
        summary=(
            "Findings remain unapproved and the report ends with a human-approval checklist."
            if status == "PASS"
            else "Human approval gate failed."
        ),
        failed_assertions=failed,
        details={},
    )


def _fix_instructions(gates: list[GateResult]) -> list[str]:
    mapping = {
        "data_integrity": "Re-run integrity, block on FAIL, and surface every WARN including partial periods.",
        "sql_validation": "Re-execute saved SQL, fix fan-out joins, and replace stale query results.",
        "reproducibility": "Save the plan, metadata, schema hash, parameters, and query list.",
        "evidence_traceability": "Link every number to a saved query_id/column/row and remove fabricated figures.",
        "fraud_logic": "Add denominators, flag small samples, and recompute any proposed rule on holdout.",
        "adversarial_review": "Record alternative explanations and any status/decision leakage caveat.",
        "human_approval": "Keep proposals in needs_review and end with the human-approval checklist.",
    }
    return [mapping[g.gate] for g in gates if g.status == "FAIL"]


def _scripted_auditor_review(ctx: dict[str, Any], verdict: str, challenges: list[dict[str, Any]]) -> dict[str, Any]:
    notes = [
        "SCRIPTED_OUTPUT: offline mock auditor reviewed saved queries and findings.",
        f"Deterministic verdict before commentary: {verdict}.",
        "Checked for alternative explanations: " + ", ".join(c["id"] for c in challenges),
    ]
    outcome = (ctx["findings"] or {}).get("outcome")
    if outcome == "premise_false":
        notes.append("Premise-false is an accepted outcome when the saved queries contradict the question.")
    if outcome == "cannot_answer":
        notes.append("Cannot-answer is an accepted outcome when the schema lacks the required fields.")
    return {
        "provider": "scripted",
        "model": "scripted-auditor",
        "text": " ".join(notes),
        "scripted": True,
        "isolated_context": True,
    }


def _live_auditor_review(ctx: dict[str, Any], verdict: str, challenges: list[dict[str, Any]]) -> dict[str, Any]:
    adapter = get_auditor_adapter()
    if adapter.provider == "mock":
        return _scripted_auditor_review(ctx, verdict, challenges)
    prompt = (
        "You are an independent fraud-analytics auditor in an isolated context. "
        "You did not write the investigation. Look for alternative explanations. "
        "Do not invent numbers. Reply with a short review.\n"
        f"Question: {ctx['question']}\n"
        f"Deterministic verdict: {verdict}\n"
        f"Outcome: {(ctx['findings'] or {}).get('outcome')}\n"
        f"Summary: {(ctx['findings'] or {}).get('summary')}\n"
        f"Challenges: {json.dumps(challenges, default=str)[:1500]}\n"
        f"Schema: {json.dumps((ctx['metadata'] or {}).get('dataset_name'))}"
    )
    try:
        response = adapter.complete([{"role": "user", "content": prompt}])
        return {
            "provider": response.provider,
            "model": response.model,
            "text": response.text,
            "cost_usd": response.cost_usd,
            "isolated_context": True,
        }
    except (LLMCapError, LLMConfigError) as exc:
        return {"provider": adapter.provider, "model": adapter.model, "error": str(exc)}


def _load_auditor_conclusion(run_dir: Path) -> dict[str, Any] | None:
    path = run_dir / "auditor_conclusion.json"
    if not path.exists():
        return None
    return _read_json(path)


def record_auditor_conclusion(
    run_dir: str | Path,
    *,
    summary: str,
    concerns: list[str] | None = None,
    serious_objection: bool = False,
    model: str | None = None,
) -> dict[str, Any]:
    root = resolve_user_path(run_dir)
    payload = {
        "recorded_at": utc_now(),
        "summary": summary,
        "concerns": concerns or [],
        "serious_objection": bool(serious_objection),
        "model": model,
        "note": (
            "This is the auditor model's own conclusion. It can block a deterministic PASS. "
            "It cannot override a deterministic FAIL."
        ),
    }
    write_json(root / "auditor_conclusion.json", payload)
    return payload


def audit_open_investigation(
    run_dir: str | Path,
    *,
    goal: str | None = None,
    schema_map_path: str | Path | None = None,
    db_path: str | Path | None = None,
    write: bool = True,
    live_commentary: bool = True,
) -> dict[str, Any]:
    ctx = load_investigation_context(
        run_dir, goal=goal, schema_map_path=schema_map_path, db_path=db_path
    )
    if ctx["metadata"].get("kind") != KIND:
        raise ValueError("audit_open_investigation requires kind=open_investigation")
    con = connect(ctx["db_path"])
    try:
        create_unified_view(con, ctx["schema"])
        live_integrity = run_integrity_gate(con, ctx["schema"]).to_dict()
        gates = [
            gate_data_integrity(ctx, live_integrity),
            gate_sql_validation(ctx, con),
            gate_reproducibility(ctx),
            gate_evidence_traceability(ctx),
            gate_fraud_logic(ctx, con),
        ]
        adversarial_gate, challenges = gate_adversarial_review(ctx, live_integrity)
        gates.append(adversarial_gate)
        gates.append(gate_human_approval(ctx))
    finally:
        con.close()

    deterministic = "PASS" if all(g.status == "PASS" for g in gates) else "FAIL"
    conclusion = _load_auditor_conclusion(ctx["run_dir"])
    scripted_run = bool(ctx["metadata"].get("scripted"))
    if scripted_run:
        commentary = _scripted_auditor_review(ctx, deterministic, challenges)
    elif conclusion:
        commentary = {
            "provider": "live_auditor_subagent",
            "model": conclusion.get("model") or "recorded",
            "text": conclusion.get("summary") or "",
            "concerns": conclusion.get("concerns") or [],
            "serious_objection": bool(conclusion.get("serious_objection")),
            "scripted": False,
            "isolated_context": True,
        }
    elif live_commentary:
        commentary = _live_auditor_review(ctx, deterministic, challenges)
        if commentary.get("provider") == "scripted" or commentary.get("scripted"):
            commentary = {
                "provider": "none",
                "model": None,
                "text": (
                    "No live auditor conclusion was recorded. "
                    "Scripted mock commentary is not used for a live investigation."
                ),
                "scripted": False,
                "isolated_context": True,
            }
    else:
        commentary = {
            "provider": "none",
            "text": "Auditor commentary was not requested for this deterministic pass.",
            "scripted": False,
        }
    verdict = deterministic
    if deterministic == "PASS" and conclusion and conclusion.get("serious_objection"):
        verdict = "FAIL"
        challenges = list(challenges) + [
            {
                "id": "auditor_model_serious_objection",
                "severity": "block",
                "summary": conclusion.get("summary") or "The auditor model recorded a serious objection.",
                "evidence": conclusion.get("concerns") or [],
            }
        ]
    report = {
        "verdict": verdict,
        "run_id": ctx["metadata"].get("run_id") or ctx["run_dir"].name,
        "run_dir": str(ctx["run_dir"]),
        "goal": ctx["question"],
        "dataset_name": ctx["schema"].dataset_name,
        "schema_map_path": str(ctx["schema_map_path"]),
        "schema_map_hash": schema_map_hash(ctx["schema_map_path"]),
        "db_path": str(ctx["db_path"]),
        "audited_at": utc_now(),
        "isolated_context": True,
        "loaded_files": ctx["loaded_files"],
        "ignored_writer_files": sorted(IGNORED_WRITER_FILES),
        "gates": [g.to_dict() for g in gates],
        "failed_assertions": [a for g in gates for a in g.failed_assertions],
        "adversarial_challenges": challenges,
        "fix_instructions": _fix_instructions(gates)
        + (
            ["Address the auditor model's serious objection before approval."]
            if verdict == "FAIL" and deterministic == "PASS"
            else []
        ),
        "deterministic_verdict": deterministic,
        "auditor_commentary": commentary,
        "auditor_conclusion": conclusion,
        "kind": KIND,
        "scripted": bool(ctx["metadata"].get("scripted")),
        "integrity": {
            "overall_status": live_integrity.get("overall_status"),
            "checks": [
                {"name": c.get("name"), "status": c.get("status"), "summary": c.get("summary")}
                for c in live_integrity.get("checks") or []
            ],
        },
    }
    unused = GATE_IDS  # keep the seven-gate contract explicit
    assert [g["gate"] for g in report["gates"]] == list(unused)
    if write:
        audits_dir = ctx["run_dir"] / "audits"
        audits_dir.mkdir(parents=True, exist_ok=True)
        version = len(list(audits_dir.glob("audit_v*.json"))) + 1
        report["audit_version"] = version
        write_json(audits_dir / f"audit_v{version:03d}.json", report)
        write_text(audits_dir / f"audit_v{version:03d}.md", audit_markdown(report))
        write_json(ctx["run_dir"] / "audit_report.json", report)
        write_text(ctx["run_dir"] / "audit_report.md", audit_markdown(report))
    return report
