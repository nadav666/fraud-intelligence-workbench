# Open investigation — answered

- Question: What drove the increase in fraud in October 2026, and which single rule (may combine several conditions) would have caught most of it?
- Outcome: **answered**
- Integrity status: **PASS**

## Summary

(no summary)

## Plan

- Hypothesis `H1`: The October 2026 increase is concentrated in an identifiable segment (merchant, category, BIN/issuer, country, IP, device, amount), not spread evenly.
- Hypothesis `H2`: The increase is driven by new devices and/or card-country vs IP-country mismatch.
- Hypothesis `H3`: The increase reflects a change in decisioning (approve/challenge/deny) rather than new attack traffic.
- Hypothesis `H4`: The apparent monthly trend is distorted by label lag or a change in reporting speed.
- Task `T1`: Monthly fraud_reported and chargeback rates; data date ranges
- Task `T2`: Measure report lag from ts to fraud_reported_at and chargeback_at; choose maturity window
- Task `T3`: Decompose Oct vs Jul-Sep by segments, with labels known as of 2026-10-31
- Task `T4`: Search conjunctive rules using only labels with report date <= 2026-10-31
- Task `T5`: Forward test 2026-11-01..12-31, mature part separately; added value vs denied/challenged

## Partial-period flags

- None recorded.

## Claims

### C1

October fraud_reported was 2052 of 93446 transactions (2.196%) versus 126 (0.158%) in September and 57 (0.073%) in August. Chargeback side by side: 1432 (1.532%) in October, 96 (0.121%) in September, 40 (0.051%) in August. These are full-hindsight labels.

- 2052 from `q_001`.fr_all row 4
- 93446 from `q_001`.n row 4
- 2.196 from `q_001`.fr_rate_pct row 4
- 126 from `q_001`.fr_all row 3
- 0.158 from `q_001`.fr_rate_pct row 3
- 57 from `q_001`.fr_all row 2
- 0.073 from `q_001`.fr_rate_pct row 2
- 1432 from `q_001`.cb_all row 4
- 1.532 from `q_001`.cb_rate_pct row 4
- 96 from `q_001`.cb_all row 3
- 0.121 from `q_001`.cb_rate_pct row 3
- 40 from `q_001`.cb_all row 2
- 0.051 from `q_001`.cb_rate_pct row 2
- Denominator: 93446
- Sample size: 93446

### C2

Label lag measured directly (report date minus transaction date). Known on 2026-10-31 for June-August: fraud_reported median 21, p95 39, max 40 days; chargeback median 37, p95 58, max 60 days. Maturity method: a transaction is mature for a label when it is at least the max observed lag older than the data end (31 December 2026), i.e. fraud_reported up to 21 November and chargeback up to 1 November. Assumptions: no report arrives later than the observed max; lag behaviour is stable over time and across segments; the latest report date is the extraction date.

- 21 from `q_012`.p50 row 0
- 39 from `q_012`.p95 row 0
- 40 from `q_012`.max_lag row 0
- 37 from `q_012`.p50 row 1
- 58 from `q_012`.p95 row 1
- 60 from `q_012`.max_lag row 1
- Denominator: 159
- Sample size: 159

### C3

Known on 2026-10-31, only 660 of October's eventual 2052 fraud_reported and 148 of 1432 chargebacks had been reported, so selection used very incomplete labels and unreported fraud counted as non-fraud.

- 660 from `q_001`.fr_asof_oct31 row 4
- 2052 from `q_001`.fr_all row 4
- 148 from `q_001`.cb_asof_oct31 row 4
- 1432 from `q_001`.cb_all row 4
- Denominator: 2052
- Sample size: 93446

### C4

Main driver: German cards at MERCH_12. In October this segment had 1730 fraud_reported in 2249 transactions (76.923%) and 1219 chargebacks (54.202%). It had 0 fraud_reported in August (441 transactions) and 59 in September (528 transactions); its first fraud_reported transaction is dated 25 September.

- 1730 from `q_009`.fr row 12
- 2249 from `q_009`.n row 12
- 76.923 from `q_009`.fr_rate_pct row 12
- 1219 from `q_009`.cb row 12
- 54.202 from `q_009`.cb_rate_pct row 12
- 0 from `q_009`.fr row 6
- 441 from `q_009`.n row 6
- 59 from `q_009`.fr row 9
- 528 from `q_009`.n row 9
- Denominator: 2249
- Sample size: 2249

### C5

Second, smaller October driver: transactions on a device of age 0 days outside the main segment, 247 fraud_reported in 359 transactions (68.802%), 165 chargebacks. It concentrates in GB cards with BIN 999107 and IP country different from card country (IP in RO 163, VN 84), mostly MERCH_04 (153) and MERCH_09 (94), amounts under 100 USD. This cluster had 0 fraud_reported in November.

- 247 from `q_009`.fr row 13
- 359 from `q_009`.n row 13
- 68.802 from `q_009`.fr_rate_pct row 13
- 165 from `q_009`.cb row 13
- 163 from `q_010`.fr row 5
- 84 from `q_010`.fr row 6
- 153 from `q_010`.fr row 7
- 94 from `q_010`.fr row 8
- 0 from `q_009`.fr row 16
- Denominator: 359
- Sample size: 359

### C6

Proposed rule (needs_review): merchant = MERCH_12 AND card_country = DE, chosen with data and labels known on 2026-10-31. As of that date it caught 571 fraud_reported (86.5% recall, 25.4% precision) and 138 chargebacks (93.2% recall, 6.1% precision) while flagging 2249 October transactions (2.41%). MERCH_12 alone caught 575 but flagged 6518; DE alone caught 573 and flagged 12197. Adding amount >= 100 lowered catches to 473. A device_age >= 150 condition changed nothing in catches and was rejected as fitted to the observed minimum.

- 571 from `q_006`.fr_caught row 2
- 86.5 from `q_006`.fr_recall_pct row 2
- 25.4 from `q_006`.fr_precision_pct row 2
- 138 from `q_006`.cb_caught row 2
- 93.2 from `q_006`.cb_recall_pct row 2
- 6.1 from `q_006`.cb_precision_pct row 2
- 2249 from `q_006`.flagged row 2
- 2.41 from `q_006`.alert_rate_pct row 2
- 575 from `q_006`.fr_caught row 0
- 6518 from `q_006`.flagged row 0
- 573 from `q_006`.fr_caught row 1
- 12197 from `q_006`.flagged row 1
- 473 from `q_006`.fr_caught row 4
- Denominator: 660
- Sample size: 2249

### C7

With full hindsight the rule catches 1730 of October's 2052 fraud_reported (84.3%) and 1219 of 1432 chargebacks (85.1%). This is the selection month, not a forward test.

- 1730 from `q_007`.caught row 5
- 2052 from `q_007`.frauds row 5
- 84.3 from `q_007`.recall_pct row 5
- 1219 from `q_007`.caught row 0
- 1432 from `q_007`.frauds row 0
- 85.1 from `q_007`.recall_pct row 0
- Denominator: 2052
- Sample size: 2249

### C8

Forward test, mature fraud_reported part (1-21 November): 1434 of 1470 caught (97.6% recall), 80.2% precision, 1789 flagged. Of the catches 11 were already denied and 124 already challenged; 1299 are new catches. New alerts on non-fraud (not denied or challenged): 324.

- 1434 from `q_007`.caught row 7
- 1470 from `q_007`.frauds row 7
- 97.6 from `q_007`.recall_pct row 7
- 80.2 from `q_007`.precision_pct row 7
- 1789 from `q_007`.flagged row 7
- 11 from `q_007`.caught_denied row 7
- 124 from `q_007`.caught_challenged row 7
- 1299 from `q_007`.caught_new row 7
- 324 from `q_007`.new_non_fraud_alerts row 7
- Denominator: 1470
- Sample size: 1789

### C9

Chargeback in the forward window is mature only for 1 November: 40 of 40 caught, 46.0% precision, 0 already denied, 3 already challenged, 37 new. For 1-21 November chargeback is still incomplete: 793 of 815 reported so far were caught, 26 already challenged.

- 40 from `q_007`.caught row 4
- 40 from `q_007`.frauds row 4
- 46 from `q_007`.precision_pct row 4
- 0 from `q_007`.caught_denied row 4
- 3 from `q_007`.caught_challenged row 4
- 37 from `q_007`.caught_new row 4
- 793 from `q_007`.caught row 2
- 815 from `q_007`.frauds row 2
- 26 from `q_007`.caught_challenged row 2
- Denominator: 40
- Sample size: 87

### C10

Whole forward window 1 November to 31 December (includes immature days, so provisional): fraud_reported 2801 of 2877 caught (97.4%), 17 already denied, 227 already challenged, 2557 new; chargeback 1236 of 1270 (97.3%), 0 denied, 39 challenged, 1197 new. Immature days 22 November to 31 December: 1367 of 1407 fraud_reported.

- 2801 from `q_007`.caught row 6
- 2877 from `q_007`.frauds row 6
- 97.4 from `q_007`.recall_pct row 6
- 17 from `q_007`.caught_denied row 6
- 227 from `q_007`.caught_challenged row 6
- 2557 from `q_007`.caught_new row 6
- 1236 from `q_007`.caught row 1
- 1270 from `q_007`.frauds row 1
- 97.3 from `q_007`.recall_pct row 1
- 0 from `q_007`.caught_denied row 1
- 39 from `q_007`.caught_challenged row 1
- 1197 from `q_007`.caught_new row 1
- 1367 from `q_007`.caught row 8
- 1407 from `q_007`.frauds row 8
- Denominator: 2877
- Sample size: 5185

### C11

Alternative for the analyst, not proposed: adding OR device_age 0 raises the as-of October catches to 627 of 660, but in the mature forward part it catches the same 1434 of 1470 while flagging 1875.

- 627 from `q_011`.caught row 0
- 660 from `q_011`.frauds row 0
- 1434 from `q_011`.caught row 1
- 1470 from `q_011`.frauds row 1
- 1875 from `q_011`.flagged row 1
- Denominator: 660
- Sample size: 2608

## Hypotheses

- `H1` supported: Increase is concentrated in DE cards at MERCH_12 (evidence: q_003, q_009)
- `H2` partially_supported: New device plus country mismatch explains a smaller second cluster, not the main one (evidence: q_005, q_009, q_010)
- `H3` not_supported: Main segment fraud was mostly frictionless; no evidence that a decisioning change caused it (evidence: q_008)
- `H4` not_supported: Lag quantiles are similar across mature months, so the October jump is not a reporting artifact; lag does hide most October labels at 31 October (evidence: q_001, q_002, q_012)

## Alternative explanations and limitations

- Alternative: A merchant-side compromise at MERCH_12 and an issuer-side compromise of German cards cannot be separated from this data.
- Alternative: Reporting or chargeback behaviour could differ for this segment.
- Limitation: Data is synthetic.
- Limitation: The data shows where the fraud is, not why it happened.
- Limitation: Month-level totals for November and December, both labels, were visible in the first query before the rule was chosen; no segment-level November-December data was queried before selection.
- Limitation: Segment exploration for selection used dimensions merchant, category, BIN, issuer, card country, IP country, device type, device age and amount; not IP address, hour or card velocity.
- Limitation: The rule_sim result uses full-hindsight labels and its own windows, so it is not the as-of selection evidence.
- Limitation: Fraud labels for denied transactions may be under-observed, and the rule's value on denied or challenged traffic is not incremental.
- Limitation: The rule names one merchant and one country; it may stop working if the attacker moves.

## Rule proposal

- Status: `needs_review`
- Conditions: `[{"column": "merchant", "op": "eq", "value": "MERCH_12"}, {"column": "card_country", "op": "eq", "value": "DE"}]`
- Train precision 0.418018, recall 0.743384, flagged 3763, FP 2190, FN 543, net benefit 472077 from `rule_sim`
- Holdout precision 0.552868, recall 0.973854, flagged 5457, FP 2440, FN 81, net benefit 883301 from `rule_sim`
- Label maturity status: `measured_report_dates`. Method: `report_timestamp`. Likely immature days: 2026-11-27, 2026-11-28, 2026-11-29, 2026-11-30, 2026-12-01, 2026-12-02, 2026-12-03, 2026-12-04, 2026-12-05, 2026-12-06, 2026-12-07, 2026-12-08, 2026-12-09, 2026-12-10, 2026-12-11, 2026-12-12, 2026-12-13, 2026-12-14, 2026-12-15, 2026-12-16, 2026-12-17, 2026-12-18, 2026-12-19, 2026-12-20, 2026-12-21, 2026-12-22, 2026-12-23, 2026-12-24, 2026-12-25, 2026-12-26, 2026-12-27, 2026-12-28, 2026-12-29, 2026-12-30, 2026-12-31.
- Days outside the likely immature window are not certified mature.
- Maturity assumption: Label maturity is an explicit assumption. Days outside a detected or confirmed window are not certified mature.
- Maturity assumption: No maturity-adjusted precision is estimated.
- Maturity assumption: The ratio of a slower label to the canonical label fell in trailing weeks. That signal can remain visible while a growing attack lifts overall reported counts.
- Maturity assumption: The canonical reported rate collapsed on trailing days while volume stayed ordinary.
- Maturity assumption: Reporting delay p90 is 35 days, estimated from observed report timestamps.
- Maturity assumption: Days after 2026-11-26 are treated as likely immature.
- Maturity assumption: Days on or before that cutoff are not certified mature unless a human confirmed the labels.
- Maturity assumption: Precision is not scaled up. Mature-only metrics exclude the likely immature days.
- Mature-only holdout precision 0.791191, recall 0.975365, flagged 2452, FP 512, FN 49. Raw reported holdout metrics above are unchanged.
- No maturity-adjusted precision is estimated.
- Primary label: `fraud_reported`. Label method: `report_dates`.
- Label `fraud_reported` full-period precision 0.497831, recall 0.880322, flagged 9220, TP 4590. This number uses `fraud_reported` only.
- Added value for `fraud_reported`: caught 4590, already denied 31, already challenged 372, incremental TP 4187, incremental precision 0.497209.
- Label `chargeback` full-period precision 0.27115, recall 0.859107, flagged 9220, TP 2500. This number uses `chargeback` only.
- Added value for `chargeback`: caught 2500, already denied 0, already challenged 86, incremental TP 2414, incremental precision 0.286664.
- Measured fraud_reported lag from `fraud_reported_at`: p50 18 days, p90 35 days, n 5214.
- Measured chargeback lag from `chargeback_at`: p50 29 days, p90 52 days, n 2910.
- Forward test: discovery through 2026-10-31 with labels as of 2026-10-31; forward window 2026-11-01 to 2026-12-31 with labels as of 2026-12-31. The forward window was not used to choose the rule.
- Forward `fraud_reported` precision 0.540212, recall 0.973584, flagged 5185, TP 2801. Forward labels are as known on 2026-12-31. Measured fraud_reported lag p90 is 35 days. Later forward days can still be immature if the snapshot is sooner than that lag. Forward days through 2026-11-26 are at least 35 days before the snapshot.
- Mature forward `fraud_reported` precision 0.790826, recall 0.975113, flagged 2180, TP 1724.
- Forward `chargeback` precision 0.23838, recall 0.973228, flagged 5185, TP 1236. Forward labels are as known on 2026-12-31. Measured chargeback lag p90 is 52 days. Later forward days can still be immature if the snapshot is sooner than that lag. Forward days through 2026-11-09 are at least 52 days before the snapshot.
- Mature forward `chargeback` precision 0.491436, recall 0.97389, flagged 759, TP 373.
- Holdout overlap: the holdout window overlaps the period used to discover this rule. The holdout window overlaps dates that appear in the investigation question or analyst SQL. Holdout metrics are not an independent discovery check.
- No rule has been applied.

## Evidence links

- `q_001`
- `q_012`
- `q_009`
- `q_010`
- `q_006`
- `q_007`
- `q_011`

## Human approval checklist

- [ ] Integrity FAIL checks were treated as blockers; WARN items such as partial periods were reviewed
- [ ] Investigation findings and SQL evidence were reviewed against the warehouse
- [ ] Every proposed rule is still `needs_review` and has not been applied
- [ ] Holdout metrics, false positives, and Net Benefit were reviewed
- [ ] Adversarial caveats were reviewed, including concentration, partial-period distortion, and target/decision leakage
- [ ] A human recorded approve / reject / needs_review with a rationale

Awaiting human approval. No rule has been applied.
