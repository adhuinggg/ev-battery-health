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
import math
import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

DAYS_PER_YEAR = 365.25
MAX_FORECAST_YEARS = 100     # beyond this a prediction is meaningless (and dates overflow)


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


def read_text(path: Path) -> str:
    """Read a text file, coping with the encodings Excel commonly saves in.

    "utf-8-sig" is modern UTF-8 (with or without Excel's invisible marker at
    the start). "cp1252" is the older Windows encoding Excel often uses.
    """
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def detect_delimiter(header_line: str) -> str:
    """Guess which character separates the columns: comma, semicolon or tab.

    In many countries Excel saves "CSV" files with semicolons because the
    comma is used as the decimal point there.
    """
    try:
        return csv.Sniffer().sniff(header_line, delimiters=",;\t").delimiter
    except csv.Error:
        return ","


def parse_number(text: str | None, column: str, line_number: int) -> float:
    """Turn text into a number, rejecting blanks, 'nan' and 'inf'."""
    try:
        value = float((text or "").strip())
    except ValueError:
        raise BatteryDataError(
            f"Line {line_number}: {column} must be a number, got {text!r}") from None
    if not math.isfinite(value):           # catches nan, inf and -inf
        raise BatteryDataError(f"Line {line_number}: {column} must be a real number, got {text!r}")
    return value


def load_readings(path: str | Path) -> list[Reading]:
    """Read a CSV battery log and return a list of Readings sorted by date.

    The CSV must have the columns: date (YYYY-MM-DD), odometer_km, capacity_kwh.
    Any problem is reported with the line number so it is easy to fix.
    """
    path = Path(path)
    if not path.is_file():
        raise BatteryDataError(f"File not found: {path}")

    lines = read_text(path).splitlines()
    if not lines:
        raise BatteryDataError(f"{path} is empty")
    reader = csv.reader(lines, delimiter=detect_delimiter(lines[0]))

    # Header names are compared without spaces or capitals, so " Date" works too.
    header = [name.strip().lower() for name in next(reader)]
    missing = REQUIRED_COLUMNS - set(header)
    if missing:
        raise BatteryDataError(
            f"{path} is missing column(s): {', '.join(sorted(missing))}. "
            f"Expected: date, odometer_km, capacity_kwh"
        )

    readings: list[Reading] = []
    # enumerate(..., start=2): line 1 is the header, so data starts on line 2
    for line_number, cells in enumerate(reader, start=2):
        if not any(cell.strip() for cell in cells):
            continue                                         # skip blank lines
        row = dict(zip(header, cells))                       # {"date": "...", ...}
        try:
            day = date.fromisoformat((row.get("date") or "").strip())
        except ValueError:
            raise BatteryDataError(
                f"Line {line_number}: date must look like 2025-03-14, got {row.get('date')!r}"
            ) from None
        odometer = parse_number(row.get("odometer_km"), "odometer_km", line_number)
        capacity = parse_number(row.get("capacity_kwh"), "capacity_kwh", line_number)
        if odometer < 0:
            raise BatteryDataError(f"Line {line_number}: odometer_km cannot be negative")
        if capacity <= 0:
            raise BatteryDataError(f"Line {line_number}: capacity_kwh must be above zero")
        readings.append(Reading(day, odometer, capacity))

    readings.sort(key=lambda r: r.day)                       # oldest first

    # An odometer only ever counts up, so a drop means a typo in the file.
    for earlier, later in zip(readings, readings[1:]):
        if later.odometer_km < earlier.odometer_km:
            raise BatteryDataError(
                f"Odometer goes backwards: {earlier.odometer_km:,.0f} km on {earlier.day} "
                f"but {later.odometer_km:,.0f} km on {later.day}. Please check the file."
            )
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
    # If the last year looks flat or even "improving", that's measurement
    # noise - batteries don't heal - so trust the long-term trend instead.
    if recent_rate is None or recent_rate <= 0:
        recent_rate = overall_rate

    km_rate = loss_rate(kms, soh)
    loss_per_10k_km = km_rate * 10_000 if km_rate is not None else None

    # Prediction: how long until health falls to the threshold?
    years_left = date_at = km_at = None
    if current_soh <= threshold_percent:
        years_left, date_at = 0.0, last.day
    elif recent_rate > 0 and (current_soh - threshold_percent) / recent_rate <= MAX_FORECAST_YEARS:
        years_left = (current_soh - threshold_percent) / recent_rate
        date_at = last.day + timedelta(days=round(years_left * DAYS_PER_YEAR))
        total_years = ages[-1]
        km_per_year = (last.odometer_km - first.odometer_km) / total_years if total_years else 0
        if km_per_year > 0:                 # only if the car has actually been driven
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
