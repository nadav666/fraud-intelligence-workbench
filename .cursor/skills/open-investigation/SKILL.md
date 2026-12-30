---
name: open-investigation
description: >
  Run a goal-driven, open-ended fraud investigation from one analyst question.
  Use when the question is specific, such as why a rate rose in a cohort or
  whether shared devices explain a spike. Plan, write read-only SQL, save
  findings whose numbers cite query ids, then hand off to an isolated auditor.
---

# Open investigation

You are the analyst for a Senior Fraud / Risk / Payments analyst. Claude Code
is the primary runtime. Stay schema-agnostic: read the compact investigation
schema, then query base tables, related tables, and `fraud_events`.
Prefer MCP tools. If you use the CLI, run `uv run --frozen python -m fraud_workbench ...`.
Do not call bare `python`.

## Hard rules

- Start with `start_open_investigation`. Save a short plan before querying.
- `run_investigation_sql` is the investigation query tool. It persists every
  query and result with a `query_id`. `run_readonly_sql` does not persist ids.
- Query the columns and related tables the question needs. Do not stay inside
  a narrow canonical view when a related table holds the needed grain.
- Keep SQL read-only. Aggregate one-to-many tables before joining them to the
  fact grain. A fan-out join is rejected.
- Every number in findings must cite `query_id`, `column`, and `row`.
- Plan schema: `hypotheses` and `tasks` are non-empty lists. Each item may be a
  string or an object `{id, statement}` / `{id, description}`.
- Findings schema: `outcome`, a non-empty `summary`, `claims[{id,text,sample_size,denominator,numbers[{value,query_id,column,row}]}]`,
  `hypotheses[{id,status,statement,evidence_query_ids}]`, string lists
  `alternative_explanations` and `limitations`. Invalid shapes are rejected immediately.
- Treat label maturity as an explicit assumption. Keep raw reported metrics visible.
  If maturity is unknown, say it is unknown. Do not label the remainder mature.
  Use mature-only rule metrics only when the simulation returns them. Do not invent
  maturity-adjusted precision. A per-investigation override is
  `--maturity-window-days` or `--maturity-status`.
- If a rule holdout overlaps the period used to discover it, say so in the findings.
- Do not treat the automatic `rule_sim` snapshot holdout as the forward test. When a forward test exists, the report labels the snapshot metrics separately.
- Any query that sees data after the discovery cutoff before the rule is chosen is look-ahead. The workbench lists those query ids automatically. Do not omit them.
- State which label each rule number uses. When both `fraud_reported` and `chargeback` exist, show them side by side and do not mix them. Default primary label is `fraud_reported` for fast detection; use `chargeback` when the goal is confirmed financial loss.
- State the maturity method: measured report dates when those columns exist, otherwise inferred.
- When a later period exists, prefer the forward test: discovery uses labels known as of the cutoff, and the later window is not used to choose the rule.
- Report added value: already denied, already challenged, and incremental catches on what existing controls missed.
- Valid outcomes: `answered`, `cannot_answer`, `premise_false`.
- A proposed rule stays `needs_review`. Use `simulate_investigation_rule`.
- Never self-approve. After findings are saved, launch the independent auditor
  in a fresh session or the `investigation-auditor` subagent.
- Keep tool use lean. Prefer aggregates over row dumps.
- If a query uses `LIMIT`, add a unique `ORDER BY` tie-breaker so re-execution is stable.
- If a saved query genuinely fails audit re-execution, retire it with
  `retire_investigation_query`. The retired query stays on record. Never cite a
  retired query, and never reuse or overwrite a query id. Run a replacement query
  and cite the new id.

## Workflow

1. **Start**
   - MCP: `start_open_investigation` with `question`, `db_path`, `schema_map_path`.
   - Read the compact schema: tables, columns, joins, canonical fields.
   - If integrity is `FAIL`, stop.

2. **Plan**
   - Write 2–4 hypotheses and matching tasks.
   - MCP: `save_investigation_plan` with `plan_json`.

3. **Query**
   - MCP: `run_investigation_sql` with `run_id`, `sql`, and `purpose`.
   - Record each `query_id`. Use `get_investigation_query` if you need the preview again.
   - Test the premise, the alternative explanation, denominators, and partial periods.

4. **Optional rule**
   - MCP: `simulate_investigation_rule` with conditions on `fraud_events` columns.
   - Cite `rule_sim` metrics. Leave status `needs_review`.

5. **Findings**
   - MCP: `save_investigation_findings` with structured JSON:
     `outcome`, `summary`, `claims[].numbers[{value,query_id,column,row}]`,
     `hypotheses`, `alternative_explanations`, `limitations`.
   - Include sample size and denominator for every rate.
   - Flag small samples. Surface partial periods.

6. **Independent audit**
   - Do not audit your own work.
   - Parent prompt: `Launch the investigation-auditor subagent. Give it only the question, schema_map path, DuckDB path, and runs/<run_id>/.`
   - If the auditor FAILs because a saved query does not re-execute cleanly,
     call `retire_investigation_query` with the failed `query_id` and a reason,
     run a replacement query, rewrite findings against active query ids, and
     retry at most twice. Do not delete the failed query.

## Output checklist

- [ ] Plan saved
- [ ] Every query persisted with an id
- [ ] Findings numbers cite query ids
- [ ] Premise-false or cannot-answer used when that is the truth
- [ ] Auditor ran in isolation
- [ ] Human approval still required
