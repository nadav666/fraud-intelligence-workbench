# Investigation — b2b_payments

- View: `fraud_events`
- Period grain: `day`
- Anomalies flagged: **4**

## Partial-period flags

- trailing day 2026-07-15 ends at 2026-07-15T09:18:00 (before 23:00)
- trailing week is incomplete: last date 2026-07-15 is not Sunday
- trailing month is incomplete: last date 2026-07-15 is not month-end
- Excluded from anomaly scoring: 2026-07-15

## Anomalies

### 2026-06-10

- spike on `fraud_amount` vs recent baseline: value=5.382e+04, median=37.15, z=8.24

### 2026-06-20

- spike on `fraud_amount` vs recent baseline: value=2.642e+04, median=3250, z=3.55
- drift on `fraud_amount` vs older baseline: value=2.642e+04, median=18.57, z=4.05

### 2026-06-22

- spike on `fraud_amount` vs recent baseline: value=3.806e+04, median=0, z=5.83

### 2026-07-10

- spike on `fraud_count` vs recent baseline: value=18, median=0, z=12.14
- spike on `fraud_amount` vs recent baseline: value=2.659e+05, median=0, z=40.75

## Segment attribution

### Period 2026-06-10 — concentrated (vs recent baseline)

- `entity`: concentrated (top-3 excess fraud share 75%)
  - ACCT-0004: excess fraud count 1.00, excess fraud amount 17110.04
  - ACCT-0011: excess fraud count 1.00, excess fraud amount 14773.96
  - ACCT-0066: excess fraud count 1.00, excess fraud amount 13077.34
- `counterparty`: concentrated (top-3 excess fraud share 75%)
  - IBAN4588269668: excess fraud count 1.00, excess fraud amount 17110.04
  - IBAN5357501856: excess fraud count 1.00, excess fraud amount 14773.96
  - IBAN7655449762: excess fraud count 1.00, excess fraud amount 13077.34
- `status`: concentrated (top-3 excess fraud share 100%)
  - rejected: excess fraud count 2.86, excess fraud amount 39102.65
  - released: excess fraud count 0.57, excess fraud amount 10062.23
  - held: excess fraud count 0.00, excess fraud amount 0.00
- `score`: concentrated (top-3 excess fraud share 100%)
  - high: excess fraud count 2.00, excess fraud amount 27851.30
  - low: excess fraud count 0.71, excess fraud amount 15891.21
  - medium: excess fraud count 0.71, excess fraud amount 5422.37
- `ccy`: concentrated (top-3 excess fraud share 100%)
  - GBP: excess fraud count 3.00, excess fraud amount 44961.34
  - USD: excess fraud count 0.57, excess fraud amount 5999.82
  - EUR: excess fraud count -0.14, excess fraud amount -1796.28
- `accounts__acct_no`: concentrated (top-3 excess fraud share 75%)
  - ACCT-0004: excess fraud count 1.00, excess fraud amount 17110.04
  - ACCT-0011: excess fraud count 1.00, excess fraud amount 14773.96
  - ACCT-0066: excess fraud count 1.00, excess fraud amount 13077.34

### Period 2026-06-20 — concentrated (vs recent baseline)

- `entity`: concentrated (top-3 excess fraud share 100%)
  - ACCT-0014: excess fraud count 1.00, excess fraud amount 15641.33
  - ACCT-0013: excess fraud count 1.00, excess fraud amount 10774.84
  - ACCT-0062: excess fraud count 0.00, excess fraud amount 0.00
- `counterparty`: concentrated (top-3 excess fraud share 100%)
  - IBAN8266252438: excess fraud count 1.00, excess fraud amount 15641.33
  - IBAN9989642546: excess fraud count 1.00, excess fraud amount 10774.84
  - IBAN2277421636: excess fraud count 0.00, excess fraud amount 0.00
- `status`: concentrated (top-3 excess fraud share 100%)
  - held: excess fraud count 1.00, excess fraud amount 15641.33
  - rejected: excess fraud count 0.57, excess fraud amount 6542.57
  - released: excess fraud count -0.14, excess fraud amount -1684.35
- `score`: concentrated (top-3 excess fraud share 100%)
  - high: excess fraud count 0.71, excess fraud amount 12858.62
  - medium: excess fraud count 0.71, excess fraud amount 7640.93
  - low: excess fraud count 0.00, excess fraud amount 0.00
- `ccy`: concentrated (top-3 excess fraud share 100%)
  - GBP: excess fraud count 0.86, excess fraud amount 13956.98
  - USD: excess fraud count 0.86, excess fraud amount 8456.41
  - EUR: excess fraud count -0.29, excess fraud amount -1913.83
- `accounts__acct_no`: concentrated (top-3 excess fraud share 100%)
  - ACCT-0014: excess fraud count 1.00, excess fraud amount 15641.33
  - ACCT-0013: excess fraud count 1.00, excess fraud amount 10774.84
  - ACCT-0062: excess fraud count 0.00, excess fraud amount 0.00

### Period 2026-06-22 — concentrated (vs recent baseline)

- `entity`: concentrated (top-3 excess fraud share 75%)
  - ACCT-0040: excess fraud count 1.00, excess fraud amount 17606.27
  - ACCT-0041: excess fraud count 1.00, excess fraud amount 14209.86
  - ACCT-0055: excess fraud count 1.00, excess fraud amount 6205.66
- `counterparty`: concentrated (top-3 excess fraud share 75%)
  - IBAN4167298652: excess fraud count 1.00, excess fraud amount 17606.27
  - IBAN5808858383: excess fraud count 1.00, excess fraud amount 14209.86
  - IBAN6120465592: excess fraud count 1.00, excess fraud amount 6205.66
- `status`: concentrated (top-3 excess fraud share 100%)
  - rejected: excess fraud count 3.57, excess fraud amount 34603.45
  - released: excess fraud count 0.00, excess fraud amount 0.00
  - held: excess fraud count -0.14, excess fraud amount -2234.48
- `score`: concentrated (top-3 excess fraud share 100%)
  - low: excess fraud count 2.00, excess fraud amount 31816.13
  - high: excess fraud count 0.71, excess fraud amount 3506.91
  - medium: excess fraud count 0.71, excess fraud amount -2954.06
- `ccy`: concentrated (top-3 excess fraud share 100%)
  - EUR: excess fraud count 1.71, excess fraud amount 18501.69
  - USD: excess fraud count 1.86, excess fraud amount 16101.77
  - GBP: excess fraud count -0.14, excess fraud amount -2234.48
- `accounts__acct_no`: concentrated (top-3 excess fraud share 75%)
  - ACCT-0040: excess fraud count 1.00, excess fraud amount 17606.27
  - ACCT-0041: excess fraud count 1.00, excess fraud amount 14209.86
  - ACCT-0055: excess fraud count 1.00, excess fraud amount 6205.66

### Period 2026-07-10 — concentrated (vs recent baseline)

- `entity`: concentrated (top-3 excess fraud share 100%)
  - ACCT-0000: excess fraud count 18.00, excess fraud amount 265910.30
  - ACCT-0016: excess fraud count 0.00, excess fraud amount 0.00
  - ACCT-0038: excess fraud count 0.00, excess fraud amount 0.00
- `counterparty`: broad (top-3 excess fraud share 17%)
  - IBAN5884792606: excess fraud count 1.00, excess fraud amount 22559.78
  - IBAN1842085114: excess fraud count 1.00, excess fraud amount 21905.67
  - IBAN6504544772: excess fraud count 1.00, excess fraud amount 21728.76
- `status`: concentrated (top-3 excess fraud share 100%)
  - rejected: excess fraud count 17.86, excess fraud amount 264500.34
  - released: excess fraud count 0.00, excess fraud amount 0.00
  - held: excess fraud count -0.14, excess fraud amount -1456.80
- `score`: concentrated (top-3 excess fraud share 100%)
  - high: excess fraud count 17.71, excess fraud amount 263043.54
  - medium: excess fraud count 0.00, excess fraud amount 0.00
  - low: excess fraud count 0.00, excess fraud amount 0.00
- `ccy`: concentrated (top-3 excess fraud share 100%)
  - EUR: excess fraud count 7.00, excess fraud amount 106393.54
  - USD: excess fraud count 5.86, excess fraud amount 88675.56
  - GBP: excess fraud count 4.86, excess fraud amount 67974.44
- `accounts__acct_no`: concentrated (top-3 excess fraud share 100%)
  - ACCT-0000: excess fraud count 18.00, excess fraud amount 265910.30
  - ACCT-0016: excess fraud count 0.00, excess fraud amount 0.00
  - ACCT-0038: excess fraud count 0.00, excess fraud amount 0.00

## Evidence

Showing 12 of 98 queries. Full SQL, parameters, and outputs are in `queries.json`.

### period_metrics

```sql
SELECT CAST("timestamp" AS DATE) AS period, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount, MIN("timestamp") AS min_ts, MAX("timestamp") AS max_ts FROM "fraud_events" WHERE "timestamp" IS NOT NULL GROUP BY 1 ORDER BY 1
```

### partial_period_assessment

```sql
derived from period_metrics max_ts / volume vs median
```

### segment_entity_2026-06-10

```sql
SELECT CAST("entity" AS VARCHAR) AS segment, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) = DATE '2026-06-10' GROUP BY 1 ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC
```

### segment_baseline_entity_2026-06-10

```sql
SELECT CAST("entity" AS VARCHAR) AS segment, COUNT(*) * 1.0 / 7 AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) * 1.0 / 7 AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / 7 AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) * 1.0 / 7 AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) IN (DATE '2026-06-03', DATE '2026-06-04', DATE '2026-06-05', DATE '2026-06-06', DATE '2026-06-07', DATE '2026-06-08', DATE '2026-06-09') GROUP BY 1
```

### segment_counterparty_2026-06-10

```sql
SELECT CAST("counterparty" AS VARCHAR) AS segment, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) = DATE '2026-06-10' GROUP BY 1 ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC
```

### segment_baseline_counterparty_2026-06-10

```sql
SELECT CAST("counterparty" AS VARCHAR) AS segment, COUNT(*) * 1.0 / 7 AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) * 1.0 / 7 AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / 7 AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) * 1.0 / 7 AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) IN (DATE '2026-06-03', DATE '2026-06-04', DATE '2026-06-05', DATE '2026-06-06', DATE '2026-06-07', DATE '2026-06-08', DATE '2026-06-09') GROUP BY 1
```

### segment_status_2026-06-10

```sql
SELECT CAST("status" AS VARCHAR) AS segment, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) = DATE '2026-06-10' GROUP BY 1 ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC
```

### segment_baseline_status_2026-06-10

```sql
SELECT CAST("status" AS VARCHAR) AS segment, COUNT(*) * 1.0 / 7 AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) * 1.0 / 7 AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / 7 AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) * 1.0 / 7 AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) IN (DATE '2026-06-03', DATE '2026-06-04', DATE '2026-06-05', DATE '2026-06-06', DATE '2026-06-07', DATE '2026-06-08', DATE '2026-06-09') GROUP BY 1
```

### segment_score_2026-06-10

```sql
SELECT CAST("score" AS VARCHAR) AS segment, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) = DATE '2026-06-10' GROUP BY 1 ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC
```

### segment_baseline_score_2026-06-10

```sql
SELECT CAST("score" AS VARCHAR) AS segment, COUNT(*) * 1.0 / 7 AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) * 1.0 / 7 AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / 7 AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) * 1.0 / 7 AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) IN (DATE '2026-06-03', DATE '2026-06-04', DATE '2026-06-05', DATE '2026-06-06', DATE '2026-06-07', DATE '2026-06-08', DATE '2026-06-09') GROUP BY 1
```

### segment_ccy_2026-06-10

```sql
SELECT CAST("ccy" AS VARCHAR) AS segment, COUNT(*) AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) = DATE '2026-06-10' GROUP BY 1 ORDER BY fraud_amount DESC, fraud_count DESC, volume DESC
```

### segment_baseline_ccy_2026-06-10

```sql
SELECT CAST("ccy" AS VARCHAR) AS segment, COUNT(*) * 1.0 / 7 AS volume, SUM(TRY_CAST("amount" AS DOUBLE)) * 1.0 / 7 AS amount, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / 7 AS fraud_count, SUM(CASE WHEN CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END = 1 THEN TRY_CAST("amount" AS DOUBLE) ELSE 0 END) * 1.0 / 7 AS fraud_amount FROM "fraud_events" WHERE CAST("timestamp" AS DATE) IN (DATE '2026-06-03', DATE '2026-06-04', DATE '2026-06-05', DATE '2026-06-06', DATE '2026-06-07', DATE '2026-06-08', DATE '2026-06-09') GROUP BY 1
```
