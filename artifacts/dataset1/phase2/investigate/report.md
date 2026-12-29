# Investigation — cnp_3ds

- View: `fraud_events`
- Period grain: `day`
- Anomalies flagged: **35**

## Partial-period flags

- trailing week is incomplete: last date 2026-10-31 is not Sunday

## Anomalies

### 2026-06-12

- spike on `fraud_amount` vs recent baseline: value=1715, median=68.43, z=10.04

### 2026-06-18

- drift on `fraud_amount` vs older baseline: value=854, median=79.88, z=4.72

### 2026-06-21

- spike on `fraud_amount` vs recent baseline: value=926.1, median=172.3, z=3.54
- drift on `fraud_amount` vs older baseline: value=926.1, median=101.5, z=5.03

### 2026-07-20

- drift on `fraud_amount` vs older baseline: value=838.3, median=135.9, z=4.28

### 2026-07-29

- spike on `fraud_amount` vs recent baseline: value=678.8, median=93.02, z=3.57

### 2026-08-01

- spike on `fraud_amount` vs recent baseline: value=822.7, median=80.43, z=4.52

### 2026-08-06

- spike on `fraud_amount` vs recent baseline: value=1193, median=80.43, z=6.78

### 2026-08-13

- spike on `fraud_amount` vs recent baseline: value=2189, median=154.8, z=12.12

### 2026-08-27

- spike on `fraud_amount` vs recent baseline: value=1629, median=198.3, z=8.72
- drift on `fraud_amount` vs older baseline: value=1629, median=143.7, z=8.46

### 2026-09-05

- spike on `fraud_amount` vs recent baseline: value=1172, median=39.15, z=6.91

### 2026-09-07

- spike on `fraud_amount` vs recent baseline: value=1355, median=65.18, z=7.86

### 2026-09-25

- spike on `fraud_amount` vs recent baseline: value=1187, median=103.7, z=6.60

### 2026-09-26

- spike on `fraud_amount` vs recent baseline: value=1476, median=124.5, z=8.24

### 2026-09-27

- drift on `fraud_count` vs older baseline: value=10, median=2, z=3.60
- spike on `fraud_amount` vs recent baseline: value=3057, median=124.5, z=15.89

### 2026-09-28

- drift on `fraud_count` vs older baseline: value=12, median=2, z=4.50
- spike on `fraud_amount` vs recent baseline: value=3997, median=382.8, z=6.37
- drift on `fraud_amount` vs older baseline: value=3997, median=174.1, z=18.71

### 2026-09-29

- drift on `fraud_count` vs older baseline: value=17, median=2, z=6.75
- drift on `fraud_amount` vs older baseline: value=4283, median=174.1, z=20.11

### 2026-09-30

- drift on `fraud_count` vs older baseline: value=24, median=2, z=9.89
- drift on `fraud_amount` vs older baseline: value=6532, median=125.6, z=39.06

### 2026-10-01

- drift on `fraud_count` vs older baseline: value=23, median=2, z=9.44
- drift on `fraud_amount` vs older baseline: value=6376, median=125.6, z=38.10

### 2026-10-02

- drift on `fraud_count` vs older baseline: value=19, median=2, z=7.64
- drift on `fraud_amount` vs older baseline: value=4943, median=119.5, z=29.40

### 2026-10-03

- drift on `fraud_count` vs older baseline: value=17, median=2, z=6.75
- drift on `fraud_amount` vs older baseline: value=4263, median=125.6, z=25.22

### 2026-10-04

- drift on `fraud_count` vs older baseline: value=23, median=2, z=9.44
- drift on `fraud_amount` vs older baseline: value=7007, median=174.1, z=33.44

### 2026-10-05

- drift on `fraud_count` vs older baseline: value=26, median=2, z=10.79
- drift on `fraud_amount` vs older baseline: value=8250, median=174.1, z=38.52

### 2026-10-06

- drift on `fraud_count` vs older baseline: value=19, median=2, z=7.64
- drift on `fraud_amount` vs older baseline: value=4184, median=174.1, z=19.13

### 2026-10-07

- drift on `fraud_count` vs older baseline: value=29, median=2, z=12.14
- drift on `fraud_amount` vs older baseline: value=8542, median=174.1, z=39.06

### 2026-10-08

- drift on `fraud_count` vs older baseline: value=23, median=2.5, z=9.22
- drift on `fraud_amount` vs older baseline: value=8582, median=226.4, z=32.34

### 2026-10-09

- drift on `fraud_count` vs older baseline: value=30, median=3, z=12.14
- drift on `fraud_amount` vs older baseline: value=1.069e+04, median=254, z=34.88

### 2026-10-10

- drift on `fraud_count` vs older baseline: value=30, median=3, z=12.14
- drift on `fraud_amount` vs older baseline: value=7987, median=295.7, z=22.15

### 2026-10-11

- drift on `fraud_count` vs older baseline: value=29, median=3, z=11.69
- drift on `fraud_amount` vs older baseline: value=8581, median=295.7, z=23.86

### 2026-10-12

- drift on `fraud_count` vs older baseline: value=33, median=3, z=10.12
- drift on `fraud_amount` vs older baseline: value=8692, median=337.8, z=19.09

### 2026-10-13

- drift on `fraud_count` vs older baseline: value=25, median=3, z=7.42
- drift on `fraud_amount` vs older baseline: value=4464, median=337.8, z=9.43

### 2026-10-14

- drift on `fraud_count` vs older baseline: value=24, median=3, z=7.08
- drift on `fraud_amount` vs older baseline: value=4988, median=371.8, z=9.46

### 2026-10-15

- drift on `fraud_count` vs older baseline: value=22, median=3.5, z=4.16
- drift on `fraud_amount` vs older baseline: value=6902, median=458.2, z=9.63

### 2026-10-16

- drift on `fraud_amount` vs older baseline: value=7035, median=860.3, z=5.09

### 2026-10-17

- drift on `fraud_amount` vs older baseline: value=1.098e+04, median=1332, z=4.91

### 2026-10-22

- spike on `fraud_count` vs recent baseline: value=69, median=24, z=15.18

## Segment attribution

### Period 2026-10-14 — concentrated (vs older baseline)

- `entity`: broad (top-3 excess fraud share 13%)
  - SYNPAN-0004003: excess fraud count 1.00, excess fraud amount 870.78
  - SYNPAN-0014601: excess fraud count 1.00, excess fraud amount 567.91
  - SYNPAN-0000061: excess fraud count 1.00, excess fraud amount 409.63
- `counterparty`: concentrated (top-3 excess fraud share 100%)
  - MERCH_12: excess fraud count 16.39, excess fraud amount 3074.78
  - MERCH_08: excess fraud count 0.89, excess fraud amount 25.28
  - MERCH_02: excess fraud count -0.04, excess fraud amount -1.66
- `status`: concentrated (top-3 excess fraud share 100%)
  - frictionless: excess fraud count 14.00, excess fraud amount 2455.19
  - challenge: excess fraud count 1.50, excess fraud amount 455.79
  - deny: excess fraud count -0.07, excess fraud amount -16.60
- `issuer`: concentrated (top-3 excess fraud share 97%)
  - ISSUER_E: excess fraud count 16.29, excess fraud amount 3083.37
  - ISSUER_D: excess fraud count -0.18, excess fraud amount -7.85
  - ISSUER_C: excess fraud count -0.18, excess fraud amount -10.98
- `card_country`: concentrated (top-3 excess fraud share 100%)
  - DE: excess fraud count 16.29, excess fraud amount 3083.37
  - GB: excess fraud count -0.18, excess fraud amount -7.85
  - US: excess fraud count -0.18, excess fraud amount -10.98
- `merchant_category`: concentrated (top-3 excess fraud share 100%)
  - electronics: excess fraud count 16.32, excess fraud amount 3047.75
  - gaming: excess fraud count 0.89, excess fraud amount 25.28
  - subscriptions: excess fraud count -0.18, excess fraud amount -2.36

### Period 2026-10-15 — concentrated (vs older baseline)

- `entity`: broad (top-3 excess fraud share 14%)
  - SYNPAN-0012821: excess fraud count 1.00, excess fraud amount 941.41
  - SYNPAN-0014595: excess fraud count 1.00, excess fraud amount 696.58
  - SYNPAN-0015243: excess fraud count 1.00, excess fraud amount 589.39
- `counterparty`: concentrated (top-3 excess fraud share 100%)
  - MERCH_12: excess fraud count 12.36, excess fraud amount 4629.98
  - MERCH_15: excess fraud count 0.89, excess fraud amount 44.91
  - MERCH_08: excess fraud count 0.89, excess fraud amount 21.53
- `status`: concentrated (top-3 excess fraud share 100%)
  - frictionless: excess fraud count 10.07, excess fraud amount 4027.99
  - challenge: excess fraud count 2.43, excess fraud amount 495.66
  - deny: excess fraud count -0.07, excess fraud amount -16.60
- `issuer`: concentrated (top-3 excess fraud share 97%)
  - ISSUER_E: excess fraud count 12.25, excess fraud amount 4638.57
  - ISSUER_C: excess fraud count 0.82, excess fraud amount 46.15
  - ISSUER_D: excess fraud count -0.18, excess fraud amount -7.85
- `card_country`: concentrated (top-3 excess fraud share 100%)
  - DE: excess fraud count 12.25, excess fraud amount 4638.57
  - US: excess fraud count 0.82, excess fraud amount 46.15
  - GB: excess fraud count -0.18, excess fraud amount -7.85
- `merchant_category`: concentrated (top-3 excess fraud share 100%)
  - electronics: excess fraud count 12.29, excess fraud amount 4602.95
  - food_delivery: excess fraud count 0.75, excess fraud amount 40.63
  - gaming: excess fraud count 0.89, excess fraud amount 21.53

### Period 2026-10-16 — concentrated (vs older baseline)

- `entity`: broad (top-3 excess fraud share 11%)
  - SYNPAN-0007426: excess fraud count 1.00, excess fraud amount 848.25
  - SYNPAN-0000457: excess fraud count 0.96, excess fraud amount 648.15
  - SYNPAN-0014475: excess fraud count 1.00, excess fraud amount 581.75
- `counterparty`: concentrated (top-3 excess fraud share 100%)
  - MERCH_12: excess fraud count 17.57, excess fraud amount 4541.50
  - MERCH_02: excess fraud count -0.04, excess fraud amount -1.66
  - MERCH_10: excess fraud count -0.18, excess fraud amount -2.36
- `status`: concentrated (top-3 excess fraud share 100%)
  - frictionless: excess fraud count 16.36, excess fraud amount 4602.27
  - deny: excess fraud count -0.07, excess fraud amount -16.60
  - challenge: excess fraud count -0.61, excess fraud amount -241.76
- `issuer`: concentrated (top-3 excess fraud share 100%)
  - ISSUER_E: excess fraud count 17.50, excess fraud amount 4551.21
  - ISSUER_C: excess fraud count -0.18, excess fraud amount -10.98
  - ISSUER_D: excess fraud count -0.21, excess fraud amount -11.07
- `card_country`: concentrated (top-3 excess fraud share 100%)
  - DE: excess fraud count 17.50, excess fraud amount 4551.21
  - US: excess fraud count -0.18, excess fraud amount -10.98
  - GB: excess fraud count -0.21, excess fraud amount -11.07
- `merchant_category`: concentrated (top-3 excess fraud share 100%)
  - electronics: excess fraud count 17.50, excess fraud amount 4514.47
  - subscriptions: excess fraud count -0.18, excess fraud amount -2.36
  - gaming: excess fraud count -0.11, excess fraud amount -2.66

### Period 2026-10-17 — concentrated (vs older baseline)

- `entity`: broad (top-3 excess fraud share 10%)
  - SYNPAN-0009288: excess fraud count 1.00, excess fraud amount 1937.24
  - SYNPAN-0008026: excess fraud count 1.00, excess fraud amount 1059.35
  - SYNPAN-0014048: excess fraud count 1.00, excess fraud amount 997.23
- `counterparty`: concentrated (top-3 excess fraud share 100%)
  - MERCH_12: excess fraud count 18.61, excess fraud amount 6137.85
  - MERCH_05: excess fraud count 0.93, excess fraud amount 1910.21
  - MERCH_15: excess fraud count 0.89, excess fraud amount 28.52
- `status`: concentrated (top-3 excess fraud share 100%)
  - frictionless: excess fraud count 17.46, excess fraud amount 7717.25
  - challenge: excess fraud count 1.32, excess fraud amount 224.65
  - deny: excess fraud count -0.11, excess fraud amount -26.71
- `issuer`: concentrated (top-3 excess fraud share 100%)
  - ISSUER_E: excess fraud count 18.50, excess fraud amount 6137.35
  - ISSUER_A: excess fraud count 1.39, excess fraud amount 1904.57
  - ISSUER_D: excess fraud count -0.18, excess fraud amount -8.39
- `card_country`: concentrated (top-3 excess fraud share 100%)
  - DE: excess fraud count 18.50, excess fraud amount 6137.35
  - IL: excess fraud count 0.86, excess fraud amount 1858.45
  - GB: excess fraud count -0.18, excess fraud amount -8.39
- `merchant_category`: concentrated (top-3 excess fraud share 100%)
  - electronics: excess fraud count 19.54, excess fraud amount 8048.06
  - food_delivery: excess fraud count 0.71, excess fraud amount 21.02
  - subscriptions: excess fraud count -0.18, excess fraud amount -2.36

### Period 2026-10-22 — concentrated (vs recent baseline)

- `entity`: broad (top-3 excess fraud share 4%)
  - SYNPAN-0014082: excess fraud count 1.00, excess fraud amount 789.32
  - SYNPAN-0009277: excess fraud count 1.00, excess fraud amount 494.49
  - SYNPAN-0016332: excess fraud count 1.00, excess fraud amount 481.70
- `counterparty`: concentrated (top-3 excess fraud share 100%)
  - MERCH_04: excess fraud count 31.86, excess fraud amount 511.70
  - MERCH_09: excess fraud count 18.00, excess fraud amount 211.76
  - MERCH_07: excess fraud count 0.00, excess fraud amount 0.00
- `status`: concentrated (top-3 excess fraud share 100%)
  - challenge: excess fraud count 5.29, excess fraud amount 1133.58
  - deny: excess fraud count 0.71, excess fraud amount -78.07
  - frictionless: excess fraud count 39.57, excess fraud amount -3123.55
- `issuer`: concentrated (top-3 excess fraud share 100%)
  - ISSUER_D: excess fraud count 50.00, excess fraud amount 726.38
  - ISSUER_F: excess fraud count 0.00, excess fraud amount 0.00
  - ISSUER_C: excess fraud count -0.14, excess fraud amount -8.16
- `card_country`: concentrated (top-3 excess fraud share 100%)
  - GB: excess fraud count 50.00, excess fraud amount 726.38
  - FR: excess fraud count 0.00, excess fraud amount 0.00
  - US: excess fraud count -0.14, excess fraud amount -8.16
- `merchant_category`: concentrated (top-3 excess fraud share 100%)
  - digital_goods: excess fraud count 31.86, excess fraud amount 511.70
  - gift_cards: excess fraud count 18.00, excess fraud amount 211.76
  - subscriptions: excess fraud count 0.00, excess fraud amount 0.00

## Evidence

Showing 12 of 92 queries. Full SQL, parameters, and outputs are in `queries.json`.

### period_metrics

```sql
SELECT CAST("timestamp" AS DATE) AS period, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount, MIN("timestamp") AS min_ts, MAX("timestamp") AS max_ts FROM "fraud_events" WHERE "timestamp" IS NOT NULL GROUP BY 1 ORDER BY 1
```

### partial_period_assessment

```sql
derived from period_metrics max_ts / volume vs median
```

### segment_entity_2026-10-14

```sql
SELECT CAST("entity" AS VARCHAR) AS segment, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) = DATE '2026-10-14' GROUP BY 1 ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC
```

### segment_baseline_entity_2026-10-14

```sql
SELECT CAST("entity" AS VARCHAR) AS segment, COUNT(*) * 1.0 / 28 AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) * 1.0 / 28 AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / 28 AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) * 1.0 / 28 AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) IN (DATE '2026-09-09', DATE '2026-09-10', DATE '2026-09-11', DATE '2026-09-12', DATE '2026-09-13', DATE '2026-09-14', DATE '2026-09-15', DATE '2026-09-16', DATE '2026-09-17', DATE '2026-09-18', DATE '2026-09-19', DATE '2026-09-20', DATE '2026-09-21', DATE '2026-09-22', DATE '2026-09-23', DATE '2026-09-24', DATE '2026-09-25', DATE '2026-09-26', DATE '2026-09-27', DATE '2026-09-28', DATE '2026-09-29', DATE '2026-09-30', DATE '2026-10-01', DATE '2026-10-02', DATE '2026-10-03', DATE '2026-10-04', DATE '2026-10-05', DATE '2026-10-06') GROUP BY 1
```

### segment_counterparty_2026-10-14

```sql
SELECT CAST("counterparty" AS VARCHAR) AS segment, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) = DATE '2026-10-14' GROUP BY 1 ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC
```

### segment_baseline_counterparty_2026-10-14

```sql
SELECT CAST("counterparty" AS VARCHAR) AS segment, COUNT(*) * 1.0 / 28 AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) * 1.0 / 28 AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / 28 AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) * 1.0 / 28 AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) IN (DATE '2026-09-09', DATE '2026-09-10', DATE '2026-09-11', DATE '2026-09-12', DATE '2026-09-13', DATE '2026-09-14', DATE '2026-09-15', DATE '2026-09-16', DATE '2026-09-17', DATE '2026-09-18', DATE '2026-09-19', DATE '2026-09-20', DATE '2026-09-21', DATE '2026-09-22', DATE '2026-09-23', DATE '2026-09-24', DATE '2026-09-25', DATE '2026-09-26', DATE '2026-09-27', DATE '2026-09-28', DATE '2026-09-29', DATE '2026-09-30', DATE '2026-10-01', DATE '2026-10-02', DATE '2026-10-03', DATE '2026-10-04', DATE '2026-10-05', DATE '2026-10-06') GROUP BY 1
```

### segment_status_2026-10-14

```sql
SELECT CAST("status" AS VARCHAR) AS segment, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) = DATE '2026-10-14' GROUP BY 1 ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC
```

### segment_baseline_status_2026-10-14

```sql
SELECT CAST("status" AS VARCHAR) AS segment, COUNT(*) * 1.0 / 28 AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) * 1.0 / 28 AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / 28 AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) * 1.0 / 28 AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) IN (DATE '2026-09-09', DATE '2026-09-10', DATE '2026-09-11', DATE '2026-09-12', DATE '2026-09-13', DATE '2026-09-14', DATE '2026-09-15', DATE '2026-09-16', DATE '2026-09-17', DATE '2026-09-18', DATE '2026-09-19', DATE '2026-09-20', DATE '2026-09-21', DATE '2026-09-22', DATE '2026-09-23', DATE '2026-09-24', DATE '2026-09-25', DATE '2026-09-26', DATE '2026-09-27', DATE '2026-09-28', DATE '2026-09-29', DATE '2026-09-30', DATE '2026-10-01', DATE '2026-10-02', DATE '2026-10-03', DATE '2026-10-04', DATE '2026-10-05', DATE '2026-10-06') GROUP BY 1
```

### segment_issuer_2026-10-14

```sql
SELECT CAST("issuer" AS VARCHAR) AS segment, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) = DATE '2026-10-14' GROUP BY 1 ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC
```

### segment_baseline_issuer_2026-10-14

```sql
SELECT CAST("issuer" AS VARCHAR) AS segment, COUNT(*) * 1.0 / 28 AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) * 1.0 / 28 AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / 28 AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) * 1.0 / 28 AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) IN (DATE '2026-09-09', DATE '2026-09-10', DATE '2026-09-11', DATE '2026-09-12', DATE '2026-09-13', DATE '2026-09-14', DATE '2026-09-15', DATE '2026-09-16', DATE '2026-09-17', DATE '2026-09-18', DATE '2026-09-19', DATE '2026-09-20', DATE '2026-09-21', DATE '2026-09-22', DATE '2026-09-23', DATE '2026-09-24', DATE '2026-09-25', DATE '2026-09-26', DATE '2026-09-27', DATE '2026-09-28', DATE '2026-09-29', DATE '2026-09-30', DATE '2026-10-01', DATE '2026-10-02', DATE '2026-10-03', DATE '2026-10-04', DATE '2026-10-05', DATE '2026-10-06') GROUP BY 1
```

### segment_card_country_2026-10-14

```sql
SELECT CAST("card_country" AS VARCHAR) AS segment, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) = DATE '2026-10-14' GROUP BY 1 ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC
```

### segment_baseline_card_country_2026-10-14

```sql
SELECT CAST("card_country" AS VARCHAR) AS segment, COUNT(*) * 1.0 / 28 AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) * 1.0 / 28 AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / 28 AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) * 1.0 / 28 AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) IN (DATE '2026-09-09', DATE '2026-09-10', DATE '2026-09-11', DATE '2026-09-12', DATE '2026-09-13', DATE '2026-09-14', DATE '2026-09-15', DATE '2026-09-16', DATE '2026-09-17', DATE '2026-09-18', DATE '2026-09-19', DATE '2026-09-20', DATE '2026-09-21', DATE '2026-09-22', DATE '2026-09-23', DATE '2026-09-24', DATE '2026-09-25', DATE '2026-09-26', DATE '2026-09-27', DATE '2026-09-28', DATE '2026-09-29', DATE '2026-09-30', DATE '2026-10-01', DATE '2026-10-02', DATE '2026-10-03', DATE '2026-10-04', DATE '2026-10-05', DATE '2026-10-06') GROUP BY 1
```
