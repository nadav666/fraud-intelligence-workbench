# Integrity gate — cnp_3ds

- Overall status: **WARN**
- Unified view: `fraud_events`
- Generated at: 2026-12-28T19:45:36Z

## row_counts_and_schema_conformance — PASS

Base table transactions has 398403 rows; schema columns resolved.

Evidence SQL:

```sql
SELECT table_name, table_type FROM information_schema.tables WHERE table_schema = 'main' ORDER BY table_name
```

```sql
DESCRIBE "transactions"
```

```sql
SELECT COUNT(*) AS n FROM "transactions"
```

Result:

```json
{
  "objects": [
    {
      "table_name": "fraud_events",
      "table_type": "VIEW"
    },
    {
      "table_name": "transactions",
      "table_type": "BASE TABLE"
    }
  ],
  "row_counts": {
    "transactions": 398403
  },
  "missing": []
}
```

## primary_key_uniqueness — PASS

transactions.trx_id is unique across 398403 rows.

Evidence SQL:

```sql
SELECT
          COUNT(*) AS row_count,
          COUNT(DISTINCT "trx_id") AS distinct_pk,
          COUNT(*) FILTER (WHERE "trx_id" IS NULL) AS null_pk
        FROM "transactions"
```

```sql
SELECT "trx_id" AS pk, COUNT(*) AS n
        FROM "transactions"
        GROUP BY "trx_id"
        HAVING COUNT(*) > 1
        ORDER BY n DESC
        LIMIT 20
```

Result:

```json
{
  "stats": {
    "row_count": 398403,
    "distinct_pk": 398403,
    "null_pk": 0
  },
  "duplicate_examples": []
}
```

## null_rates_critical_fields — PASS

NULL rates on mapped fields are within tolerance.

Evidence SQL:

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "trx_id" IS NULL) AS null_count
            FROM "transactions"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "ts" IS NULL) AS null_count
            FROM "transactions"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "amount_usd" IS NULL) AS null_count
            FROM "transactions"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "pan" IS NULL) AS null_count
            FROM "transactions"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "pan" IS NULL) AS null_count
            FROM "transactions"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "merchant" IS NULL) AS null_count
            FROM "transactions"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "merchant" IS NULL) AS null_count
            FROM "transactions"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "fraud_reported" IS NULL) AS null_count
            FROM "transactions"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "fraud_reported" IS NULL) AS null_count
            FROM "transactions"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "decision" IS NULL) AS null_count
            FROM "transactions"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "decision" IS NULL) AS null_count
            FROM "transactions"
```

Result:

```json
{
  "transaction_id": {
    "table": "transactions",
    "column": "trx_id",
    "null_count": 0,
    "null_rate": 0.0
  },
  "timestamp": {
    "table": "transactions",
    "column": "ts",
    "null_count": 0,
    "null_rate": 0.0
  },
  "amount": {
    "table": "transactions",
    "column": "amount_usd",
    "null_count": 0,
    "null_rate": 0.0
  },
  "entity": {
    "table": "transactions",
    "column": "pan",
    "null_count": 0,
    "null_rate": 0.0
  },
  "card": {
    "table": "transactions",
    "column": "pan",
    "null_count": 0,
    "null_rate": 0.0
  },
  "counterparty": {
    "table": "transactions",
    "column": "merchant",
    "null_count": 0,
    "null_rate": 0.0
  },
  "merchant": {
    "table": "transactions",
    "column": "merchant",
    "null_count": 0,
    "null_rate": 0.0
  },
  "label": {
    "table": "transactions",
    "column": "fraud_reported",
    "null_count": 0,
    "null_rate": 0.0
  },
  "fraud_flag": {
    "table": "transactions",
    "column": "fraud_reported",
    "null_count": 0,
    "null_rate": 0.0
  },
  "status": {
    "table": "transactions",
    "column": "decision",
    "null_count": 0,
    "null_rate": 0.0
  },
  "decision": {
    "table": "transactions",
    "column": "decision",
    "null_count": 0,
    "null_rate": 0.0
  }
}
```

## timestamp_range_and_partial_period — WARN

Partial trailing period detected: trailing week is incomplete: last date 2026-10-31 is not Sunday

Evidence SQL:

```sql
SELECT
          MIN("ts") AS min_ts,
          MAX("ts") AS max_ts,
          COUNT(*) AS row_count,
          COUNT(*) FILTER (WHERE "ts" IS NULL) AS null_ts
        FROM "transactions"
```

```sql
SELECT
          CAST("ts" AS DATE) AS event_date,
          COUNT(*) AS n,
          MIN("ts") AS min_ts,
          MAX("ts") AS max_ts
        FROM "transactions"
        WHERE "ts" IS NOT NULL
        GROUP BY 1
        ORDER BY 1
```

Result:

```json
{
  "range": {
    "min_ts": "2026-06-01T00:03:04",
    "max_ts": "2026-10-31T23:59:34",
    "row_count": 398403,
    "null_ts": 0
  },
  "daily": [
    {
      "event_date": "2026-06-01",
      "n": 2238,
      "min_ts": "2026-06-01T00:03:04",
      "max_ts": "2026-06-01T23:59:02"
    },
    {
      "event_date": "2026-06-02",
      "n": 2329,
      "min_ts": "2026-06-02T00:00:26",
      "max_ts": "2026-06-02T23:59:58"
    },
    {
      "event_date": "2026-06-03",
      "n": 2413,
      "min_ts": "2026-06-03T00:02:01",
      "max_ts": "2026-06-03T23:58:32"
    },
    {
      "event_date": "2026-06-04",
      "n": 2448,
      "min_ts": "2026-06-04T00:00:56",
      "max_ts": "2026-06-04T23:56:42"
    },
    {
      "event_date": "2026-06-05",
      "n": 2632,
      "min_ts": "2026-06-05T00:00:16",
      "max_ts": "2026-06-05T23:59:43"
    },
    {
      "event_date": "2026-06-06",
      "n": 2084,
      "min_ts": "2026-06-06T00:01:13",
      "max_ts": "2026-06-06T23:59:32"
    },
    {
      "event_date": "2026-06-07",
      "n": 2070,
      "min_ts": "2026-06-07T00:02:48",
      "max_ts": "2026-06-07T23:59:57"
    },
    {
      "event_date": "2026-06-08",
      "n": 2389,
      "min_ts": "2026-06-08T00:02:56",
      "max_ts": "2026-06-08T23:59:27"
    },
    {
      "event_date": "2026-06-09",
      "n": 2364,
      "min_ts": "2026-06-09T00:03:09",
      "max_ts": "2026-06-09T23:59:55"
    },
    {
      "event_date": "2026-06-10",
      "n": 2421,
      "min_ts": "2026-06-10T00:00:58",
      "max_ts": "2026-06-10T23:59:40"
    },
    {
      "event_date": "2026-06-11",
      "n": 2546,
      "min_ts": "2026-06-11T00:00:04",
      "max_ts": "2026-06-11T23:58:20"
    },
    {
      "event_date": "2026-06-12",
      "n": 2541,
      "min_ts": "2026-06-12T00:00:50",
      "max_ts": "2026-06-12T23:59:26"
    },
    {
      "event_date": "2026-06-13",
      "n": 2114,
      "min_ts": "2026-06-13T00:02:01",
      "max_ts": "2026-06-13T23:59:03"
    },
    {
      "event_date": "2026-06-14",
      "n": 2031,
      "min_ts": "2026-06-14T00:00:09",
      "max_ts": "2026-06-14T23:59:54"
    },
    {
      "event_date": "2026-06-15",
      "n": 2351,
      "min_ts": "2026-06-15T00:00:41",
      "max_ts": "2026-06-15T23:59:21"
    },
    {
      "event_date": "2026-06-16",
      "n": 2307,
      "min_ts": "2026-06-16T00:01:29",
      "max_ts": "2026-06-16T23:57:52"
    },
    {
      "event_date": "2026-06-17",
      "n": 2467,
      "min_ts": "2026-06-17T00:02:20",
      "max_ts": "2026-06-17T23:58:43"
    },
    {
      "event_date": "2026-06-18",
      "n": 2482,
      "min_ts": "2026-06-18T00:00:02",
      "max_ts": "2026-06-18T23:58:53"
    },
    {
      "event_date": "2026-06-19",
      "n": 2568,
      "min_ts": "2026-06-19T00:00:09",
      "max_ts": "2026-06-19T23:59:54"
    },
    {
      "event_date": "2026-06-20",
      "n": 2101,
      "min_ts": "2026-06-20T00:00:21",
      "max_ts": "2026-06-20T23:58:51"
    },
    {
      "event_date": "2026-06-21",
      "n": 2022,
      "min_ts": "2026-06-21T00:10:40",
      "max_ts": "2026-06-21T23:59:58"
    },
    {
      "event_date": "2026-06-22",
      "n": 2462,
      "min_ts": "2026-06-22T00:02:51",
      "max_ts": "2026-06-22T23:59:13"
    },
    {
      "event_date": "2026-06-23",
      "n": 2396,
      "min_ts": "2026-06-23T00:00:29",
      "max_ts": "2026-06-23T23:59:00"
    },
    {
      "event_date": "2026-06-24",
      "n": 2517,
      "min_ts": "2026-06-24T00:00:05",
      "max_ts": "2026-06-24T23:59:59"
    },
    {
      "event_date": "2026-06-25",
      "n": 2575,
      "min_ts": "2026-06-25T00:01:41",
      "max_ts": "2026-06-25T23:59:32"
    },
    {
      "event_date": "2026-06-26",
      "n": 2722,
      "min_ts": "2026-06-26T00:00:51",
      "max_ts": "2026-06-26T23:59:54"
    },
    {
      "event_date": "2026-06-27",
      "n": 2096,
      "min_ts": "2026-06-27T00:02:22",
      "max_ts": "2026-06-27T23:58:04"
    },
    {
      "event_date": "2026-06-28",
      "n": 2004,
      "min_ts": "2026-06-28T00:01:01",
      "max_ts": "2026-06-28T23:58:52"
    },
    {
      "event_date": "2026-06-29",
      "n": 2397,
      "min_ts": "2026-06-29T00:01:56",
      "max_ts": "2026-06-29T23:59:31"
    },
    {
      "event_date": "2026-06-30",
      "n": 2364,
      "min_ts": "2026-06-30T00:00:42",
      "max_ts": "2026-06-30T23:59:34"
    },
    {
      "event_date": "2026-07-01",
      "n": 2494,
      "min_ts": "2026-07-01T00:00:37",
      "max_ts": "2026-07-01T23:57:17"
    },
    {
      "event_date": "2026-07-02",
      "n": 2498,
      "min_ts": "2026-07-02T00:01:26",
      "max_ts": "2026-07-02T23:59:16"
    },
    {
      "event_date": "2026-07-03",
      "n": 2611,
      "min_ts": "2026-07-03T00:01:39",
      "max_ts": "2026-07-03T23:57:41"
    },
    {
      "event_date": "2026-07-04",
      "n": 2171,
      "min_ts": "2026-07-04T00:06:40",
      "max_ts": "2026-07-04T23:58:18"
    },
    {
      "event_date": "2026-07-05",
      "n": 2151,
      "min_ts": "2026-07-05T00:00:26",
      "max_ts": "2026-07-05T23:59:56"
    },
    {
      "event_date": "2026-07-06",
      "n": 2439,
      "min_ts": "2026-07-06T00:02:32",
      "max_ts": "2026-07-06T23:59:50"
    },
    {
      "event_date": "2026-07-07",
      "n": 2515,
      "min_ts": "2026-07-07T00:02:31",
      "max_ts": "2026-07-07T23:58:55"
    },
    {
      "event_date": "2026-07-08",
      "n": 2532,
      "min_ts": "2026-07-08T00:04:36",
      "max_ts": "2026-07-08T23:59:20"
    },
    {
      "event_date": "2026-07-09",
      "n": 2554,
      "min_ts": "2026-07-09T00:01:24",
      "max_ts": "2026-07-09T23:59:43"
    },
    {
      "event_date": "2026-07-10",
      "n": 2637,
      "min_ts": "2026-07-10T00:00:09",
      "max_ts": "2026-07-10T23:58:50"
    },
    {
      "event_date": "2026-07-11",
      "n": 2259,
      "min_ts": "2026-07-11T00:00:14",
      "max_ts": "2026-07-11T23:59:28"
    },
    {
      "event_date": "2026-07-12",
      "n": 2061,
      "min_ts": "2026-07-12T00:02:20",
      "max_ts": "2026-07-12T23:58:38"
    },
    {
      "event_date": "2026-07-13",
      "n": 2426,
      "min_ts": "2026-07-13T00:01:07",
      "max_ts": "2026-07-13T23:59:41"
    },
    {
      "event_date": "2026-07-14",
      "n": 2516,
      "min_ts": "2026-07-14T00:02:10",
      "max_ts": "2026-07-14T23:59:56"
    },
    {
      "event_date": "2026-07-15",
      "n": 2562,
      "min_ts": "2026-07-15T00:00:57",
      "max_ts": "2026-07-15T23:58:49"
    },
    {
      "event_date": "2026-07-16",
      "n": 2685,
      "min_ts": "2026-07-16T00:03:00",
      "max_ts": "2026-07-16T23:58:34"
    },
    {
      "event_date": "2026-07-17",
      "n": 2790,
      "min_ts": "2026-07-17T00:04:52",
      "max_ts": "2026-07-17T23:59:53"
    },
    {
      "event_date": "2026-07-18",
      "n": 2228,
      "min_ts": "2026-07-18T00:12:20",
      "max_ts": "2026-07-18T23:59:41"
    },
    {
      "event_date": "2026-07-19",
      "n": 2121,
      "min_ts": "2026-07-19T00:03:40",
      "max_ts": "2026-07-19T23:57:51"
    },
    {
      "event_date": "2026-07-20",
      "n": 2496,
      "min_ts": "2026-07-20T00:01:57",
      "max_ts": "2026-07-20T23:59:29"
    },
    {
      "event_date": "2026-07-21",
      "n": 2483,
      "min_ts": "2026-07-21T00:00:40",
      "max_ts": "2026-07-21T23:59:31"
    },
    {
      "event_date": "2026-07-22",
      "n": 2549,
      "min_ts": "2026-07-22T00:05:11",
      "max_ts": "2026-07-22T23:58:57"
    },
    {
      "event_date": "2026-07-23",
      "n": 2542,
      "min_ts": "2026-07-23T00:01:10",
      "max_ts": "2026-07-23T23:58:57"
    },
    {
      "event_date": "2026-07-24",
      "n": 2675,
      "min_ts": "2026-07-24T00:01:12",
      "max_ts": "2026-07-24T23:59:44"
    },
    {
      "event_date": "2026-07-25",
      "n": 2252,
      "min_ts": "2026-07-25T00:02:15",
      "max_ts": "2026-07-25T23:58:28"
    },
    {
      "event_date": "2026-07-26",
      "n": 2117,
      "min_ts": "2026-07-26T00:00:20",

... truncated ...
```

## join_reconciliation_fanout — PASS

Single-table view preserves 398403 rows and amount 51691006.689999685.

Evidence SQL:

```sql
SELECT COUNT(*) AS n
        FROM information_schema.tables
        WHERE table_schema = 'main' AND table_name = 'fraud_events'
```

```sql
SELECT COUNT(*) AS n, SUM(TRY_CAST("amount_usd" AS DOUBLE)) AS total_amount
        FROM "transactions"
```

```sql
SELECT COUNT(*) AS n, SUM(TRY_CAST(amount AS DOUBLE)) AS total_amount
        FROM "fraud_events"
```

Result:

```json
{
  "base": {
    "n": 398403,
    "total_amount": 51691006.689999685
  },
  "view": {
    "n": 398403,
    "total_amount": 51691006.689999685
  },
  "joins": []
}
```
