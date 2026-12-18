"""
battery_health.py - the analysis "engine" of the EV Battery Health Tracker.

This file contains no printing or user interface; it only does calculations.
Keeping the maths separate from the display makes it easy to test and reuse.

Key idea - State of Health (SoH):
    SoH % = (capacity the battery holds now / capacity when new) x 100
A brand-new battery is 100 %. Most people consider a battery "worn" around 80 %.
"""

from __future__ import annotations

import csv
import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

DAYS_PER_YEAR = 365.25


# ---------------------------------------------------------------------------
# 1. Data structures
# ---------------------------------------------------------------------------
# A "dataclass" is a simple container that bundles related values together,
# like one row of a spreadsheet with named columns.

@dataclass
class Reading:
    """One measurement from the battery log."""
    day: date
    odometer_km: float
    capacity_kwh: float


@dataclass
class HealthReport:
    """Everything the analysis found out, ready to be displayed."""
    rated_capacity_kwh: float       # capacity when new
    first_day: date
    last_day: date
    reading_count: int
    current_soh: float              # health now, in % (smoothed)
    current_capacity_kwh: float
    total_loss_percent: float       # how much health has been lost so far
    loss_per_year: float            # average % lost per year (whole history)
    recent_loss_per_year: float     # % lost per year over the recent period
    loss_per_10k_km: float | None   # % lost per 10,000 km driven
    threshold_percent: float        # the "worn out" line, e.g. 80 %
    years_to_threshold: float | None
    date_at_threshold: date | None
    km_at_threshold: float | None
    rating: str


# ---------------------------------------------------------------------------
# 2. Loading data
# ---------------------------------------------------------------------------

class BatteryDataError(ValueError):
    """Raised when the input file is missing columns or has bad values."""


REQUIRED_COLUMNS = {"date", "odometer_km", "capacity_kwh"}


def load_readings(path: str | Path) -> list[Reading]:
    """Read a CSV battery log and return a list of Readings sorted by date.

    The CSV must have the columns: date (YYYY-MM-DD), odometer_km, capacity_kwh.
    Any problem is reported with the line number so it is easy to fix.
    """
    path = Path(path)
    if not path.exists():
        raise BatteryDataError(f"File not found: {path}")

    readings: list[Reading] = []
    with path.open(newline="", encoding="utf-8-sig") as f:   # utf-8-sig copes with Excel files
        reader = csv.DictReader(f)                           # each row becomes a dictionary
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise BatteryDataError(
                f"{path} is missing column(s): {', '.join(sorted(missing))}. "
                f"Expected: date, odometer_km, capacity_kwh"
            )

        # enumerate(..., start=2): line 1 is the header, so data starts on line 2
        for line_number, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue                                     # skip blank lines
            try:
                reading = Reading(
                    day=date.fromisoformat(row["date"].strip()),
                    odometer_km=float(row["odometer_km"]),
                    capacity_kwh=float(row["capacity_kwh"]),
                )
            except (ValueError, AttributeError) as error:
                raise BatteryDataError(f"Line {line_number}: could not read {row} ({error})") from None
            if reading.capacity_kwh <= 0:
                raise BatteryDataError(f"Line {line_number}: capacity must be above zero")
            readings.append(reading)

    readings.sort(key=lambda r: r.day)                       # oldest first
    return readings


# ---------------------------------------------------------------------------
# 3. Calculations
# ---------------------------------------------------------------------------

def state_of_health(capacity_kwh: float, rated_capacity_kwh: float) -> float:
    """Convert a capacity in kWh into a health percentage."""
    return capacity_kwh / rated_capacity_kwh * 100


def loss_rate(xs: list[float], soh_values: list[float]) -> float | None:
    """Fit a best-fit straight line and return how fast health DROPS per unit of x.

    For example, if xs are ages in years, the answer is "% lost per year".
    Returns None when there is not enough spread in the data to fit a line.
    """
    if len(xs) < 2 or len(set(xs)) < 2:
        return None
    slope, _intercept = statistics.linear_regression(xs, soh_values)
    return -slope            # the line slopes downwards, so flip the sign


def health_rating(soh: float, threshold: float) -> str:
    """Turn a health percentage into a plain-English label."""
    if soh >= 95:
        return "Excellent - like new"
    if soh >= 90:
        return "Good - normal ageing"
    if soh >= 85:
        return "Fair - noticeable wear"
    if soh >= threshold:
        return "Worn - range clearly reduced"
    return "End of life - consider a battery check or replacement"


def analyze(
    readings: list[Reading],
    rated_capacity_kwh: float | None = None,
    threshold_percent: float = 80.0,
    recent_days: int = 365,
) -> HealthReport:
    """Work out how worn the battery is and predict when it reaches the threshold.

    rated_capacity_kwh: capacity when new. If not given, the first reading is used.
    threshold_percent:  health level that counts as "worn out" (default 80 %).
    recent_days:        how far back the "recent" wear rate looks (default 1 year).
    """
    if len(readings) < 2:
        raise BatteryDataError("Need at least 2 readings to measure wear over time.")

    rated = rated_capacity_kwh or readings[0].capacity_kwh
    first, last = readings[0], readings[-1]

    # Health % and age in years for every reading
    soh = [state_of_health(r.capacity_kwh, rated) for r in readings]
    ages = [(r.day - first.day).days / DAYS_PER_YEAR for r in readings]
    kms = [r.odometer_km for r in readings]

    # Single readings wobble, so "current health" is the median (middle value)
    # of the last 3 readings - one odd measurement can't throw it off.
    current_soh = statistics.median(soh[-3:])

    overall_rate = loss_rate(ages, soh) or 0.0

    # Wear usually slows as a battery ages, so the last year predicts the
    # future better than the whole history. Fall back if there is too little data.
    cutoff = last.day - timedelta(days=recent_days)
    recent = [(a, s) for a, s, r in zip(ages, soh, readings) if r.day >= cutoff]
    recent_rate = None
    if len(recent) >= 3:
        recent_rate = loss_rate([a for a, _ in recent], [s for _, s in recent])
    if recent_rate is None:
        recent_rate = overall_rate

    km_rate = loss_rate(kms, soh)
    loss_per_10k_km = km_rate * 10_000 if km_rate is not None else None

    # Prediction: how long until health falls to the threshold?
    years_left = date_at = km_at = None
    if current_soh <= threshold_percent:
        years_left, date_at = 0.0, last.day
    elif recent_rate > 0:
        years_left = (current_soh - threshold_percent) / recent_rate
        date_at = last.day + timedelta(days=round(years_left * DAYS_PER_YEAR))
        total_years = ages[-1]
        if total_years > 0:
            km_per_year = (last.odometer_km - first.odometer_km) / total_years
            km_at = last.odometer_km + km_per_year * years_left

    return HealthReport(
        rated_capacity_kwh=rated,
        first_day=first.day,
        last_day=last.day,
        reading_count=len(readings),
        current_soh=current_soh,
        current_capacity_kwh=rated * current_soh / 100,
        total_loss_percent=100 - current_soh,
        loss_per_year=overall_rate,
        recent_loss_per_year=recent_rate,
        loss_per_10k_km=loss_per_10k_km,
        threshold_percent=threshold_percent,
        years_to_threshold=years_left,
        date_at_threshold=date_at,
        km_at_threshold=km_at,
        rating=health_rating(current_soh, threshold_percent),
    )
