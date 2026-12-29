# Clarifying questions

## q_entity

Which column is the primary entity for velocity and network analysis (account, card, or customer)?

- accounts.acct_no
- devices.acct_no
- payments.payer_acct

## q_join_cardinality

Join accounts.acct_no → devices.acct_no looks one_to_many. Should the analytical view preserve one row per payments record (aggregate the many side)?

- yes, preserve grain and aggregate the many side
- no, allow fan-out for this investigation view

## q_status

Confirm payments.outcome is the decision / status field used for approval vs decline analysis.

- confirm
- use a different column
- no decision field
