"""
cli.py - the command-line interface: reads your options, prints the report.

Examples (type these in a terminal, inside the project folder):
    py -m evbattery data/sample_battery_log.csv --rated 60
    py -m evbattery my_log.csv --rated 75 --threshold 70
    py -m evbattery my_log.csv --rated 60 --plot     (also saves a chart)
    py -m evbattery --help                           (shows all options)

After `pip install .` the same thing is available as the command `ev-battery`.
"""

import argparse
import dataclasses
import json
import sys
from datetime import date

from . import __version__
from .analysis import HealthReport, analyze
from .data import BatteryDataError, load_readings

DEFAULT_CHART = "output/battery_health.svg"


def parse_args(argv=None) -> argparse.Namespace:
    """Describe the options the program accepts, then read what the user typed."""
    parser = argparse.ArgumentParser(
        prog="ev-battery",
        description="Check how much an EV battery has worn out over time.",
    )
    parser.add_argument("csv_file",
                        help="battery log CSV: either date, odometer_km, capacity_kwh "
                             "or a charging history: date, odometer_km, energy_kwh, soc_start, soc_end")
    parser.add_argument("--rated", type=float, default=None,
                        help="battery capacity when new, in kWh (default: the first reading)")
    parser.add_argument("--threshold", type=float, default=80.0,
                        help="health %% that counts as worn out (default: 80)")
    parser.add_argument("--charger-efficiency", type=float, default=0.90,
                        help="for charging histories: share of energy that reaches the battery "
                             "(default: 0.90; DC fast charging is closer to 0.93)")
    parser.add_argument("--plot", nargs="?", const=DEFAULT_CHART, default=None, metavar="FILE",
                        help=f"also save a chart (SVG image); default file: {DEFAULT_CHART}")
    parser.add_argument("--json", action="store_true",
                        help="print the results as JSON (for other programs) instead of a report")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser.parse_args(argv)


def report_as_dict(report: HealthReport) -> dict:
    """The report as plain dictionaries and lists, ready to turn into JSON."""
    data = dataclasses.asdict(report)          # also converts the model and readings inside
    data["model"]["formula"] = report.model.describe()
    return tidy_numbers(data)


def tidy_numbers(value, places: int = 4):
    """Round every decimal number inside nested dicts/lists.

    Computers store decimals in binary, so 92.8 can come out as
    92.80000000000001. Rounding hides that noise.
    """
    if isinstance(value, float):
        return round(value, places)
    if isinstance(value, dict):
        return {key: tidy_numbers(item, places) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [tidy_numbers(item, places) for item in value]
    return value


def to_json(report: HealthReport) -> str:
    def convert(value):
        if isinstance(value, date):            # JSON has no date type: use "2025-03-14" text
            return value.isoformat()
        raise TypeError(f"can't convert {type(value).__name__} to JSON")
    return json.dumps(report_as_dict(report), indent=2, default=convert)


def format_report(report) -> str:
    """Turn the HealthReport numbers into friendly, readable text."""
    lines = [
        "",
        "=" * 52,
        "  EV BATTERY HEALTH REPORT",
        "=" * 52,
        f"  Data period      : {report.first_day} to {report.last_day} "
        f"({report.reading_count} readings)",
        f"  Capacity new     : {report.rated_capacity_kwh:.1f} kWh",
        f"  Capacity now     : {report.current_capacity_kwh:.1f} kWh",
        "",
        f"  STATE OF HEALTH  : {report.current_soh:.1f} %",
        f"  Rating           : {report.rating}",
        f"  Worn so far      : {report.total_loss_percent:.1f} % of original capacity",
        "",
        "  Wear rate",
        f"    average        : {report.loss_per_year:.2f} % per year",
        f"    last 12 months : {report.recent_loss_per_year:.2f} % per year",
    ]
    if report.loss_per_10k_km is not None:
        lines.append(f"    by distance    : {report.loss_per_10k_km:.2f} % per 10,000 km")

    if report.outliers:
        lines += ["", f"  Set aside {len(report.outliers)} unusual reading(s) - please double-check:"]
        for r in report.outliers:
            soh = r.capacity_kwh / report.rated_capacity_kwh * 100
            lines.append(f"    {r.day}: {r.capacity_kwh:.2f} kWh ({soh:.1f} %)")

    lines += [
        "",
        "  Ageing curve fitted to your readings",
        f"    {report.model.describe()}",
        f"    typical miss: +/- {report.model.rmse:.2f} % points",
    ]

    lines += ["", f"  Outlook (worn-out line = {report.threshold_percent:.0f} % health)"]
    if report.years_to_threshold == 0:
        lines.append("    The battery is already at or below this level.")
    elif report.years_to_threshold is None:
        lines.append("    Wear is too slow to predict a date (none measured, or over 100 years away).")
    else:
        lines.append(f"    About {report.years_to_threshold:.1f} more years "
                     f"(around {report.date_at_threshold:%B %Y})")
        early, late = report.date_range
        if early and late:
            lines.append(f"    likely between {early:%b %Y} and {late:%b %Y}")
        elif early:
            lines.append(f"    not before about {early:%b %Y}")
        else:
            lines.append("    (add more readings - 6 or more - to see a likely range)")
        if report.km_at_threshold is not None:
            lines.append(f"    at roughly {report.km_at_threshold:,.0f} km on the odometer")
        lines.append("    (estimate assumes your driving and charging habits stay the same)")
    lines.append("=" * 52)
    return "\n".join(lines)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        readings = load_readings(args.csv_file, charger_efficiency=args.charger_efficiency)
        report = analyze(readings, rated_capacity_kwh=args.rated, threshold_percent=args.threshold)
    except BatteryDataError as error:
        # Show a clear message instead of a scary Python error screen.
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(to_json(report) if args.json else format_report(report))

    if args.plot:
        from .chart import save_chart        # imported only when a chart is wanted
        path = save_chart(readings, report, args.plot)
        # With --json, messages go to "stderr" so the JSON output stays clean.
        print(f"\nChart saved to {path}  (open it in your web browser)",
              file=sys.stderr if args.json else sys.stdout)
    return 0      # 0 means "finished without errors" to the operating system


if __name__ == "__main__":
    sys.exit(main())
