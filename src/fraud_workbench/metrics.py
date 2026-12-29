"""Schema-agnostic metric helpers over the unified fraud_events view."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fraud_workbench.db import quote_ident
from fraud_workbench.schema_map import SchemaMap

FRAUD_TRUE_SQL = """
CASE
  WHEN {flag} IS NULL THEN 0
  WHEN TRY_CAST({flag} AS INTEGER) = 1 THEN 1
  WHEN LOWER(CAST({flag} AS VARCHAR)) IN ('1', 'true', 't', 'yes', 'y', 'fraud') THEN 1
  ELSE 0
END
""".strip()


def view_name(schema: SchemaMap) -> str:
    return quote_ident(schema.view_name)


def fraud_expr(schema: SchemaMap) -> str:
    if schema.fields.get("fraud_flag") is None and schema.fields.get("label") is None:
        return "0"
    col = "fraud_flag" if schema.fields.get("fraud_flag") is not None else "label"
    return FRAUD_TRUE_SQL.format(flag=quote_ident(col))


def amount_expr() -> str:
    return 'TRY_CAST("amount" AS DOUBLE)'


def parse_date(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            width = 19 if " " in fmt or "T" in fmt else 10
            return datetime.strptime(text[:width], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def period_trunc_sql(period: str) -> str:
    period = period.lower()
    if period == "week":
        return "DATE_TRUNC('week', CAST(\"timestamp\" AS TIMESTAMP))"
    if period == "month":
        return "DATE_TRUNC('month', CAST(\"timestamp\" AS TIMESTAMP))"
    return 'CAST("timestamp" AS DATE)'


def detect_partial_periods(
    daily_rows: list[dict[str, Any]], *, period: str = "day"
) -> dict[str, Any]:
    """Flag incomplete trailing day / week / month from period aggregates."""
    flags: list[str] = []
    incomplete_days: list[str] = []
    exclude: list[str] = []
    if not daily_rows:
        return {
            "flags": ["no daily rows"],
            "incomplete_days": [],
            "exclude_from_scoring": [],
        }
    last = daily_rows[-1]
    last_max = parse_date(last.get("max_ts") or last.get("period"))
    last_period = str(last.get("period") or last.get("event_date"))[:10]
    last_event_date = last_max or parse_date(last_period)
    counts = [int(r.get("volume") or r.get("n") or 0) for r in daily_rows]
    median = sorted(counts)[len(counts) // 2] if counts else 0
    grain = (period or "day").lower()

    day_incomplete = False
    if last_max and last_max.hour < 23:
        day_label = last_max.date().isoformat()
        flags.append(
            f"trailing day {day_label} ends at {last_max.isoformat()} (before 23:00)"
        )
        day_incomplete = True
    if grain == "day" and median and int(last.get("volume") or last.get("n") or 0) < 0.5 * median:
        flags.append(
            f"trailing day volume {last.get('volume') or last.get('n')} is below 50% of median daily volume {median}"
        )
        day_incomplete = True
    if day_incomplete and last_event_date:
        incomplete_days.append(last_event_date.date().isoformat())

    week_incomplete = False
    month_incomplete = False
    if last_event_date:
        month_complete = (last_event_date + timedelta(days=1)).month != last_event_date.month
        day_complete = not day_incomplete
        if last_event_date.weekday() != 6 and not (month_complete and day_complete):
            week_incomplete = True
            flags.append(
                f"trailing week is incomplete: last date {last_event_date.date().isoformat()} is not Sunday"
            )
        next_day = last_event_date + timedelta(days=1)
        if next_day.month == last_event_date.month:
            month_incomplete = True
            flags.append(
                f"trailing month is incomplete: last date {last_event_date.date().isoformat()} is not month-end"
            )

    if grain == "day" and day_incomplete:
        exclude.append(last_period)
    elif grain == "week" and (week_incomplete or day_incomplete):
        exclude.append(last_period)
        flags.append(f"excluded incomplete trailing week {last_period} from scoring")
    elif grain == "month" and (month_incomplete or day_incomplete):
        exclude.append(last_period)
        flags.append(f"excluded incomplete trailing month {last_period} from scoring")

    return {
        "flags": flags,
        "incomplete_days": incomplete_days,
        "exclude_from_scoring": exclude,
        "median_daily_volume": median,
        "period": grain,
    }


def mad(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        median = ordered[mid]
    else:
        median = 0.5 * (ordered[mid - 1] + ordered[mid])
    deviations = sorted(abs(v - median) for v in values)
    dmid = len(deviations) // 2
    if len(deviations) % 2:
        return deviations[dmid]
    return 0.5 * (deviations[dmid - 1] + deviations[dmid])


def median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[mid])
    return 0.5 * (ordered[mid - 1] + ordered[mid])


def robust_z(value: float, baseline: list[float], *, floor: float) -> dict[str, float]:
    """Median/MAD z-score with a small-denominator floor."""
    if not baseline:
        return {"median": 0.0, "mad": 0.0, "z": 0.0, "n": 0}
    med = median(baseline)
    raw_mad = mad(baseline)
    guarded = max(raw_mad, floor, 0.05 * abs(med) if med else floor)
    z = 0.6745 * (value - med) / guarded
    return {
        "median": med,
        "mad": raw_mad,
        "mad_guarded": guarded,
        "z": z,
        "n": len(baseline),
    }
