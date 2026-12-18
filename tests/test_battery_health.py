"""
Automatic tests for battery_health.py.

Run all tests from the project folder with:
    py -m unittest

Each method whose name starts with "test_" is one check. `unittest` (built
into Python) runs them all and reports which passed or failed.
"""

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from battery_health import (
    BatteryDataError,
    Reading,
    analyze,
    health_rating,
    load_readings,
    state_of_health,
)


def steady_fade(years: int, percent_per_year: float, rated: float = 60.0) -> list[Reading]:
    """Build fake monthly readings for a battery that loses a fixed % per year."""
    start = date(2020, 1, 1)
    readings = []
    for month in range(years * 12 + 1):
        age_years = month / 12
        soh = 100 - percent_per_year * age_years
        readings.append(Reading(
            day=start + timedelta(days=round(age_years * 365.25)),
            odometer_km=month * 1000,                       # 12,000 km per year
            capacity_kwh=rated * soh / 100,
        ))
    return readings


class StateOfHealthTests(unittest.TestCase):
    def test_new_battery_is_100_percent(self):
        self.assertEqual(state_of_health(60, 60), 100)

    def test_half_capacity_is_50_percent(self):
        self.assertAlmostEqual(state_of_health(30, 60), 50)


class AnalyzeTests(unittest.TestCase):
    def test_steady_fade_is_measured_correctly(self):
        report = analyze(steady_fade(years=4, percent_per_year=2.5), rated_capacity_kwh=60)
        self.assertAlmostEqual(report.loss_per_year, 2.5, places=1)
        self.assertAlmostEqual(report.recent_loss_per_year, 2.5, places=1)
        self.assertAlmostEqual(report.current_soh, 90.0, places=0)

    def test_prediction_reaches_threshold(self):
        # 90 % now, losing 2.5 %/year -> 80 % in about 4 more years
        report = analyze(steady_fade(years=4, percent_per_year=2.5), rated_capacity_kwh=60)
        self.assertAlmostEqual(report.years_to_threshold, 4.0, delta=0.2)
        self.assertEqual(report.date_at_threshold.year, 2028)
        # 12,000 km/year x 8 years in total = about 96,000 km
        self.assertAlmostEqual(report.km_at_threshold, 96_000, delta=3_000)

    def test_rated_capacity_defaults_to_first_reading(self):
        report = analyze(steady_fade(years=2, percent_per_year=2, rated=75))
        self.assertAlmostEqual(report.rated_capacity_kwh, 75)

    def test_no_wear_gives_no_prediction(self):
        readings = steady_fade(years=2, percent_per_year=0)
        report = analyze(readings, rated_capacity_kwh=60)
        self.assertIsNone(report.years_to_threshold)

    def test_already_below_threshold(self):
        readings = steady_fade(years=10, percent_per_year=2.5)    # ends at 75 %
        report = analyze(readings, rated_capacity_kwh=60)
        self.assertEqual(report.years_to_threshold, 0)

    def test_needs_two_readings(self):
        with self.assertRaises(BatteryDataError):
            analyze(steady_fade(years=0, percent_per_year=1))


class RatingTests(unittest.TestCase):
    def test_labels(self):
        self.assertTrue(health_rating(97, 80).startswith("Excellent"))
        self.assertTrue(health_rating(92, 80).startswith("Good"))
        self.assertTrue(health_rating(86, 80).startswith("Fair"))
        self.assertTrue(health_rating(81, 80).startswith("Worn"))
        self.assertTrue(health_rating(75, 80).startswith("End of life"))


class LoadReadingsTests(unittest.TestCase):
    def write_csv(self, text: str) -> Path:
        """Save `text` into a temporary file and return its path."""
        folder = Path(tempfile.mkdtemp())
        path = folder / "log.csv"
        path.write_text(text, encoding="utf-8")
        return path

    def test_reads_and_sorts_by_date(self):
        path = self.write_csv(
            "date,odometer_km,capacity_kwh\n"
            "2024-06-01,5000,58.5\n"
            "2024-01-01,0,60\n"
            "\n"                                   # blank line is ignored
        )
        readings = load_readings(path)
        self.assertEqual(len(readings), 2)
        self.assertEqual(readings[0].day, date(2024, 1, 1))

    def test_missing_column_is_reported(self):
        path = self.write_csv("date,capacity_kwh\n2024-01-01,60\n")
        with self.assertRaisesRegex(BatteryDataError, "odometer_km"):
            load_readings(path)

    def test_bad_value_reports_line_number(self):
        path = self.write_csv("date,odometer_km,capacity_kwh\n2024-01-01,0,sixty\n")
        with self.assertRaisesRegex(BatteryDataError, "Line 2"):
            load_readings(path)

    def test_missing_file(self):
        with self.assertRaises(BatteryDataError):
            load_readings("does_not_exist.csv")


if __name__ == "__main__":
    unittest.main()
