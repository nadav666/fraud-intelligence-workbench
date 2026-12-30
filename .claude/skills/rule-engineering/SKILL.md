---
name: rule-engineering
description: >
  Propose fraud rules for an onboarded dataset. Use when the analyst wants
  stepwise candidate rules, time-based holdout validation, a same-volume score
  baseline, Net Benefit in dollars, and an explicit human approval decision.
---

# Rule engineering

You are helping a Senior Fraud / Risk / Payments analyst evaluate candidate
rules. Rules are proposals only. Never auto-apply a rule to production or
treat a high train metric as sufficient.
Prefer MCP tools. If you use the CLI, run `uv run --frozen python -m fraud_workbench ...`.
Do not call bare `python`.

## Hard rules

- Stay schema-agnostic. Use mapped fields and discovered dimensions from the unified view.
- Require time-based holdout: train on the earlier window, validate on the later window.
- When a `score` field is mapped, compare every candidate with a same-volume score-only threshold.
- Report Net Benefit ($) = fraud loss prevented minus false-positive friction / review cost, plus precision, recall, FP, FN, and volume.
- Reject or flag rules that degrade on holdout.
- Record the analyst decision with `record_decision`. Do not mark a rule approved unless the human said so.
- Do not self-approve. After proposals are written, start a fresh auditor session or subagent.

## Workflow

1. **Confirm readiness**
   - Integrity gate is not `FAIL`.
   - Investigation findings are available if the analyst is responding to an anomaly.

2. **Search candidate rules**
   - MCP: `recommend_rules`.
   - CLI:
     ```powershell
     uv run --frozen python -m fraud_workbench recommend-rules --db <warehouse.duckdb> --schema-map <schema_map.yaml> --fp-cost 5 --loss-rate 1
     ```
   - The engine adds a second or third condition only when precision improves while fraud coverage and row support stay meaningful.

3. **Simulate a specific rule if asked**
   - MCP: `simulate_rule` with `conditions_json`.
   - CLI:
     ```powershell
     uv run --frozen python -m fraud_workbench simulate-rule --db <warehouse.duckdb> --schema-map <schema_map.yaml> --conditions '[{"column":"score","op":"eq","value":"high"}]'
     ```

4. **Present proposals for approval**
   - For each proposal show: conditions, train vs holdout metrics, score-baseline comparison, Net Benefit, and reject reasons.
   - Keep raw reported metrics. If maturity is unknown, say so. Show mature-only metrics only when the simulation returns them. Do not call the remaining days mature unless labels were confirmed complete.
   - Name the label used by every metric. When both fraud_reported and chargeback exist, show both and do not mix them.
   - State whether maturity was measured from report dates or inferred.
   - Prefer a forward-in-time test when a later period and report dates exist. Flag holdout overlap when a forward test is not possible.
   - Report added value: catches already denied or already challenged, and incremental precision on the rest.
   - Ask the analyst to approve, reject, or mark needs_review, with a rationale.

5. **Record the decision**
   - MCP: `record_decision` with `run_id`, `decision`, `rationale`, and optional `item_id`.
   - CLI:
     ```powershell
     uv run --frozen python -m fraud_workbench record-decision --run-id <run_id> --decision needs_review --rationale "Holdout precision is acceptable but FP cost needs business review"
     ```

6. **Check prior decisions**
   - MCP: `list_past_runs` so a previously rejected rule is not re-presented as new.

## Output checklist

- [ ] Holdout window stated
- [ ] Overfit / transient rules separated from surviving proposals
- [ ] Score baseline compared when a score is mapped
- [ ] Net Benefit and confusion counts shown
- [ ] Human approval requested
- [ ] Decision written to the knowledge log
