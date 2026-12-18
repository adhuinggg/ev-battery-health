"""
analysis.py - the maths: how healthy is the battery, and how fast is it wearing?

This file contains no printing or user interface; it only does calculations.
Keeping the maths separate from the display makes it easy to test and reuse.

Key idea - State of Health (SoH):
    SoH % = (capacity the battery holds now / capacity when new) x 100
A brand-new battery is 100 %. Most people consider a battery "worn" around 80 %.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date, timedelta

from .data import BatteryDataError, Reading
from .model import DegradationModel, find_outliers, fit_degradation, forecast_range

DAYS_PER_YEAR = 365.25
MAX_FORECAST_YEARS = 100     # beyond this a prediction is meaningless (and dates overflow)
MIN_READINGS_FOR_RANGE = 6   # fewer points can't show how noisy the data is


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
    model: DegradationModel                  # the fitted ageing curve
    date_range: tuple[date | None, date | None]   # (early, late) - 80 % likely range
    outliers: list[Reading]                  # unusual readings left out of the analysis


# ---------------------------------------------------------------------------
# Calculations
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
    if rated_capacity_kwh is not None and not rated_capacity_kwh > 0:
        raise BatteryDataError(f"Rated capacity must be above zero, got {rated_capacity_kwh}")
    if not 0 < threshold_percent < 100:
        raise BatteryDataError(f"Threshold must be between 0 and 100 %, got {threshold_percent}")

    rated = rated_capacity_kwh if rated_capacity_kwh is not None else readings[0].capacity_kwh
    first, last = readings[0], readings[-1]

    # Health % and age in years for every reading
    soh = [state_of_health(r.capacity_kwh, rated) for r in readings]
    ages = [(r.day - first.day).days / DAYS_PER_YEAR for r in readings]
    kms = [r.odometer_km for r in readings]

    # Set aside readings that sit far from the overall curve (likely glitches),
    # as long as enough good readings remain to work with.
    outliers: list[Reading] = []
    if len(readings) >= 6:
        bad = set(find_outliers(ages, soh))
        if bad and len(readings) - len(bad) >= 4:
            outliers = [r for i, r in enumerate(readings) if i in bad]
            keep = [i for i in range(len(readings)) if i not in bad]
            readings = [readings[i] for i in keep]
            soh, ages, kms = [soh[i] for i in keep], [ages[i] for i in keep], [kms[i] for i in keep]
            last = readings[-1]
            # If "capacity when new" came from the first reading and that reading
            # was a glitch, take it from the first *good* reading instead.
            if rated_capacity_kwh is None:
                rated = readings[0].capacity_kwh
                soh = [state_of_health(r.capacity_kwh, rated) for r in readings]

    # Single readings wobble, so "current health" is the median (middle value)
    # of the last 3 readings - one odd measurement can't throw it off.
    current_soh = statistics.median(soh[-3:])

    overall_rate = loss_rate(ages, soh) or 0.0

    # Wear usually slows as a battery ages, so the last year predicts the
    # future better than the whole history. Fall back if there is too little data.
    cutoff = last.day - timedelta(days=recent_days)
    recent = [(a, s) for a, s, r in zip(ages, soh, readings, strict=True) if r.day >= cutoff]
    recent_rate = None
    if len(recent) >= 3:
        recent_rate = loss_rate([a for a, _ in recent], [s for _, s in recent])
    # If the last year looks flat or even "improving", that's measurement
    # noise - batteries don't heal - so trust the long-term trend instead.
    if recent_rate is None or recent_rate <= 0:
        recent_rate = overall_rate

    km_rate = loss_rate(kms, soh)
    loss_per_10k_km = km_rate * 10_000 if km_rate is not None else None

    # Prediction: fit the ageing curve (see model.py) and find where it
    # crosses the threshold. The range comes from bootstrapping.
    model = fit_degradation(ages, soh)
    now = ages[-1]

    def to_date(age: float | None) -> date | None:
        """Convert an age in years into a calendar date (None if too far away)."""
        if age is None or age - now > MAX_FORECAST_YEARS:
            return None
        return first.day + timedelta(days=round(max(age, now) * DAYS_PER_YEAR))

    years_left = date_at = km_at = None
    date_range: tuple[date | None, date | None] = (None, None)
    if current_soh <= threshold_percent:
        years_left, date_at = 0.0, last.day
    else:
        cross_age = model.years_until(threshold_percent)
        date_at = to_date(cross_age)
        if date_at is not None and cross_age is not None:
            years_left = max(cross_age - now, 0.0)
            if len(readings) >= MIN_READINGS_FOR_RANGE:
                early, late = forecast_range(ages, soh, model, threshold_percent)
                date_range = (to_date(early), to_date(late))
            km_per_year = (last.odometer_km - first.odometer_km) / now if now else 0
            if km_per_year > 0:                 # only if the car has actually been driven
                km_at = last.odometer_km + km_per_year * years_left

    return HealthReport(
        rated_capacity_kwh=rated,
        first_day=first.day,
        last_day=last.day,
        reading_count=len(readings) + len(outliers),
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
        model=model,
        date_range=date_range,
        outliers=outliers,
    )
