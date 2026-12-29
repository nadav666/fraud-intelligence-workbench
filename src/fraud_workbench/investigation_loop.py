"""Headless open-investigation loop: scripted mock, or live adapter with caps.

Claude Code is the primary analyst and does not use this loop. The loop reuses
the same persistence, SQL guardrails, and independent auditor.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fraud_workbench.db import quote_ident
from fraud_workbench.investigation_audit import audit_open_investigation
from fraud_workbench.llm.adapter import LLMCapError, LLMConfigError, get_analyst_adapter, get_auditor_adapter
from fraud_workbench.metrics import fraud_expr
from fraud_workbench.open_investigation import (
    SCRIPTED_BANNER,
    compact_schema,
    load_metadata,
    run_dir_for,
    run_investigation_sql,
    save_findings,
    save_plan,
    simulate_investigation_rule,
    start_investigation,
)
from fraud_workbench.paths import resolve_user_path
from fraud_workbench.reports import write_json
from fraud_workbench.schema_map import load_schema_map


def _saved_rows(run_id: str, query_id: str, runs_dir: str | Path) -> list[dict[str, Any]]:
    path = run_dir_for(run_id, runs_dir) / "queries" / f"{query_id}.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    return list(payload.get("rows") or [])

JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def _extract_json(text: str) -> dict[str, Any]:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        raw = re.sub(r"```$", "", raw).strip()
    try:
        payload = json.loads(raw)
        if isinstance(payload, dict):
            return payload
    except json.JSONDecodeError:
        pass
    match = JSON_OBJECT.search(raw)
    if not match:
        raise ValueError("model did not return a JSON object")
    payload = json.loads(match.group(0))
    if not isinstance(payload, dict):
        raise ValueError("model JSON was not an object")
    return payload


def _first_dimension(schema_snapshot: dict[str, Any]) -> str | None:
    view = schema_snapshot.get("view_name")
    skip = {
        "transaction_id",
        "timestamp",
        "amount",
        "label",
        "fraud_flag",
        "entity",
        "account",
        "card",
    }
    for rel in schema_snapshot.get("relations") or []:
        if rel.get("name") != view:
            continue
        for col in rel.get("columns") or []:
            name = col.get("name")
            dtype = str(col.get("type") or "").upper()
            if name in skip:
                continue
            if any(tok in dtype for tok in ("CHAR", "TEXT", "STRING", "BOOL")):
                return name
    return None


def _scripted_plan(question: str) -> dict[str, Any]:
    return {
        "question": question,
        "hypotheses": [
            {
                "id": "h1",
                "statement": "The question's premise is true and is visible in the mapped fraud label.",
            },
            {
                "id": "h2",
                "statement": "An alternative segment or data limitation explains the pattern, or the data cannot answer the question.",
            },
        ],
        "tasks": [
            {"id": "t1", "description": "Measure overall volume and fraud rate.", "hypothesis_ids": ["h1"]},
            {"id": "t2", "description": "Break the fraud rate down by time and one available dimension.", "hypothesis_ids": ["h1", "h2"]},
            {"id": "t3", "description": "Check whether required fields exist; otherwise record cannot_answer or premise_false.", "hypothesis_ids": ["h2"]},
        ],
        "notes": SCRIPTED_BANNER,
    }


def _scripted_analyst(
    run_id: str,
    question: str,
    *,
    runs_dir: str | Path,
    inject_fabricated_number: bool = False,
) -> dict[str, Any]:
    run_dir = run_dir_for(run_id, runs_dir)
    meta = load_metadata(run_dir)
    schema = load_schema_map(meta["schema_map_path"])
    snapshot = compact_schema(meta["db_path"], meta["schema_map_path"])
    # A retry retires the previous scripted queries. Ids stay on record and are
    # never reused or overwritten.
    from fraud_workbench.open_investigation import retire_active_queries

    retire_active_queries(
        run_id,
        reason="superseded by scripted retry",
        runs_dir=runs_dir,
    )
    save_plan(run_id, _scripted_plan(question), runs_dir=runs_dir)

    fraud = fraud_expr(schema)
    view = quote_ident(schema.view_name)
    q_overall = run_investigation_sql(
        run_id,
        f"""
        SELECT COUNT(*) AS n,
               SUM({fraud}) AS fraud_n,
               SUM({fraud}) * 1.0 / COUNT(*) AS fraud_rate
        FROM {view}
        """,
        purpose="overall volume and fraud rate",
        runs_dir=runs_dir,
    )
    q_month = run_investigation_sql(
        run_id,
        f"""
        SELECT CAST(date_trunc('month', "timestamp") AS DATE) AS month,
               COUNT(*) AS n,
               SUM({fraud}) AS fraud_n,
               SUM({fraud}) * 1.0 / COUNT(*) AS fraud_rate
        FROM {view}
        WHERE "timestamp" IS NOT NULL
        GROUP BY 1
        ORDER BY 1
        """,
        purpose="monthly fraud rate",
        runs_dir=runs_dir,
    )
    dim = _first_dimension(snapshot)
    q_dim = None
    if dim:
        q_dim = run_investigation_sql(
            run_id,
            f"""
            SELECT CAST({quote_ident(dim)} AS VARCHAR) AS segment,
                   COUNT(*) AS n,
                   SUM({fraud}) AS fraud_n,
                   SUM({fraud}) * 1.0 / COUNT(*) AS fraud_rate
            FROM {view}
            GROUP BY 1
            ORDER BY fraud_n DESC, segment ASC
            LIMIT 8
            """,
            purpose=f"fraud rate by {dim}",
            runs_dir=runs_dir,
        )

    overall_rows = _saved_rows(run_id, q_overall["query_id"], runs_dir)
    month_rows = _saved_rows(run_id, q_month["query_id"], runs_dir)
    overall = overall_rows[0] if overall_rows else {}
    months = month_rows
    first_month = months[0] if months else {}
    last_month = months[-1] if months else {}
    dim_rows = _saved_rows(run_id, q_dim["query_id"], runs_dir) if q_dim and q_dim.get("ok") else []
    top_seg = dim_rows[0] if dim_rows else {}

    claims = [
        {
            "id": "c_overall",
            "text": "Overall fraud rate on the mapped label, with volume as the denominator.",
            "sample_size": int(overall.get("n") or 0),
            "denominator": overall.get("n"),
            "numbers": [
                {"value": overall.get("n"), "query_id": q_overall["query_id"], "column": "n", "row": 0},
                {"value": overall.get("fraud_n"), "query_id": q_overall["query_id"], "column": "fraud_n", "row": 0},
                {"value": overall.get("fraud_rate"), "query_id": q_overall["query_id"], "column": "fraud_rate", "row": 0},
            ],
        }
    ]
    if first_month and last_month:
        claims.append(
            {
                "id": "c_months",
                "text": "First and last observed months, used to test whether the rate actually rose.",
                "sample_size": int(last_month.get("n") or 0),
                "denominator": last_month.get("n"),
                "numbers": [
                    {"value": first_month.get("fraud_rate"), "query_id": q_month["query_id"], "column": "fraud_rate", "row": 0},
                    {
                        "value": last_month.get("fraud_rate"),
                        "query_id": q_month["query_id"],
                        "column": "fraud_rate",
                        "row": max(len(months) - 1, 0),
                    },
                    {
                        "value": last_month.get("n"),
                        "query_id": q_month["query_id"],
                        "column": "n",
                        "row": max(len(months) - 1, 0),
                    },
                ],
            }
        )
    if q_dim and top_seg:
        claims.append(
            {
                "id": "c_segment",
                "text": f"Highest fraud-count segment on dimension {dim}.",
                "sample_size": int(top_seg.get("n") or 0),
                "denominator": top_seg.get("n"),
                "numbers": [
                    {"value": top_seg.get("n"), "query_id": q_dim["query_id"], "column": "n", "row": 0},
                    {"value": top_seg.get("fraud_n"), "query_id": q_dim["query_id"], "column": "fraud_n", "row": 0},
                    {"value": top_seg.get("fraud_rate"), "query_id": q_dim["query_id"], "column": "fraud_rate", "row": 0},
                ],
            }
        )

    asked_new = any(tok in question.lower() for tok in ("new customer", "new customers", "new card", "newly"))
    asked_device = "device" in question.lower()
    outcome = "answered"
    summary = (
        f"{SCRIPTED_BANNER} Overall fraud_n={overall.get('fraud_n')} of n={overall.get('n')}."
    )
    limitations = [
        "Scripted mode runs a fixed schema-agnostic query set; it does not replace a live analyst.",
        "Partial trailing periods must be reviewed by a human.",
    ]
    alternatives = [
        "A rate change can come from mix shift, a single segment, or an incomplete trailing period."
    ]
    if asked_device:
        has_device_id = any(
            any("device" in str(c.get("name")).lower() and "age" not in str(c.get("name")).lower() and "type" not in str(c.get("name")).lower()
                for c in (rel.get("columns") or []))
            or "device" in str(rel.get("name")).lower()
            for rel in snapshot.get("relations") or []
        )
        if not has_device_id:
            outcome = "cannot_answer"
            summary = (
                f"{SCRIPTED_BANNER} The schema has no device identifier or devices table, "
                "so a shared-device question cannot be answered."
            )
            limitations.append("No device fingerprint is available to test shared-device concentration.")
    if asked_new and months:
        # Scripted mode does not invent a new-customer definition; it records the limitation.
        limitations.append(
            "Scripted mode does not define 'new customer' from first-seen dates; a live analyst should test that premise."
        )

    findings = {
        "outcome": outcome,
        "summary": summary,
        "claims": claims,
        "hypotheses": [
            {"id": "h1", "status": "inconclusive", "statement": "Premise tested with overall and monthly rates.", "evidence_query_ids": [q_overall["query_id"], q_month["query_id"]]},
            {"id": "h2", "status": "inconclusive", "statement": "Alternative segment or missing fields considered.", "evidence_query_ids": [q_dim["query_id"]] if q_dim else []},
        ],
        "alternative_explanations": alternatives,
        "limitations": limitations,
        "scripted": True,
    }
    if inject_fabricated_number:
        findings["claims"][0]["numbers"].append(
            {"value": 9999999, "query_id": q_overall["query_id"], "column": "n", "row": 0}
        )
        findings["summary"] = findings["summary"] + " Hallucinated fraud loss 9999999."
    return save_findings(run_id, findings, runs_dir=runs_dir, strict=not inject_fabricated_number)


def _analyst_prompt(question: str, schema: dict[str, Any], state: dict[str, Any], fix: list[str] | None) -> str:
    return (
        "You are the analyst for a fraud investigation. Reply with ONE JSON object only.\n"
        "Allowed actions: save_plan, sql, simulate_rule, retire_query, save_findings.\n"
        "If a saved query fails audit re-execution, retire_query with query_id and reason, "
        "then run a replacement query. Do not cite a retired query. Query ids are never reused.\n"
        "save_plan fields: hypotheses[{id,statement}], tasks[{id,description}].\n"
        "sql fields: sql, purpose. Query base tables, related tables, and the unified view. "
        "Aggregate one-to-many joins. Do not invent numbers.\n"
        "save_findings fields: outcome (answered|cannot_answer|premise_false), summary, "
        "claims[{id,text,sample_size,denominator,numbers[{value,query_id,column,row}]}], "
        "hypotheses, alternative_explanations, limitations, optional proposed_rule.\n"
        "Every number must cite a saved query_id.\n"
        "Plan items may be strings or objects. Findings claims and hypotheses must be objects.\n"
        "Keep raw rule metrics. If maturity is unknown, say it is unknown and do not call the remainder mature. "
        "Use mature-only metrics only when the simulation returns them. Do not invent maturity-adjusted precision.\n"
        "If holdout overlaps the discovery period, say so.\n"
        f"Question: {question}\n"
        f"Schema: {json.dumps(schema, default=str)[:3500]}\n"
        f"State: {json.dumps(state, default=str)[:2500]}\n"
        f"Fix instructions: {json.dumps(fix or [])}\n"
    )


def _live_analyst_round(
    run_id: str,
    question: str,
    schema: dict[str, Any],
    *,
    runs_dir: str | Path,
    fix: list[str] | None = None,
) -> dict[str, Any]:
    adapter = get_analyst_adapter()
    history: list[dict[str, str]] = []
    last_sql: list[dict[str, Any]] = []
    findings_saved = False
    for _ in range(adapter.max_rounds):
        state = {
            "run_id": run_id,
            "queries": last_sql[-6:],
            "findings_saved": findings_saved,
        }
        messages = history + [{"role": "user", "content": _analyst_prompt(question, schema, state, fix)}]
        response = adapter.complete(messages)
        history.append({"role": "assistant", "content": response.text})
        action = _extract_json(response.text)
        kind = str(action.get("action") or "")
        if kind == "save_plan":
            save_plan(run_id, action.get("plan") or action, runs_dir=runs_dir)
        elif kind == "sql":
            result = run_investigation_sql(
                run_id,
                str(action.get("sql") or ""),
                purpose=str(action.get("purpose") or ""),
                runs_dir=runs_dir,
            )
            last_sql.append(result)
            history.append({"role": "user", "content": json.dumps(result, default=str)[:1500]})
        elif kind == "simulate_rule":
            simulate_investigation_rule(run_id, action.get("conditions") or [], runs_dir=runs_dir)
        elif kind == "retire_query":
            from fraud_workbench.open_investigation import retire_query

            try:
                retired = retire_query(
                    run_id,
                    str(action.get("query_id") or ""),
                    reason=str(action.get("reason") or "retired after audit failure"),
                    superseded_by=action.get("superseded_by"),
                    runs_dir=runs_dir,
                )
            except Exception as exc:  # noqa: BLE001
                retired = {"ok": False, "error": str(exc)}
            history.append({"role": "user", "content": json.dumps(retired, default=str)[:1500]})
        elif kind == "save_findings":
            saved = save_findings(run_id, action.get("findings") or action, runs_dir=runs_dir, strict=True)
            findings_saved = bool(saved.get("ok"))
            if findings_saved:
                return {"ok": True, "adapter_rounds": adapter.rounds_used, "tokens": adapter.tokens_used, "cost_usd": adapter.cost_used}
            history.append({"role": "user", "content": json.dumps(saved, default=str)[:1500]})
        else:
            history.append({"role": "user", "content": "Unknown action. Use save_plan, sql, simulate_rule, or save_findings."})
    return {
        "ok": findings_saved,
        "error": None if findings_saved else "analyst round cap reached before findings were saved",
        "adapter_rounds": adapter.rounds_used,
        "tokens": adapter.tokens_used,
        "cost_usd": adapter.cost_used,
    }


def _live_auditor_checks(run_id: str, question: str, *, runs_dir: str | Path) -> dict[str, Any]:
    adapter = get_auditor_adapter()
    if adapter.provider == "mock":
        # Scripted auditor check query: re-count the fact grain.
        meta = load_metadata(run_dir_for(run_id, runs_dir))
        schema = load_schema_map(meta["schema_map_path"])
        result = run_investigation_sql(
            run_id,
            f'SELECT COUNT(*) AS n FROM {quote_ident(schema.base_table)}',
            purpose="auditor grain check",
            role="auditor",
            runs_dir=runs_dir,
        )
        return {"provider": "scripted", "check_query": result, "scripted": True}
    run_dir = run_dir_for(run_id, runs_dir)
    findings = json.loads((run_dir / "findings.json").read_text(encoding="utf-8"))
    prompt = (
        "You are the independent auditor. Isolated context only. "
        "You may request one read-only check query. Reply with JSON "
        '{"action":"sql","sql":"...","purpose":"..."} or {"action":"done"}.\n'
        f"Question: {question}\nFindings summary: {findings.get('summary')}\n"
        f"Outcome: {findings.get('outcome')}"
    )
    try:
        response = adapter.complete([{"role": "user", "content": prompt}])
        action = _extract_json(response.text)
    except (LLMCapError, LLMConfigError, ValueError, json.JSONDecodeError) as exc:
        return {"provider": adapter.provider, "error": str(exc)}
    if action.get("action") == "sql":
        result = run_investigation_sql(
            run_id,
            str(action.get("sql") or ""),
            purpose=str(action.get("purpose") or "auditor check"),
            role="auditor",
            runs_dir=runs_dir,
        )
        return {"provider": adapter.provider, "check_query": result}
    return {"provider": adapter.provider, "action": "done"}


def run_open_investigation(
    question: str,
    db_path: str | Path,
    schema_map_path: str | Path,
    *,
    runs_dir: str | Path = "runs",
    max_retries: int = 2,
    scripted: bool | None = None,
    inject_fabricated_number: bool = False,
    maturity_window_days: int | None = None,
    maturity_status: str | None = None,
) -> dict[str, Any]:
    analyst = get_analyst_adapter()
    use_scripted = analyst.provider == "mock" if scripted is None else scripted
    started = start_investigation(
        question,
        db_path,
        schema_map_path,
        runs_dir=runs_dir,
        mode="scripted" if use_scripted else "live",
        scripted=use_scripted,
        maturity_window_days=maturity_window_days,
        maturity_status=maturity_status,
    )
    run_id = started["run_id"]
    run_dir = Path(started["run_dir"])
    schema_snapshot = started["schema"]
    attempts: list[dict[str, Any]] = []
    max_attempts = max(1, int(max_retries) + 1)
    final_audit: dict[str, Any] | None = None
    fabricated = inject_fabricated_number

    for attempt_idx in range(1, max_attempts + 1):
        if use_scripted:
            analyst_result = _scripted_analyst(
                run_id,
                question,
                runs_dir=runs_dir,
                inject_fabricated_number=fabricated,
            )
        else:
            try:
                analyst_result = _live_analyst_round(
                    run_id,
                    question,
                    schema_snapshot,
                    runs_dir=runs_dir,
                    fix=(final_audit or {}).get("fix_instructions") if final_audit else None,
                )
            except (LLMCapError, LLMConfigError) as exc:
                analyst_result = {"ok": False, "error": str(exc), "capped": True}

        auditor_checks = _live_auditor_checks(run_id, question, runs_dir=runs_dir)
        audit = audit_open_investigation(run_dir, goal=question, live_commentary=not use_scripted)
        attempt = {
            "attempt": attempt_idx,
            "verdict": audit["verdict"],
            "failed_assertions": audit.get("failed_assertions") or [],
            "fix_instructions": audit.get("fix_instructions") or [],
            "analyst": analyst_result,
            "auditor_checks": auditor_checks,
            "scripted": use_scripted,
        }
        attempts.append(attempt)
        final_audit = audit
        attempt_dir = run_dir / "attempts" / f"attempt_{attempt_idx:02d}"
        attempt_dir.mkdir(parents=True, exist_ok=True)
        write_json(attempt_dir / "audit_report.json", audit)
        if audit["verdict"] == "PASS":
            break
        fabricated = False
        if attempt_idx >= max_attempts:
            break

    assert final_audit is not None
    write_json(run_dir / "attempts.json", attempts)
    return {
        "run_id": run_id,
        "run_dir": str(run_dir),
        "verdict": final_audit["verdict"],
        "attempts": attempts,
        "audit": final_audit,
        "approval_required": True,
        "scripted": use_scripted,
        "scripted_label": SCRIPTED_BANNER if use_scripted else None,
        "outcome": (json.loads((run_dir / "findings.json").read_text(encoding="utf-8")).get("outcome")
                    if (run_dir / "findings.json").exists() else None),
    }
