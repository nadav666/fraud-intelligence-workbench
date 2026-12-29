# Integrity gate — b2b_payments

- Overall status: **WARN**
- Unified view: `fraud_events`
- Generated at: 2026-12-28T19:45:37Z

## row_counts_and_schema_conformance — PASS

Base table payments has 1200 rows; schema columns resolved.

Evidence SQL:

```sql
SELECT table_name, table_type FROM information_schema.tables WHERE table_schema = 'main' ORDER BY table_name
```

```sql
DESCRIBE "payments"
```

```sql
SELECT COUNT(*) AS n FROM "accounts"
```

```sql
SELECT COUNT(*) AS n FROM "devices"
```

```sql
SELECT COUNT(*) AS n FROM "disputes"
```

```sql
SELECT COUNT(*) AS n FROM "payments"
```

Result:

```json
{
  "objects": [
    {
      "table_name": "accounts",
      "table_type": "BASE TABLE"
    },
    {
      "table_name": "devices",
      "table_type": "BASE TABLE"
    },
    {
      "table_name": "disputes",
      "table_type": "BASE TABLE"
    },
    {
      "table_name": "fraud_events",
      "table_type": "VIEW"
    },
    {
      "table_name": "payments",
      "table_type": "BASE TABLE"
    }
  ],
  "row_counts": {
    "accounts": 80,
    "devices": 198,
    "disputes": 89,
    "payments": 1200
  },
  "missing": []
}
```

## primary_key_uniqueness — PASS

payments.pmt_ref is unique across 1200 rows.

Evidence SQL:

```sql
SELECT
          COUNT(*) AS row_count,
          COUNT(DISTINCT "pmt_ref") AS distinct_pk,
          COUNT(*) FILTER (WHERE "pmt_ref" IS NULL) AS null_pk
        FROM "payments"
```

```sql
SELECT "pmt_ref" AS pk, COUNT(*) AS n
        FROM "payments"
        GROUP BY "pmt_ref"
        HAVING COUNT(*) > 1
        ORDER BY n DESC
        LIMIT 20
```

Result:

```json
{
  "stats": {
    "row_count": 1200,
    "distinct_pk": 1200,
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
              COUNT(*) FILTER (WHERE "pmt_ref" IS NULL) AS null_count
            FROM "payments"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "booked_at" IS NULL) AS null_count
            FROM "payments"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "gross_amt" IS NULL) AS null_count
            FROM "payments"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "payer_acct" IS NULL) AS null_count
            FROM "payments"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "payer_acct" IS NULL) AS null_count
            FROM "payments"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "payee_iban" IS NULL) AS null_count
            FROM "payments"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "fraud_case" IS NULL) AS null_count
            FROM "payments"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "fraud_case" IS NULL) AS null_count
            FROM "payments"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "outcome" IS NULL) AS null_count
            FROM "payments"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "outcome" IS NULL) AS null_count
            FROM "payments"
```

```sql
SELECT
              COUNT(*) AS row_count,
              COUNT(*) FILTER (WHERE "risk_band" IS NULL) AS null_count
            FROM "payments"
```

Result:

```json
{
  "transaction_id": {
    "table": "payments",
    "column": "pmt_ref",
    "null_count": 0,
    "null_rate": 0.0
  },
  "timestamp": {
    "table": "payments",
    "column": "booked_at",
    "null_count": 0,
    "null_rate": 0.0
  },
  "amount": {
    "table": "payments",
    "column": "gross_amt",
    "null_count": 0,
    "null_rate": 0.0
  },
  "entity": {
    "table": "payments",
    "column": "payer_acct",
    "null_count": 0,
    "null_rate": 0.0
  },
  "account": {
    "table": "payments",
    "column": "payer_acct",
    "null_count": 0,
    "null_rate": 0.0
  },
  "counterparty": {
    "table": "payments",
    "column": "payee_iban",
    "null_count": 0,
    "null_rate": 0.0
  },
  "label": {
    "table": "payments",
    "column": "fraud_case",
    "null_count": 0,
    "null_rate": 0.0
  },
  "fraud_flag": {
    "table": "payments",
    "column": "fraud_case",
    "null_count": 0,
    "null_rate": 0.0
  },
  "status": {
    "table": "payments",
    "column": "outcome",
    "null_count": 0,
    "null_rate": 0.0
  },
  "decision": {
    "table": "payments",
    "column": "outcome",
    "null_count": 0,
    "null_rate": 0.0
  },
  "score": {
    "table": "payments",
    "column": "risk_band",
    "null_count": 0,
    "null_rate": 0.0
  }
}
```

## timestamp_range_and_partial_period — WARN

Partial trailing period detected: trailing day 2026-07-15 ends at 2026-07-15T09:18:00 (before 23:00); trailing week is incomplete: last date 2026-07-15 is not Sunday; trailing month is incomplete: last date 2026-07-15 is not month-end

Evidence SQL:

```sql
SELECT
          MIN("booked_at") AS min_ts,
          MAX("booked_at") AS max_ts,
          COUNT(*) AS row_count,
          COUNT(*) FILTER (WHERE "booked_at" IS NULL) AS null_ts
        FROM "payments"
```

```sql
SELECT
          CAST("booked_at" AS DATE) AS event_date,
          COUNT(*) AS n,
          MIN("booked_at") AS min_ts,
          MAX("booked_at") AS max_ts
        FROM "payments"
        WHERE "booked_at" IS NOT NULL
        GROUP BY 1
        ORDER BY 1
```

Result:

```json
{
  "range": {
    "min_ts": "2026-06-01T01:20:56",
    "max_ts": "2026-07-15T09:18:00",
    "row_count": 1200,
    "null_ts": 0
  },
  "daily": [
    {
      "event_date": "2026-06-01",
      "n": 27,
      "min_ts": "2026-06-01T01:20:56",
      "max_ts": "2026-06-01T21:55:07"
    },
    {
      "event_date": "2026-06-02",
      "n": 28,
      "min_ts": "2026-06-02T01:12:33",
      "max_ts": "2026-06-02T23:10:33"
    },
    {
      "event_date": "2026-06-03",
      "n": 21,
      "min_ts": "2026-06-03T01:49:41",
      "max_ts": "2026-06-03T23:53:54"
    },
    {
      "event_date": "2026-06-04",
      "n": 28,
      "min_ts": "2026-06-04T00:02:12",
      "max_ts": "2026-06-04T21:20:10"
    },
    {
      "event_date": "2026-06-05",
      "n": 30,
      "min_ts": "2026-06-05T01:04:19",
      "max_ts": "2026-06-05T21:58:42"
    },
    {
      "event_date": "2026-06-06",
      "n": 31,
      "min_ts": "2026-06-06T00:25:17",
      "max_ts": "2026-06-06T23:21:42"
    },
    {
      "event_date": "2026-06-07",
      "n": 24,
      "min_ts": "2026-06-07T00:09:03",
      "max_ts": "2026-06-07T23:51:02"
    },
    {
      "event_date": "2026-06-08",
      "n": 31,
      "min_ts": "2026-06-08T00:38:00",
      "max_ts": "2026-06-08T21:53:50"
    },
    {
      "event_date": "2026-06-09",
      "n": 24,
      "min_ts": "2026-06-09T00:19:08",
      "max_ts": "2026-06-09T23:43:32"
    },
    {
      "event_date": "2026-06-10",
      "n": 32,
      "min_ts": "2026-06-10T00:50:42",
      "max_ts": "2026-06-10T21:14:44"
    },
    {
      "event_date": "2026-06-11",
      "n": 24,
      "min_ts": "2026-06-11T00:59:33",
      "max_ts": "2026-06-11T23:34:39"
    },
    {
      "event_date": "2026-06-12",
      "n": 20,
      "min_ts": "2026-06-12T00:42:25",
      "max_ts": "2026-06-12T23:36:59"
    },
    {
      "event_date": "2026-06-13",
      "n": 30,
      "min_ts": "2026-06-13T00:16:19",
      "max_ts": "2026-06-13T23:43:59"
    },
    {
      "event_date": "2026-06-14",
      "n": 15,
      "min_ts": "2026-06-14T00:43:00",
      "max_ts": "2026-06-14T23:52:53"
    },
    {
      "event_date": "2026-06-15",
      "n": 37,
      "min_ts": "2026-06-15T00:19:43",
      "max_ts": "2026-06-15T23:55:05"
    },
    {
      "event_date": "2026-06-16",
      "n": 21,
      "min_ts": "2026-06-16T00:46:20",
      "max_ts": "2026-06-16T20:02:13"
    },
    {
      "event_date": "2026-06-17",
      "n": 20,
      "min_ts": "2026-06-17T02:48:13",
      "max_ts": "2026-06-17T23:39:14"
    },
    {
      "event_date": "2026-06-18",
      "n": 29,
      "min_ts": "2026-06-18T03:29:56",
      "max_ts": "2026-06-18T23:20:24"
    },
    {
      "event_date": "2026-06-19",
      "n": 41,
      "min_ts": "2026-06-19T00:47:32",
      "max_ts": "2026-06-19T23:44:11"
    },
    {
      "event_date": "2026-06-20",
      "n": 34,
      "min_ts": "2026-06-20T01:36:46",
      "max_ts": "2026-06-20T23:13:22"
    },
    {
      "event_date": "2026-06-21",
      "n": 27,
      "min_ts": "2026-06-21T00:05:30",
      "max_ts": "2026-06-21T23:29:20"
    },
    {
      "event_date": "2026-06-22",
      "n": 27,
      "min_ts": "2026-06-22T01:19:47",
      "max_ts": "2026-06-22T23:59:07"
    },
    {
      "event_date": "2026-06-23",
      "n": 22,
      "min_ts": "2026-06-23T05:52:59",
      "max_ts": "2026-06-23T23:50:23"
    },
    {
      "event_date": "2026-06-24",
      "n": 29,
      "min_ts": "2026-06-24T00:09:18",
      "max_ts": "2026-06-24T23:24:43"
    },
    {
      "event_date": "2026-06-25",
      "n": 32,
      "min_ts": "2026-06-25T01:27:41",
      "max_ts": "2026-06-25T23:47:41"
    },
    {
      "event_date": "2026-06-26",
      "n": 21,
      "min_ts": "2026-06-26T02:00:48",
      "max_ts": "2026-06-26T23:22:09"
    },
    {
      "event_date": "2026-06-27",
      "n": 21,
      "min_ts": "2026-06-27T00:37:52",
      "max_ts": "2026-06-27T22:38:04"
    },
    {
      "event_date": "2026-06-28",
      "n": 29,
      "min_ts": "2026-06-28T00:02:41",
      "max_ts": "2026-06-28T23:29:48"
    },
    {
      "event_date": "2026-06-29",
      "n": 32,
      "min_ts": "2026-06-29T00:25:13",
      "max_ts": "2026-06-29T23:55:33"
    },
    {
      "event_date": "2026-06-30",
      "n": 23,
      "min_ts": "2026-06-30T00:38:59",
      "max_ts": "2026-06-30T23:47:24"
    },
    {
      "event_date": "2026-07-01",
      "n": 29,
      "min_ts": "2026-07-01T00:23:02",
      "max_ts": "2026-07-01T23:37:45"
    },
    {
      "event_date": "2026-07-02",
      "n": 26,
      "min_ts": "2026-07-02T00:18:59",
      "max_ts": "2026-07-02T23:28:52"
    },
    {
      "event_date": "2026-07-03",
      "n": 26,
      "min_ts": "2026-07-03T02:16:16",
      "max_ts": "2026-07-03T22:35:07"
    },
    {
      "event_date": "2026-07-04",
      "n": 26,
      "min_ts": "2026-07-04T00:36:17",
      "max_ts": "2026-07-04T23:49:39"
    },
    {
      "event_date": "2026-07-05",
      "n": 19,
      "min_ts": "2026-07-05T00:21:39",
      "max_ts": "2026-07-05T21:37:37"
    },
    {
      "event_date": "2026-07-06",
      "n": 23,
      "min_ts": "2026-07-06T00:19:20",
      "max_ts": "2026-07-06T22:15:39"
    },
    {
      "event_date": "2026-07-07",
      "n": 24,
      "min_ts": "2026-07-07T00:14:51",
      "max_ts": "2026-07-07T23:49:15"
    },
    {
      "event_date": "2026-07-08",
      "n": 21,
      "min_ts": "2026-07-08T00:11:47",
      "max_ts": "2026-07-08T22:46:27"
    },
    {
      "event_date": "2026-07-09",
      "n": 28,
      "min_ts": "2026-07-09T00:12:23",
      "max_ts": "2026-07-09T23:52:45"
    },
    {
      "event_date": "2026-07-10",
      "n": 33,
      "min_ts": "2026-07-10T00:54:47",
      "max_ts": "2026-07-10T23:48:31"
    },
    {
      "event_date": "2026-07-11",
      "n": 28,
      "min_ts": "2026-07-11T00:23:34",
      "max_ts": "2026-07-11T21:47:08"
    },
    {
      "event_date": "2026-07-12",
      "n": 19,
      "min_ts": "2026-07-12T01:06:06",
      "max_ts": "2026-07-12T21:44:50"
    },
    {
      "event_date": "2026-07-13",
      "n": 28,
      "min_ts": "2026-07-13T00:20:43",
      "max_ts": "2026-07-13T23:48:51"
    },
    {
      "event_date": "2026-07-14",
      "n": 20,
      "min_ts": "2026-07-14T00:49:28",
      "max_ts": "2026-07-14T16:54:08"
    },
    {
      "event_date": "2026-07-15",
      "n": 40,
      "min_ts": "2026-07-15T08:00:00",
      "max_ts": "2026-07-15T09:18:00"
    }
  ],
  "median_daily_count": 27
}
```

## join_reconciliation_fanout — PASS

Joined view preserves base grain: 1200 rows and amount 10706393.169999998 match payments.

Evidence SQL:

```sql
SELECT COUNT(*) AS n
        FROM information_schema.tables
        WHERE table_schema = 'main' AND table_name = 'fraud_events'
```

```sql
SELECT COUNT(*) AS n, SUM(TRY_CAST("gross_amt" AS DOUBLE)) AS total_amount
        FROM "payments"
```

```sql
SELECT COUNT(*) AS n, SUM(TRY_CAST(amount AS DOUBLE)) AS total_amount
        FROM "fraud_events"
```

Result:

```json
{
  "base": {
    "n": 1200,
    "total_amount": 10706393.169999998
  },
  "view": {
    "n": 1200,
    "total_amount": 10706393.169999998
  },
  "joins": [
    {
      "left_table": "accounts",
      "left_key": "acct_no",
      "right_table": "devices",
      "right_key": "acct_no",
      "how": "left",
      "cardinality": "one_to_many",
      "preserve_grain": true,
      "notes": "overlap=80; left_overlap=100.00%; right_overlap=100.00%"
    },
    {
      "left_table": "payments",
      "left_key": "pmt_ref",
      "right_table": "disputes",
      "right_key": "pmt_ref",
      "how": "left",
      "cardinality": "one_to_one",
      "preserve_grain": true,
      "notes": "overlap=89; left_overlap=7.42%; right_overlap=100.00%"
    },
    {
      "left_table": "payments",
      "left_key": "payer_acct",
      "right_table": "accounts",
      "right_key": "acct_no",
      "how": "left",
      "cardinality": "many_to_one",
      "preserve_grain": true,
      "notes": "overlap=80; left_overlap=100.00%; right_overlap=100.00%"
    }
  ]
}
```
