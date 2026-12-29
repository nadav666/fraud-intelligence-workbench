"""Write structured JSON and readable Markdown reports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_json(path: str | Path, payload: Any) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    return out


def write_text(path: str | Path, text: str) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    return out


HUMAN_APPROVAL_CHECKLIST = """## Human approval checklist

- [ ] Integrity FAIL checks were treated as blockers; WARN items such as partial periods were reviewed
- [ ] Investigation findings and SQL evidence were reviewed against the warehouse
- [ ] Every proposed rule is still `needs_review` and has not been applied
- [ ] Holdout metrics, false positives, and Net Benefit were reviewed
- [ ] Adversarial caveats were reviewed, including concentration, partial-period distortion, and target/decision leakage
- [ ] A human recorded approve / reject / needs_review with a rationale

Awaiting human approval. No rule has been applied.
"""


def human_approval_checklist() -> str:
    return HUMAN_APPROVAL_CHECKLIST.strip()


def questions_markdown(questions: list[dict[str, Any]]) -> str:
    lines = ["# Clarifying questions", ""]
    if not questions:
        lines.append("No clarifying questions.")
        return "\n".join(lines)
    for q in questions:
        lines.append(f"## {q.get('id', 'question')}")
        lines.append("")
        lines.append(str(q.get("prompt", "")))
        options = q.get("options") or []
        if options:
            lines.append("")
            for opt in options:
                lines.append(f"- {opt}")
        lines.append("")
    return "\n".join(lines)
