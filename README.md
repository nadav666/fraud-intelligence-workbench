# AI Fraud Intelligence Workbench

A schema-flexible analytics workbench for fraud, risk, and payments data.

The system loads CSV, CSV.gz, Parquet, or SQLite into DuckDB, proposes a canonical fraud schema, asks a human to confirm ambiguous mappings, and runs an evidence-traceable integrity gate. It then investigates anomalies, proposes holdout-validated rules, and audits the saved run. A separate open-investigation loop lets an analyst ask a specific question; the model writes a plan, persisted read-only SQL, and findings whose numbers cite query ids. The same tools are available from a CLI, a local MCP server, and Claude Code skills.

## Honest scope

- **Both datasets in this repository are synthetic.** Dataset 1 is a synthetic 3-D Secure card-not-present sample. Dataset 2 is a deterministic synthetic B2B payments generator.
- A 300-row Dataset 1 sample is committed at `data/samples/transactions_sample.csv`. The full synthetic file is not committed; place it at `data/external/transactions.csv.gz`.
- Findings in `artifacts/` are verification outputs from those synthetic datasets.
- **The original pipeline is verified offline.** Tests, the demo script, and the default deterministic MCP / CLI path do not call a live model.
- Open investigations were verified with automated tests, the scripted offline loop, and direct MCP tool execution on the two synthetic datasets. Example runs are in `examples/open-investigations/` and are labeled as MCP analyst walkthroughs, not live Claude Code sessions.
- **One live Claude Code investigation has been run** by the owner on Windows, using the Claude desktop app Code tab, against full synthetic Dataset 1. That session is not re-executed in this repository's automated tests.
- Live headless Anthropic / OpenAI / Gemini loops have not been verified here.
- Optional live adapters exist for Anthropic, OpenAI, and Gemini. They can drive the headless investigation loop with separate analyst and auditor models and token, round, and cost caps. The live LLM path has not been verified here.
- Scripted / mock investigation output is labeled `SCRIPTED_OUTPUT`.
- Investigation audit re-execution accepts valid tied `LIMIT` pages and unordered results. A saved row that the warehouse does not support still fails.
- Public research datasets such as PaySim or IEEE-CIS can be pointed at with the same CLI. They are not vendored here.

## Architecture

```mermaid
flowchart TD
    files[CSV / CSV.gz / Parquet / SQLite] --> onboard[Ingest, profile, schema_map.yaml]
    onboard --> questions[Human clarifying questions]
    questions --> view[Unified fraud_events view]
    view --> integrity[Integrity gate]
    integrity --> investigate[Two-baseline anomaly triage]
    investigate --> rules[Holdout-validated rule proposals]
    rules --> draft[Draft executive report]
    draft --> auditor[Independent auditor, isolated context]
    auditor -->|PASS| executive[Final executive report awaiting human approval]
    auditor -->|FAIL| retry[Bounded fix-and-retry harness]
    retry --> draft
    executive --> human[Human approve / reject / needs_review]
    question[Analyst question] --> plan[Saved investigation plan]
    plan --> sql[Persisted read-only SQL with query ids]
    sql --> findings[Findings linked to query results]
    findings --> openaudit[Isolated investigation auditor]
    openaudit -->|FAIL| findings
    openaudit -->|PASS| human
```

The auditor never reads the analyst conversation. It receives only the original goal, `schema_map.yaml`, the DuckDB path, and saved `runs/<run_id>/` artifacts.

## What the workbench does

1. **Onboarding** — profile tables, propose `schema_map.yaml`, ask clarifying questions, including the label-maturity assumption, then create `fraud_events` after approval. Existing schema maps without `label_maturity` still load; maturity is treated as unknown until a human confirms it. Re-onboarding is not required.
2. **Integrity gate** — primary keys, critical NULLs, partial periods, and JOIN fan-out, with the exact SQL stored as evidence.
3. **Investigation** — daily / weekly / monthly volume and fraud metrics against a recent baseline and an older baseline, plus segment attribution.
4. **Rule engineering** — stepwise 1–3 condition search, time-based holdout, optional same-volume score baseline, and Net Benefit. Proposals stay `needs_review`. Raw reported metrics stay visible. Mature-only metrics are shown only after a confirmed maturity window or a lag signal. If maturity is unknown, the workbench says so and does not label the rest of the extract mature.
5. **Independent auditor** — seven pass/fail gates, including a Number Audit. FAIL feeds a bounded retry loop (`--max-retries`, default 2).
6. **Open investigation** — given a question, save a plan, persist read-only SQL against the relevant tables, write findings linked to query ids, then audit in isolation. `cannot_answer` and `premise_false` are valid outcomes. Findings require a non-empty summary. If a forward test exists, the automatic snapshot rule metrics are labeled separately. Queries that saw data after the discovery cutoff before the rule was chosen are listed as look-ahead.
7. **MCP + skills** — local stdio tools and Claude Code skills for onboarding, deterministic investigation, open investigation, rules, and audit.

## Hard constraints

- The default path runs **100% offline**. Tests and the mock CLI do not need an LLM API key.
- Deterministic investigation, rules, and audit read `schema_map.yaml` and `fraud_events`.
- Open investigations may query base tables and related tables, with read-only SQL, row limits, timeouts, and JOIN fan-out rejection.
- SQL exposed to an LLM or MCP is **read-only**.
- Proposed rules are never auto-applied.
- Python is pinned to **3.12** through uv. The project does not use the Windows Store `python` alias.

## Windows setup (PowerShell)

Prerequisites: Git, [uv](https://docs.astral.sh/uv/), Node.js is optional, and Claude Code. The project expects uv at `%USERPROFILE%\.local\bin\uv.exe`.

```powershell
cd C:\dev\fraud-intelligence-workbench
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

`setup.ps1` installs uv-managed Python 3.12, syncs dependencies from `uv.lock`, runs the test suite, and adds uv to the user PATH if needed. Restart Claude Code after setup.

Copy `.env.example` to `.env` only if you want to change defaults. Leave `FRAUD_LLM_PROVIDER=mock` and `AUDITOR_LLM_PROVIDER=mock` for offline use.

## Demo

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\demo.ps1
```

This generates synthetic Dataset 2, onboards `output/demo/warehouse.duckdb`, runs the integrity gate, and executes the audited workflow offline. The MCP server defaults to that demo warehouse.

## CLI

Use uv so the command does not depend on `python` being on PATH:

```powershell
uv run --frozen python -m fraud_workbench generate-dataset2 --output data/generated/b2b_payments

uv run --frozen python -m fraud_workbench onboard --path data/generated/b2b_payments --output output/dataset2 --dataset-name b2b_payments

uv run --frozen python -m fraud_workbench onboard --path data/generated/b2b_payments --output output/dataset2 --dataset-name b2b_payments --accept-proposal

uv run --frozen python -m fraud_workbench integrity --db output/dataset2/warehouse.duckdb --schema-map output/dataset2/schema_map.yaml --output output/dataset2

uv run --frozen python -m fraud_workbench query --db output/dataset2/warehouse.duckdb --sql "SELECT fraud_flag, COUNT(*) AS n, SUM(amount) AS amt FROM fraud_events GROUP BY 1"

uv run --frozen python -m fraud_workbench investigate --db output/dataset2/warehouse.duckdb --schema-map output/dataset2/schema_map.yaml

uv run --frozen python -m fraud_workbench recommend-rules --db output/dataset2/warehouse.duckdb --schema-map output/dataset2/schema_map.yaml --fp-cost 5 --loss-rate 1

uv run --frozen python -m fraud_workbench simulate-rule --db output/dataset2/warehouse.duckdb --schema-map output/dataset2/schema_map.yaml --conditions "[{\"column\":\"status\",\"op\":\"eq\",\"value\":\"rejected\"}]"

uv run --frozen python -m fraud_workbench list-runs

uv run --frozen python -m fraud_workbench audit --run-dir runs/<run_id>

uv run --frozen python -m fraud_workbench run-workflow --db output/dataset2/warehouse.duckdb --schema-map output/dataset2/schema_map.yaml --goal "Investigate the B2B payments spike and propose rules for human review" --max-retries 2

uv run --frozen python -m fraud_workbench investigate-question --question "Was the July fraud increase caused by multi-device accounts?" --db output/dataset2/warehouse.duckdb --schema-map output/dataset2/schema_map.yaml --scripted
```

### Dataset 1 (synthetic 3DS card-not-present)

The original extract stays `data/external/transactions.csv.gz` (June-October, no report dates). Dataset 1 v2 is a separate file with report dates and November-December. Ground truth is written under `data/evaluation/` and is not an investigation input.

```powershell
uv run --frozen python -m fraud_workbench generate-dataset1 --version v1 --output data/external/transactions.csv.gz --evaluation-dir data/evaluation/dataset1_v1

uv run --frozen python -m fraud_workbench generate-dataset1 --version v2 --output data/external/transactions_v2.csv.gz --evaluation-dir data/evaluation/dataset1_v2

uv run --frozen python -m fraud_workbench onboard --path data/external/transactions.csv.gz --output output/dataset1 --dataset-name cnp_3ds --accept-proposal

uv run --frozen python -m fraud_workbench onboard --path data/external/transactions_v2.csv.gz --output output/dataset1_v2 --dataset-name cnp_3ds_v2 --accept-proposal

uv run --frozen python -m fraud_workbench integrity --db output/dataset1/warehouse.duckdb --schema-map output/dataset1/schema_map.yaml --output output/dataset1

uv run --frozen python -m fraud_workbench run-workflow --db output/dataset1/warehouse.duckdb --schema-map output/dataset1/schema_map.yaml --goal "Investigate the synthetic 3DS fraud drift and propose rules for human review"
```

Sample columns: `trx_id`, `ts`, `pan`, `bin`, `issuer`, `card_country`, `merchant`, `merchant_category`, `amount_usd`, `ip`, `ip_country`, `device_type`, `device_age_days`, `decision`, `challenge_result`, `fraud_reported`, `chargeback`, `is_synthetic`.

v2 adds optional `fraud_reported_at` and `chargeback_at`. Empty means the label was not yet known at the snapshot. When those columns exist, the workbench measures lag directly and can rebuild labels as of a cutoff. When they are absent, maturity stays inferred.

### Dataset 2 (multi-table, different schema)

Generated tables use unrelated names: `pmt_ref`, `booked_at`, `payer_acct`, `payee_iban`, `gross_amt`, `fraud_case`, `acct_no`, `device_fp`, and so on.

The generator plants two edge cases:

- a **partial trailing day** (events stop in the morning)
- a **1-to-many** `devices` table that fans out if joined without grain preservation

Dataset 2 maps `status` / `decision` to `payments.outcome`. If a recommended rule uses a post-decision value such as `status = rejected`, the auditor flags a leakage / circularity caveat for human review.

### Drop in public CSVs with zero code changes

```powershell
uv run --frozen python -m fraud_workbench onboard --path C:\data\paysim.csv --output output/paysim
uv run --frozen python -m fraud_workbench onboard --path C:\data\ieee_cis --output output/ieee_cis
```

Review `questions.md`. IEEE-CIS `TransactionDT` is a timedelta, and PaySim `step` is a simulation hour.

## MCP server and Claude Code

`.mcp.json` starts the server with `powershell.exe` and `scripts/mcp-launch.ps1`. The launcher finds `uv.exe` in `%USERPROFILE%\.local\bin` and runs `uv run --frozen python -m fraud_workbench mcp-serve`. It does not use bare `python`, an activated virtualenv, or a committed machine-specific path.

On macOS or Linux, change the `.mcp.json` command to `node` and the args to `scripts/mcp-launch.mjs`.

1. Run setup and the demo.
2. Start Claude Code in the project folder and approve `fraud-workbench`.
3. Confirm `/skills` lists the five project skills in `.claude/skills/`.
4. Ask Claude to call `list_tables` and `SELECT COUNT(*) AS n FROM fraud_events`.
5. Use the writer skills, then start a **fresh** Claude Code session or the `investigation-auditor` subagent for an independent audit.

See [CLAUDE.md](CLAUDE.md) for first prompts and the isolated-auditor workflow.

To smoke-check the MCP tools from PowerShell after the demo:

```powershell
uv run --frozen python scripts/verify_mcp.py
claude mcp get fraud-workbench
```

### Optional live providers

Live keys are optional. Deterministic gates and mock mode remain the default.

| Role | Provider env | Model env | Key |
| --- | --- | --- | --- |
| Analyst | `FRAUD_LLM_PROVIDER` | `FRAUD_LLM_MODEL` | `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `GEMINI_API_KEY` |
| Auditor | `AUDITOR_LLM_PROVIDER` | `AUDITOR_LLM_MODEL` | same provider keys |

A live model, when configured, can add commentary on the deterministic workflow. The headless `investigate-question` loop can also be driven by live analyst and auditor adapters. Those live paths have not been verified here. Offline `investigate-question` is scripted and labeled as such.

## Sample artifacts

Checked-in outputs from the verification runs live in `artifacts/dataset1/` and `artifacts/dataset2/`.

## Tests

```powershell
uv run --frozen python -m pytest
```

If `data/external/transactions.csv.gz` is present, the full Dataset 1 file is exercised as well.

## Repository layout

```
src/fraud_workbench/     # ingest, profile, schema map, integrity, investigation, rules, auditor, harness, MCP, CLI
src/fraud_workbench/llm/ # analyst and auditor provider adapters
skills/                  # canonical skill copies
.claude/skills/          # Claude Code project skills
.claude/agents/          # isolated investigation-auditor subagent
scripts/                 # setup.ps1, demo.ps1, MCP launchers
data/samples/            # small Dataset 1 sample
artifacts/               # sample reports from synthetic verification runs
examples/open-investigations/  # MCP analyst walkthroughs on the synthetic datasets
tests/
.mcp.json
CLAUDE.md
```

## License

MIT
