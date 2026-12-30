"""Detect queries that saw post-cutoff data before a rule was chosen."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
MONTH_RE = re.compile(r"\d{4}-\d{2}")
ASOF_RE = re.compile(
    r"(?:<=|as of|as-of|known on)\s*(?:DATE\s*)?'?(20\d{2}-\d{2}-\d{2})",
    re.IGNORECASE,
)


def _read_json(path: Path) -> Any:
    import json

    return json.loads(path.read_text(encoding="utf-8"))


def infer_discovery_cutoff(run_dir: Path, *, data_end: str | None = None) -> str | None:
    """Return the as-of date used before the forward window, if the queries name one."""
    queries_path = run_dir / "queries.json"
    if not queries_path.exists():
        return None
    counts: dict[str, int] = {}
    for item in _read_json(queries_path):
        if str(item.get("role") or "analyst") == "auditor":
            continue
        if str(item.get("status") or "") == "retired":
            continue
        text = f"{item.get('sql') or ''} {item.get('purpose') or ''}"
        for match in ASOF_RE.findall(text):
            counts[match] = counts.get(match, 0) + 1
        for match in DATE_RE.findall(text):
            if "as of" in text.lower() or "asof" in text.lower() or "<=" in text:
                counts[match] = counts.get(match, 0) + 1
    if not counts:
        return None
    ranked = sorted(counts.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
    cutoff = ranked[0][0]
    if data_end and cutoff >= data_end:
        earlier = [day for day, _n in ranked if day < data_end]
        return earlier[0] if earlier else None
    return cutoff


def _query_detail(run_dir: Path, item: dict[str, Any]) -> dict[str, Any]:
    qid = item.get("query_id") or item.get("id")
    path = run_dir / "queries" / f"{qid}.json"
    if path.exists():
        return _read_json(path)
    return item


def _touches_after_cutoff(detail: dict[str, Any], cutoff: str) -> bool:
    cutoff_month = cutoff[:7]
    for row in detail.get("rows") or detail.get("preview") or []:
        if not isinstance(row, dict):
            continue
        for value in row.values():
            text = str(value)
            for day in DATE_RE.findall(text):
                if day > cutoff:
                    return True
            if re.fullmatch(r"\d{4}-\d{2}", text) and text > cutoff_month:
                return True
    sql = str(detail.get("sql") or "")
    exclusive = re.findall(
        r"(?:ts|timestamp)\s*<\s*(?:TIMESTAMP|DATE)\s*'(\d{4}-\d{2}-\d{2})",
        sql,
        flags=re.IGNORECASE,
    )
    inclusive = re.findall(
        r"(?:ts|timestamp)\s*<=\s*(?:TIMESTAMP|DATE)\s*'(\d{4}-\d{2}-\d{2})",
        sql,
        flags=re.IGNORECASE,
    )
    # ts < the day after the cutoff does not read the later period.
    allowed_exclusive = {
        (datetime.fromisoformat(cutoff).date()).isoformat(),
    }
    next_day = (datetime.fromisoformat(cutoff).date()).toordinal() + 1
    allowed_exclusive.add(datetime.fromordinal(next_day).date().isoformat())
    for day in DATE_RE.findall(sql):
        if day <= cutoff:
            continue
        if day in exclusive and day in allowed_exclusive and day not in inclusive:
            continue
        return True
    upper_bounds = exclusive + inclusive
    if upper_bounds and max(upper_bounds) <= cutoff:
        return False
    if re.search(r"\bfrom\b", sql, flags=re.IGNORECASE) and not upper_bounds:
        # Full-table reads can see the later period even when the result is unlabeled.
        if "where" not in sql.lower():
            return True
    return False


def _rule_choice_time(
    queries: list[dict[str, Any]],
    *,
    cutoff: str,
    conditions: list[dict[str, Any]],
) -> str | None:
    values = [str(c.get("value")) for c in conditions if c.get("value") is not None]
    for item in queries:
        if str(item.get("role") or "analyst") == "auditor":
            continue
        if str(item.get("status") or "") == "retired":
            continue
        sql = str(item.get("sql") or "")
        if not values or not all(value in sql for value in values):
            continue
        if _touches_after_cutoff(item, cutoff):
            return str(item.get("saved_at") or item.get("timestamp") or "")
    return None


def detect_lookahead(
    run_dir: Path,
    *,
    cutoff: str | None,
    conditions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not cutoff:
        return {
            "cutoff": None,
            "queries": [],
            "note": "No discovery cutoff was identified, so look-ahead was not scored.",
        }
    raw = _read_json(run_dir / "queries.json") if (run_dir / "queries.json").exists() else []
    details = [_query_detail(run_dir, item) for item in raw]
    analyst = [
        item
        for item in details
        if str(item.get("role") or "analyst") != "auditor"
        and str(item.get("status") or "") != "retired"
        and str(item.get("query_id") or item.get("id") or "").startswith("q_")
    ]
    analyst.sort(key=lambda item: str(item.get("saved_at") or ""))
    choice_at = _rule_choice_time(analyst, cutoff=cutoff, conditions=conditions or [])
    flagged = []
    for item in analyst:
        saved = str(item.get("saved_at") or "")
        if choice_at and saved >= choice_at:
            continue
        if _touches_after_cutoff(item, cutoff):
            flagged.append(
                {
                    "query_id": item.get("query_id") or item.get("id"),
                    "saved_at": saved,
                    "purpose": item.get("purpose"),
                }
            )
    return {
        "cutoff": cutoff,
        "rule_choice_at": choice_at,
        "queries": flagged,
        "note": (
            "These queries touched data after the discovery cutoff before the rule was chosen."
            if flagged
            else "No pre-choice query touched data after the discovery cutoff."
        ),
    }


def lookahead_limitation(report: dict[str, Any]) -> str | None:
    queries = report.get("queries") or []
    if not queries:
        return None
    ids = ", ".join(str(item.get("query_id")) for item in queries)
    return (
        f"Look-ahead: before the rule was chosen, {ids} touched data after the discovery "
        f"cutoff {report.get('cutoff')}."
    )
