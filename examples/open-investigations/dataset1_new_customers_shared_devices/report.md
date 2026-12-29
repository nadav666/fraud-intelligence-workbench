MCP_ANALYST_WALKTHROUGH: this run was produced by calling the fraud-workbench MCP tools directly in the analyst role. It is not a live Claude Code session and not a live API model run.

# Open investigation — premise_false

- Question: Why did the fraud rate rise among new customers, and is it related to shared devices?
- Outcome: **premise_false**
- Integrity status: **WARN**

## Summary

The fraud rate did rise, from 0.000922627 in June to 0.00685254 in October, but the rise is not among new cards. In October, new cards in their first 7 days had fraud_n 3 of n 4644, while established cards had fraud_n 638 of n 88898. The warehouse has no device identifier, so a shared-device explanation cannot be tested. October fraud is concentrated in electronics: fraud_n 564 of n 11143.

## Plan

- Hypothesis `h1`: The fraud rate rose, and the rise is concentrated among newly seen cards or customers.
- Hypothesis `h2`: The rise is related to shared devices or shared network identifiers.
- Hypothesis `h3`: The rise is explained by another segment, such as merchant category, issuer, or device age, and the new-customer premise is false.
- Task `t1`: Measure monthly fraud rate and volume to confirm whether a rise occurred.
- Task `t2`: Define new cards by first-seen date and compare fraud rates for new vs established cards.
- Task `t3`: Check whether a device identifier exists; if not, test weaker proxies such as device age, device type, and shared IPs.
- Task `t4`: Break the later-period fraud count down by merchant category and issuer as alternative explanations.

## Partial-period flags

- trailing week is incomplete: last date 2026-10-31 is not Sunday
- Incomplete trailing periods were treated as partial, not as a full comparison window.

## Claims

### c_monthly

Monthly fraud rate rose sharply in October.

- 0.000922627 from `q_001`.fraud_rate row 0
- 70451 from `q_001`.n row 0
- 0.00685254 from `q_001`.fraud_rate row 4
- 93542 from `q_001`.n row 4
- 641 from `q_001`.fraud_n row 4
- Denominator: 93542
- Sample size: 93542

### c_new_cards

October fraud is not concentrated in newly seen cards.

- 4644 from `q_002`.n row 9
- 3 from `q_002`.fraud_n row 9
- 0.000645995 from `q_002`.fraud_rate row 9
- 88898 from `q_002`.n row 8
- 638 from `q_002`.fraud_n row 8
- 0.00717676 from `q_002`.fraud_rate row 8
- Denominator: 4644
- Sample size: 4644

### c_devices

No device identifier is present. Device age is only a weak proxy: new devices have a higher overall fraud rate, but most October fraud is on older devices.

- 3 from `q_003`.device_types row 0
- 3751 from `q_004`.n row 2
- 53 from `q_004`.fraud_n row 2
- 0.0141296 from `q_004`.fraud_rate row 2
- 1050 from `q_007`.n row 0
- 51 from `q_007`.fraud_n row 0
- 590 from `q_007`.fraud_n row 1
- Denominator: 3751
- Sample size: 3751

### c_electronics

October fraud is concentrated in electronics.

- 11143 from `q_005`.n row 0
- 564 from `q_005`.fraud_n row 0
- 0.0506147 from `q_005`.fraud_rate row 0
- Denominator: 11143
- Sample size: 11143

### c_ip_proxy

Shared-IP buckets do not show a higher fraud rate for IPs used by 4 or more cards.

- 115560 from `q_006`.n row 1
- 235 from `q_006`.fraud_n row 1
- 0.00203358 from `q_006`.fraud_rate row 1
- 97406 from `q_006`.n row 2
- 0.00232019 from `q_006`.fraud_rate row 2
- Denominator: 115560
- Sample size: 115560

## Hypotheses

- `h1` rejected: The rise is concentrated among new cards. (evidence: q_001, q_002)
- `h2` inconclusive: Shared devices explain the rise. (evidence: q_003, q_006)
- `h3` supported: October electronics concentration explains the rise. (evidence: q_005)

## Alternative explanations and limitations

- Alternative: October electronics concentration is a stronger explanation than new-card mix.
- Alternative: New devices under 7 days have a higher rate, but they account for 51 of 641 October fraud cases.
- Alternative: The trailing week is incomplete because 2026-10-31 is not Sunday; October itself ends on a complete day.
- Limitation: There is no customer identifier separate from the card PAN, so new customer is approximated by first-seen card date.
- Limitation: There is no device fingerprint, so shared-device concentration cannot be answered.
- Limitation: IP sharing is only a network proxy, not a device graph.

## Rule proposal

- Status: `needs_review`
- Conditions: `[{"column": "merchant_category", "op": "eq", "value": "electronics"}]`
- Train precision 0.000825201, recall 0.0978723, flagged 27872, FP 27849, FN 212, net benefit -132429 from `rule_sim`
- Holdout precision 0.0410576, recall 0.851752, flagged 15393, FP 14761, FN 110, net benefit 118622 from `rule_sim`
- No rule has been applied.

## Evidence links

- `q_001`
- `q_002`
- `q_003`
- `q_004`
- `q_007`
- `q_005`
- `q_006`

## Human approval checklist

- [ ] Integrity FAIL checks were treated as blockers; WARN items such as partial periods were reviewed
- [ ] Investigation findings and SQL evidence were reviewed against the warehouse
- [ ] Every proposed rule is still `needs_review` and has not been applied
- [ ] Holdout metrics, false positives, and Net Benefit were reviewed
- [ ] Adversarial caveats were reviewed, including concentration, partial-period distortion, and target/decision leakage
- [ ] A human recorded approve / reject / needs_review with a rationale

Awaiting human approval. No rule has been applied.
