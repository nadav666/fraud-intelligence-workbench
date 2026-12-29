# Executive Decision Report — b2b_payments

- Goal: Investigate the B2B payments spike and propose rules for human review
- Dataset: `b2b_payments`
- Schema map hash: `5f5661e976983453d6c4ede11f593da5608b90be58367a378229e4e14212eab0`
- Integrity status: **WARN**
- Anomalies flagged: **4**
- Rule proposals awaiting review: **8**

## Integrity

- `row_counts_and_schema_conformance`: PASS — Base table payments has 1200 rows; schema columns resolved.
- `primary_key_uniqueness`: PASS — payments.pmt_ref is unique across 1200 rows.
- `null_rates_critical_fields`: PASS — NULL rates on mapped fields are within tolerance.
- `timestamp_range_and_partial_period`: WARN — Partial trailing period detected: trailing day 2026-07-15 ends at 2026-07-15T09:18:00 (before 23:00); trailing week is incomplete: last date 2026-07-15 is not Sunday; trailing month is incomplete: last date 2026-07-15 is not month-end
- `join_reconciliation_fanout`: PASS — Joined view preserves base grain: 1200 rows and amount 10841393.169999998 match payments.

## Partial-period flags

- trailing day 2026-07-15 ends at 2026-07-15T09:18:00 (before 23:00)
- trailing week is incomplete: last date 2026-07-15 is not Sunday
- trailing month is incomplete: last date 2026-07-15 is not month-end
- Excluded from anomaly scoring: 2026-07-15

## Investigation findings

### 2026-07-10

- spike on `fraud_count` vs recent baseline: value=18, median=0, z=12.14
- spike on `fraud_amount` vs recent baseline: value=2.659e+05, median=0, z=40.75

### 2026-06-10

- spike on `fraud_amount` vs recent baseline: value=5.382e+04, median=37.15, z=8.24

### 2026-06-22

- spike on `fraud_amount` vs recent baseline: value=3.806e+04, median=0, z=5.83

### 2026-06-20

- spike on `fraud_amount` vs recent baseline: value=2.642e+04, median=3250, z=3.55
- drift on `fraud_amount` vs older baseline: value=2.642e+04, median=18.57, z=4.05

## Segment attribution

- Period 2026-06-10: concentrated (vs recent baseline)
  - `entity`: concentrated (top-3 excess fraud share 75%)
  - `counterparty`: concentrated (top-3 excess fraud share 75%)
  - `status`: concentrated (top-3 excess fraud share 100%)
- Period 2026-06-20: concentrated (vs recent baseline)
  - `entity`: concentrated (top-3 excess fraud share 100%)
  - `counterparty`: concentrated (top-3 excess fraud share 100%)
  - `status`: concentrated (top-3 excess fraud share 100%)
- Period 2026-06-22: concentrated (vs recent baseline)
  - `entity`: concentrated (top-3 excess fraud share 75%)
  - `counterparty`: concentrated (top-3 excess fraud share 75%)
  - `status`: concentrated (top-3 excess fraud share 100%)
- Period 2026-07-10: concentrated (vs recent baseline)
  - `entity`: concentrated (top-3 excess fraud share 100%)
  - `counterparty`: broad (top-3 excess fraud share 17%)
  - `status`: concentrated (top-3 excess fraud share 100%)

## Rule proposals awaiting human approval

- Train: 2026-06-01 → 2026-07-01
- Holdout: 2026-07-02 → 2026-07-14
- FP cost: 5.0
- Loss rate: 1.0

### rule_001 — needs_review

- Predicate: `(TRY_CAST("amount" AS DOUBLE) >= 8983.3)`
- Train precision 0.040, recall 0.654, flagged 420, FP 403, FN 9, net benefit $229960.73
- Holdout precision 0.126, recall 0.957, flagged 175, FP 153, FN 1, net benefit $317854.07
- Same-volume score baseline holdout precision 0.113, net benefit $326395.92

### rule_002 — needs_review

- Predicate: `(CAST("status" AS VARCHAR) = 'rejected')`
- Train precision 0.062, recall 0.692, flagged 291, FP 273, FN 8, net benefit $198528.71
- Holdout precision 0.156, recall 0.870, flagged 128, FP 108, FN 3, net benefit $287956.64
- Same-volume score baseline holdout precision 0.113, net benefit $326395.92

### rule_004 — needs_review

- Predicate: `(TRY_CAST("amount" AS DOUBLE) >= 8983.3) AND (CAST("status" AS VARCHAR) = 'rejected')`
- Train precision 0.090, recall 0.500, flagged 145, FP 132, FN 13, net benefit $178232.65
- Holdout precision 0.271, recall 0.826, flagged 70, FP 51, FN 4, net benefit $279564.79
- Same-volume score baseline holdout precision 0.191, net benefit $313404.38

### rule_008 — needs_review

- Predicate: `(TRY_CAST("amount" AS DOUBLE) >= 13505.29)`
- Train precision 0.038, recall 0.308, flagged 210, FP 202, FN 18, net benefit $126012.73
- Holdout precision 0.130, recall 0.435, flagged 77, FP 67, FN 13, net benefit $178803.65
- Same-volume score baseline holdout precision 0.191, net benefit $313404.38

### rule_009 — needs_review

- Predicate: `(CAST("ccy" AS VARCHAR) = 'USD')`
- Train precision 0.048, recall 0.500, flagged 273, FP 260, FN 13, net benefit $123271.39
- Holdout precision 0.068, recall 0.304, flagged 103, FP 96, FN 16, net benefit $99475.26
- Same-volume score baseline holdout precision 0.191, net benefit $313404.38

### rule_012 — needs_review

- Predicate: `(CAST("status" AS VARCHAR) = 'rejected') AND (TRY_CAST("amount" AS DOUBLE) >= 13505.29)`
- Train precision 0.091, recall 0.269, flagged 77, FP 70, FN 19, net benefit $111031.40
- Holdout precision 0.300, recall 0.391, flagged 30, FP 21, FN 14, net benefit $163858.48
- Same-volume score baseline holdout precision 0.191, net benefit $313404.38

### rule_013 — needs_review

- Predicate: `(CAST("status" AS VARCHAR) = 'rejected') AND (CAST("ccy" AS VARCHAR) = 'USD')`
- Train precision 0.109, recall 0.385, flagged 92, FP 82, FN 16, net benefit $109611.01
- Holdout precision 0.149, recall 0.304, flagged 47, FP 40, FN 16, net benefit $99755.26
- Same-volume score baseline holdout precision 0.191, net benefit $313404.38

### rule_016 — needs_review

- Predicate: `(TRY_CAST("amount" AS DOUBLE) >= 8983.3) AND (CAST("status" AS VARCHAR) = 'rejected') AND (CAST("ccy" AS VARCHAR) = 'USD')`
- Train precision 0.179, recall 0.269, flagged 39, FP 32, FN 19, net benefit $98315.56
- Holdout precision 0.219, recall 0.304, flagged 32, FP 25, FN 16, net benefit $99830.26
- Same-volume score baseline holdout precision 0.191, net benefit $313404.38

## Adversarial caveats and limitations

- **partial_period_distortion**: Partial or incomplete trailing periods can distort volume and fraud rates. Confirm incomplete windows were excluded or explicitly flagged.
  - Evidence: `trailing day 2026-07-15 ends at 2026-07-15T09:18:00 (before 23:00)`
  - Evidence: `trailing week is incomplete: last date 2026-07-15 is not Sunday`
  - Evidence: `trailing month is incomplete: last date 2026-07-15 is not month-end`
- **single_entity_concentration**: Excess fraud is concentrated in a small set of segments. A single-entity or single-merchant spike is an alternative explanation to a portfolio-wide attack.
  - Evidence: `2026-06-10`
  - Evidence: `2026-06-10:entity=ACCT-0004`
  - Evidence: `2026-06-10:counterparty=IBAN4588269668`
  - Evidence: `2026-06-10:status=rejected`
  - Evidence: `2026-06-10:score=high`
  - Evidence: `2026-06-10:ccy=GBP`
- **target_decision_leakage**: One or more recommended rules use a mapped status or decision column. A post-decision value such as status = rejected can leak the outcome and create a circular rule. A human must review this before any approval.
  - Leakage / circularity risk: a recommended rule relies on a post-decision status or decision column such as `status = rejected`. A human must review this before any approval.
  - Evidence: `rule_002` `(CAST("status" AS VARCHAR) = 'rejected')`
  - Evidence: `rule_004` `(TRY_CAST("amount" AS DOUBLE) >= 8983.3) AND (CAST("status" AS VARCHAR) = 'rejected')`
  - Evidence: `rule_012` `(CAST("status" AS VARCHAR) = 'rejected') AND (TRY_CAST("amount" AS DOUBLE) >= 13505.29)`
  - Evidence: `rule_013` `(CAST("status" AS VARCHAR) = 'rejected') AND (CAST("ccy" AS VARCHAR) = 'USD')`
  - Evidence: `rule_016` `(TRY_CAST("amount" AS DOUBLE) >= 8983.3) AND (CAST("status" AS VARCHAR) = 'rejected') AND (CAST("ccy" AS VARCHAR) = 'USD')`

## Evidence links

Showing 12 of 1229 queries. Full SQL, parameters, and outputs are in `queries.json`.

- `integrity_row_counts_and_schema_conformance`
- `integrity_primary_key_uniqueness`
- `integrity_null_rates_critical_fields`
- `integrity_timestamp_range_and_partial_period`
- `integrity_join_reconciliation_fanout`
- `period_metrics`
- `partial_period_assessment`
- `segment_entity_2026-06-10`
- `segment_baseline_entity_2026-06-10`
- `segment_counterparty_2026-06-10`
- `segment_baseline_counterparty_2026-06-10`
- `segment_status_2026-06-10`

## Human approval checklist

- [ ] Integrity FAIL checks were treated as blockers; WARN items such as partial periods were reviewed
- [ ] Investigation findings and SQL evidence were reviewed against the warehouse
- [ ] Every proposed rule is still `needs_review` and has not been applied
- [ ] Holdout metrics, false positives, and Net Benefit were reviewed
- [ ] Adversarial caveats were reviewed, including concentration, partial-period distortion, and target/decision leakage
- [ ] A human recorded approve / reject / needs_review with a rationale

Awaiting human approval. No rule has been applied.
