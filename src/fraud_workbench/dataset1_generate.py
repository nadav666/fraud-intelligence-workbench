"""Seeded synthetic Dataset 1 generator.

Version v1 reproduces the original June-October extract and does not write
report dates. Version v2 keeps the same planted scenarios, writes optional
report and chargeback dates, and extends the extract through December.

Ground truth is written only to a separate evaluation directory. The
investigation tools never read that directory.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from fraud_workbench.paths import resolve_user_path

ISSUERS = {"ISSUER_A": "IL", "ISSUER_B": "IL", "ISSUER_C": "US", "ISSUER_D": "GB", "ISSUER_E": "DE", "ISSUER_F": "FR"}
BINS = [f"9991{i:02d}" for i in range(1, 13)]
BIN_ISSUER = {b: list(ISSUERS)[i // 2] for i, b in enumerate(BINS)}
BIN_WEIGHTS = np.array([0.14, 0.12, 0.11, 0.10, 0.09, 0.08, 0.08, 0.07, 0.06, 0.06, 0.05, 0.04])
MERCHANTS = {
    "MERCH_01": "grocery",
    "MERCH_02": "fashion",
    "MERCH_03": "travel",
    "MERCH_04": "digital_goods",
    "MERCH_05": "electronics",
    "MERCH_06": "food_delivery",
    "MERCH_07": "marketplace",
    "MERCH_08": "gaming",
    "MERCH_09": "gift_cards",
    "MERCH_10": "subscriptions",
    "MERCH_11": "fashion",
    "MERCH_12": "electronics",
    "MERCH_13": "travel",
    "MERCH_14": "marketplace",
    "MERCH_15": "food_delivery",
}
MERCH_WEIGHTS = np.array([0.12, 0.08, 0.05, 0.07, 0.05, 0.10, 0.10, 0.06, 0.05, 0.07, 0.06, 0.05, 0.04, 0.06, 0.04])
CATEGORY_MEDIAN_USD = {
    "grocery": 60,
    "fashion": 70,
    "travel": 380,
    "digital_goods": 18,
    "electronics": 220,
    "food_delivery": 32,
    "marketplace": 45,
    "gaming": 25,
    "gift_cards": 50,
    "subscriptions": 15,
}
OTHER_COUNTRIES = ["IL", "US", "GB", "DE", "FR", "NL", "ES", "IT"]
HOUR_P = np.array([1, 0.6, 0.4, 0.3, 0.3, 0.5, 1, 2, 3.5, 4.5, 5, 5.5, 6, 6, 5.5, 5.5, 5.5, 6, 6.5, 7, 7, 6, 4, 2.5])
HOUR_P = HOUR_P / HOUR_P.sum()

ATTACK_DATE = "2026-10-22"
ATTACK_BIN = "999107"
ATTACK_PAIRS = {"MERCH_04": 90, "MERCH_09": 60}
ONBOARD_DATE = "2026-10-20"
ONBOARD_BIN = "999103"
ONBOARD_CARDS = 1_000
SLOW_START = "2026-09-24"
SLOW_ISSUER = "ISSUER_E"
SLOW_MERCHANT = "MERCH_12"
SLOW_RAMP_DAYS = 25
SLOW_STEP = 0.20
NOISE_DATE = "2026-10-24"
NOISE_MULT = 2.0

V1_COLUMNS = [
    "trx_id",
    "ts",
    "pan",
    "bin",
    "issuer",
    "card_country",
    "merchant",
    "merchant_category",
    "amount_usd",
    "ip",
    "ip_country",
    "device_type",
    "device_age_days",
    "decision",
    "challenge_result",
    "fraud_reported",
    "chargeback",
    "is_synthetic",
]
V2_COLUMNS = V1_COLUMNS[:-1] + ["fraud_reported_at", "chargeback_at", "is_synthetic"]


@dataclass
class Dataset1Settings:
    start: str = "2026-06-01"
    days: int = 153
    n_pans: int = 14_000
    daily_new_card_rate: float = 0.0015
    seed: int = 11
    version: str = "v1"
    include_report_dates: bool = False


def settings_for_version(version: str, seed: int = 11) -> Dataset1Settings:
    version = version.lower()
    if version == "v1":
        return Dataset1Settings(days=153, seed=seed, version="v1", include_report_dates=False)
    if version == "v2":
        # 2026-06-01 through 2026-12-31.
        return Dataset1Settings(days=214, seed=seed, version="v2", include_report_dates=True)
    raise ValueError("Dataset 1 version must be v1 or v2")


def _decide(rng, amount, device_age, ip_country, card_country, rules_fire=True):
    n = len(amount)
    mismatch = (ip_country != card_country).astype(float)
    if rules_fire:
        p_deny = 0.008 + 0.02 * (amount > 1000) + 0.02 * mismatch
        p_ch = 0.04 + 0.10 * (amount > 300) + 0.08 * (device_age <= 1) + 0.04 * mismatch
    else:
        p_deny = np.full(n, 0.008)
        p_ch = np.full(n, 0.04)
    u = rng.random(n)
    return np.where(u < p_deny, "deny", np.where(u < p_deny + p_ch, "challenge", "frictionless"))


def _amounts(rng, categories):
    med = np.array([CATEGORY_MEDIAN_USD[c] for c in categories], dtype=float)
    return np.round(med * rng.lognormal(0.0, 0.8, len(categories)), 2).clip(1.0, 9_000)


def generate_dataset1(settings: Dataset1Settings | None = None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    s = settings or Dataset1Settings()
    rng = np.random.default_rng(s.seed)
    dates = pd.date_range(s.start, periods=s.days, freq="D")
    day_of = {d.strftime("%Y-%m-%d"): i for i, d in enumerate(dates)}
    d_onb, d_atk, d_noise, d_slow = (day_of[ONBOARD_DATE], day_of[ATTACK_DATE], day_of[NOISE_DATE], day_of[SLOW_START])

    first_day = [np.zeros(s.n_pans, dtype=int)]
    bins = [rng.choice(len(BINS), s.n_pans, p=BIN_WEIGHTS)]
    for d in range(1, s.days):
        k = rng.poisson(s.n_pans * s.daily_new_card_rate)
        first_day.append(np.full(k, d))
        bins.append(rng.choice(len(BINS), k, p=BIN_WEIGHTS))
    first_day.append(np.full(ONBOARD_CARDS, d_onb))
    bins.append(np.full(ONBOARD_CARDS, BINS.index(ONBOARD_BIN)))
    first_day = np.concatenate(first_day)
    bins = np.concatenate(bins)
    n = len(first_day)
    onboard = np.zeros(n, dtype=bool)
    onboard[-ONBOARD_CARDS:] = True
    rate = rng.lognormal(np.log(0.13), 0.7, n)
    pan_merch = np.array([rng.choice(len(MERCHANTS), 4, replace=False, p=MERCH_WEIGHTS) for _ in range(n)])
    pref = np.array([0.4, 0.3, 0.2, 0.1])
    home_ip = rng.integers(0, int(n / 1.2), n)
    dev_age0 = rng.integers(30, 1_000, n)
    dev_type = rng.choice(np.array(["mobile_web", "desktop", "app"]), n, p=[0.45, 0.30, 0.25])
    pan_country = np.array([ISSUERS[BIN_ISSUER[BINS[b]]] for b in bins])

    weekday = np.array([1.0, 1.0, 1.02, 1.05, 1.1, 0.9, 0.85])
    rows = []
    for d in range(s.days):
        active = np.flatnonzero(first_day <= d)
        lam = rate[active] * weekday[dates[d].weekday()]
        if d == d_noise:
            lam = lam * NOISE_MULT
        onb = onboard[active] & (d - first_day[active] <= 1)
        lam = np.where(onb, 0.9, lam)
        k = rng.poisson(lam)
        idx = np.repeat(active, k)
        if len(idx):
            rows.append((d, idx))

    day = np.concatenate([np.full(len(i), d) for d, i in rows])
    pan = np.concatenate([i for _, i in rows])
    m = len(pan)
    merch = pan_merch[pan, rng.choice(4, m, p=pref)]
    mobile = rng.random(m) < 0.20
    ip = np.where(mobile, n + rng.integers(0, 2_500, m), home_ip[pan])
    travel = rng.random(m) < 0.03
    ip_country = np.where(travel, rng.choice(OTHER_COUNTRIES, m), pan_country[pan])
    new_dev = rng.random(m) < 0.04
    dev_age = np.where(new_dev, rng.integers(0, 31, m), dev_age0[pan] + day)
    secs = rng.choice(24, m, p=HOUR_P) * 3600 + rng.integers(0, 3600, m)
    g = pd.DataFrame(
        {
            "day": day,
            "pan_i": pan,
            "merchant": np.array(list(MERCHANTS))[merch],
            "ip_i": ip,
            "ip_country": ip_country,
            "device_age_days": dev_age,
            "device_type": dev_type[pan],
            "secs": secs,
        }
    )
    g["event"] = "none"
    g["is_fraud"] = rng.random(m) < 0.0008
    g["rules_fire"] = True

    pan_bin = np.array(BINS)[bins]
    pan_issuer = np.array([BIN_ISSUER[b] for b in pan_bin])
    first_seen = g.groupby("pan_i")["day"].min()

    def established_pans(mask_fn, before_day):
        fs = first_seen[first_seen <= before_day - 7]
        return fs.index.values[mask_fn(fs.index.values)]

    extra = []
    cand = established_pans(lambda p: pan_bin[p] == ATTACK_BIN, d_atk)
    atk_ips = n + 10_000 + np.arange(6)
    atk_ip_country = np.array(["RO", "RO", "RO", "RO", "VN", "VN"])
    chosen = rng.choice(cand, sum(ATTACK_PAIRS.values()), replace=False)
    start = 0
    for mer, cnt in ATTACK_PAIRS.items():
        cards = chosen[start : start + cnt]
        start += cnt
        tries = 1 + rng.poisson(0.6, cnt)
        p_ = np.repeat(cards, tries)
        k = len(p_)
        ipk = rng.integers(0, 6, k)
        extra.append(
            pd.DataFrame(
                {
                    "day": d_atk,
                    "pan_i": p_,
                    "merchant": mer,
                    "ip_i": atk_ips[ipk],
                    "ip_country": atk_ip_country[ipk],
                    "device_age_days": 0,
                    "device_type": "desktop",
                    "secs": rng.integers(3600, 4 * 3600, k),
                    "event": "attack",
                    "is_fraud": True,
                    "rules_fire": False,
                    "amount_usd": np.where(
                        rng.random(k) < 0.7,
                        np.round(rng.uniform(1, 10, k), 2),
                        np.round(rng.uniform(20, 80, k), 2),
                    ),
                }
            )
        )

    im = g[(pan_issuer[g.pan_i.values] == SLOW_ISSUER) & (g.merchant == SLOW_MERCHANT) & (g.day < d_slow)]
    base_hits = len(im) / max(d_slow, 1)
    for d in range(d_slow + 1, s.days):
        t = min(d - d_slow, SLOW_RAMP_DAYS)
        k = rng.poisson(base_hits * SLOW_STEP * t)
        cand = established_pans(lambda p: pan_issuer[p] == SLOW_ISSUER, d)
        p_ = rng.choice(cand, k, replace=True)
        extra.append(
            pd.DataFrame(
                {
                    "day": d,
                    "pan_i": p_,
                    "merchant": SLOW_MERCHANT,
                    "ip_i": home_ip[p_],
                    "ip_country": pan_country[p_],
                    "device_age_days": dev_age0[p_] + d,
                    "device_type": dev_type[p_],
                    "secs": rng.choice(24, k, p=HOUR_P) * 3600 + rng.integers(0, 3600, k),
                    "event": "slow_rise",
                    "is_fraud": True,
                    "rules_fire": True,
                    "amount_usd": _amounts(rng, ["electronics"] * k),
                }
            )
        )

    g["amount_usd"] = _amounts(rng, [MERCHANTS[x] for x in g.merchant])
    df = pd.concat([g] + extra, ignore_index=True)
    df.loc[onboard[df.pan_i.values] & (df.day - first_day[df.pan_i.values] <= 1) & (df.event == "none"), "event"] = (
        "onboarding"
    )
    df.loc[(df.day == d_noise) & (df.event == "none"), "event"] = "noise_campaign_day"

    n_rows = len(df)
    df["bin"] = pan_bin[df.pan_i.values]
    df["issuer"] = pan_issuer[df.pan_i.values]
    df["card_country"] = pan_country[df.pan_i.values]
    df["merchant_category"] = df.merchant.map(MERCHANTS)
    dec = np.empty(n_rows, dtype=object)
    for fire in (True, False):
        msk = (df.rules_fire == fire).values
        dec[msk] = _decide(
            rng,
            df.amount_usd.values[msk],
            df.device_age_days.values[msk],
            df.ip_country.values[msk],
            df.card_country.values[msk],
            rules_fire=fire,
        )
    df["decision"] = dec
    p_fail = np.where(df.is_fraud, np.where(df.event == "attack", 0.75, 0.6), 0.12)
    failed = rng.random(n_rows) < p_fail
    df["challenge_result"] = np.where(df.decision == "challenge", np.where(failed, "failed", "passed"), "")
    as_of = s.days - 1
    approved = (df.decision == "frictionless") | (df.challenge_result == "passed")
    rep_day = df.day + rng.integers(1, 41, n_rows)
    cb_day = df.day + rng.integers(10, 61, n_rows)
    has_cb = df.is_fraud & approved & (rng.random(n_rows) < 0.75)
    reported = df.is_fraud & (rep_day <= as_of)
    charged = has_cb & (cb_day <= as_of)
    df["fraud_reported"] = reported.astype(int)
    df["chargeback"] = charged.astype(int)
    if s.include_report_dates:
        df["fraud_reported_at"] = [
            dates[int(day_i)].strftime("%Y-%m-%d") if flag else ""
            for flag, day_i in zip(reported.tolist(), np.asarray(rep_day).tolist())
        ]
        df["chargeback_at"] = [
            dates[int(day_i)].strftime("%Y-%m-%d") if flag else ""
            for flag, day_i in zip(charged.tolist(), np.asarray(cb_day).tolist())
        ]

    ts = dates[df.day.values] + pd.to_timedelta(df.secs.values, unit="s")
    df["ts"] = ts
    df = df.sort_values(["ts", "pan_i"], kind="stable").reset_index(drop=True)
    df["trx_id"] = [f"SYNTRX-{i:07d}" for i in range(len(df))]
    df["pan"] = [f"SYNPAN-{i:07d}" for i in df.pan_i.values]
    df["ip"] = [f"ip_{i:06d}" for i in df.ip_i.values]
    df["is_synthetic"] = 1

    cols = list(V2_COLUMNS if s.include_report_dates else V1_COLUMNS)
    trx = df[cols].copy()
    truth_rows = df[["trx_id", "event"]].assign(is_fraud=df.is_fraud.astype(int).values)
    truth = {
        "note": "EVALUATION ONLY. The detector never reads this file.",
        "dataset_version": s.version,
        "data_as_of": dates[-1].strftime("%Y-%m-%d"),
        "settings": asdict(s),
        "events": [
            {"name": "attack", "date": ATTACK_DATE, "bin": ATTACK_BIN, "merchants": list(ATTACK_PAIRS)},
            {"name": "onboarding", "date": ONBOARD_DATE, "bin": ONBOARD_BIN, "cards": ONBOARD_CARDS},
            {
                "name": "slow_rise",
                "start": SLOW_START,
                "issuer": SLOW_ISSUER,
                "merchant": SLOW_MERCHANT,
                "ramp_days": SLOW_RAMP_DAYS,
                "continues_flat_after_ramp": True,
                "baseline_hits_per_day": round(float(base_hits), 2),
            },
            {"name": "noise_campaign_day", "date": NOISE_DATE, "multiplier": NOISE_MULT},
        ],
    }
    return trx, truth_rows, truth


def write_dataset1(
    output_path: str | Path,
    *,
    version: str = "v2",
    seed: int = 11,
    evaluation_dir: str | Path | None = None,
) -> dict:
    """Write the analyst extract and, separately, evaluation-only ground truth."""
    settings = settings_for_version(version, seed=seed)
    trx, truth_rows, truth = generate_dataset1(settings)
    out = resolve_user_path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    written = trx.copy()
    written["ts"] = pd.to_datetime(written["ts"]).dt.strftime("%Y-%m-%d %H:%M:%S")
    written.to_csv(out, index=False, compression="gzip" if str(out).endswith(".gz") else None)

    eval_dir = resolve_user_path(evaluation_dir) if evaluation_dir else out.parent / "evaluation" / f"dataset1_{settings.version}"
    eval_dir.mkdir(parents=True, exist_ok=True)
    truth_path = eval_dir / "ground_truth_events.json"
    rows_path = eval_dir / "ground_truth_rows.csv.gz"
    truth_path.write_text(json.dumps(truth, indent=2), encoding="utf-8")
    truth_rows.to_csv(rows_path, index=False, compression="gzip")
    return {
        "version": settings.version,
        "rows": int(len(trx)),
        "start": str(pd.to_datetime(trx["ts"]).min().date()),
        "end": str(pd.to_datetime(trx["ts"]).max().date()),
        "fraud_reported": int(trx["fraud_reported"].sum()),
        "chargeback": int(trx["chargeback"].sum()),
        "transactions": str(out),
        "evaluation_dir": str(eval_dir),
        "report_dates": bool(settings.include_report_dates),
    }
