# Rule proposals — b2b_payments

All rules are proposals only and require explicit human approval.

- Train: 2026-06-01 → 2026-07-01
- Holdout: 2026-07-02 → 2026-07-14
- FP cost: 5.0
- Loss rate: 1.0

## Proposals

### rule_001 — needs_review

- Predicate: `(TRY_CAST("amount" AS DOUBLE) >= 8983.3)`
- Train precision 0.040, recall 0.654, flagged 420, FP 403, FN 9, net benefit $229960.73
- Holdout precision 0.126, recall 0.957, flagged 175, FP 153, FN 1, net benefit $317854.07
- Same-volume score baseline holdout precision 0.113, net benefit $326395.92
- Note: holdout precision is much higher than train; later window may reflect a new attack pattern

### rule_002 — needs_review

- Predicate: `(CAST("status" AS VARCHAR) = 'rejected')`
- Train precision 0.062, recall 0.692, flagged 291, FP 273, FN 8, net benefit $198528.71
- Holdout precision 0.156, recall 0.870, flagged 128, FP 108, FN 3, net benefit $287956.64
- Same-volume score baseline holdout precision 0.113, net benefit $326395.92
- Note: holdout precision is much higher than train; later window may reflect a new attack pattern

### rule_004 — needs_review

- Predicate: `(TRY_CAST("amount" AS DOUBLE) >= 8983.3) AND (CAST("status" AS VARCHAR) = 'rejected')`
- Train precision 0.090, recall 0.500, flagged 145, FP 132, FN 13, net benefit $178232.65
- Holdout precision 0.271, recall 0.826, flagged 70, FP 51, FN 4, net benefit $279564.79
- Same-volume score baseline holdout precision 0.191, net benefit $313404.38
- Note: holdout precision is much higher than train; later window may reflect a new attack pattern

### rule_008 — needs_review

- Predicate: `(TRY_CAST("amount" AS DOUBLE) >= 13505.29)`
- Train precision 0.038, recall 0.308, flagged 210, FP 202, FN 18, net benefit $126012.73
- Holdout precision 0.130, recall 0.435, flagged 77, FP 67, FN 13, net benefit $178803.65
- Same-volume score baseline holdout precision 0.191, net benefit $313404.38
- Note: holdout precision is much higher than train; later window may reflect a new attack pattern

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
- Note: holdout precision is much higher than train; later window may reflect a new attack pattern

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

## Rejected as overfit / transient

- rule_003: holdout precision degraded versus train, holdout recall collapsed versus train (`(TRY_CAST("devices__devices_row_count" AS DOUBLE) >= 2.0)`)
- rule_005: holdout recall collapsed versus train (`(TRY_CAST("devices__devices_row_count" AS DOUBLE) >= 2.0) AND (TRY_CAST("amount" AS DOUBLE) >= 8983.3)`)
- rule_006: holdout precision degraded versus train, holdout recall collapsed versus train (`(TRY_CAST("devices__devices_row_count" AS DOUBLE) >= 2.0) AND (CAST("status" AS VARCHAR) = 'rejected')`)
- rule_007: holdout precision degraded versus train, holdout recall collapsed versus train (`(TRY_CAST("devices__devices_row_count" AS DOUBLE) >= 3.0)`)
- rule_010: holdout precision degraded versus train, holdout recall collapsed versus train (`(TRY_CAST("devices__devices_row_count" AS DOUBLE) >= 2.0) AND (TRY_CAST("amount" AS DOUBLE) >= 8983.3) AND (CAST("status" AS VARCHAR) = 'rejected')`)
- rule_011: holdout precision degraded versus train, holdout recall collapsed versus train (`(CAST("accounts__kyc_tier" AS VARCHAR) = 'enhanced')`)
- rule_014: holdout precision degraded versus train, holdout recall collapsed versus train (`(CAST("score" AS VARCHAR) = 'medium')`)
- rule_015: holdout precision degraded versus train, holdout recall collapsed versus train (`(CAST("accounts__kyc_tier" AS VARCHAR) = 'standard')`)

## Evidence

Showing 12 of 1182 queries. Full SQL, parameters, and outputs are in `queries.json`.

### rule_daily_periods

```sql
SELECT CAST("timestamp" AS DATE) AS period, COUNT(*) AS volume, MAX("timestamp") AS max_ts FROM "fraud_events" WHERE "timestamp" IS NOT NULL GROUP BY 1 ORDER BY 1
```

### candidate_values_counterparty

```sql
SELECT CAST("counterparty" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_status

```sql
SELECT CAST("status" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_score

```sql
SELECT CAST("score" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_ccy

```sql
SELECT CAST("ccy" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_accounts__acct_no

```sql
SELECT CAST("accounts__acct_no" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_accounts__legal_name

```sql
SELECT CAST("accounts__legal_name" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_accounts__country

```sql
SELECT CAST("accounts__country" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_accounts__kyc_tier

```sql
SELECT CAST("accounts__kyc_tier" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_accounts__opened_on

```sql
SELECT CAST("accounts__opened_on" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_values_devices__acct_no

```sql
SELECT CAST("devices__acct_no" AS VARCHAR) AS value, COUNT(*) AS n, SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) AS fraud_n FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01' GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY (SUM(CASE WHEN "fraud_flag" IS NULL THEN 0 WHEN TRY_CAST("fraud_flag" AS INTEGER) = 1 THEN 1 WHEN LOWER(CAST("fraud_flag" AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1 ELSE 0 END) * 1.0 / COUNT(*)) DESC, COUNT(*) DESC LIMIT 8
```

### candidate_thresholds_amount

```sql
SELECT QUANTILE_CONT(TRY_CAST("amount" AS DOUBLE), 0.5) AS p50, QUANTILE_CONT(TRY_CAST("amount" AS DOUBLE), 0.75) AS p75, QUANTILE_CONT(TRY_CAST("amount" AS DOUBLE), 0.9) AS p90 FROM "fraud_events" WHERE "timestamp" IS NOT NULL AND CAST("timestamp" AS DATE) <= DATE '2026-07-01'
```
