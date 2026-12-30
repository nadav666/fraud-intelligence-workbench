from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
LIVE_RUN = ROOT / "tests" / "fixtures" / "openinv_live_run"
QUERIES = LIVE_RUN / "queries"


def _load_query(query_id: str) -> dict:
    return json.loads((QUERIES / f"{query_id}.json").read_text(encoding="utf-8"))


def _row(query: dict, **equals: object) -> dict:
    matches = [
        row
        for row in query["rows"]
        if all(row.get(key) == value for key, value in equals.items())
    ]
    assert len(matches) == 1, equals
    return matches[0]


def test_readme_example_numbers_match_live_run_fixture() -> None:
    readme = README.read_text(encoding="utf-8")
    q001 = _load_query("q_001")
    q006 = _load_query("q_006")
    q007 = _load_query("q_007")
    q008 = _load_query("q_008")
    q012 = _load_query("q_012")
    a002 = _load_query("a_002")

    asof = _row(q006, rule="03 MERCH_12 & DE")
    october = _row(q007, win="a Oct 1-31 (selection month, full hindsight)", label="fraud_reported")
    forward = _row(q007, win="c Nov1-21 (fraud_reported mature)", label="fraud_reported")
    october_month = _row(q001, month="2026-10")
    failed = _row(q008, win="c Nov1-21", decision="challenge", challenge_result="failed")
    passed = _row(q008, win="c Nov1-21", decision="challenge", challenge_result="passed")
    auditor = _row(a002, rule="base_M12_DE", w="fwd_nov1_21")
    lag_fr = _row(q012, item="fraud_reported lag Jun-Aug")
    lag_cb = _row(q012, item="chargeback lag Jun-Aug")

    assert asof["fr_precision_pct"] == 25.4
    assert october["precision_pct"] == 76.9
    assert october["caught"] == 1730
    assert october["flagged"] == 2249
    assert october_month["max_fr_at"] == "2026-12-10"
    assert lag_fr["max_lag"] == 40
    assert lag_cb["max_lag"] == 60
    assert forward["caught"] == 1434
    assert forward["frauds"] == 1470
    assert forward["recall_pct"] == 97.6
    assert forward["precision_pct"] == 80.2
    assert forward["flagged"] == 1789
    assert forward["caught_denied"] == 11
    assert forward["caught_challenged"] == 124
    assert forward["caught_new"] == 1299
    assert forward["new_non_fraud_alerts"] == 324
    assert failed["fr"] == 68
    assert passed["fr"] == 56
    assert auditor["caught_challenge_failed"] == 68
    assert auditor["caught_challenge_passed"] == 56
    assert failed["fr"] + passed["fr"] == forward["caught_challenged"]

    expected_phrases = [
        "25.4%",
        "76.9%",
        "1,730 of 2,249",
        "2026-12-10",
        "40 days",
        "60 days",
        "1,434 of 1,470",
        "97.6%",
        "80.2%",
        "1,789",
        "| Already denied | 11 |",
        "| Already challenged | 124 |",
        "| Of those challenged, already failed | 68 |",
        "| Of those challenged, passed | 56 |",
        "1,299",
        "324",
        "68 already failed the challenge",
    ]
    for phrase in expected_phrases:
        assert phrase in readme, phrase

    for query_id in ("q_001", "q_006", "q_007", "q_008", "q_012", "a_002"):
        rel = f"tests/fixtures/openinv_live_run/queries/{query_id}.json"
        assert f"]({rel})" in readme
        assert (ROOT / rel).is_file()

    decisions = "tests/fixtures/openinv_live_run/decisions.jsonl"
    assert f"]({decisions})" in readme
    assert (ROOT / decisions).is_file()
    decision = json.loads((ROOT / decisions).read_text(encoding="utf-8").splitlines()[0])
    assert decision["decision"] == "approved"

    assert "C:\\dev\\fraud-intelligence-workbench" not in readme
    assert "git clone https://github.com/nadav666/fraud-intelligence-workbench.git" in readme
    assert "--accept-proposal" in readme
    assert "demo shortcut" in readme
    assert "Several live Claude Code" not in readme
    assert "Live Claude Code sessions via MCP were run on synthetic data" in readme
    assert "Live headless API-adapter loops have not been verified" in readme
    assert readme.count("```mermaid") == 2
    assert "Dataset 1 v2 is the synthetic" in readme.split("## Worked example", 1)[1]


def test_claude_md_matches_readme_verification_and_setup() -> None:
    readme = README.read_text(encoding="utf-8")
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    examples = (ROOT / "examples" / "README.md").read_text(encoding="utf-8")

    for text in (readme, claude):
        assert "Live Claude Code sessions via MCP were run on synthetic data" in text
        assert "Live headless API-adapter loops" in text
        assert "git clone https://github.com/nadav666/fraud-intelligence-workbench.git" in text
        assert "C:\\dev\\fraud-intelligence-workbench" not in text
        assert "Several live Claude Code" not in text
        assert "One live Claude Code investigation has been run" not in text
        assert "Live Claude Code and live API adapters have not been verified" not in text

    assert "demo shortcut" in examples
    assert re.search(r"auto-accepts the proposed mapping", examples)
