# Clarifying questions

## q_label

Several columns look like a fraud label. Which one should be the canonical fraud_flag for investigations?

- transactions.fraud_reported
- transactions.chargeback

## q_status

Confirm transactions.decision is the decision / status field used for approval vs decline analysis.

- confirm
- use a different column
- no decision field

## q_currency

Is the mapped amount already in a single analysis currency, or do we need an FX conversion field?

- single currency
- needs FX conversion
- amount is not monetary
