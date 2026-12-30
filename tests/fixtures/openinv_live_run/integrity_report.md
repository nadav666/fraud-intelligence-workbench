# Integrity gate — cnp_3ds_v2

- Overall status: **PASS**
- Unified view: `fraud_events`
- Generated at: 2026-12-30T14:03:21Z

## row_counts_and_schema_conformance — PASS

Base table transactions_v2 has 589106 rows; schema columns resolved.

Evidence SQL:

```sql
SELECT table_name, table_type FROM information_schema.tables WHERE table_schema = 'main' ORDER BY table_name
```

```sql
DESCRIBE "transactions_v2"
```

```sql
SELECT COUNT(*) AS n FROM "transactions_v2"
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
      "table_name": "transactions_v2",
      "table_type": "BASE TABLE"
    }
  ],
  "row_counts": {
    "transactions_v2": 589106
  },
  "missing": []
}
```

## primary_key_uniqueness — PASS

transactions_v2.trx_id is unique across 589106 rows.

Evidence SQL:

```sql
SELECT
          COUNT(*) AS row_count,
          COUNT(DISTINCT "trx_id") AS distinct_pk,
          COUNT(*) FILTER (WHERE "trx_id" IS NULL) AS null_pk
        FROM "transactions_v2"
```

```sql
SELECT "trx_id" AS pk, COUNT(*) AS n
        FROM "transactions_v2"
        GROUP BY "trx_id"
        HAVING COUNT(*) > 1
        ORDER BY n DESC
        LIMIT 20
```

Result:

```json
{
  "stats": {
    "row_count": 589106,
    "distinct_pk": 589106,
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
            FROM "transactions_v2"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "ts" IS NULL) AS null_count
            FROM "transactions_v2"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "amount_usd" IS NULL) AS null_count
            FROM "transactions_v2"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "pan" IS NULL) AS null_count
            FROM "transactions_v2"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "pan" IS NULL) AS null_count
            FROM "transactions_v2"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "merchant" IS NULL) AS null_count
            FROM "transactions_v2"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "merchant" IS NULL) AS null_count
            FROM "transactions_v2"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "fraud_reported" IS NULL) AS null_count
            FROM "transactions_v2"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "fraud_reported" IS NULL) AS null_count
            FROM "transactions_v2"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "decision" IS NULL) AS null_count
            FROM "transactions_v2"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "decision" IS NULL) AS null_count
            FROM "transactions_v2"
```

Result:

```json
{
  "transaction_id": {
    "table": "transactions_v2",
    "column": "trx_id",
    "null_count": 0,
    "null_rate": 0.0
  },
  "timestamp": {
    "table": "transactions_v2",
    "column": "ts",
    "null_count": 0,
    "null_rate": 0.0
  },
  "amount": {
    "table": "transactions_v2",
    "column": "amount_usd",
    "null_count": 0,
    "null_rate": 0.0
  },
  "entity": {
    "table": "transactions_v2",
    "column": "pan",
    "null_count": 0,
    "null_rate": 0.0
  },
  "card": {
    "table": "transactions_v2",
    "column": "pan",
    "null_count": 0,
    "null_rate": 0.0
  },
  "counterparty": {
    "table": "transactions_v2",
    "column": "merchant",
    "null_count": 0,
    "null_rate": 0.0
  },
  "merchant": {
    "table": "transactions_v2",
    "column": "merchant",
    "null_count": 0,
    "null_rate": 0.0
  },
  "label": {
    "table": "transactions_v2",
    "column": "fraud_reported",
    "null_count": 0,
    "null_rate": 0.0
  },
  "fraud_flag": {
    "table": "transactions_v2",
    "column": "fraud_reported",
    "null_count": 0,
    "null_rate": 0.0
  },
  "status": {
    "table": "transactions_v2",
    "column": "decision",
    "null_count": 0,
    "null_rate": 0.0
  },
  "decision": {
    "table": "transactions_v2",
    "column": "decision",
    "null_count": 0,
    "null_rate": 0.0
  }
}
```

## timestamp_range_and_partial_period — PASS

Timestamp range 2026-06-01T00:03:35 → 2026-12-31T23:59:26 looks complete at day/month grain.

Evidence SQL:

```sql
SELECT
          MIN("ts") AS min_ts,
          MAX("ts") AS max_ts,
          COUNT(*) AS row_count,
          COUNT(*) FILTER (WHERE "ts" IS NULL) AS null_ts
        FROM "transactions_v2"
```

```sql
SELECT
          CAST("ts" AS DATE) AS event_date,
          COUNT(*) AS n,
          MIN("ts") AS min_ts,
          MAX("ts") AS max_ts
        FROM "transactions_v2"
        WHERE "ts" IS NOT NULL
        GROUP BY 1
        ORDER BY 1
```

Result:

```json
{
  "range": {
    "min_ts": "2026-06-01T00:03:35",
    "max_ts": "2026-12-31T23:59:26",
    "row_count": 589106,
    "null_ts": 0
  },
  "daily": [
    {
      "event_date": "2026-06-01",
      "n": 2373,
      "min_ts": "2026-06-01T00:03:35",
      "max_ts": "2026-06-01T23:58:56"
    },
    {
      "event_date": "2026-06-02",
      "n": 2286,
      "min_ts": "2026-06-02T00:01:30",
      "max_ts": "2026-06-02T23:58:19"
    },
    {
      "event_date": "2026-06-03",
      "n": 2486,
      "min_ts": "2026-06-03T00:06:14",
      "max_ts": "2026-06-03T23:59:37"
    },
    {
      "event_date": "2026-06-04",
      "n": 2387,
      "min_ts": "2026-06-04T00:01:22",
      "max_ts": "2026-06-04T23:59:02"
    },
    {
      "event_date": "2026-06-05",
      "n": 2611,
      "min_ts": "2026-06-05T00:00:28",
      "max_ts": "2026-06-05T23:59:59"
    },
    {
      "event_date": "2026-06-06",
      "n": 2200,
      "min_ts": "2026-06-06T00:03:27",
      "max_ts": "2026-06-06T23:58:57"
    },
    {
      "event_date": "2026-06-07",
      "n": 2049,
      "min_ts": "2026-06-07T00:00:32",
      "max_ts": "2026-06-07T23:51:23"
    },
    {
      "event_date": "2026-06-08",
      "n": 2282,
      "min_ts": "2026-06-08T00:00:47",
      "max_ts": "2026-06-08T23:59:45"
    },
    {
      "event_date": "2026-06-09",
      "n": 2382,
      "min_ts": "2026-06-09T00:03:28",
      "max_ts": "2026-06-09T23:59:51"
    },
    {
      "event_date": "2026-06-10",
      "n": 2420,
      "min_ts": "2026-06-10T00:00:41",
      "max_ts": "2026-06-10T23:59:06"
    },
    {
      "event_date": "2026-06-11",
      "n": 2446,
      "min_ts": "2026-06-11T00:04:25",
      "max_ts": "2026-06-11T23:59:18"
    },
    {
      "event_date": "2026-06-12",
      "n": 2580,
      "min_ts": "2026-06-12T00:00:19",
      "max_ts": "2026-06-12T23:59:42"
    },
    {
      "event_date": "2026-06-13",
      "n": 2130,
      "min_ts": "2026-06-13T00:01:09",
      "max_ts": "2026-06-13T23:56:46"
    },
    {
      "event_date": "2026-06-14",
      "n": 2012,
      "min_ts": "2026-06-14T00:01:37",
      "max_ts": "2026-06-14T23:58:31"
    },
    {
      "event_date": "2026-06-15",
      "n": 2299,
      "min_ts": "2026-06-15T00:00:36",
      "max_ts": "2026-06-15T23:59:47"
    },
    {
      "event_date": "2026-06-16",
      "n": 2418,
      "min_ts": "2026-06-16T00:03:40",
      "max_ts": "2026-06-16T23:59:44"
    },
    {
      "event_date": "2026-06-17",
      "n": 2412,
      "min_ts": "2026-06-17T00:04:03",
      "max_ts": "2026-06-17T23:59:46"
    },
    {
      "event_date": "2026-06-18",
      "n": 2491,
      "min_ts": "2026-06-18T00:00:20",
      "max_ts": "2026-06-18T23:58:45"
    },
    {
      "event_date": "2026-06-19",
      "n": 2564,
      "min_ts": "2026-06-19T00:00:36",
      "max_ts": "2026-06-19T23:59:22"
    },
    {
      "event_date": "2026-06-20",
      "n": 2076,
      "min_ts": "2026-06-20T00:02:14",
      "max_ts": "2026-06-20T23:58:47"
    },
    {
      "event_date": "2026-06-21",
      "n": 1998,
      "min_ts": "2026-06-21T00:01:31",
      "max_ts": "2026-06-21T23:58:44"
    },
    {
      "event_date": "2026-06-22",
      "n": 2450,
      "min_ts": "2026-06-22T00:00:06",
      "max_ts": "2026-06-22T23:59:39"
    },
    {
      "event_date": "2026-06-23",
      "n": 2360,
      "min_ts": "2026-06-23T00:01:51",
      "max_ts": "2026-06-23T23:59:58"
    },
    {
      "event_date": "2026-06-24",
      "n": 2459,
      "min_ts": "2026-06-24T00:01:01",
      "max_ts": "2026-06-24T23:58:28"
    },
    {
      "event_date": "2026-06-25",
      "n": 2563,
      "min_ts": "2026-06-25T00:02:33",
      "max_ts": "2026-06-25T23:59:13"
    },
    {
      "event_date": "2026-06-26",
      "n": 2685,
      "min_ts": "2026-06-26T00:04:58",
      "max_ts": "2026-06-26T23:59:36"
    },
    {
      "event_date": "2026-06-27",
      "n": 2091,
      "min_ts": "2026-06-27T00:03:03",
      "max_ts": "2026-06-27T23:59:29"
    },
    {
      "event_date": "2026-06-28",
      "n": 2087,
      "min_ts": "2026-06-28T00:03:01",
      "max_ts": "2026-06-28T23:59:04"
    },
    {
      "event_date": "2026-06-29",
      "n": 2360,
      "min_ts": "2026-06-29T00:03:21",
      "max_ts": "2026-06-29T23:59:56"
    },
    {
      "event_date": "2026-06-30",
      "n": 2357,
      "min_ts": "2026-06-30T00:00:54",
      "max_ts": "2026-06-30T23:58:54"
    },
    {
      "event_date": "2026-07-01",
      "n": 2421,
      "min_ts": "2026-07-01T00:00:37",
      "max_ts": "2026-07-01T23:58:56"
    },
    {
      "event_date": "2026-07-02",
      "n": 2513,
      "min_ts": "2026-07-02T00:00:28",
      "max_ts": "2026-07-02T23:59:02"
    },
    {
      "event_date": "2026-07-03",
      "n": 2677,
      "min_ts": "2026-07-03T00:01:43",
      "max_ts": "2026-07-03T23:59:47"
    },
    {
      "event_date": "2026-07-04",
      "n": 2272,
      "min_ts": "2026-07-04T00:04:06",
      "max_ts": "2026-07-04T23:58:10"
    },
    {
      "event_date": "2026-07-05",
      "n": 2089,
      "min_ts": "2026-07-05T00:00:44",
      "max_ts": "2026-07-05T23:58:43"
    },
    {
      "event_date": "2026-07-06",
      "n": 2524,
      "min_ts": "2026-07-06T00:02:24",
      "max_ts": "2026-07-06T23:58:27"
    },
    {
      "event_date": "2026-07-07",
      "n": 2531,
      "min_ts": "2026-07-07T00:00:47",
      "max_ts": "2026-07-07T23:59:58"
    },
    {
      "event_date": "2026-07-08",
      "n": 2427,
      "min_ts": "2026-07-08T00:02:12",
      "max_ts": "2026-07-08T23:57:49"
    },
    {
      "event_date": "2026-07-09",
      "n": 2453,
      "min_ts": "2026-07-09T00:00:36",
      "max_ts": "2026-07-09T23:58:33"
    },
    {
      "event_date": "2026-07-10",
      "n": 2725,
      "min_ts": "2026-07-10T00:03:23",
      "max_ts": "2026-07-10T23:59:09"
    },
    {
      "event_date": "2026-07-11",
      "n": 2234,
      "min_ts": "2026-07-11T00:01:43",
      "max_ts": "2026-07-11T23:59:16"
    },
    {
      "event_date": "2026-07-12",
      "n": 2132,
      "min_ts": "2026-07-12T00:04:39",
      "max_ts": "2026-07-12T23:59:50"
    },
    {
      "event_date": "2026-07-13",
      "n": 2460,
      "min_ts": "2026-07-13T00:00:16",
      "max_ts": "2026-07-13T23:59:49"
    },
    {
      "event_date": "2026-07-14",
      "n": 2516,
      "min_ts": "2026-07-14T00:00:54",
      "max_ts": "2026-07-14T23:59:54"
    },
    {
      "event_date": "2026-07-15",
      "n": 2588,
      "min_ts": "2026-07-15T00:02:57",
      "max_ts": "2026-07-15T23:59:25"
    },
    {
      "event_date": "2026-07-16",
      "n": 2582,
      "min_ts": "2026-07-16T00:03:02",
      "max_ts": "2026-07-16T23:59:23"
    },
    {
      "event_date": "2026-07-17",
      "n": 2724,
      "min_ts": "2026-07-17T00:00:53",
      "max_ts": "2026-07-17T23:59:34"
    },
    {
      "event_date": "2026-07-18",
      "n": 2219,
      "min_ts": "2026-07-18T00:03:25",
      "max_ts": "2026-07-18T23:59:32"
    },
    {
      "event_date": "2026-07-19",
      "n": 2131,
      "min_ts": "2026-07-19T00:01:48",
      "max_ts": "2026-07-19T23:59:58"
    },
    {
      "event_date": "2026-07-20",
      "n": 2486,
      "min_ts": "2026-07-20T00:04:24",
      "max_ts": "2026-07-20T23:58:21"
    },
    {
      "event_date": "2026-07-21",
      "n": 2504,
      "min_ts": "2026-07-21T00:00:59",
      "max_ts": "2026-07-21T23:58:56"
    },
    {
      "event_date": "2026-07-22",
      "n": 2432,
      "min_ts": "2026-07-22T00:05:04",
      "max_ts": "2026-07-22T23:59:51"
    },
    {
      "event_date": "2026-07-23",
      "n": 2561,
      "min_ts": "2026-07-23T00:00:10",
      "max_ts": "2026-07-23T23:59:41"
    },
    {
      "event_date": "2026-07-24",
      "n": 2721,
      "min_ts": "2026-07-24T00:00:46",
      "max_ts": "2026-07-24T23:58:26"
    },
    {
      "event_date": "2026-07-25",
      "n": 2254,
      "min_ts": "2026-07-25T00:00:49",
      "max_ts": "2026-07-25T23:58:46"
    },
    {
      "event_date": "2026-07-26",
      "n": 2121,
      "min_ts": "2026-07-26T00:00:19",

... truncated ...
```

## join_reconciliation_fanout — PASS

Single-table view preserves 589106 rows and amount 77274939.98000033.

Evidence SQL:

```sql
SELECT COUNT(*) AS n
        FROM information_schema.tables
        WHERE table_schema = 'main' AND table_name = 'fraud_events'
```

```sql
SELECT COUNT(*) AS n, SUM(TRY_CAST("amount_usd" AS DOUBLE)) AS total_amount
        FROM "transactions_v2"
```

```sql
SELECT COUNT(*) AS n, SUM(TRY_CAST(amount AS DOUBLE)) AS total_amount
        FROM "fraud_events"
```

Result:

```json
{
  "base": {
    "n": 589106,
    "total_amount": 77274939.98000032
  },
  "view": {
    "n": 589106,
    "total_amount": 77274939.98000033
  },
  "joins": []
}
```
