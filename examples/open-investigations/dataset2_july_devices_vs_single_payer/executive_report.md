MCP_ANALYST_WALKTHROUGH: this run was produced by calling the fraud-workbench MCP tools directly in the analyst role. It is not a live Claude Code session and not a live API model run.

# Open investigation — answered

- Question: Was the July fraud increase caused by accounts with many devices, or is it a single-payer spike?
- Outcome: **answered**
- Integrity status: **WARN**

## Summary

July fraud_n is 25 of n 390, versus June fraud_n 26 of n 810. On 2026-07-10, fraud_n is 18 of n 33. ACCT-0000 had fraud_n 18 of n 18 that day and has n_dev 1. 3plus device accounts have fraud_rate 0.03074141048824593, lower than 1-device accounts at 0.07627118644067797. A naive payments-to-devices join was rejected for fan-out. The trailing day is partial.

## Plan

- Hypothesis `h1`: Accounts with more devices have a higher fraud rate and explain the July increase.
- Hypothesis `h2`: The July increase is a single-payer spike rather than a multi-device pattern.
- Hypothesis `h3`: A naive payments-to-devices join fans out and would distort any device comparison.
- Task `t1`: Measure monthly and peak-day fraud, and flag the partial trailing day.
- Task `t2`: Aggregate devices per account, then compare fraud rates by device-count bucket.
- Task `t3`: Identify the top payer on the peak fraud day with a deterministic ORDER BY.
- Task `t4`: Confirm naive device joins fan out, then use an aggregated join.

## Partial-period flags

- trailing day 2026-07-15 ends at 2026-07-15T09:18:00 (before 23:00)
- trailing week is incomplete: last date 2026-07-15 is not Sunday
- trailing month is incomplete: last date 2026-07-15 is not month-end
- Incomplete trailing periods were treated as partial, not as a full comparison window.

## Claims

### c_months

July vs June fraud totals. July is an incomplete month.

- 810 from `q_001`.n row 0
- 26 from `q_001`.fraud_n row 0
- 0.0320988 from `q_001`.fraud_rate row 0
- 390 from `q_001`.n row 1
- 25 from `q_001`.fraud_n row 1
- 0.0641026 from `q_001`.fraud_rate row 1
- Denominator: 390
- Sample size: 390

### c_devices

Fraud rate by devices per account after aggregating the devices table.

- 354 from `q_002`.n row 0
- 27 from `q_002`.fraud_n row 0
- 0.0762712 from `q_002`.fraud_rate row 0
- 553 from `q_002`.n row 2
- 17 from `q_002`.fraud_n row 2
- 0.0307414 from `q_002`.fraud_rate row 2
- Denominator: 553
- Sample size: 553

### c_spike

Peak-day payer concentration. Small sample.

- 18 from `q_003`.n row 0
- 18 from `q_003`.fraud_n row 0
- 265910 from `q_003`.amount row 0
- 33 from `q_004`.n row 0
- 18 from `q_004`.fraud_n row 0
- 0.545455 from `q_004`.fraud_rate row 0
- 1 from `q_006`.n_dev row 0
- Denominator: 18
- Sample size: 18 (small sample)

### c_partial

Trailing day volume.

- 40 from `q_005`.n row 0
- Denominator: 40
- Sample size: 40

## Hypotheses

- `h1` rejected: Many-device accounts caused the July increase. (evidence: q_002, q_006)
- `h2` supported: The peak is a single-payer spike. (evidence: q_003, q_004)
- `h3` supported: Naive device joins fan out. (evidence: q_002)

## Alternative explanations and limitations

- Alternative: July is an incomplete month and the trailing day is partial.
- Alternative: ACCT-0000 concentration can lift the July rate without a multi-device effect.
- Alternative: 1-device accounts have a higher baseline fraud rate than 3plus-device accounts.
- Limitation: July comparisons use an incomplete trailing month.
- Limitation: Device sharing is measured as devices per account; device_fp values are unique.
- Limitation: The peak-payer day sample is small.

## Rule proposal

- Status: `needs_review`
- Conditions: `[{"column": "account", "op": "eq", "value": "ACCT-0000"}]`
- Train precision 0.0714286, recall 0.0384615, flagged 14, FP 13, FN 25, net benefit 8793.88 from `rule_sim`
- Holdout precision 0.857143, recall 0.782609, flagged 21, FP 3, FN 5, net benefit 265895 from `rule_sim`
- No rule has been applied.

## Evidence links

- `q_001`
- `q_002`
- `q_003`
- `q_004`
- `q_006`
- `q_005`

## Human approval checklist

- [ ] Integrity FAIL checks were treated as blockers; WARN items such as partial periods were reviewed
- [ ] Investigation findings and SQL evidence were reviewed against the warehouse
- [ ] Every proposed rule is still `needs_review` and has not been applied
- [ ] Holdout metrics, false positives, and Net Benefit were reviewed
- [ ] Adversarial caveats were reviewed, including concentration, partial-period distortion, and target/decision leakage
- [ ] A human recorded approve / reject / needs_review with a rationale

Awaiting human approval. No rule has been applied.
