"""Tests for model.py - the fitted ageing curve and its forecast range."""

import math
import random
import unittest

from evbattery.model import (
    DegradationModel,
    find_outliers,
    fit_degradation,
    forecast_range,
    solve_linear,
)


def curve(c, a, b, ages, noise=0.0, seed=1):
    """Make health values from a known curve, optionally with random noise."""
    rng = random.Random(seed)
    return [c - a * math.sqrt(t) - b * t + rng.gauss(0, noise) for t in ages]


MONTHLY_4_YEARS = [m / 12 for m in range(49)]


class SolveLinearTests(unittest.TestCase):
    def test_solves_simultaneous_equations(self):
        # 2x + y = 5 and x - y = 1  ->  x = 2, y = 1
        x, y = solve_linear([[2, 1], [1, -1]], [5, 1])
        self.assertAlmostEqual(x, 2)
        self.assertAlmostEqual(y, 1)

    def test_needs_row_swap(self):
        # The first equation has 0 in front of x, so rows must be swapped.
        x, y = solve_linear([[0, 1], [1, 0]], [3, 4])
        self.assertAlmostEqual(x, 4)
        self.assertAlmostEqual(y, 3)

    def test_no_single_answer_returns_none(self):
        self.assertIsNone(solve_linear([[1, 2], [2, 4]], [3, 6]))


class FitTests(unittest.TestCase):
    def test_recovers_exact_curve(self):
        model = fit_degradation(MONTHLY_4_YEARS, curve(100, 2.5, 1.0, MONTHLY_4_YEARS))
        self.assertAlmostEqual(model.c, 100, places=6)
        self.assertAlmostEqual(model.a, 2.5, places=6)
        self.assertAlmostEqual(model.b, 1.0, places=6)
        self.assertAlmostEqual(model.rmse, 0, places=6)

    def test_straight_line_data(self):
        model = fit_degradation(MONTHLY_4_YEARS, curve(100, 0, 2.0, MONTHLY_4_YEARS))
        self.assertAlmostEqual(model.b, 2.0, places=6)
        self.assertAlmostEqual(model.a, 0.0, places=6)

    def test_never_fits_a_healing_battery(self):
        # Health going UP over time must not produce negative wear terms.
        model = fit_degradation(MONTHLY_4_YEARS, curve(90, 0, -1.0, MONTHLY_4_YEARS))
        self.assertGreaterEqual(model.a, 0)
        self.assertGreaterEqual(model.b, 0)
        self.assertIsNone(model.years_until(80))

    def test_noisy_data_is_close(self):
        ages = [m / 12 for m in range(61)]
        model = fit_degradation(ages, curve(100, 2.6, 0.9, ages, noise=0.4))
        self.assertAlmostEqual(model.years_until(80), DegradationModel(100, 2.6, 0.9, 0).years_until(80),
                               delta=1.5)


class OutlierTests(unittest.TestCase):
    def test_finds_the_glitch(self):
        soh = curve(100, 2.6, 0.9, MONTHLY_4_YEARS, noise=0.3)
        soh[20] -= 6                                   # one wild reading
        self.assertEqual(find_outliers(MONTHLY_4_YEARS, soh), [20])

    def test_clean_data_has_no_outliers(self):
        soh = curve(100, 2.6, 0.9, MONTHLY_4_YEARS, noise=0.3)
        self.assertEqual(find_outliers(MONTHLY_4_YEARS, soh), [])

    def test_perfect_data_has_no_outliers(self):
        soh = curve(100, 2.6, 0.9, MONTHLY_4_YEARS)
        self.assertEqual(find_outliers(MONTHLY_4_YEARS, soh), [])


class YearsUntilTests(unittest.TestCase):
    def test_linear_only(self):
        self.assertAlmostEqual(DegradationModel(100, 0, 2, 0).years_until(80), 10)

    def test_sqrt_only(self):
        # 100 - 5*sqrt(t) = 80  ->  sqrt(t) = 4  ->  t = 16
        self.assertAlmostEqual(DegradationModel(100, 5, 0, 0).years_until(80), 16)

    def test_both_terms(self):
        model = DegradationModel(100, 2, 1, 0)
        t = model.years_until(80)
        self.assertAlmostEqual(model.health_at(t), 80, places=9)

    def test_already_below(self):
        self.assertEqual(DegradationModel(79, 1, 1, 0).years_until(80), 0)


class ForecastRangeTests(unittest.TestCase):
    def setUp(self):
        self.ages = [m / 12 for m in range(37)]
        self.soh = curve(100, 2.6, 0.9, self.ages, noise=0.5, seed=3)
        self.model = fit_degradation(self.ages, self.soh)

    def test_range_is_ordered_and_contains_estimate(self):
        early, late = forecast_range(self.ages, self.soh, self.model, 80)
        estimate = self.model.years_until(80)
        self.assertLessEqual(early, estimate)
        self.assertGreaterEqual(late, estimate)

    def test_same_answer_every_run(self):
        first = forecast_range(self.ages, self.soh, self.model, 80)
        second = forecast_range(self.ages, self.soh, self.model, 80)
        self.assertEqual(first, second)

    def test_perfect_data_gives_a_tight_range(self):
        soh = curve(100, 2.6, 0.9, self.ages)
        model = fit_degradation(self.ages, soh)
        early, late = forecast_range(self.ages, soh, model, 80)
        self.assertAlmostEqual(early, late, places=6)


if __name__ == "__main__":
    unittest.main()
