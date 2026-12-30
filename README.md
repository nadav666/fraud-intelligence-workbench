# AI Fraud Intelligence Workbench

Fraud operations have two recurring problems. Labels arrive late, so a rule that looks weak on today's reported fraud can be strong once chargebacks mature. And an AI analysis is hard to trust unless every number can be traced back to a query and checked by someone who did not write it.

This workbench is a local, offline-first answer to both. It loads fraud, risk, or payments data into DuckDB, asks a human to confirm the schema, and runs integrity checks with the SQL saved as evidence. An analyst, or a model using the same tools, can then investigate a specific question, propose a rule, and leave that rule in `needs_review`. An independent auditor re-runs the saved queries and applies seven quality gates. A human still approves or rejects the result.

The same path is available from a CLI, a local MCP server, and Claude Code skills.

## Worked example

This example is the saved live Claude Code run in `tests/fixtures/openinv_live_run/`. Dataset 1 v2 is the synthetic card-not-present extract with report dates and November–December, generated to `data/external/transactions_v2.csv.gz`. Ground truth was not an input to the investigation.

Question: what drove the October 2026 fraud increase, and which single rule would have caught most of it?

The rule `merchant = MERCH_12 AND card_country = DE` was chosen using only labels known as of 2026-10-31. On that date, October precision for `fraud_reported` was 25.4% ([q_006](tests/fixtures/openinv_live_run/queries/q_006.json)). The same rule on the same October transactions, scored with `fraud_reported` labels known as of the 2026-12-31 snapshot, had 76.9% precision: 1,730 of 2,249 flagged transactions ([q_007](tests/fixtures/openinv_live_run/queries/q_007.json)). October `fraud_reported` labels in that extract were complete by 2026-12-10 ([q_001](tests/fixtures/openinv_live_run/queries/q_001.json)). Measured label lag explains why the 31 October number was low: `fraud_reported` arrived up to 40 days after the transaction, and `chargeback` up to 60 days ([q_012](tests/fixtures/openinv_live_run/queries/q_012.json), June–August labels known by 2026-10-31).

The mature forward window is 1–21 November 2026, after the rule was frozen:

| Measure | `fraud_reported` | Source |
| --- | ---: | --- |
| Caught | 1,434 of 1,470 | [q_007](tests/fixtures/openinv_live_run/queries/q_007.json) |
| Recall | 97.6% | [q_007](tests/fixtures/openinv_live_run/queries/q_007.json) |
| Precision | 80.2% | [q_007](tests/fixtures/openinv_live_run/queries/q_007.json) |
| Flagged | 1,789 | [q_007](tests/fixtures/openinv_live_run/queries/q_007.json) |
| Already denied | 11 | [q_007](tests/fixtures/openinv_live_run/queries/q_007.json) |
| Already challenged | 124 | [q_007](tests/fixtures/openinv_live_run/queries/q_007.json) |
| Of those challenged, already failed | 68 | [q_008](tests/fixtures/openinv_live_run/queries/q_008.json), [a_002](tests/fixtures/openinv_live_run/queries/a_002.json) |
| Of those challenged, passed | 56 | [q_008](tests/fixtures/openinv_live_run/queries/q_008.json), [a_002](tests/fixtures/openinv_live_run/queries/a_002.json) |
| New catches | 1,299 | [q_007](tests/fixtures/openinv_live_run/queries/q_007.json) |
| New alerts on non-fraud | 324 | [q_007](tests/fixtures/openinv_live_run/queries/q_007.json) |

Of the 124 already challenged, 68 already failed the challenge and were likely already stopped ([q_008](tests/fixtures/openinv_live_run/queries/q_008.json), [a_002](tests/fixtures/openinv_live_run/queries/a_002.json)). The rule added 324 alerts on transactions not reported as fraud and not denied or challenged ([q_007](tests/fixtures/openinv_live_run/queries/q_007.json)). The data is synthetic with a planted pattern, so 97.6% recall is a result on that planted pattern.

All seven auditor gates passed. The saved proposal stayed `needs_review`. The human later approved that same rule. The approval is recorded in [decisions.jsonl](tests/fixtures/openinv_live_run/decisions.jsonl).

Two limits from that run are part of the record. Month-level November and December totals were visible before the rule was chosen. The automatic snapshot rule simulation used a different label window from the forward test. Later changes require a findings summary, label snapshot metrics separately from the forward test, and list look-ahead queries automatically.

## Architecture

Fixed audited workflow:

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
```

Open investigations:

```mermaid
flowchart TD
    question[Analyst question] --> plan[Saved investigation plan]
    plan --> sql[Persisted read-only SQL with query ids]
    sql --> findings[Findings linked to query results]
    findings --> openaudit[Isolated investigation auditor]
    openaudit -->|FAIL| findings
    openaudit -->|PASS| human[Human approve / reject / needs_review]
```

The auditor never reads the analyst conversation. It receives only the original goal, `schema_map.yaml`, the DuckDB path, and saved `runs/<run_id>/` artifacts.

## What the workbench does

1. **Onboarding** — profile tables, propose `schema_map.yaml`, ask clarifying questions, including the label-maturity assumption, then create `fraud_events` after approval. Existing schema maps without `label_maturity` still load; maturity is treated as unknown until a human confirms it.
2. **Integrity gate** — primary keys, critical NULLs, partial periods, and JOIN fan-out, with the exact SQL stored as evidence.
3. **Investigation** — daily, weekly, and monthly volume and fraud metrics against a recent baseline and an older baseline, plus segment attribution.
4. **Rule engineering** — stepwise 1–3 condition search, time-based holdout, optional same-volume score baseline, and Net Benefit. Proposals stay `needs_review`. When report dates exist, lag is measured directly and a later period can be used as a forward test. When they do not, maturity stays inferred.
5. **Independent auditor** — seven pass/fail gates. FAIL feeds a bounded retry loop (`--max-retries`, default 2).
6. **Open investigation** — given a question, save a plan, persist read-only SQL, and write findings whose numbers cite query ids. `cannot_answer` and `premise_false` are valid outcomes. Findings require a non-empty summary.
7. **MCP + skills** — local stdio tools and Claude Code skills for onboarding, investigation, rules, and audit.

## Seven quality gates

1. **Data integrity** — the integrity gate ran, and WARN items such as partial periods are surfaced.
2. **SQL validation** — saved SQL is re-executed. Stale figures, JOIN fan-out, and double-counting fail the gate.
3. **Reproducibility** — metadata includes the dataset, schema map hash, parameters, and query list.
4. **Evidence traceability** — every reported number must trace to a saved query result. An untraceable number fails.
5. **Fraud logic** — precision, recall, holdout or forward-test windows, denominators, label choice, maturity method, look-ahead disclosure, and added value versus existing controls.
6. **Adversarial review** — concentration, partial periods, leakage, and alternative explanations.
7. **Human approval** — every proposal stays `needs_review` until a human decides. The report ends with an approval checklist.

## Data

Both datasets in this repository are synthetic.

- Dataset 1 is a synthetic 3-D Secure card-not-present sample. A 300-row sample is committed at `data/samples/transactions_sample.csv`. The full extracts are generated locally and are not committed.
- Dataset 1 v1 is the original June–October extract at `data/external/transactions.csv.gz`.
- Dataset 1 v2 adds `fraud_reported_at` and `chargeback_at`, plus November–December, at `data/external/transactions_v2.csv.gz`.
- Dataset 2 is a deterministic synthetic B2B payments generator.
- Ground truth is written under `data/evaluation/` and is used only for evaluation. It is not an investigation input, and it is not committed.

Public research datasets such as PaySim or IEEE-CIS can be pointed at with the same CLI. They are not vendored here.

## Setup

Prerequisites: Git and [uv](https://docs.astral.sh/uv/). Python 3.12 is installed by uv. Claude Code is optional and only needed for the MCP skills path.

`--accept-proposal` is a demo shortcut. It auto-accepts the proposed mapping and creates `fraud_events` without waiting for answers in `questions.md`. The reviewed path is: onboard without that flag, answer the questions in `questions.md`, set `approved: true` on `schema_map.yaml`, then onboard again with `--schema-map`.

### Windows (PowerShell)

```powershell
git clone https://github.com/nadav666/fraud-intelligence-workbench.git
cd fraud-intelligence-workbench
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\demo.ps1
```

`setup.ps1` installs uv-managed Python 3.12, syncs dependencies from `uv.lock`, and runs the test suite. The demo generates Dataset 2, onboards `output/demo/warehouse.duckdb` with the `--accept-proposal` shortcut, runs the integrity gate, and executes the audited workflow offline.

### macOS or Linux

```bash
git clone https://github.com/nadav666/fraud-intelligence-workbench.git
cd fraud-intelligence-workbench
uv sync --frozen --extra dev
uv run --frozen python -m pytest
uv run --frozen python -m fraud_workbench generate-dataset2 --output data/generated/b2b_payments
uv run --frozen python -m fraud_workbench onboard --path data/generated/b2b_payments --output output/demo --dataset-name b2b_payments --accept-proposal
uv run --frozen python -m fraud_workbench integrity --db output/demo/warehouse.duckdb --schema-map output/demo/schema_map.yaml --output output/demo
uv run --frozen python -m fraud_workbench run-workflow --db output/demo/warehouse.duckdb --schema-map output/demo/schema_map.yaml --goal "Investigate the synthetic B2B payments data and propose rules for human review" --runs-dir runs/demo --max-retries 2
```

On macOS or Linux, change the `.mcp.json` command to `node` and the args to `scripts/mcp-launch.mjs`.

Copy `.env.example` to `.env` only to change defaults. Leave `FRAUD_LLM_PROVIDER=mock` and `AUDITOR_LLM_PROVIDER=mock` for the offline path.

## CLI

Use uv so the command does not depend on `python` being on PATH. The same commands work in PowerShell and in a macOS or Linux shell.

The onboard line below uses the `--accept-proposal` demo shortcut. For a reviewed mapping, omit that flag, answer `questions.md`, then rerun onboard with `--schema-map output/dataset1_v2/schema_map.yaml`.

```bash
uv run --frozen python -m fraud_workbench generate-dataset1 --version v2 --output data/external/transactions_v2.csv.gz --evaluation-dir data/evaluation/dataset1_v2
uv run --frozen python -m fraud_workbench onboard --path data/external/transactions_v2.csv.gz --output output/dataset1_v2 --dataset-name cnp_3ds_v2 --accept-proposal
uv run --frozen python -m fraud_workbench integrity --db output/dataset1_v2/warehouse.duckdb --schema-map output/dataset1_v2/schema_map.yaml --output output/dataset1_v2
uv run --frozen python -m fraud_workbench investigate-question --question "What drove the October fraud increase?" --db output/dataset1_v2/warehouse.duckdb --schema-map output/dataset1_v2/schema_map.yaml --scripted
uv run --frozen python -m fraud_workbench audit --run-dir runs/<run_id>
```

Reviewed schema approval:

```bash
uv run --frozen python -m fraud_workbench onboard --path data/external/transactions_v2.csv.gz --output output/dataset1_v2 --dataset-name cnp_3ds_v2
# Answer questions.md, record the answers on schema_map.yaml, and set approved: true.
uv run --frozen python -m fraud_workbench onboard --path data/external/transactions_v2.csv.gz --output output/dataset1_v2 --schema-map output/dataset1_v2/schema_map.yaml
```

Dataset 2 uses different column names, including `pmt_ref`, `booked_at`, `fraud_case`, and `outcome`. Its generator plants a partial trailing day and a one-to-many `devices` table that fans out if joined without preserving grain.

## MCP server and Claude Code

On Windows, `.mcp.json` starts the server with `powershell.exe` and `scripts/mcp-launch.ps1`. The launcher finds `uv.exe` and runs `uv run --frozen python -m fraud_workbench mcp-serve`. It does not use bare `python`.

1. Run setup and the demo.
2. Start Claude Code in the project folder and approve `fraud-workbench`.
3. Confirm `/skills` lists the project skills in `.claude/skills/`.
4. Use the writer skills, then start a fresh Claude Code session or the `investigation-auditor` subagent for an independent audit.

See [CLAUDE.md](CLAUDE.md) for first prompts and the isolated-auditor workflow.

```bash
uv run --frozen python scripts/verify_mcp.py
```

## What has been verified

- The default pipeline is offline. Tests, the demo, and the deterministic CLI path do not call a live model.
- Live Claude Code sessions via MCP were run on synthetic data. The Dataset 1 v2 run is saved as a fixture at `tests/fixtures/openinv_live_run/`. Those sessions are not re-executed by the automated tests.
- Scripted investigation output is labeled `SCRIPTED_OUTPUT`.
- Live headless API-adapter loops have not been verified here. Optional Anthropic, OpenAI, and Gemini adapters exist, with token, round, and cost caps.
- Proposed rules are never auto-applied.

## Tests

```bash
uv sync --frozen --extra dev
uv run --frozen python -m pytest
```

## Repository layout

```
src/fraud_workbench/     # ingest, schema map, integrity, investigation, rules, auditor, MCP, CLI
skills/                  # canonical skill copies
.claude/skills/          # Claude Code project skills
.claude/agents/          # isolated investigation-auditor subagent
scripts/                 # Windows setup and demo, MCP launchers
data/samples/            # small Dataset 1 sample
artifacts/               # sample reports from synthetic verification runs
examples/open-investigations/  # MCP analyst walkthroughs on the synthetic datasets
tests/fixtures/openinv_live_run/  # saved live Dataset 1 v2 investigation
```

## License

MIT
