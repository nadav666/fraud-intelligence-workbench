"""Deterministic multi-table B2B payments dataset generator (Dataset 2)."""

from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

from fraud_workbench.paths import resolve_user_path


def generate_b2b_payments(
    output_dir: str | Path,
    *,
    seed: int = 42,
    n_accounts: int = 80,
    n_payments: int = 1200,
) -> dict[str, str]:
    """Write payments, accounts, disputes, and devices CSVs with a known schema.

    Edge cases baked in:
    - trailing day is partial (events stop at 09:40)
    - devices is 1-to-many vs accounts (fan-out if joined without aggregation)
    - column names differ completely from the 3DS card dataset
    """
    out = resolve_user_path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)

    countries = ["NL", "DE", "SG", "US", "GB", "AE"]
    kyc = ["basic", "standard", "enhanced"]
    outcomes = ["released", "held", "rejected"]
    reasons = ["goods_not_received", "duplicate", "fraud_claim", "amount_mismatch"]
    os_families = ["windows", "macos", "linux", "ios", "android"]

    accounts = []
    for i in range(n_accounts):
        opened = datetime(2024, 1, 1) + timedelta(days=rng.randint(0, 700))
        accounts.append(
            {
                "acct_no": f"ACCT-{i:04d}",
                "legal_name": f"Vendor_{i:04d}_Ltd",
                "country": rng.choice(countries),
                "kyc_tier": rng.choice(kyc),
                "opened_on": opened.date().isoformat(),
            }
        )

    devices = []
    device_seq = 0
    for acct in accounts:
        n_dev = rng.randint(1, 4)  # 1-to-many
        for _ in range(n_dev):
            first = datetime(2025, 1, 1) + timedelta(days=rng.randint(0, 400))
            last = first + timedelta(days=rng.randint(1, 80))
            devices.append(
                {
                    "device_fp": f"DEV-{device_seq:05d}",
                    "acct_no": acct["acct_no"],
                    "first_seen": first.isoformat(sep=" "),
                    "last_seen": last.isoformat(sep=" "),
                    "os_family": rng.choice(os_families),
                }
            )
            device_seq += 1

    start = datetime(2026, 6, 1, 0, 5, 0)
    # Full days through 2026-07-14, then a partial trailing day on 2026-07-15.
    end_full = datetime(2026, 7, 14, 23, 50, 0)
    payments = []
    span_seconds = int((end_full - start).total_seconds())
    for i in range(n_payments - 40):
        ts = start + timedelta(seconds=rng.randint(0, span_seconds))
        payer = rng.choice(accounts)["acct_no"]
        fraud = 1 if rng.random() < 0.03 else 0
        outcome = "rejected" if fraud and rng.random() < 0.6 else rng.choice(outcomes)
        payments.append(
            {
                "pmt_ref": f"PMT-{i:06d}",
                "booked_at": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "payer_acct": payer,
                "payee_iban": f"IBAN{rng.randint(10**9, 10**10 - 1)}",
                "gross_amt": round(rng.uniform(25.0, 18000.0), 2),
                "ccy": rng.choice(["EUR", "USD", "GBP"]),
                "risk_band": rng.choice(["low", "medium", "high"]),
                "outcome": outcome,
                "fraud_case": fraud,
            }
        )

    # Partial trailing day: 40 payments between 08:00 and 09:40 on 2026-07-15.
    for j in range(40):
        i = n_payments - 40 + j
        ts = datetime(2026, 7, 15, 8, 0, 0) + timedelta(minutes=j * 2)
        payer = rng.choice(accounts)["acct_no"]
        payments.append(
            {
                "pmt_ref": f"PMT-{i:06d}",
                "booked_at": ts.strftime("%Y-%m-%d %H:%M:%S"),
                "payer_acct": payer,
                "payee_iban": f"IBAN{rng.randint(10**9, 10**10 - 1)}",
                "gross_amt": round(rng.uniform(25.0, 18000.0), 2),
                "ccy": rng.choice(["EUR", "USD", "GBP"]),
                "risk_band": rng.choice(["low", "medium", "high"]),
                "outcome": rng.choice(outcomes),
                "fraud_case": 1 if rng.random() < 0.05 else 0,
            }
        )

    payments.sort(key=lambda r: r["booked_at"])

    # Plant a concentrated fraud spike on a complete day so investigation has a
    # detectable, schema-agnostic signal. Row counts stay unchanged.
    spike_day = "2026-07-10"
    spike_acct = accounts[0]["acct_no"]
    spiked = 0
    for pmt in payments:
        if pmt["booked_at"].startswith(spike_day) and spiked < 18:
            pmt["payer_acct"] = spike_acct
            pmt["fraud_case"] = 1
            pmt["risk_band"] = "high"
            pmt["outcome"] = "rejected"
            pmt["gross_amt"] = round(float(pmt["gross_amt"]) + 7500.0, 2)
            spiked += 1

    disputes = []
    case_n = 0
    for pmt in payments:
        if pmt["fraud_case"] == 1 or rng.random() < 0.04:
            opened = datetime.strptime(pmt["booked_at"], "%Y-%m-%d %H:%M:%S") + timedelta(
                days=rng.randint(1, 12)
            )
            disputes.append(
                {
                    "case_id": f"DSP-{case_n:05d}",
                    "pmt_ref": pmt["pmt_ref"],
                    "opened_at": opened.strftime("%Y-%m-%d %H:%M:%S"),
                    "reason_code": rng.choice(reasons),
                    "dispute_status": rng.choice(["open", "won", "lost"]),
                }
            )
            case_n += 1

    files = {
        "accounts": (accounts, ["acct_no", "legal_name", "country", "kyc_tier", "opened_on"]),
        "devices": (devices, ["device_fp", "acct_no", "first_seen", "last_seen", "os_family"]),
        "payments": (
            payments,
            [
                "pmt_ref",
                "booked_at",
                "payer_acct",
                "payee_iban",
                "gross_amt",
                "ccy",
                "risk_band",
                "outcome",
                "fraud_case",
            ],
        ),
        "disputes": (
            disputes,
            ["case_id", "pmt_ref", "opened_at", "reason_code", "dispute_status"],
        ),
    }
    written: dict[str, str] = {}
    for name, (rows, cols) in files.items():
        path = out / f"{name}.csv"
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=cols)
            writer.writeheader()
            writer.writerows(rows)
        written[name] = str(path)
    return written
