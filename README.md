# EV Battery Health Tracker

[![CI](https://github.com/adhuinggg/ev-battery-health/actions/workflows/ci.yml/badge.svg)](https://github.com/adhuinggg/ev-battery-health/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A command-line tool that reads an electric vehicle's battery history and answers
two questions: **how worn out is the battery now**, and **when will it reach end
of life** (80 % health by default) - with an honest range, not just a single date.

It works from either measured capacity readings *or* ordinary charging-session
logs, and uses only the Python standard library.

![Example chart: measured health, fitted ageing curve and forecast range](docs/example_chart.svg)

## Highlights

- **Physics-informed forecast** - fits the `a·√t + b·t` capacity-fade curve that
  lithium-ion cells follow, instead of a straight line. On 150 simulated
  batteries with 5 years of data it cuts the median forecast error from
  **2.0 years to 0.4 years** ([benchmark](#how-accurate-is-it)).
- **Calibrated uncertainty** - a residual bootstrap gives a 10-90 % date range
  that contains the true answer 75-81 % of the time.
- **Works with data owners actually have** - estimates capacity from
  charging sessions (energy added + battery % before/after).
- **Robust to messy data** - flags glitchy readings with an iterative
  median-based outlier test; reads Excel CSVs (UTF-8 or Windows encoding,
  comma/semicolon/tab); rejects impossible values with line-numbered errors.
- **Zero dependencies, well tested** - 68 unit and end-to-end tests, run by
  CI on Windows, macOS and Linux with Python 3.10-3.13.

## Quick start

```bash
git clone https://github.com/adhuinggg/ev-battery-health.git
cd ev-battery-health
python -m pip install .          # installs the `ev-battery` command

ev-battery data/sample_battery_log.csv --rated 60 --plot
```

No install needed to just try it: `python -m evbattery data/sample_battery_log.csv --rated 60`
(on Windows, `py` instead of `python`).

### Example report

```
  STATE OF HEALTH  : 92.8 %
  Rating           : Good - normal ageing
  Worn so far      : 7.2 % of original capacity

  Wear rate
    average        : 2.07 % per year
    last 12 months : 2.00 % per year
    by distance    : 1.38 % per 10,000 km

  Set aside 1 unusual reading(s) - please double-check:
    2025-01-30: 55.11 kWh (91.8 %)

  Ageing curve fitted to your readings
    health = 99.7 - 2.47*sqrt(years) - 0.90*years
    typical miss: +/- 0.32 % points

  Outlook (worn-out line = 80 % health)
    About 9.3 more years (around March 2036)
    likely between Nov 2034 and Mar 2038
    at roughly 184,993 km on the odometer
```

Add `--json` for machine-readable output.

## Your own data

Two CSV layouts are recognised automatically from the header row.

**1. Measured capacity** - from the car's battery-health screen, a service
report, or an OBD-II app:

| column         | meaning                                      | example      |
|----------------|----------------------------------------------|--------------|
| `date`         | `YYYY-MM-DD`                                 | `2025-03-14` |
| `odometer_km`  | total distance on the car                    | `18250`      |
| `capacity_kwh` | usable capacity measured that day            | `57.4`       |

**2. Charging sessions** - from a wallbox, charging network or car app:

| column         | meaning                                      | example      |
|----------------|----------------------------------------------|--------------|
| `date`         | `YYYY-MM-DD`                                 | `2025-03-14` |
| `odometer_km`  | total distance on the car                    | `18250`      |
| `energy_kwh`   | energy delivered by the charger              | `30.5`       |
| `soc_start`    | battery % when charging started              | `22`         |
| `soc_end`      | battery % when charging stopped              | `78`         |

Capacity per session = `energy × charger efficiency ÷ (soc_end − soc_start)`.
Top-ups under 30 % are ignored and each month is reduced to its median.

### Options

| option                      | meaning                                                     |
|-----------------------------|-------------------------------------------------------------|
| `--rated 75`                | capacity when new, kWh (default: first reading)             |
| `--threshold 70`            | end-of-life level in % (default 80; some warranties use 70) |
| `--charger-efficiency 0.93` | for session logs (default 0.90 for AC charging)             |
| `--plot [FILE]`             | save an SVG chart (default `output/battery_health.svg`)     |
| `--json`                    | print JSON instead of the text report                       |
| `--version`, `--help`       |                                                             |

## How it works

1. **State of Health** for each reading: `capacity ÷ rated capacity × 100`.
2. **Outliers**: fit the curve, score each reading by a modified z-score
   (median absolute deviation), drop the worst if it scores above 3.5, refit,
   repeat. At most 20 % of readings can be set aside.
3. **Ageing curve**: least-squares fit of `health = c − a·√t − b·t` with
   `a, b ≥ 0` (batteries don't heal). The √t term models SEI-layer growth
   (fast early fade); the linear term models steady cycling wear.
4. **Forecast**: the crossing with the threshold has a closed-form solution
   (a quadratic in √t). A 400-round residual bootstrap gives the 10-90 % range.

Full details and the reasoning behind each choice:
[docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## How accurate is it?

`python -m evbattery.benchmark` simulates 150 batteries per case with random
wear rates and noise, forecasts the age at 80 % health, and compares with the
known true answer:

| data available | straight-line method | ageing curve (this tool) | range contains truth |
|----------------|----------------------|--------------------------|----------------------|
| 2 years        | 2.8 years off        | **2.3 years off**        | 81 %                 |
| 3 years        | 1.8 years off        | **1.2 years off**        | 75 %                 |
| 5 years        | 2.0 years off        | **0.4 years off**        | 79 %                 |

(Median absolute error.) A straight line doesn't improve with more data
because it is the wrong shape; the curve does. The simulated batteries follow
the same curve family the model assumes, so this measures the fitting and
forecasting method, not how well real cells match the curve.

## Project layout

```
evbattery/
  cli.py        command-line interface, text and JSON output
  data.py       CSV reading, validation, charging-session estimates
  analysis.py   State of Health, wear rates, ties the pieces together
  model.py      ageing-curve fit, outlier test, bootstrap range
  chart.py      dependency-free SVG chart
  sample.py     generates the sample data in data/
  benchmark.py  accuracy benchmark on simulated batteries
tests/          68 unit and end-to-end tests
docs/           methodology and example chart
```

## Development

```bash
python -m unittest          # run all tests
python -m pip install ruff
ruff check .                # style and common-mistake checks
python -m evbattery.sample  # regenerate the sample data
```

## Limitations

- The forecast assumes driving, charging and climate stay similar.
  Heat, frequent DC fast charging and long periods at 100 % speed up wear.
- Capacity readings from cars and OBD apps are themselves estimates by the
  car's battery management system; more readings over a longer time help.
- The curve describes gradual ageing, not sudden faults (e.g. a failed cell module).

## License

MIT - see [LICENSE](LICENSE).
