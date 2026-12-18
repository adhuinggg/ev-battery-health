"""
sample.py - creates a practice battery log so you can try the tool.

Run it with:
    py -m evbattery.sample

It writes data/sample_battery_log.csv. A CSV ("comma-separated values") file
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


def main() -> None:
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


# This line means: only run main() when the file is run directly,
# not when another file imports it.
if __name__ == "__main__":
    main()
