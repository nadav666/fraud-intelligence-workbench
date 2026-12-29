# Claude Code guide

This is a local, offline-first fraud analytics workbench. Both bundled datasets are synthetic. The verified path is mock / deterministic mode.

## Ground rules

- Prefer the `fraud-workbench` MCP tools. If you use the CLI, run `uv run --frozen python -m fraud_workbench ...`.
- Do not call bare `python`. On this machine that command is the Microsoft Store alias.
- Stay schema-agnostic. Read `schema_map.yaml` and query `fraud_events`.
- `run_readonly_sql` is the only ad-hoc SQL tool. Never run write SQL.
- Never auto-apply a rule. Every proposal stays `needs_review` until a human decides.
- The writer must never self-approve. Run the auditor in a fresh session or subagent.
- Do not invent numbers. Every figure in a report must trace to SQL or saved JSON.

## First-time setup

From PowerShell in `C:\dev\fraud-intelligence-workbench`:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\demo.ps1
```

Then start Claude Code in this folder, approve the `fraud-workbench` MCP server, and confirm `/skills` lists:

- `schema-onboarding`
- `fraud-investigation`
- `rule-engineering`
- `independent-auditor`

The MCP default warehouse is `output/demo/warehouse.duckdb` after the demo.

## First prompts

1. `List the fraud-workbench MCP tools, then call list_tables and run_readonly_sql with SELECT COUNT(*) AS n FROM fraud_events. Confirm the demo warehouse is reachable.`
2. `Use the schema-onboarding skill on data/generated/b2b_payments. Do not approve the schema map until I answer the clarifying questions.`
3. `Use the fraud-investigation skill, then the rule-engineering skill, on output/demo/warehouse.duckdb and output/demo/schema_map.yaml. Do not approve any rule.`
4. Auditor, separate session: exit this chat, start a new Claude Code session in the same folder, then say: `You are the independent auditor. Do not continue any previous analyst conversation. Use the independent-auditor skill on the latest runs/demo/<run_id> directory.`
5. Auditor, subagent: `Launch a separate auditor subagent. Give it only the goal, output/demo/schema_map.yaml, output/demo/warehouse.duckdb, and the saved runs/demo/<run_id>/ artifacts. The writer must not audit its own work.`

## Dataset 1

Place the full synthetic file at `data/external/transactions.csv.gz`. It stays out of git. A 300-row sample is at `data/samples/transactions_sample.csv`.

## What is deterministic

Investigation, rule search, integrity checks, SQL guardrails, and the seven auditor gates are deterministic Python. Optional live LLM adapters can add commentary only. They do not replace those engines, and the live path has not been verified here.
