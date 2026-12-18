# EV Battery Health Tracker

A small Python tool that reads your electric vehicle's battery history and
tells you **how much the battery has worn out** and **roughly when it will
reach the "worn out" level** (80 % health by default).

It needs only Python 3.10 or newer. No extra libraries to install.

## What it tells you

```
====================================================
  EV BATTERY HEALTH REPORT
====================================================
  Data period      : 2023-12-01 to 2026-12-01 (37 readings)
  Capacity new     : 60.0 kWh
  Capacity now     : 55.7 kWh

  STATE OF HEALTH  : 92.8 %
  Rating           : Good - normal ageing
  Worn so far      : 7.2 % of original capacity

  Wear rate
    average        : 2.08 % per year
    last 12 months : 2.00 % per year
    by distance    : 1.39 % per 10,000 km

  Outlook (worn-out line = 80 % health)
    About 6.4 more years (around April 2033)
    at roughly 140,904 km on the odometer
====================================================
```

With `--plot` it also saves a chart (`output/battery_health.svg`) you can open
in any web browser.

## Quick start (Windows)

Open a terminal in this folder and run:

```powershell
py -m evbattery data/sample_battery_log.csv --rated 60 --plot
```

On Mac or Linux, type `python3` instead of `py`.

## Using your own car's data

Make a CSV file (you can save one from Excel: *File → Save As → CSV*) with
these three columns:

| column         | meaning                                          | example      |
|----------------|--------------------------------------------------|--------------|
| `date`         | day of the measurement, written `YYYY-MM-DD`     | `2025-03-14` |
| `odometer_km`  | total kilometres on the car                      | `18250`      |
| `capacity_kwh` | usable battery capacity measured that day (kWh)  | `57.4`       |

Where to get the capacity: many EVs show it in a battery-health screen or
service report, and OBD-II apps (for example Car Scanner, LeafSpy, or
brand-specific apps) can read it. More readings over a longer time give a
better estimate; one per month is plenty.

Then run:

```powershell
py -m evbattery my_battery_log.csv --rated 75
```

### Options

| option            | what it does                                                     |
|-------------------|------------------------------------------------------------------|
| `--rated 75`      | capacity when new, in kWh. If left out, the first reading is used |
| `--threshold 70`  | change the "worn out" level (some warranties use 70 %)           |
| `--plot`          | also save a chart to `output/battery_health.svg`                 |
| `--help`          | list all options                                                 |

## How it works

1. **State of Health (SoH)** for each reading = capacity now ÷ capacity new × 100.
2. **Current health** is the median of the last 3 readings, so one odd
   measurement can't throw it off.
3. **Wear rate** comes from a best-fit straight line (linear regression)
   through the readings: over the whole history, over the last 12 months,
   and per 10,000 km.
4. **Prediction**: batteries usually wear fastest when new, so the *last
   12 months'* rate is used to estimate when health reaches the threshold.

The prediction is only an estimate. Heat, frequent fast charging and keeping
the battery at 100 % for long periods all speed up wear.

## Project files

| file                          | purpose                                              |
|-------------------------------|------------------------------------------------------|
| `evbattery/cli.py`            | the command you run; prints the report               |
| `evbattery/data.py`           | reads and checks the CSV file                        |
| `evbattery/analysis.py`       | the calculations (health, wear rate, prediction)     |
| `evbattery/chart.py`          | draws the chart as an SVG image                      |
| `evbattery/sample.py`         | creates the practice file in `data/`                 |
| `data/sample_battery_log.csv` | 3 years of made-up readings to try the tool          |
| `tests/`                      | automatic checks; run them with `py -m unittest`     |
| `pyproject.toml`              | package settings; `pip install .` adds `ev-battery`  |

## License

MIT - see [LICENSE](LICENSE).
