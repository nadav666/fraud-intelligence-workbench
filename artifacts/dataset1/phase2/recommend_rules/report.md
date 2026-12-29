# Rule proposals — cnp_3ds

All rules are proposals only and require explicit human approval.

- Train: 2026-06-01 → 2026-09-15
- Holdout: 2026-09-16 → 2026-10-31
- FP cost: 5.0
- Loss rate: 1.0

## Proposals

No rule survived support, coverage, positive train Net Benefit, and holdout checks.

## Rejected as overfit / transient

- rule_001: holdout precision degraded versus train, holdout recall collapsed versus train, holdout net benefit is non-positive (`(CAST("counterparty" AS VARCHAR) = 'MERCH_13')`)
- rule_003: holdout recall collapsed versus train, holdout net benefit is non-positive (`(CAST("counterparty" AS VARCHAR) = 'MERCH_09')`)
- rule_004: holdout recall collapsed versus train, holdout net benefit is non-positive (`(CAST("merchant_category" AS VARCHAR) = 'gift_cards')`)
- rule_005: holdout precision degraded versus train, holdout recall collapsed versus train, holdout net benefit is non-positive (`(CAST("counterparty" AS VARCHAR) = 'MERCH_11')`)
- rule_006: holdout recall collapsed versus train, holdout net benefit is non-positive (`(CAST("merchant_category" AS VARCHAR) = 'gaming')`)
- rule_007: holdout precision degraded versus train, holdout recall collapsed versus train, holdout net benefit is non-positive (`(CAST("counterparty" AS VARCHAR) = 'MERCH_14')`)
- rule_008: holdout net benefit is non-positive (`(CAST("counterparty" AS VARCHAR) = 'MERCH_04')`)
- rule_009: holdout net benefit is non-positive (`(CAST("merchant_category" AS VARCHAR) = 'digital_goods')`)
- rule_010: holdout precision degraded versus train, holdout recall collapsed versus train, holdout net benefit is non-positive (`(CAST("counterparty" AS VARCHAR) = 'MERCH_02')`)
- rule_011: holdout precision degraded versus train, holdout recall collapsed versus train, holdout net benefit is non-positive (`(CAST("merchant_category" AS VARCHAR) = 'travel')`)

## Rejected for non-positive train Net Benefit

- rule_002: train NB $-64401.46, holdout NB $149858.99 (`(CAST("counterparty" AS VARCHAR) = 'MERCH_12')`)
- rule_012: train NB $-115291.43, holdout NB $60966.99 (`(TRY_CAST("amount" AS DOUBLE) >= 313.9)`)
- rule_018: train NB $-132428.51, holdout NB $118622.15 (`(CAST("merchant_category" AS VARCHAR) = 'electronics')`)
- rule_019: train NB $-149287.77, holdout NB $108434.55 (`(CAST("issuer" AS VARCHAR) = 'ISSUER_E')`)
- rule_020: train NB $-149287.77, holdout NB $108434.55 (`(CAST("card_country" AS VARCHAR) = 'DE')`)
- rule_021: train NB $-150329.34, holdout NB $108069.05 (`(CAST("ip_country" AS VARCHAR) = 'DE')`)

## Evidence

Showing 12 of 622 queries. Full SQL, parameters, and outputs are in `queries.json`.

### rule_daily_periods

```sql
SELECT CAST("timestamp" AS DATE) AS period, COUNT(*) AS volume, MAX("timestamp") AS max_ts FROM "fraud_events" WHERE "timestamp" IS NOT NULL GROUP BY 1 ORDER BY 1
```

### candidate_values_counterparty

```sql
SELECT CAST("counterparty" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_status

```sql
SELECT CAST("status" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_issuer

```sql
SELECT CAST("issuer" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_card_country

```sql
SELECT CAST("card_country" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_merchant_category

```sql
SELECT CAST("merchant_category" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_ip_country

```sql
SELECT CAST("ip_country" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_device_type

```sql
SELECT CAST("device_type" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_challenge_result

```sql
SELECT CAST("challenge_result" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_thresholds_amount

```sql
SELECT QUANTILE_CONT(TRY_CAST("amount" AS DOUBLE), 0.5) AS p50, QUANTILE_CONT(TRY_CAST("amount" AS DOUBLE), 0.75) AS p75, QUANTILE_CONT(TRY_CAST("amount" AS DOUBLE), 0.9) AS p90 FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15'
```

### candidate_thresholds_bin

```sql
SELECT QUANTILE_CONT(TRY_CAST("bin" AS DOUBLE), 0.5) AS p50, QUANTILE_CONT(TRY_CAST("bin" AS DOUBLE), 0.75) AS p75, QUANTILE_CONT(TRY_CAST("bin" AS DOUBLE), 0.9) AS p90 FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15'
```

### candidate_thresholds_device_age_days

```sql
SELECT QUANTILE_CONT(TRY_CAST("device_age_days" AS DOUBLE), 0.5) AS p50, QUANTILE_CONT(TRY_CAST("device_age_days" AS DOUBLE), 0.75) AS p75, QUANTILE_CONT(TRY_CAST("device_age_days" AS DOUBLE), 0.9) AS p90 FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-09-15'
```
