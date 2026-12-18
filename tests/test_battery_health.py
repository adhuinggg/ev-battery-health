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

from evbattery.analysis import analyze, health_rating, state_of_health
from evbattery.data import BatteryDataError, Reading, load_readings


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

    def test_glitch_is_set_aside_and_reported(self):
        clean = steady_fade(years=4, percent_per_year=2.5)
        glitchy = list(clean)
        bad = glitchy[20]
        glitchy[20] = Reading(bad.day, bad.odometer_km, bad.capacity_kwh - 4)   # sudden fake drop
        report = analyze(glitchy, rated_capacity_kwh=60)
        self.assertEqual([r.day for r in report.outliers], [bad.day])
        self.assertEqual(report.reading_count, len(glitchy))
        expected = analyze(clean, rated_capacity_kwh=60).years_to_threshold
        self.assertAlmostEqual(report.years_to_threshold, expected, delta=0.05)

    def test_glitchy_first_reading_is_not_used_as_new_capacity(self):
        # Bug: with no --rated, a bad FIRST reading became "capacity when new",
        # so health came out above 100 %.
        readings = steady_fade(years=3, percent_per_year=2)
        readings[0] = Reading(readings[0].day, 0, 54.0)          # should be 60
        report = analyze(readings)
        self.assertEqual(len(report.outliers), 1)
        self.assertAlmostEqual(report.rated_capacity_kwh, 60, delta=0.2)
        self.assertLess(report.current_soh, 100)

    def test_two_readings_still_give_a_forecast(self):
        # Bug: the curve model needed 3+ readings, so 2 gave no forecast at all.
        report = analyze(steady_fade(years=1, percent_per_year=2.5)[::12], rated_capacity_kwh=60)
        self.assertEqual(report.reading_count, 2)
        self.assertAlmostEqual(report.years_to_threshold, 7.0, delta=0.1)

    def test_no_falsely_certain_range_from_few_readings(self):
        # Bug: with 3-5 readings the curve fits exactly, so the range collapsed
        # to a single date ("between Dec 2029 and Dec 2029").
        few = steady_fade(years=4, percent_per_year=2.5)[::12]          # 5 readings
        self.assertEqual(analyze(few, rated_capacity_kwh=60).date_range, (None, None))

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

    # --- Regression tests: each one recreates a bug that was found and fixed ---

    def test_nan_and_inf_are_rejected(self):
        for bad in ("nan", "inf", "-inf"):
            path = self.write_csv(f"date,odometer_km,capacity_kwh\n2024-01-01,0,{bad}\n")
            with self.assertRaisesRegex(BatteryDataError, "Line 2"):
                load_readings(path)

    def test_negative_odometer_is_rejected(self):
        path = self.write_csv("date,odometer_km,capacity_kwh\n2024-01-01,-5,60\n")
        with self.assertRaisesRegex(BatteryDataError, "negative"):
            load_readings(path)

    def test_odometer_going_backwards_is_rejected(self):
        path = self.write_csv("date,odometer_km,capacity_kwh\n"
                              "2024-01-01,9000,60\n2024-06-01,10,59\n")
        with self.assertRaisesRegex(BatteryDataError, "backwards"):
            load_readings(path)

    def test_windows_excel_encoding_is_read(self):
        folder = Path(tempfile.mkdtemp())
        path = folder / "log.csv"
        path.write_bytes("date,odometer_km,capacity_kwh,note\n2024-01-01,0,60,caf\xe9\n"
                         .encode("cp1252"))
        self.assertEqual(len(load_readings(path)), 1)

    def test_semicolon_and_tab_separated_files(self):
        for sep in (";", "\t"):
            text = f"date{sep}odometer_km{sep}capacity_kwh\n2024-01-01{sep}0{sep}60\n"
            self.assertEqual(len(load_readings(self.write_csv(text))), 1)

    def test_header_spaces_and_capitals_are_ignored(self):
        path = self.write_csv(" Date , Odometer_km , CAPACITY_KWH\n2024-01-01,0,60\n")
        self.assertEqual(len(load_readings(path)), 1)

    def test_empty_file(self):
        with self.assertRaisesRegex(BatteryDataError, "empty"):
            load_readings(self.write_csv(""))


class AnalyzeRegressionTests(unittest.TestCase):
    """Edge cases in analyze() that used to crash or give nonsense."""

    def readings(self, *rows):
        start = date(2020, 1, 1)
        return [Reading(start + timedelta(days=d), km, cap) for d, km, cap in rows]

    def test_extremely_slow_wear_does_not_crash(self):
        # Used to raise OverflowError: the predicted date was after year 9999.
        report = analyze(self.readings((0, 0, 60), (365, 1, 59.99999), (730, 2, 59.99998)), 60)
        self.assertIsNone(report.date_at_threshold)

    def test_zero_or_negative_rated_capacity_is_rejected(self):
        rows = self.readings((0, 0, 60), (365, 1000, 59))
        for bad in (0, -60):
            with self.assertRaises(BatteryDataError):
                analyze(rows, bad)

    def test_threshold_must_be_a_percentage(self):
        rows = self.readings((0, 0, 60), (365, 1000, 59))
        for bad in (0, 100, 150):
            with self.assertRaises(BatteryDataError):
                analyze(rows, 60, threshold_percent=bad)

    def test_parked_car_gets_no_km_prediction(self):
        report = analyze(self.readings((0, 500, 60), (365, 500, 59), (730, 500, 58)), 60)
        self.assertIsNone(report.km_at_threshold)
        self.assertIsNotNone(report.date_at_threshold)

    def test_noisy_recent_rise_falls_back_to_long_term_trend(self):
        rows = [(d * 30, d * 1000, 60 - 0.2 * d) for d in range(30)]
        rows += [(900, 30000, 55.0), (930, 31000, 55.6), (960, 32000, 56.2)]  # "healing"
        report = analyze(self.readings(*rows), 60)
        self.assertGreater(report.recent_loss_per_year, 0)
        self.assertIsNotNone(report.date_at_threshold)


if __name__ == "__main__":
    unittest.main()
