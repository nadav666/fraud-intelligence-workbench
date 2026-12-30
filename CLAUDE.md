# Claude Code guide

This is a local, offline-first fraud analytics workbench. Both bundled datasets are synthetic. The verified automated path is mock / deterministic mode plus MCP tool execution. Live Claude Code sessions via MCP were run on synthetic data; the Dataset 1 v2 run is saved as a fixture at `tests/fixtures/openinv_live_run/`. Live headless API-adapter loops are not verified.

## Ground rules

- Prefer the `fraud-workbench` MCP tools. If you use the CLI, run `uv run --frozen python -m fraud_workbench ...`.
- Do not call bare `python`. On this machine that command is the Microsoft Store alias.
- Stay schema-agnostic. Read `schema_map.yaml`. For open questions, query base tables, related tables, and `fraud_events`.
- Investigation SQL goes through `run_investigation_sql` so every query is saved with an id. `run_readonly_sql` remains available for one-off checks.
- Never run write SQL. Never auto-apply a rule. Every proposal stays `needs_review` until a human decides.
- The writer must never self-approve. Run the auditor in a fresh session or the `investigation-auditor` subagent.
- Do not invent numbers. Every figure in an open investigation must cite a saved `query_id`.

## First-time setup

Clone the repository, then from PowerShell in the project folder:

```powershell
git clone https://github.com/nadav666/fraud-intelligence-workbench.git
cd fraud-intelligence-workbench
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\demo.ps1
```

On macOS or Linux, clone the same repository, `cd fraud-intelligence-workbench`, then follow the README setup commands.

`--accept-proposal` in the demo is a shortcut that auto-accepts the proposed mapping. The reviewed path is onboard without that flag, answer `questions.md`, set `approved: true`, then onboard again with `--schema-map`.

Then start Claude Code in this folder, approve the `fraud-workbench` MCP server, and confirm `/skills` lists:

- `schema-onboarding`
- `fraud-investigation`
- `open-investigation`
- `rule-engineering`
- `independent-auditor`

The MCP default warehouse is `output/demo/warehouse.duckdb` after the demo.

## First prompts

1. `List the fraud-workbench MCP tools, then call list_tables and run_readonly_sql with SELECT COUNT(*) AS n FROM fraud_events. Confirm the demo warehouse is reachable.`
2. `Use the schema-onboarding skill on data/generated/b2b_payments. Do not approve the schema map until I answer the clarifying questions.`
3. `Use the fraud-investigation skill, then the rule-engineering skill, on output/demo/warehouse.duckdb and output/demo/schema_map.yaml. Do not approve any rule.`
4. Open question, analyst session:
   `Use the open-investigation skill. Question: Why did the fraud rate rise among new customers, and is it related to shared devices? Warehouse: output/dataset1/warehouse.duckdb. Schema map: output/dataset1/schema_map.yaml. Save the plan, run your own read-only SQL, and save findings whose numbers cite query ids. If a saved query fails audit re-execution, retire it with retire_investigation_query, run a replacement query, and do not cite the retired id. Do not audit your own work.`
5. Auditor subagent:
   `Launch the investigation-auditor subagent. Give it only the question, output/dataset1/schema_map.yaml, output/dataset1/warehouse.duckdb, and the saved runs/<run_id>/ artifacts. The writer must not audit its own work.`
6. Auditor, separate session: exit this chat, start a new Claude Code session in the same folder, then say: `You are the independent auditor. Do not continue any previous analyst conversation. Use the independent-auditor skill on the latest open investigation run.`

## Dataset 1

Place the full synthetic file at `data/external/transactions.csv.gz`. It stays out of git. A 300-row sample is at `data/samples/transactions_sample.csv`. Dataset 1 v2, with report dates and November-December, is generated separately to `data/external/transactions_v2.csv.gz`. Evaluation ground truth stays under `data/evaluation/` and is not an investigation input.

## What is deterministic

The original investigation, rule search, integrity checks, SQL guardrails, and seven auditor gates remain deterministic Python. Open investigations add a plan / SQL / findings loop. Offline `investigate-question` uses a scripted analyst and auditor and labels that output `SCRIPTED_OUTPUT`. Optional live adapters can drive the same loop with token, round, and cost caps. Live Claude Code sessions via MCP were run on synthetic data; the Dataset 1 v2 run is saved as a fixture. Live headless API-adapter loops are not verified.
