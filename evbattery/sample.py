"""
sample.py - creates a practice battery log so you can try the tool.

Run it with:
    py -m evbattery.sample

It writes two files:
    data/sample_battery_log.csv       - measured capacity once a month
    data/sample_charging_sessions.csv - everyday charging sessions A CSV ("comma-separated values") file
is just a text table: the first line holds the column names and every other
line is one row. You can open it in Excel or Notepad.

The numbers are made up, but they follow how real lithium-ion EV batteries
age: they lose capacity quickly in the first year, then more slowly.
"""

import csv                      # built-in library for reading/writing CSV files
import math                     # built-in maths functions (we use square root)
import random                   # built-in random-number generator
from datetime import date, timedelta
from pathlib import Path        # a handy way to work with file/folder paths

# --- Settings you can play with -------------------------------------------
RATED_CAPACITY_KWH = 60.0   # how much energy the battery held when new
MONTHS = 36                 # how many monthly readings to create (3 years)
KM_PER_MONTH = 1_250        # typical driving distance per month
START_DATE = date(2023, 12, 1)
OUTPUT_FILE = Path("data") / "sample_battery_log.csv"
# One deliberately bad reading, as happens in real logs (a battery measured on a
# freezing morning looks smaller than it is). The tool should spot and set it aside.
GLITCH_MONTH = 14
SESSIONS_FILE = Path("data") / "sample_charging_sessions.csv"
# ---------------------------------------------------------------------------


def simulated_capacity(days_old: int, rng: random.Random) -> float:
    """Return a believable capacity (kWh) for a battery that is `days_old` days old.

    Real batteries fade roughly with the *square root* of time at first
    (fast early loss that slows down), plus a slow steady part. We add a
    little random noise because real measurements always wobble a bit.
    """
    years = days_old / 365
    percent_lost = 2.6 * math.sqrt(years) + 0.9 * years
    noise = rng.uniform(-0.6, 0.6)                 # +/- 0.6 % measurement wobble
    health_percent = 100 - percent_lost + noise
    return round(RATED_CAPACITY_KWH * health_percent / 100, 2)


def true_capacity(days_old: int) -> float:
    """The battery's real capacity (kWh) with no measurement noise."""
    years = days_old / 365
    return RATED_CAPACITY_KWH * (100 - 2.6 * math.sqrt(years) - 0.9 * years) / 100


def write_capacity_log() -> None:
    """One measured capacity per month (like a battery-health screen or OBD app)."""
    # A fixed "seed" makes the random numbers the same every run,
    # so everyone who runs this gets an identical file.
    rng = random.Random(42)

    OUTPUT_FILE.parent.mkdir(exist_ok=True)        # create the data/ folder if needed

    with OUTPUT_FILE.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "odometer_km", "capacity_kwh"])   # header row

        for month in range(MONTHS + 1):
            reading_date = START_DATE + timedelta(days=round(month * 30.44))
            days_old = (reading_date - START_DATE).days
            odometer = month * KM_PER_MONTH + rng.randint(-150, 150) if month else 0
            capacity = RATED_CAPACITY_KWH if month == 0 else simulated_capacity(days_old, rng)
            if month == GLITCH_MONTH:
                capacity = round(capacity * 0.95, 2)    # a cold-morning reading 5 % too low
            writer.writerow([reading_date.isoformat(), max(odometer, 0), capacity])

    print(f"Wrote {MONTHS + 1} readings to {OUTPUT_FILE}")


def write_charging_sessions() -> None:
    """Two years of everyday charging, as a wallbox or charging app would record it.

    The screen shows battery % rounded to whole numbers and some energy is
    lost as heat, so each session alone is a rough guide - just like real life.
    """
    rng = random.Random(2024)
    day, odometer, rows = START_DATE, 0.0, []
    while day < START_DATE + timedelta(days=730):
        gap = rng.randint(2, 6)                         # days since the last charge
        day += timedelta(days=gap)
        odometer += gap * rng.uniform(25, 60)
        start = rng.uniform(8, 65)
        end = 100.0 if rng.random() < 0.3 else rng.uniform(max(start + 5, 75), 92)
        if rng.random() < 0.2:                          # a quick top-up
            end = min(start + rng.uniform(5, 20), 100.0)
        efficiency = rng.uniform(0.88, 0.92)            # varies with weather and charge speed
        energy = true_capacity((day - START_DATE).days) * (end - start) / 100 / efficiency
        rows.append([day.isoformat(), round(odometer), round(energy, 1), round(start), round(end)])

    with SESSIONS_FILE.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "odometer_km", "energy_kwh", "soc_start", "soc_end"])
        writer.writerows(rows)
    print(f"Wrote {len(rows)} charging sessions to {SESSIONS_FILE}")


def main() -> None:
    write_capacity_log()
    write_charging_sessions()


# This line means: only run main() when the file is run directly,
# not when another file imports it.
if __name__ == "__main__":
    main()
