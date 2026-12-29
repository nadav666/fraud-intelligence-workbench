# Independent audit — workflow_20261228T202151Z_146a840d

- Verdict: **PASS**
- Goal: Investigate the synthetic 3DS fraud drift and propose rules for human review
- Dataset: cnp_3ds
- Isolated files loaded: metadata.json, findings.json, queries.json, executive_report.md, integrity_report.json, goal.txt

## Gates

### data_integrity — PASS

Integrity gate ran independently; FAILs block approval and WARNs must be surfaced.

### sql_validation — PASS

Independent SQL re-execution matched recorded counts and dollar totals.

### reproducibility — PASS

Run metadata is complete and deterministic re-execution matched recorded totals.

### evidence_traceability — PASS

Every numeric claim in the Markdown report traces to a JSON fact or SQL output.

### fraud_logic — PASS

Fraud metrics, holdout checks, and score-baseline comparisons recomputed cleanly.

### adversarial_review — PASS

Adversarial review recorded alternative explanations and leakage caveats.

### human_approval — PASS

Every proposed rule remains needs_review and the report ends with a human-approval checklist.

## Adversarial challenges

- **partial_period_distortion**: Partial or incomplete trailing periods can distort volume and fraud rates. Confirm incomplete windows were excluded or explicitly flagged.
- **single_entity_concentration**: Excess fraud is concentrated in a small set of segments. A single-entity or single-merchant spike is an alternative explanation to a portfolio-wide attack.
- **decision_field_available**: A status or decision field is mapped. Confirm no recommended rule treats a post-decision outcome as an independent fraud signal.

## Fix instructions

- None. The audit passed.
