# Executive Decision Report — cnp_3ds

- Goal: Investigate the synthetic 3DS fraud drift and propose rules for human review
- Dataset: `cnp_3ds`
- Schema map hash: `bdedf198332d70a81abc382b3831dcf048ab004eb34e96acfcae9f62f4172c68`
- Integrity status: **WARN**
- Anomalies flagged: **35**
- Rule proposals awaiting review: **0**

## Integrity

- `row_counts_and_schema_conformance`: PASS — Base table transactions has 398403 rows; schema columns resolved.
- `primary_key_uniqueness`: PASS — transactions.trx_id is unique across 398403 rows.
- `null_rates_critical_fields`: PASS — NULL rates on mapped fields are within tolerance.
- `timestamp_range_and_partial_period`: WARN — Partial trailing period detected: trailing week is incomplete: last date 2026-10-31 is not Sunday
- `join_reconciliation_fanout`: PASS — Single-table view preserves 398403 rows and amount 51691006.68999975.

## Partial-period flags

- trailing week is incomplete: last date 2026-10-31 is not Sunday

## Investigation findings

Showing the 12 highest-z anomalies of 35. The full anomaly list is in `findings.json`.

### 2026-10-07

- drift on `fraud_count` vs older baseline: value=29, median=2, z=12.14
- drift on `fraud_amount` vs older baseline: value=8542, median=174.1, z=39.06

### 2026-09-30

- drift on `fraud_count` vs older baseline: value=24, median=2, z=9.89
- drift on `fraud_amount` vs older baseline: value=6532, median=125.6, z=39.06

### 2026-10-05

- drift on `fraud_count` vs older baseline: value=26, median=2, z=10.79
- drift on `fraud_amount` vs older baseline: value=8250, median=174.1, z=38.52

### 2026-10-01

- drift on `fraud_count` vs older baseline: value=23, median=2, z=9.44
- drift on `fraud_amount` vs older baseline: value=6376, median=125.6, z=38.10

### 2026-10-09

- drift on `fraud_count` vs older baseline: value=30, median=3, z=12.14
- drift on `fraud_amount` vs older baseline: value=1.069e+04, median=254, z=34.88

### 2026-10-04

- drift on `fraud_count` vs older baseline: value=23, median=2, z=9.44
- drift on `fraud_amount` vs older baseline: value=7007, median=174.1, z=33.44

### 2026-10-08

- drift on `fraud_count` vs older baseline: value=23, median=2.5, z=9.22
- drift on `fraud_amount` vs older baseline: value=8582, median=226.4, z=32.34

### 2026-10-02

- drift on `fraud_count` vs older baseline: value=19, median=2, z=7.64
- drift on `fraud_amount` vs older baseline: value=4943, median=119.5, z=29.40

### 2026-10-03

- drift on `fraud_count` vs older baseline: value=17, median=2, z=6.75
- drift on `fraud_amount` vs older baseline: value=4263, median=125.6, z=25.22

### 2026-10-11

- drift on `fraud_count` vs older baseline: value=29, median=3, z=11.69
- drift on `fraud_amount` vs older baseline: value=8581, median=295.7, z=23.86

### 2026-10-10

- drift on `fraud_count` vs older baseline: value=30, median=3, z=12.14
- drift on `fraud_amount` vs older baseline: value=7987, median=295.7, z=22.15

### 2026-09-29

- drift on `fraud_count` vs older baseline: value=17, median=2, z=6.75
- drift on `fraud_amount` vs older baseline: value=4283, median=174.1, z=20.11

## Segment attribution

- Period 2026-10-14: concentrated (vs older baseline)
  - `entity`: broad (top-3 excess fraud share 13%)
  - `counterparty`: concentrated (top-3 excess fraud share 100%)
  - `status`: concentrated (top-3 excess fraud share 100%)
- Period 2026-10-15: concentrated (vs older baseline)
  - `entity`: broad (top-3 excess fraud share 14%)
  - `counterparty`: concentrated (top-3 excess fraud share 100%)
  - `status`: concentrated (top-3 excess fraud share 100%)
- Period 2026-10-16: concentrated (vs older baseline)
  - `entity`: broad (top-3 excess fraud share 11%)
  - `counterparty`: concentrated (top-3 excess fraud share 100%)
  - `status`: concentrated (top-3 excess fraud share 100%)
- Period 2026-10-17: concentrated (vs older baseline)
  - `entity`: broad (top-3 excess fraud share 10%)
  - `counterparty`: concentrated (top-3 excess fraud share 100%)
  - `status`: concentrated (top-3 excess fraud share 100%)
- Period 2026-10-22: concentrated (vs recent baseline)
  - `entity`: broad (top-3 excess fraud share 4%)
  - `counterparty`: concentrated (top-3 excess fraud share 100%)
  - `status`: concentrated (top-3 excess fraud share 100%)

## Rule proposals awaiting human approval

- Train: 2026-06-01 → 2026-09-15
- Holdout: 2026-09-16 → 2026-10-31
- FP cost: 5.0
- Loss rate: 1.0

No rule survived support, coverage, positive train Net Benefit, and holdout checks.

Rejected for non-positive train Net Benefit:
- rule_002: train NB $-64401.46, holdout NB $149858.99 (`(CAST("counterparty" AS VARCHAR) = 'MERCH_12')`)
- rule_012: train NB $-115291.43, holdout NB $60966.99 (`(TRY_CAST("amount" AS DOUBLE) >= 313.9)`)
- rule_018: train NB $-132428.51, holdout NB $118622.15 (`(CAST("merchant_category" AS VARCHAR) = 'electronics')`)
- rule_019: train NB $-149287.77, holdout NB $108434.55 (`(CAST("issuer" AS VARCHAR) = 'ISSUER_E')`)
- rule_020: train NB $-149287.77, holdout NB $108434.55 (`(CAST("card_country" AS VARCHAR) = 'DE')`)
- rule_021: train NB $-150329.34, holdout NB $108069.05 (`(CAST("ip_country" AS VARCHAR) = 'DE')`)

## Adversarial caveats and limitations

- **partial_period_distortion**: Partial or incomplete trailing periods can distort volume and fraud rates. Confirm incomplete windows were excluded or explicitly flagged.
  - Evidence: `trailing week is incomplete: last date 2026-10-31 is not Sunday`
- **single_entity_concentration**: Excess fraud is concentrated in a small set of segments. A single-entity or single-merchant spike is an alternative explanation to a portfolio-wide attack.
  - Evidence: `2026-10-14`
  - Evidence: `2026-10-14:counterparty=MERCH_12`
  - Evidence: `2026-10-14:status=frictionless`
  - Evidence: `2026-10-14:issuer=ISSUER_E`
  - Evidence: `2026-10-14:card_country=DE`
  - Evidence: `2026-10-14:merchant_category=electronics`
- **decision_field_available**: A status or decision field is mapped. Confirm no recommended rule treats a post-decision outcome as an independent fraud signal.

## Evidence links

Showing 12 of 719 queries. Full SQL, parameters, and outputs are in `queries.json`.

- `integrity_row_counts_and_schema_conformance`
- `integrity_primary_key_uniqueness`
- `integrity_null_rates_critical_fields`
- `integrity_timestamp_range_and_partial_period`
- `integrity_join_reconciliation_fanout`
- `period_metrics`
- `partial_period_assessment`
- `segment_entity_2026-10-14`
- `segment_baseline_entity_2026-10-14`
- `segment_counterparty_2026-10-14`
- `segment_baseline_counterparty_2026-10-14`
- `segment_status_2026-10-14`

## Human approval checklist

- [ ] Integrity FAIL checks were treated as blockers; WARN items such as partial periods were reviewed
- [ ] Investigation findings and SQL evidence were reviewed against the warehouse
- [ ] Every proposed rule is still `needs_review` and has not been applied
- [ ] Holdout metrics, false positives, and Net Benefit were reviewed
- [ ] Adversarial caveats were reviewed, including concentration, partial-period distortion, and target/decision leakage
- [ ] A human recorded approve / reject / needs_review with a rationale

Awaiting human approval. No rule has been applied.
