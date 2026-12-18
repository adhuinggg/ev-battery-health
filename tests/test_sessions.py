"""Tests for estimating capacity from charging sessions (data.py)."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from evbattery.data import (
    BatteryDataError,
    ChargeSession,
    file_kind,
    load_readings,
    session_capacity,
    sessions_to_readings,
)

HEADER = "date,odometer_km,energy_kwh,soc_start,soc_end\n"


def write(text: str) -> Path:
    path = Path(tempfile.mkdtemp()) / "sessions.csv"
    path.write_text(text, encoding="utf-8")
    return path


def session(day, start, end, energy, km=0):
    return ChargeSession(day, km, energy, start, end)


class SessionCapacityTests(unittest.TestCase):
    def test_worked_example(self):
        # 30 kWh x 0.9 = 27 kWh into the battery, filling 45 %  ->  60 kWh
        self.assertAlmostEqual(session_capacity(session(date(2024, 1, 1), 20, 65, 30), 0.9), 60)

    def test_perfect_charger(self):
        self.assertAlmostEqual(session_capacity(session(date(2024, 1, 1), 0, 100, 75), 1.0), 75)


class SessionsToReadingsTests(unittest.TestCase):
    def test_small_top_ups_are_ignored(self):
        sessions = [
            session(date(2024, 1, 5), 20, 80, 40),     # 40*0.9/0.6 = 60 kWh
            session(date(2024, 1, 9), 70, 80, 10),     # top-up: would say 90 kWh
        ]
        readings = sessions_to_readings(sessions, 0.9)
        self.assertEqual(len(readings), 1)
        self.assertAlmostEqual(readings[0].capacity_kwh, 60)

    def test_one_reading_per_month_using_the_median(self):
        sessions = [
            session(date(2024, 1, 3), 20, 80, 40, km=100),    # 60
            session(date(2024, 1, 10), 20, 80, 41, km=300),   # 61.5
            session(date(2024, 1, 20), 20, 80, 30, km=500),   # 45 - an odd one
            session(date(2024, 2, 2), 10, 90, 52, km=900),    # 58.5
        ]
        readings = sessions_to_readings(sessions, 0.9)
        self.assertEqual([r.day for r in readings], [date(2024, 1, 20), date(2024, 2, 2)])
        self.assertAlmostEqual(readings[0].capacity_kwh, 60)     # the median ignores the 45
        self.assertEqual(readings[0].odometer_km, 500)

    def test_only_top_ups_is_an_error(self):
        with self.assertRaisesRegex(BatteryDataError, "30 %"):
            sessions_to_readings([session(date(2024, 1, 1), 70, 80, 10)])

    def test_bad_efficiency(self):
        for bad in (0, -0.5, 1.2):
            with self.assertRaises(BatteryDataError):
                sessions_to_readings([session(date(2024, 1, 1), 20, 80, 40)], bad)


class LoadingTests(unittest.TestCase):
    def test_file_kind_is_detected(self):
        self.assertEqual(file_kind(write(HEADER)), "sessions")
        self.assertEqual(file_kind(write("date,odometer_km,capacity_kwh\n")), "capacity")

    def test_load_readings_handles_sessions(self):
        path = write(HEADER + "2024-01-05,100,40,20,80\n2024-02-05,900,39.5,20,80\n")
        readings = load_readings(path, charger_efficiency=0.9)
        self.assertEqual(len(readings), 2)
        self.assertAlmostEqual(readings[0].capacity_kwh, 60)

    def test_soc_must_go_up(self):
        path = write(HEADER + "2024-01-05,100,40,80,20\n")
        with self.assertRaisesRegex(BatteryDataError, "Line 2"):
            load_readings(path)

    def test_soc_must_be_a_percentage(self):
        path = write(HEADER + "2024-01-05,100,40,20,120\n")
        with self.assertRaisesRegex(BatteryDataError, "Line 2"):
            load_readings(path)

    def test_sample_file_gives_sensible_health(self):
        sample = Path(__file__).resolve().parent.parent / "data" / "sample_charging_sessions.csv"
        readings = load_readings(sample)
        self.assertGreaterEqual(len(readings), 20)
        for r in readings:                      # every month within 3 kWh of the true range
            self.assertTrue(54 < r.capacity_kwh < 61, r)


if __name__ == "__main__":
    unittest.main()
