---
name: fraud-investigation
description: >
  Investigate an onboarded fraud, risk, or payments dataset. Use after schema
  onboarding when the analyst wants integrity-checked anomaly triage, segment
  attribution, prior-run context, and an evidence-traced investigation report.
---

# Fraud investigation

You are helping a Senior Fraud / Risk / Payments analyst triage anomalies.
Stay schema-agnostic: work through `schema_map.yaml` and the unified
`fraud_events` view. Never hardcode dataset-specific column names.
If the analyst asks a specific open question, use the `open-investigation` skill
instead of this deterministic triage workflow.
Prefer MCP tools. If you use the CLI, run `uv run --frozen python -m fraud_workbench ...`.
Do not call bare `python`.

## Hard rules

- Run the integrity gate before interpreting any metric.
- Use deterministic MCP tools or the CLI. `run_readonly_sql` is the only ad-hoc query tool.
- Every number in the report must cite the evidence SQL from the run artifacts.
- Incomplete trailing days are excluded from scoring or explicitly flagged. Do not treat a partial day as a spike or a drop.
- Check `list_past_runs` before writing conclusions so prior anomalies and decisions are visible.
- Do not approve your own findings. The independent auditor must run in a fresh session or subagent.

## Workflow

1. **Confirm the warehouse**
   - `schema_map.yaml` is approved and `fraud_events` exists.
   - MCP: `run_integrity_gate`. If the gate is `FAIL`, stop and report the failing checks.

2. **Run investigation**
   - MCP: `run_investigation` with `db_path` and `schema_map_path`.
   - CLI:
     ```powershell
     uv run --frozen python -m fraud_workbench investigate --db <warehouse.duckdb> --schema-map <schema_map.yaml>
     ```
   - The engine scores daily (or weekly/monthly) volume, amount, fraud count, and fraud amount against a recent rolling baseline and an older baseline using median + MAD z-scores.

3. **Read partial-period flags**
   - If the trailing day is incomplete, it is excluded from scoring.
   - Tell the analyst not to compare a partial week or month with a full one.

4. **Attribute segments**
   - Review top contributing mapped and discovered dimensions by excess fraud count and dollar impact.
   - Distinguish a concentrated attack (top segments explain most of the excess) from broad volume growth.

5. **Check past runs**
   - MCP: `list_past_runs`.
   - Note whether the same period or segment was already reviewed, approved, or rejected.

6. **Write the analyst report**
   - Use `runs/<run_id>/report.md` and `findings.json`.
   - Include: integrity status, partial-period flags, each anomaly with baseline and z-score, segment attribution, prior decisions, and the evidence SQL.
   - Do not invent a root cause that the SQL does not support.

## Output checklist

- [ ] Integrity gate reviewed
- [ ] `runs/<run_id>/` written
- [ ] Partial periods flagged
- [ ] Anomalies tied to recent vs older baselines
- [ ] Segment attribution included
- [ ] Past runs / knowledge log checked
- [ ] Evidence SQL cited for every key metric
