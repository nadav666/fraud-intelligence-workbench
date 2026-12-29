"""Independent auditor with seven mandatory quality gates.

The auditor runs in an isolated context. It receives only the original goal,
schema_map.yaml, the DuckDB path, and saved run artifacts. It never reads an
analyst conversation, scratchpad, or other writer-side notes.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb

from fraud_workbench.db import connect, fetch_dicts, quote_ident
from fraud_workbench.integrity import run_integrity_gate
from fraud_workbench.llm.adapter import LLMCapError, LLMConfigError, get_auditor_adapter
from fraud_workbench.metrics import amount_expr, fraud_expr, period_trunc_sql
from fraud_workbench.reports import write_json, write_text
from fraud_workbench.rules import RuleCostConfig, evaluate_rule, rule_predicate
from fraud_workbench.runs import schema_map_hash, utc_now
from fraud_workbench.paths import resolve_user_path
from fraud_workbench.schema_map import SchemaMap, load_schema_map
from fraud_workbench.views import create_unified_view
from fraud_workbench.evidence import EvidenceLog

GATE_IDS = (
    "data_integrity",
    "sql_validation",
    "reproducibility",
    "evidence_traceability",
    "fraud_logic",
    "adversarial_review",
    "human_approval",
)

ALLOWED_ARTIFACTS = {
    "metadata.json",
    "findings.json",
    "queries.json",
    "report.md",
    "executive_report.md",
    "executive_report.json",
    "integrity_report.json",
    "integrity_report.md",
    "goal.txt",
    "audit_report.json",
    "audit_report.md",
}

IGNORED_WRITER_FILES = {
    "scratchpad.md",
    "conversation.json",
    "analyst_notes.md",
    "messages.json",
    "transcript.md",
}

DATE_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?)?"
)
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])"
    r"\$?"
    r"-?"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)"
    r"(?:\.\d+)?"
    r"(?:[eE][+-]?\d+)?"
    r"%?"
    r"(?![A-Za-z0-9_])"
)
DECISION_COLUMNS = {"status", "decision"}
REQUIRED_METADATA = (
    "run_id",
    "kind",
    "dataset_name",
    "schema_map_path",
    "schema_map_hash",
    "timestamp",
    "db_path",
)
FORMATS = (".0f", ".1f", ".2f", ".3f", ".4f", ".2g", ".3g", ".4g", ".6g")


@dataclass
class GateResult:
    gate: str
    status: str
    summary: str
    failed_assertions: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate": self.gate,
            "status": self.status,
            "summary": self.summary,
            "failed_assertions": self.failed_assertions,
            "details": self.details,
        }


@dataclass
class AuditContext:
    goal: str
    schema_map_path: Path
    db_path: Path
    run_dir: Path
    schema: SchemaMap
    metadata: dict[str, Any]
    findings: dict[str, Any]
    queries: list[dict[str, Any]]
    report_markdown: str
    integrity_report: dict[str, Any] | None
    loaded_files: list[str]


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _safe_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number):
            return None
        return number
    text = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return number


def _close(a: float, b: float) -> bool:
    if not math.isfinite(a) or not math.isfinite(b):
        return False
    return abs(a - b) <= max(1e-6, 1e-9 * max(abs(a), abs(b)))


def _format_aliases(value: float) -> set[float]:
    aliases = {float(value)}
    for fmt in FORMATS:
        try:
            aliases.add(float(format(value, fmt)))
        except (ValueError, OverflowError):
            continue
    if 0.0 <= value <= 1.0:
        aliases.add(float(round(value * 100.0)))
        aliases.add(float(round(value * 100.0, 1)))
    return aliases


def collect_traceable_numbers(payload: Any) -> tuple[set[float], set[str]]:
    """Collect numeric facts and date strings from nested artifacts."""
    numbers: set[float] = set()
    dates: set[str] = set()

    def walk(node: Any) -> None:
        if node is None or isinstance(node, bool):
            return
        if isinstance(node, (int, float)):
            value = _safe_float(node)
            if value is not None:
                numbers.update(_format_aliases(value))
            return
        if isinstance(node, str):
            if re.fullmatch(r"[0-9a-fA-F]{64}", node.strip()):
                return
            for match in DATE_RE.findall(node):
                dates.add(match[:10])
                dates.add(match)
            for match in NUMBER_RE.findall(node):
                value = _safe_float(match)
                if value is not None:
                    numbers.update(_format_aliases(value))
            return
        if isinstance(node, dict):
            for key, value in node.items():
                walk(key)
                walk(value)
            return
        if isinstance(node, (list, tuple)):
            numbers.update(_format_aliases(float(len(node))))
            for item in node:
                walk(item)

    walk(payload)
    return numbers, dates


def extract_report_dates(markdown: str) -> list[str]:
    return DATE_RE.findall(markdown)


def extract_report_numbers(markdown: str) -> list[tuple[str, float]]:
    """Extract standalone numeric claims, ignoring identifiers and ISO dates."""
    stripped = DATE_RE.sub(" ", markdown)
    claims: list[tuple[str, float]] = []
    for raw in NUMBER_RE.findall(stripped):
        value = _safe_float(raw)
        if value is None:
            continue
        claims.append((raw, value))
    return claims


def _investigation_block(findings: dict[str, Any]) -> dict[str, Any] | None:
    if findings.get("kind") == "workflow":
        return findings.get("investigation")
    if "anomalies" in findings and "series" in findings:
        return findings
    return None


def _rules_block(findings: dict[str, Any]) -> dict[str, Any] | None:
    if findings.get("kind") == "workflow":
        return findings.get("rules")
    if "proposals" in findings and "windows" in findings:
        return findings
    return None


def leakage_proposals(rules: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not rules:
        return []
    flagged = []
    for proposal in rules.get("proposals") or []:
        columns = {str(c.get("column")) for c in proposal.get("conditions") or []}
        predicate = str(proposal.get("predicate_sql") or "")
        if columns & DECISION_COLUMNS or '"status"' in predicate or '"decision"' in predicate:
            flagged.append(proposal)
    return flagged


def adversarial_challenges(
    findings: dict[str, Any],
    integrity: dict[str, Any] | None,
    schema: SchemaMap,
) -> list[dict[str, Any]]:
    challenges: list[dict[str, Any]] = []
    investigation = _investigation_block(findings) or {}
    rules = _rules_block(findings)
    partial = (investigation.get("partial_periods") or (rules or {}).get("partial_periods") or {})
    flags = partial.get("flags") or []
    if flags or (integrity and integrity.get("overall_status") == "WARN"):
        challenges.append(
            {
                "id": "partial_period_distortion",
                "severity": "review",
                "summary": (
                    "Partial or incomplete trailing periods can distort volume and fraud "
                    "rates. Confirm incomplete windows were excluded or explicitly flagged."
                ),
                "evidence": flags,
            }
        )

    concentrated = []
    broad = []
    for attr in investigation.get("attributions") or []:
        pattern = attr.get("overall_pattern")
        if pattern == "concentrated":
            concentrated.append(attr.get("period"))
        elif pattern == "broad":
            broad.append(attr.get("period"))
        for dim in attr.get("dimensions") or []:
            top = (dim.get("top_segments") or [{}])[0]
            share = float(dim.get("top3_excess_fraud_share") or 0.0)
            if share >= 0.6 and top:
                concentrated.append(
                    f"{attr.get('period')}:{dim.get('dimension')}={top.get('segment')}"
                )
    if concentrated:
        challenges.append(
            {
                "id": "single_entity_concentration",
                "severity": "review",
                "summary": (
                    "Excess fraud is concentrated in a small set of segments. A single-entity "
                    "or single-merchant spike is an alternative explanation to a portfolio-wide attack."
                ),
                "evidence": concentrated[:12],
            }
        )
    if broad:
        challenges.append(
            {
                "id": "broad_volume_growth",
                "severity": "review",
                "summary": (
                    "Some flagged periods look broad rather than targeted. Check whether fraud "
                    "rose with overall volume instead of a focused attack."
                ),
                "evidence": broad[:12],
            }
        )

    leaked = leakage_proposals(rules)
    if leaked:
        challenges.append(
            {
                "id": "target_decision_leakage",
                "severity": "review",
                "summary": (
                    "One or more recommended rules use a mapped status or decision column. "
                    "A post-decision value such as status = rejected can leak the outcome and "
                    "create a circular rule. A human must review this before any approval."
                ),
                "evidence": [
                    {
                        "rule_id": p.get("rule_id"),
                        "predicate_sql": p.get("predicate_sql"),
                        "conditions": p.get("conditions"),
                    }
                    for p in leaked
                ],
            }
        )
    elif schema.fields.get("status") is not None or schema.fields.get("decision") is not None:
        challenges.append(
            {
                "id": "decision_field_available",
                "severity": "note",
                "summary": (
                    "A status or decision field is mapped. Confirm no recommended rule treats a "
                    "post-decision outcome as an independent fraud signal."
                ),
                "evidence": [],
            }
        )
    return challenges


def load_audit_context(
    run_dir: str | Path,
    *,
    goal: str | None = None,
    schema_map_path: str | Path | None = None,
    db_path: str | Path | None = None,
) -> AuditContext:
    root = resolve_user_path(run_dir)
    if not root.exists():
        raise FileNotFoundError(f"Run directory not found: {root}")

    loaded: list[str] = []

    def load_if(name: str) -> Path | None:
        path = root / name
        if path.exists() and name in ALLOWED_ARTIFACTS:
            loaded.append(name)
            return path
        return None

    meta_path = load_if("metadata.json")
    if meta_path is None:
        raise FileNotFoundError(f"metadata.json missing in {root}")
    metadata = _read_json(meta_path)

    findings_path = load_if("findings.json")
    findings = _read_json(findings_path) if findings_path else {}
    queries_path = load_if("queries.json")
    queries = _read_json(queries_path) if queries_path else list(findings.get("evidence") or [])

    report_path = load_if("executive_report.md") or load_if("report.md")
    report_markdown = report_path.read_text(encoding="utf-8") if report_path else ""

    integrity_path = load_if("integrity_report.json")
    integrity_report = _read_json(integrity_path) if integrity_path else None

    goal_path = load_if("goal.txt")
    resolved_goal = goal or (
        goal_path.read_text(encoding="utf-8").strip() if goal_path else metadata.get("goal") or ""
    )

    resolved_schema = resolve_user_path(schema_map_path or metadata.get("schema_map_path") or "")
    if not resolved_schema.exists():
        raise FileNotFoundError(f"schema_map.yaml not found: {resolved_schema}")
    resolved_db = resolve_user_path(db_path or metadata.get("db_path") or "")
    if not resolved_db.exists():
        raise FileNotFoundError(f"DuckDB warehouse not found: {resolved_db}")

    # Explicitly ignore writer-side files even if present.
    for ignored in IGNORED_WRITER_FILES:
        _ = (root / ignored).exists()

    return AuditContext(
        goal=resolved_goal,
        schema_map_path=resolved_schema,
        db_path=resolved_db,
        run_dir=root,
        schema=load_schema_map(resolved_schema),
        metadata=metadata,
        findings=findings,
        queries=queries if isinstance(queries, list) else [],
        report_markdown=report_markdown,
        integrity_report=integrity_report,
        loaded_files=loaded,
    )


def _period_metrics_sql(schema: SchemaMap, period: str = "day") -> str:
    trunc = period_trunc_sql(period)
    fraud = fraud_expr(schema)
    amt = amount_expr()
    view = quote_ident(schema.view_name)
    return f"""
        SELECT
          {trunc} AS period,
          COUNT(*) AS volume,
          SUM({amt}) AS amount,
          SUM({fraud}) AS fraud_count,
          SUM(CASE WHEN {fraud} = 1 THEN {amt} ELSE 0 END) AS fraud_amount
        FROM {view}
        WHERE "timestamp" IS NOT NULL
        GROUP BY 1
        ORDER BY 1
    """


def _totals_sql(schema: SchemaMap) -> tuple[str, str]:
    base = schema.base_table
    amount_map = schema.fields.get("amount")
    view_sql = f"""
        SELECT COUNT(*) AS n, SUM({amount_expr()}) AS total_amount
        FROM {quote_ident(schema.view_name)}
    """
    if amount_map is None:
        base_sql = f'SELECT COUNT(*) AS n, NULL AS total_amount FROM {quote_ident(base)}'
    else:
        base_sql = (
            f'SELECT COUNT(*) AS n, SUM(TRY_CAST({quote_ident(amount_map.column)} AS DOUBLE)) '
            f'AS total_amount FROM {quote_ident(base)}'
        )
    return base_sql, view_sql


def _canon_row(row: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    items = []
    for key, value in row.items():
        number = _safe_float(value)
        if number is not None and not isinstance(value, str):
            items.append((str(key), f"{number:.8g}"))
        else:
            items.append((str(key), str(value)[:19] if value is not None else ""))
    return tuple(sorted(items))


def _row_in_live(recorded: dict[str, Any], live: list[dict[str, Any]]) -> bool:
    for candidate in live:
        if _row_mismatch(recorded, candidate) is None:
            return True
    return False


def _compare_rows(recorded: Any, live: list[dict[str, Any]]) -> str | None:
    if isinstance(recorded, dict) and recorded.get("truncated"):
        if int(recorded.get("row_count") or 0) != len(live):
            return (
                f"truncated query row_count {recorded.get('row_count')} "
                f"!= re-executed {len(live)}"
            )
        preview = recorded.get("preview") or []
        for row in preview:
            if not _row_in_live(row, live):
                return f"truncated preview row not found in live result: {row}"
        return None
    if not isinstance(recorded, list):
        return None
    if len(recorded) != len(live):
        return f"row count {len(recorded)} != re-executed {len(live)}"
    live_sorted = sorted(live, key=_canon_row)
    recorded_sorted = sorted(recorded, key=_canon_row)
    for idx, row in enumerate(recorded_sorted):
        mismatch = _row_mismatch(row, live_sorted[idx])
        if mismatch:
            return f"row {idx}: {mismatch}"
    return None


def _row_mismatch(recorded: dict[str, Any], live: dict[str, Any]) -> str | None:
    for key, value in recorded.items():
        if key not in live:
            continue
        left = _safe_float(value)
        right = _safe_float(live[key])
        if left is not None and right is not None:
            if not _close(left, right) and abs(left - right) > 1e-4:
                return f"{key} recorded {value} != live {live[key]}"
        elif str(value)[:19] != str(live[key])[:19] and str(value) != str(live[key]):
            # timestamps may differ in formatting; compare prefixes when both look temporal
            if str(value)[:10] != str(live[key])[:10]:
                return f"{key} recorded {value} != live {live[key]}"
    return None


def gate_data_integrity(
    ctx: AuditContext,
    live_integrity: dict[str, Any],
) -> GateResult:
    failed: list[str] = []
    persisted = ctx.integrity_report
    if persisted is None and ctx.metadata.get("kind") == "workflow":
        failed.append("workflow run is missing integrity_report.json")
    status = live_integrity.get("overall_status")
    if status == "FAIL":
        failed.append("integrity gate overall_status is FAIL; approval is blocked")
        for check in live_integrity.get("checks") or []:
            if check.get("status") == "FAIL":
                failed.append(f"integrity check {check.get('name')} FAIL: {check.get('summary')}")
    if persisted and persisted.get("overall_status") == "FAIL" and status != "FAIL":
        failed.append("persisted integrity report is FAIL but live re-run did not reproduce FAIL")
    report = ctx.report_markdown.lower()
    warn_checks = [c for c in live_integrity.get("checks") or [] if c.get("status") == "WARN"]
    if warn_checks:
        surfaced = any(
            token in report
            for token in ("partial", "incomplete", "warn", "trailing")
        )
        if not surfaced:
            failed.append(
                "integrity WARNs such as partial periods are not surfaced in the report"
            )
        for check in warn_checks:
            if check.get("name") == "timestamp_range_and_partial_period":
                flags = (check.get("details") or {}).get("flags") or []
                if flags and not any(
                    token in report for token in ("partial", "incomplete", "trailing")
                ):
                    failed.append(
                        "partial-period WARN flags are not surfaced in the report: "
                        + "; ".join(str(f) for f in flags)
                    )
    gate_status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="data_integrity",
        status=gate_status,
        summary=(
            "Integrity gate ran independently; FAILs block approval and WARNs must be surfaced."
            if gate_status == "PASS"
            else "Integrity gate failed or WARNs were not surfaced."
        ),
        failed_assertions=failed,
        details={
            "live_overall_status": status,
            "persisted_overall_status": None if persisted is None else persisted.get("overall_status"),
            "warn_checks": [c.get("name") for c in warn_checks],
        },
    )


def gate_sql_validation(
    ctx: AuditContext,
    con: duckdb.DuckDBPyConnection,
) -> GateResult:
    failed: list[str] = []
    schema = ctx.schema
    base_sql, view_sql = _totals_sql(schema)
    base = fetch_dicts(con, base_sql)[0]
    view = fetch_dicts(con, view_sql)[0]
    base_n = int(base["n"] or 0)
    view_n = int(view["n"] or 0)
    if base_n != view_n:
        failed.append(
            f"JOIN fan-out or double-counting: base rows {base_n} != view rows {view_n}"
        )
    if base.get("total_amount") is not None and view.get("total_amount") is not None:
        if abs(float(base["total_amount"]) - float(view["total_amount"])) > 1e-4:
            failed.append(
                f"dollar totals diverge: base {base['total_amount']} != view {view['total_amount']}"
            )

    investigation = _investigation_block(ctx.findings)
    if investigation and investigation.get("series"):
        live_series = fetch_dicts(con, _period_metrics_sql(schema, investigation.get("period") or "day"))
        recorded_fraud = sum(float(r.get("fraud_count") or 0) for r in investigation["series"])
        live_fraud = sum(float(r.get("fraud_count") or 0) for r in live_series)
        recorded_amount = sum(float(r.get("amount") or 0) for r in investigation["series"])
        live_amount = sum(float(r.get("amount") or 0) for r in live_series)
        if not _close(recorded_fraud, live_fraud) and abs(recorded_fraud - live_fraud) > 1e-4:
            failed.append(
                f"stale fraud_count total: recorded {recorded_fraud} != live {live_fraud}"
            )
        if not _close(recorded_amount, live_amount) and abs(recorded_amount - live_amount) > 1e-3:
            failed.append(
                f"stale amount total: recorded {recorded_amount} != live {live_amount}"
            )

    reexecuted = 0
    key_names = {"period_metrics", "rule_daily_periods", "daily_periods"}
    candidates = []
    for item in ctx.queries:
        sql = str(item.get("sql") or "").strip()
        if not sql:
            continue
        start = sql.split(None, 1)[0].upper()
        if start not in {"SELECT", "WITH"}:
            continue
        if item.get("name") in key_names or reexecuted < 8:
            candidates.append(item)
    seen: set[str] = set()
    for item in candidates:
        name = str(item.get("name") or "")
        sql = str(item.get("sql") or "")
        key = name + "|" + sql
        if key in seen:
            continue
        seen.add(key)
        try:
            live = fetch_dicts(con, sql)
        except Exception as exc:  # noqa: BLE001 - auditor records the failure
            failed.append(f"could not re-execute query {name}: {exc}")
            continue
        mismatch = _compare_rows(item.get("result"), live)
        if mismatch:
            failed.append(f"query {name} stale or mismatched: {mismatch}")
        reexecuted += 1
        if reexecuted >= 12 and name not in key_names:
            break

    if reexecuted == 0 and ctx.queries:
        failed.append("no recorded SQL query could be re-executed")
    if not ctx.queries:
        failed.append("run has no recorded SQL queries to validate")

    gate_status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="sql_validation",
        status=gate_status,
        summary=(
            "Independent SQL re-execution matched recorded counts and dollar totals."
            if gate_status == "PASS"
            else "SQL validation found stale figures, fan-out, or mismatched query results."
        ),
        failed_assertions=failed,
        details={
            "base_rows": base_n,
            "view_rows": view_n,
            "base_amount": base.get("total_amount"),
            "view_amount": view.get("total_amount"),
            "queries_reexecuted": reexecuted,
        },
    )


def gate_reproducibility(
    ctx: AuditContext,
    con: duckdb.DuckDBPyConnection,
) -> GateResult:
    failed: list[str] = []
    meta = ctx.metadata
    for key in REQUIRED_METADATA:
        if not meta.get(key):
            failed.append(f"metadata missing {key}")
    if not meta.get("parameters") and meta.get("kind") in {"investigate", "recommend-rules", "workflow"}:
        # parameters may live in findings for older runs
        findings_params = (
            ctx.findings.get("parameters")
            or (_investigation_block(ctx.findings) or {}).get("parameters")
            or (_rules_block(ctx.findings) or {}).get("cost_config")
        )
        if not findings_params:
            failed.append("run parameters are missing from metadata and findings")
    if not ctx.queries:
        failed.append("query list is empty")
    live_hash = schema_map_hash(ctx.schema_map_path)
    if meta.get("schema_map_hash") and meta.get("schema_map_hash") != live_hash:
        failed.append("schema_map.yaml hash does not match metadata")
    if meta.get("dataset_name") and meta.get("dataset_name") != ctx.schema.dataset_name:
        failed.append("dataset_name in metadata does not match schema_map.yaml")

    investigation = _investigation_block(ctx.findings)
    if investigation and investigation.get("series"):
        live_series = fetch_dicts(
            con, _period_metrics_sql(ctx.schema, investigation.get("period") or "day")
        )
        recorded = {
            str(r.get("period"))[:10]: r for r in investigation["series"]
        }
        live = {str(r.get("period"))[:10]: r for r in live_series}
        if set(recorded) != set(live):
            failed.append("deterministic re-execution produced a different period set")
        else:
            for period, row in recorded.items():
                live_row = live[period]
                for metric in ("volume", "fraud_count"):
                    left = float(row.get(metric) or 0)
                    right = float(live_row.get(metric) or 0)
                    if abs(left - right) > 1e-6:
                        failed.append(
                            f"re-execution mismatch on {period} {metric}: {left} != {right}"
                        )
                        break

    gate_status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="reproducibility",
        status=gate_status,
        summary=(
            "Run metadata is complete and deterministic re-execution matched recorded totals."
            if gate_status == "PASS"
            else "Run metadata is incomplete or re-execution did not match recorded totals."
        ),
        failed_assertions=failed,
        details={
            "schema_map_hash": live_hash,
            "query_count": len(ctx.queries),
            "metadata_keys": sorted(meta.keys()),
        },
    )


def gate_evidence_traceability(ctx: AuditContext) -> GateResult:
    failed: list[str] = []
    artifacts = {
        "findings": ctx.findings,
        "queries": ctx.queries,
        "metadata": ctx.metadata,
        "integrity": ctx.integrity_report or {},
        "goal": ctx.goal,
    }
    numbers, dates = collect_traceable_numbers(artifacts)
    untraceable_dates = []
    for raw in extract_report_dates(ctx.report_markdown):
        day = raw[:10]
        if day not in dates and raw not in dates:
            untraceable_dates.append(raw)
    if untraceable_dates:
        failed.append(
            "untraceable dates in report: " + ", ".join(sorted(set(untraceable_dates))[:12])
        )

    untraceable_numbers = []
    for raw, value in extract_report_numbers(ctx.report_markdown):
        matched = any(_close(value, candidate) for candidate in numbers)
        if not matched:
            untraceable_numbers.append(raw)
    if untraceable_numbers:
        unique = []
        for item in untraceable_numbers:
            if item not in unique:
                unique.append(item)
        failed.append(
            "untraceable numbers in report: " + ", ".join(unique[:20])
        )

    gate_status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="evidence_traceability",
        status=gate_status,
        summary=(
            "Every numeric claim in the Markdown report traces to a JSON fact or SQL output."
            if gate_status == "PASS"
            else "Number audit found figures that do not trace to computed facts."
        ),
        failed_assertions=failed,
        details={
            "traceable_number_count": len(numbers),
            "report_number_count": len(extract_report_numbers(ctx.report_markdown)),
            "untraceable_numbers": untraceable_numbers[:20],
        },
    )


def _metric_mismatch(label: str, recorded: dict[str, Any], live: dict[str, Any]) -> list[str]:
    failed = []
    for key in ("fp", "fn", "tp", "flagged", "precision", "recall", "net_benefit"):
        if key not in recorded:
            failed.append(f"{label} missing {key}")
            continue
        left = float(recorded.get(key) or 0)
        right = float(live.get(key) or 0)
        tol = 1e-6 if key in {"fp", "fn", "tp", "flagged"} else 1e-4
        if abs(left - right) > tol and not _close(left, right):
            failed.append(f"{label} {key} recorded {left} != recomputed {right}")
    return failed


def gate_fraud_logic(
    ctx: AuditContext,
    con: duckdb.DuckDBPyConnection,
) -> GateResult:
    failed: list[str] = []
    rules = _rules_block(ctx.findings)
    investigation = _investigation_block(ctx.findings)
    details: dict[str, Any] = {"rules_present": rules is not None}

    if investigation:
        for anomaly in investigation.get("anomalies") or []:
            if not anomaly.get("flags"):
                failed.append(f"anomaly {anomaly.get('period')} has no scored flags")
            for flag in anomaly.get("flags") or []:
                if flag.get("z") is None or flag.get("metric") is None:
                    failed.append(f"anomaly {anomaly.get('period')} flag is missing z or metric")

    if rules:
        windows = rules.get("windows") or {}
        for key in ("train_start", "train_end", "holdout_start", "holdout_end"):
            if not windows.get(key):
                failed.append(f"rule findings missing holdout window field {key}")
        if windows.get("train_end") and windows.get("holdout_start"):
            if str(windows["holdout_start"]) <= str(windows["train_end"]):
                failed.append("holdout window is not strictly after the train window")
        costs_raw = rules.get("cost_config") or {}
        costs = RuleCostConfig(
            fp_cost=float(costs_raw.get("fp_cost", 5.0)),
            loss_rate=float(costs_raw.get("loss_rate", 1.0)),
        )
        score_mapped = ctx.schema.fields.get("score") is not None
        rejected_ids = {p.get("rule_id") for p in rules.get("rejected") or []}
        evidence = EvidenceLog()
        for proposal in rules.get("proposals") or []:
            rule_id = proposal.get("rule_id")
            if proposal.get("overfit"):
                failed.append(f"{rule_id} is marked overfit but was promoted")
            if proposal.get("status") in {"rejected_overfit", "rejected_economics"}:
                failed.append(f"{rule_id} has a rejected status but appears in proposals")
            if rule_id in rejected_ids:
                failed.append(f"{rule_id} is listed as both proposed and rejected")
            holdout = proposal.get("holdout") or {}
            train = proposal.get("train") or {}
            if holdout.get("precision") is None or holdout.get("recall") is None:
                failed.append(f"{rule_id} is missing holdout precision/recall")
            if train.get("fp") is None or train.get("fn") is None:
                failed.append(f"{rule_id} is missing train FP/FN")
            if score_mapped and not proposal.get("score_baseline_holdout"):
                failed.append(f"{rule_id} is missing same-volume score-baseline comparison")
            conditions = proposal.get("conditions") or []
            try:
                live_train = evaluate_rule(
                    con,
                    ctx.schema,
                    evidence,
                    conditions,
                    start=windows.get("train_start"),
                    end=windows.get("train_end"),
                    costs=costs,
                    label=f"audit_train_{rule_id}",
                )
                live_holdout = evaluate_rule(
                    con,
                    ctx.schema,
                    evidence,
                    conditions,
                    start=windows.get("holdout_start"),
                    end=windows.get("holdout_end"),
                    costs=costs,
                    label=f"audit_holdout_{rule_id}",
                )
            except Exception as exc:  # noqa: BLE001
                failed.append(f"{rule_id} could not be recomputed: {exc}")
                continue
            failed.extend(_metric_mismatch(f"{rule_id} train", train, live_train))
            failed.extend(_metric_mismatch(f"{rule_id} holdout", holdout, live_holdout))
            recorded_pred = proposal.get("predicate_sql")
            if recorded_pred and recorded_pred != rule_predicate(conditions):
                failed.append(f"{rule_id} predicate_sql does not match conditions")
        details["proposal_count"] = len(rules.get("proposals") or [])
        details["score_mapped"] = score_mapped

    if not investigation and not rules:
        failed.append("findings contain neither investigation nor rule results")

    gate_status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="fraud_logic",
        status=gate_status,
        summary=(
            "Fraud metrics, holdout checks, and score-baseline comparisons recomputed cleanly."
            if gate_status == "PASS"
            else "Fraud logic validation found inaccurate or improperly promoted metrics."
        ),
        failed_assertions=failed,
        details=details,
    )


def gate_adversarial_review(
    ctx: AuditContext,
    live_integrity: dict[str, Any],
) -> tuple[GateResult, list[dict[str, Any]]]:
    challenges = adversarial_challenges(ctx.findings, live_integrity, ctx.schema)
    failed: list[str] = []
    report = ctx.report_markdown.lower()
    leaked = leakage_proposals(_rules_block(ctx.findings))
    if leaked:
        if "leakage" not in report and "circular" not in report:
            failed.append(
                "recommended rules use a status/decision column but the report does not "
                "flag target/decision leakage or circularity for human review"
            )
    if any(c["id"] == "partial_period_distortion" for c in challenges):
        if not any(token in report for token in ("partial", "incomplete", "trailing")):
            failed.append("partial-period distortion risk is not discussed in the report")
    if not challenges:
        challenges.append(
            {
                "id": "no_alternative_explanation_triggered",
                "severity": "note",
                "summary": (
                    "No concentration, partial-period, or leakage trigger fired. "
                    "The auditor still requires a human to review residual uncertainty."
                ),
                "evidence": [],
            }
        )
    gate_status = "FAIL" if failed else "PASS"
    result = GateResult(
        gate="adversarial_review",
        status=gate_status,
        summary=(
            "Adversarial review recorded alternative explanations and leakage caveats."
            if gate_status == "PASS"
            else "Adversarial review found an unsurfaced confirmation-bias or leakage risk."
        ),
        failed_assertions=failed,
        details={"challenge_ids": [c["id"] for c in challenges]},
    )
    return result, challenges


def gate_human_approval(ctx: AuditContext) -> GateResult:
    failed: list[str] = []
    rules = _rules_block(ctx.findings)
    if rules:
        if rules.get("approval_required") is False:
            failed.append("rule findings do not require human approval")
        for proposal in rules.get("proposals") or []:
            status = proposal.get("status")
            if status != "needs_review":
                failed.append(
                    f"{proposal.get('rule_id')} status is {status!r}; proposed rules must remain needs_review"
                )
    report = ctx.report_markdown
    tail = "\n".join(report.strip().splitlines()[-40:]).lower()
    if "human approval checklist" not in report.lower():
        failed.append("final report does not contain an explicit human-approval checklist")
    if "awaiting human approval" not in tail and "human approval checklist" not in tail:
        failed.append("final report does not end with the human-approval checklist")
    if "no rule has been applied" not in report.lower() and rules:
        failed.append("final report does not state that no rule has been applied")
    gate_status = "FAIL" if failed else "PASS"
    return GateResult(
        gate="human_approval",
        status=gate_status,
        summary=(
            "Every proposed rule remains needs_review and the report ends with a human-approval checklist."
            if gate_status == "PASS"
            else "Human approval gate failed: a rule was auto-applied or the checklist is missing."
        ),
        failed_assertions=failed,
        details={"proposal_count": 0 if not rules else len(rules.get("proposals") or [])},
    )


def _fix_instructions(gates: list[GateResult]) -> list[str]:
    instructions = []
    mapping = {
        "data_integrity": (
            "Re-run the integrity gate, block approval on FAIL, and surface every WARN "
            "including partial periods in the report."
        ),
        "sql_validation": (
            "Recompute base counts and dollar totals from DuckDB, fix JOIN fan-out, and "
            "replace stale SQL outputs before rewriting the report."
        ),
        "reproducibility": (
            "Rewrite metadata with dataset, schema_map hash, parameters, and the query list, "
            "then re-execute the deterministic engines."
        ),
        "evidence_traceability": (
            "Remove untraceable numbers from the Markdown report and regenerate it from "
            "findings.json and queries.json only."
        ),
        "fraud_logic": (
            "Recompute FP/FN, precision/recall, holdout metrics, and the score baseline. "
            "Do not promote a holdout-failed rule."
        ),
        "adversarial_review": (
            "Add adversarial caveats for concentration, broad volume growth, partial-period "
            "distortion, and any status/decision leakage such as status = rejected."
        ),
        "human_approval": (
            "Reset every proposed rule to needs_review and end the report with the explicit "
            "human-approval checklist."
        ),
    }
    for gate in gates:
        if gate.status == "FAIL":
            instructions.append(mapping[gate.gate])
    return instructions


def audit_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# Independent audit — {report.get('run_id')}",
        "",
        f"- Verdict: **{report['verdict']}**",
        f"- Goal: {report.get('goal') or '(none)'}",
        f"- Dataset: {report.get('dataset_name')}",
        f"- Isolated files loaded: {', '.join(report.get('loaded_files') or [])}",
        "",
        "## Gates",
        "",
    ]
    for gate in report.get("gates") or []:
        lines.append(f"### {gate['gate']} — {gate['status']}")
        lines.append("")
        lines.append(gate.get("summary") or "")
        lines.append("")
        for assertion in gate.get("failed_assertions") or []:
            lines.append(f"- FAIL: {assertion}")
        if gate.get("failed_assertions"):
            lines.append("")
    lines.extend(["## Adversarial challenges", ""])
    for challenge in report.get("adversarial_challenges") or []:
        lines.append(f"- **{challenge.get('id')}**: {challenge.get('summary')}")
    lines.extend(["", "## Fix instructions", ""])
    fixes = report.get("fix_instructions") or []
    if not fixes:
        lines.append("- None. The audit passed.")
    for item in fixes:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def _optional_auditor_commentary(ctx: AuditContext, verdict: str, challenges: list[dict[str, Any]]) -> dict[str, Any]:
    adapter = get_auditor_adapter()
    prompt = (
        "You are an independent fraud-analytics auditor. You receive only the goal, "
        "gate verdict, and adversarial challenges. Do not invent numbers.\n"
        f"Goal: {ctx.goal}\nVerdict: {verdict}\n"
        f"Challenges: {json.dumps(challenges, default=str)[:2000]}"
    )
    try:
        response = adapter.complete([{"role": "user", "content": prompt}])
        return {
            "provider": response.provider,
            "model": response.model,
            "text": response.text,
            "cost_usd": response.cost_usd,
            "tokens": response.input_tokens + response.output_tokens,
        }
    except (LLMCapError, LLMConfigError) as exc:
        return {"provider": adapter.provider, "model": adapter.model, "error": str(exc)}


def audit_run(
    run_dir: str | Path,
    *,
    goal: str | None = None,
    schema_map_path: str | Path | None = None,
    db_path: str | Path | None = None,
    write: bool = True,
) -> dict[str, Any]:
    root = resolve_user_path(run_dir)
    meta_path = root / "metadata.json"
    if meta_path.exists():
        kind = json.loads(meta_path.read_text(encoding="utf-8")).get("kind")
        if kind == "open_investigation":
            from fraud_workbench.investigation_audit import audit_open_investigation

            return audit_open_investigation(
                run_dir,
                goal=goal,
                schema_map_path=schema_map_path,
                db_path=db_path,
                write=write,
            )
    ctx = load_audit_context(
        run_dir,
        goal=goal,
        schema_map_path=schema_map_path,
        db_path=db_path,
    )
    con = connect(ctx.db_path)
    try:
        create_unified_view(con, ctx.schema)
        live_integrity = run_integrity_gate(con, ctx.schema).to_dict()
        gates = [
            gate_data_integrity(ctx, live_integrity),
            gate_sql_validation(ctx, con),
            gate_reproducibility(ctx, con),
            gate_evidence_traceability(ctx),
            gate_fraud_logic(ctx, con),
        ]
        adversarial_gate, challenges = gate_adversarial_review(ctx, live_integrity)
        gates.append(adversarial_gate)
        gates.append(gate_human_approval(ctx))
    finally:
        con.close()

    verdict = "PASS" if all(g.status == "PASS" for g in gates) else "FAIL"
    commentary = _optional_auditor_commentary(ctx, verdict, challenges)
    report = {
        "verdict": verdict,
        "run_id": ctx.metadata.get("run_id") or ctx.run_dir.name,
        "run_dir": str(ctx.run_dir),
        "goal": ctx.goal,
        "dataset_name": ctx.schema.dataset_name,
        "schema_map_path": str(ctx.schema_map_path),
        "schema_map_hash": schema_map_hash(ctx.schema_map_path),
        "db_path": str(ctx.db_path),
        "audited_at": utc_now(),
        "isolated_context": True,
        "loaded_files": ctx.loaded_files,
        "ignored_writer_files": sorted(IGNORED_WRITER_FILES),
        "gates": [g.to_dict() for g in gates],
        "failed_assertions": [a for g in gates for a in g.failed_assertions],
        "adversarial_challenges": challenges,
        "fix_instructions": _fix_instructions(gates),
        "auditor_commentary": commentary,
        "integrity": {
            "overall_status": live_integrity.get("overall_status"),
            "checks": [
                {"name": c.get("name"), "status": c.get("status"), "summary": c.get("summary")}
                for c in live_integrity.get("checks") or []
            ],
        },
    }
    if write:
        write_json(ctx.run_dir / "audit_report.json", report)
        write_text(ctx.run_dir / "audit_report.md", audit_markdown(report))
    return report
