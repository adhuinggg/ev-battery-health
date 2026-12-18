"""
data.py - reading and checking the battery log file.

Everything that touches the input file lives here, so the maths in
analysis.py can assume it always receives clean, sorted, valid readings.
"""

from __future__ import annotations

import csv
import math
import statistics
from dataclasses import dataclass
from datetime import date
from pathlib import Path

REQUIRED_COLUMNS = {"date", "odometer_km", "capacity_kwh"}


class BatteryDataError(ValueError):
    """Raised when the input is missing columns, has bad values or bad settings."""


# A "dataclass" is a simple container that bundles related values together,
# like one row of a spreadsheet with named columns. frozen=True means a
# Reading can't be changed after it is created, which prevents accidents.
@dataclass(frozen=True)
class Reading:
    """One measurement from the battery log."""
    day: date
    odometer_km: float
    capacity_kwh: float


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


def parse_date(text: str | None, line_number: int) -> date:
    """Turn 'YYYY-MM-DD' text into a date, with a helpful message if it isn't."""
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        raise BatteryDataError(
            f"Line {line_number}: date must look like 2025-03-14, got {text!r}") from None


def read_table(path: str | Path, required: set[str]) -> list[tuple[int, dict[str, str]]]:
    """Read a CSV into (line_number, row) pairs, checking the required columns exist.

    Header names are compared without spaces or capitals, so " Date" works too.
    Blank lines are skipped.
    """
    path = Path(path)
    if not path.is_file():
        raise BatteryDataError(f"File not found: {path}")

    lines = read_text(path).splitlines()
    if not lines:
        raise BatteryDataError(f"{path} is empty")
    reader = csv.reader(lines, delimiter=detect_delimiter(lines[0]))

    header = [name.strip().lower() for name in next(reader)]
    missing = required - set(header)
    if missing:
        raise BatteryDataError(
            f"{path} is missing column(s): {', '.join(sorted(missing))}. "
            f"Expected: {', '.join(sorted(required))}"
        )

    rows = []
    # enumerate(..., start=2): line 1 is the header, so data starts on line 2
    for line_number, cells in enumerate(reader, start=2):
        if any(cell.strip() for cell in cells):
            rows.append((line_number, dict(zip(header, cells, strict=False))))
    return rows


def check_odometer_order(readings: list[Reading]) -> None:
    """An odometer only ever counts up, so a drop means a typo in the file."""
    for earlier, later in zip(readings, readings[1:], strict=False):
        if later.odometer_km < earlier.odometer_km:
            raise BatteryDataError(
                f"Odometer goes backwards: {earlier.odometer_km:,.0f} km on {earlier.day} "
                f"but {later.odometer_km:,.0f} km on {later.day}. Please check the file."
            )


def load_readings(path: str | Path, charger_efficiency: float = 0.90) -> list[Reading]:
    """Read a battery log CSV and return Readings sorted by date.

    Two kinds of file are understood, recognised by their column names:
      * capacity log:     date, odometer_km, capacity_kwh
      * charging history: date, odometer_km, energy_kwh, soc_start, soc_end
        (capacity is then estimated from the sessions - see sessions_to_readings)
    Any problem is reported with the line number so it is easy to fix.
    """
    if file_kind(path) == "sessions":
        return sessions_to_readings(load_sessions(path), charger_efficiency)
    return load_capacity_log(path)


def file_kind(path: str | Path) -> str:
    """Look at the header line and say which kind of log this is."""
    path = Path(path)
    if not path.is_file():
        raise BatteryDataError(f"File not found: {path}")
    first_line = (read_text(path).splitlines() or [""])[0]
    names = {n.strip().lower() for n in first_line.split(detect_delimiter(first_line))}
    if "capacity_kwh" not in names and SESSION_COLUMNS <= names:
        return "sessions"
    return "capacity"


def load_capacity_log(path: str | Path) -> list[Reading]:
    """Read a log with measured capacities: date, odometer_km, capacity_kwh."""
    readings: list[Reading] = []
    for line_number, row in read_table(path, REQUIRED_COLUMNS):
        day = parse_date(row.get("date"), line_number)
        odometer = parse_number(row.get("odometer_km"), "odometer_km", line_number)
        capacity = parse_number(row.get("capacity_kwh"), "capacity_kwh", line_number)
        if odometer < 0:
            raise BatteryDataError(f"Line {line_number}: odometer_km cannot be negative")
        if capacity <= 0:
            raise BatteryDataError(f"Line {line_number}: capacity_kwh must be above zero")
        readings.append(Reading(day, odometer, capacity))

    readings.sort(key=lambda r: r.day)                       # oldest first
    check_odometer_order(readings)
    return readings


# ---------------------------------------------------------------------------
# Charging-session logs
# ---------------------------------------------------------------------------

SESSION_COLUMNS = {"date", "odometer_km", "energy_kwh", "soc_start", "soc_end"}
MIN_SOC_WINDOW = 30      # ignore top-ups smaller than this many % points


@dataclass(frozen=True)
class ChargeSession:
    """One charging session: how much energy went in, and the battery % before/after."""
    day: date
    odometer_km: float
    energy_kwh: float
    soc_start: float
    soc_end: float


def load_sessions(path: str | Path) -> list[ChargeSession]:
    """Read a charging history: date, odometer_km, energy_kwh, soc_start, soc_end."""
    sessions: list[ChargeSession] = []
    for line_number, row in read_table(path, SESSION_COLUMNS):
        day = parse_date(row.get("date"), line_number)
        values = {name: parse_number(row.get(name), name, line_number)
                  for name in ("odometer_km", "energy_kwh", "soc_start", "soc_end")}
        if values["odometer_km"] < 0:
            raise BatteryDataError(f"Line {line_number}: odometer_km cannot be negative")
        if values["energy_kwh"] <= 0:
            raise BatteryDataError(f"Line {line_number}: energy_kwh must be above zero")
        if not 0 <= values["soc_start"] < values["soc_end"] <= 100:
            raise BatteryDataError(
                f"Line {line_number}: need 0 <= soc_start < soc_end <= 100, "
                f"got {values['soc_start']} -> {values['soc_end']}")
        sessions.append(ChargeSession(day, **values))
    sessions.sort(key=lambda s: s.day)
    return sessions


def session_capacity(session: ChargeSession, charger_efficiency: float) -> float:
    """Estimate full-battery capacity from one session.

    Example: 30 kWh from the wall, 90 % of it reaches the battery = 27 kWh,
    which filled 45 % of the battery  ->  27 / 0.45 = 60 kWh in total.
    """
    window = (session.soc_end - session.soc_start) / 100
    return session.energy_kwh * charger_efficiency / window


def sessions_to_readings(sessions: list[ChargeSession], charger_efficiency: float = 0.90,
                         min_soc_window: float = MIN_SOC_WINDOW) -> list[Reading]:
    """Turn many noisy charging sessions into one solid reading per month.

    1. Skip small top-ups: the battery % on screen is rounded, so a 10 % top-up
       can be off by 10 % - far too shaky. Big charges are much more reliable.
    2. Estimate capacity for each remaining session.
    3. Take the median per calendar month, which shrugs off odd sessions.
    """
    if not 0 < charger_efficiency <= 1:
        raise BatteryDataError(f"Charger efficiency must be between 0 and 1, got {charger_efficiency}")
    by_month: dict[tuple[int, int], list[ChargeSession]] = {}
    for s in sessions:
        if s.soc_end - s.soc_start >= min_soc_window:
            by_month.setdefault((s.day.year, s.day.month), []).append(s)
    if not by_month:
        raise BatteryDataError(
            f"No charging session filled at least {min_soc_window:.0f} % of the battery, "
            "so capacity can't be estimated reliably.")

    readings = []
    for month in sorted(by_month):
        group = by_month[month]
        capacity = statistics.median(session_capacity(s, charger_efficiency) for s in group)
        readings.append(Reading(group[-1].day, max(s.odometer_km for s in group), capacity))
    check_odometer_order(readings)
    return readings
