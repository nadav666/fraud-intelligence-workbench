# Independent audit — openinv_20261229T105704Z_15cea0f3

- Verdict: **PASS**
- Goal: Was the July fraud increase caused by accounts with many devices, or is it a single-payer spike?
- Dataset: b2b_payments
- Isolated files loaded: metadata.json, findings.json, queries.json, executive_report.md, integrity_report.json, plan.json, question.txt, rule_simulation.json

## Gates

### data_integrity — PASS

Integrity gate ran independently; WARNs are surfaced.

### sql_validation — PASS

Independent SQL re-execution matched recorded investigation queries.

### reproducibility — PASS

Investigation metadata, plan, and query list are complete.

### evidence_traceability — PASS

Every finding number traces to a saved query result.

### fraud_logic — PASS

Investigation outcomes, denominators, sample sizes, and any rule metrics check out.

### adversarial_review — PASS

Adversarial review recorded alternative explanations and leakage caveats.

### human_approval — PASS

Findings remain unapproved and the report ends with a human-approval checklist.

## Adversarial challenges

- **partial_period_distortion**: Partial trailing periods can distort rates. Confirm they were flagged.

## Fix instructions

- None. The audit passed.
