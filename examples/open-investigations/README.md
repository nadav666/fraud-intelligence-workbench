# Open investigation examples

These folders are **MCP analyst walkthroughs** on the synthetic datasets. They were produced by calling the `fraud-workbench` MCP tools directly in the analyst role. They are **not** live Claude Code sessions and **not** live API model runs.

Each report starts with `MCP_ANALYST_WALKTHROUGH`.

## Dataset 1

Question: `Why did the fraud rate rise among new customers, and is it related to shared devices?`

Warehouse: full synthetic Dataset 1 at `data/external/transactions.csv.gz`, onboarded to `output/dataset1/`.

Outcome: `premise_false`. The fraud rate rose in October, but not among newly seen cards. There is no device identifier, so shared devices cannot be tested. October fraud is concentrated in electronics. Audit verdict: PASS, awaiting human approval.

## Dataset 2

Question: `Was the July fraud increase caused by accounts with many devices, or is it a single-payer spike?`

Warehouse: generated synthetic B2B payments, onboarded to `output/dataset2/`.

Outcome: `answered`. Multi-device accounts do not have the highest fraud rate. The 2026-07-10 peak is concentrated in `ACCT-0000`, which has one device. A naive payments-to-devices join was rejected for fan-out. Audit verdict: PASS, awaiting human approval.

## Friction found during the walkthrough

- A 12-row preview hid a 45-day series. Previews now return up to 60 rows in full.
- `LIMIT` without a unique `ORDER BY` tie-breaker made re-execution unstable. The auditor correctly failed that run; the saved example uses a deterministic order.
- The SQL guard previously executed masked SQL and dropped string filters. That is fixed so category filters work.
