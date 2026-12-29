CREATE OR REPLACE VIEW "fraud_events" AS
SELECT
  "base"."trx_id" AS "transaction_id",
  "base"."ts" AS "timestamp",
  "base"."amount_usd" AS "amount",
  "base"."pan" AS "entity",
  "base"."pan" AS "card",
  "base"."merchant" AS "counterparty",
  "base"."merchant" AS "merchant",
  "base"."fraud_reported" AS "label",
  "base"."fraud_reported" AS "fraud_flag",
  "base"."decision" AS "status",
  "base"."decision" AS "decision",
  "base".*
FROM "transactions" AS "base"
