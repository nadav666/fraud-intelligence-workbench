CREATE OR REPLACE VIEW "fraud_events" AS
SELECT
  "base"."pmt_ref" AS "transaction_id",
  "base"."booked_at" AS "timestamp",
  "base"."gross_amt" AS "amount",
  "base"."payer_acct" AS "entity",
  "base"."payer_acct" AS "account",
  "base"."payee_iban" AS "counterparty",
  "base"."fraud_case" AS "label",
  "base"."fraud_case" AS "fraud_flag",
  "base"."risk_band" AS "score",
  "base"."outcome" AS "status",
  "base"."outcome" AS "decision",
  "base".*
FROM "payments" AS "base"
LEFT JOIN "disputes" AS "disputes" ON "base"."pmt_ref" = "disputes"."pmt_ref"
LEFT JOIN "accounts" AS "accounts" ON "base"."payer_acct" = "accounts"."acct_no"
LEFT JOIN (SELECT "acct_no" AS "acct_no", COUNT(*) AS "devices_row_count" FROM "devices" GROUP BY "acct_no") AS "devices" ON "accounts"."acct_no" = "devices"."acct_no"
