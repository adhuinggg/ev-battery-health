"""
data.py - reading and checking the battery log file.

Everything that touches the input file lives here, so the maths in
analysis.py can assume it always receives clean, sorted, valid readings.
"""

from __future__ import annotations

import csv
import math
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


def load_readings(path: str | Path) -> list[Reading]:
    """Read a CSV battery log and return a list of Readings sorted by date.

    The CSV must have the columns: date (YYYY-MM-DD), odometer_km, capacity_kwh.
    Any problem is reported with the line number so it is easy to fix.
    """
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
