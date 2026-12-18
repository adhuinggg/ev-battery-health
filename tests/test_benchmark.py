"""A small, fast version of the accuracy benchmark, so it can't silently break."""

import statistics
import unittest

from evbattery.benchmark import run


class BenchmarkTests(unittest.TestCase):
    def test_curve_beats_straight_line_with_five_years_of_data(self):
        result = run(batteries=25, years_of_data=5, rounds=60)
        self.assertLess(statistics.median(result.curve_errors), statistics.median(result.line_errors))
        self.assertLess(statistics.median(result.curve_errors), 1.0)      # under a year off

    def test_range_is_roughly_calibrated(self):
        result = run(batteries=40, years_of_data=3, rounds=60)
        self.assertGreaterEqual(result.covered / result.count, 0.5)


if __name__ == "__main__":
    unittest.main()
