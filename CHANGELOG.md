# Changelog

All notable changes to this project. Versions follow [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-19

### Added
- Forecast with a fitted `c − a·√t − b·t` ageing curve instead of a straight line.
- 10-90 % forecast range from a residual bootstrap.
- Iterative MAD-based outlier detection; set-aside readings are reported and
  marked on the chart.
- Capacity estimation from charging-session logs (`energy_kwh`, `soc_start`,
  `soc_end`), with `--charger-efficiency`.
- `--json` output, `--plot FILE`, `--version`.
- Accuracy benchmark (`python -m evbattery.benchmark`).
- Installable package with an `ev-battery` command (`pyproject.toml`).
- GitHub Actions CI on Windows, macOS and Linux, Python 3.10-3.13, plus ruff.
- Methodology documentation.

### Fixed
- `nan`/`inf` values, negative odometers and odometers that go backwards were accepted.
- Excel files saved in Windows-1252 encoding crashed with `UnicodeDecodeError`.
- Semicolon- and tab-separated CSVs were reported as missing columns.
- Very slow wear crashed with `OverflowError` (forecast date past year 9999).
- `--rated 0` was silently ignored; negative capacities gave negative health.
- A parked car got a nonsense "worn out at N km" forecast.
- Forecast vanished when noise made the last year look like improvement.
- Chart year labels overlapped on long forecasts.
- A glitchy first reading became "capacity when new" (health above 100 %).
- Two readings gave no forecast; three to five gave a falsely certain range.

## [0.1.0] - 2026-12-19

### Added
- First version: CSV capacity log, State of Health, linear wear rates,
  80 % forecast, SVG chart, sample data, unit tests.
