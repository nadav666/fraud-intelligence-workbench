---
name: schema-onboarding
description: >
  Onboard a new fraud, risk, or payments dataset into the AI Fraud Intelligence
  Workbench. Use when the analyst provides CSV, CSV.gz, Parquet, or SQLite files
  and needs a profiled DuckDB warehouse, a proposed schema_map.yaml, human
  clarifying questions, and an integrity gate before any investigation.
---

# Schema onboarding

You are helping a Senior Fraud / Risk / Payments analyst onboard a dataset.
Stay deterministic. Prefer the workbench MCP tools. If you must use the CLI,
run `uv run --frozen python -m fraud_workbench ...` from the project root.
Do not call bare `python`. Never invent column meanings. Never run write SQL.

## Hard rules

- Use only synthetic or public data in demos. Do not request private production extracts.
- `run_readonly_sql` is the only query tool. If a statement is not `SELECT` / `WITH` / `DESCRIBE` / `SUMMARIZE` / `SHOW`, stop.
- Do not approve `schema_map.yaml` until the analyst answers the clarifying questions.
- After approval, always run the integrity gate and read the evidence SQL before interpreting metrics.

## Workflow

1. **Locate the source**
   - Accept a single file or a directory of `payments` / `accounts` / `disputes` / `devices` (or any other tables).
   - Supported formats: `.csv`, `.csv.gz`, `.parquet`, `.sqlite` / `.db`.

2. **Onboard without approving**
   - MCP: `onboard_dataset` with `path` and `output_dir`, `accept_proposal=false`.
   - CLI:
     ```powershell
     uv run --frozen python -m fraud_workbench onboard --path <source> --output output/<dataset>
     ```
   - This writes `profile.json`, `schema_map.proposed.yaml`, `schema_map.yaml`, `questions.md`.

3. **Present the profile**
   - Tables, row counts, candidate primary keys, NULL rates, timestamp ranges.
   - Candidate joins: keys, overlap, inferred cardinality.

4. **Ask the clarifying questions**
   - Show every question in `questions.md`.
   - Typical topics: which fraud label, which entity grain, join cardinality / fan-out, timestamp units, amount currency, and label maturity.
   - Ask how many days labels may still be incomplete. `unknown` is a valid answer. Do not treat the rest of the extract as mature when the answer is unknown.
   - Wait for human sign-off. Record answers in the YAML `questions[].answer` fields and set `approved: true`.
   - Existing approved schema maps without `label_maturity` still work. Re-onboarding is optional; add the answer or pass a per-investigation override.

5. **Save the approved map and create the view**
   - MCP: `onboard_dataset` again with `schema_map_path` pointing at the approved file, or CLI:
     ```powershell
     uv run --frozen python -m fraud_workbench onboard --path <source> --output output/<dataset> --schema-map output/<dataset>/schema_map.yaml
     ```
   - Confirm `fraud_events` exists.

6. **Run the integrity gate**
   - MCP: `run_integrity_gate`.
   - CLI:
     ```powershell
     uv run --frozen python -m fraud_workbench integrity --db output/<dataset>/warehouse.duckdb --schema-map output/<dataset>/schema_map.yaml --output output/<dataset>
     ```
   - Read `integrity_report.md`. Each check includes the exact SQL and result.
   - **FAIL** on duplicate transaction ids, critical NULLs, or JOIN fan-out (view row count or amount no longer matches the base table).
   - **WARN** on a partial trailing day / week / month. Do not compare a partial period with a full period.

7. **Only then query**
   - Use `run_readonly_sql` or:
     ```powershell
     uv run --frozen python -m fraud_workbench query --db output/<dataset>/warehouse.duckdb --sql "SELECT COUNT(*) AS n FROM fraud_events"
     ```

## Output checklist

- [ ] `warehouse.duckdb`
- [ ] `profile.json`
- [ ] `schema_map.yaml` with canonical fields (`timestamp`, `amount`, `transaction_id`, `entity` / `account` / `card`, `counterparty` / `merchant`, `label` / `fraud_flag`, `score`, `status` / `decision`, `joins`)
- [ ] Human answers recorded for clarifying questions
- [ ] `integrity_report.json` and `integrity_report.md`
- [ ] Analyst warned about any partial period or fan-out
