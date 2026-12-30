# Independent audit — openinv_20261230T140321Z_54fc61e5

- Verdict: **PASS**
- Goal: What drove the increase in fraud in October 2026, and which single rule (may combine several conditions) would have caught most of it?
- Dataset: cnp_3ds_v2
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

- **residual_uncertainty**: No automatic trigger fired. A human must still review residual uncertainty.

## Fix instructions

- None. The audit passed.
