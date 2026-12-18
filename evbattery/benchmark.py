"""
benchmark.py - how accurate are the forecasts? Test them where the answer is known.

Run it with:
    py -m evbattery.benchmark

We simulate many batteries, each with its own hidden wear rates and noise.
Because we made them up, we know exactly when each one truly reaches 80 %.
We give the tool only the first few years of readings and compare:

  * "straight line" - the simple method: project the last 12 months' rate
  * "ageing curve"  - the fitted sqrt+linear model the tool now uses

and check how often the reported "likely range" really contains the truth
(it is meant to be an 80 % range, so ideally about 80 % of the time).
"""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass

from .analysis import loss_rate
from .model import DegradationModel, fit_degradation, forecast_range

THRESHOLD = 80.0


@dataclass
class Result:
    line_errors: list[float]      # |predicted - true| in years, straight-line method
    curve_errors: list[float]     # |predicted - true| in years, ageing-curve method
    covered: int                  # how often the truth fell inside the likely range
    count: int


def simulate(rng: random.Random, years_of_data: float) -> tuple[list[float], list[float], float]:
    """One made-up battery: monthly (ages, health %) readings and its true 80 % age."""
    truth = DegradationModel(100.0, rng.uniform(1.5, 3.5), rng.uniform(0.3, 1.4), 0.0)
    noise = rng.uniform(0.2, 0.7)
    ages = [m / 12 for m in range(int(years_of_data * 12) + 1)]
    soh = [truth.health_at(t) + rng.gauss(0, noise) for t in ages]
    true_age = truth.years_until(THRESHOLD)
    assert true_age is not None
    return ages, soh, true_age


def straight_line_forecast(ages: list[float], soh: list[float]) -> float | None:
    """The old method: last 12 months' rate, starting from the median of the last 3 readings."""
    recent = [(t, s) for t, s in zip(ages, soh, strict=True) if t >= ages[-1] - 1]
    rate = loss_rate([t for t, _ in recent], [s for _, s in recent])
    if not rate or rate <= 0:
        return None
    return ages[-1] + (statistics.median(soh[-3:]) - THRESHOLD) / rate


def run(batteries: int = 150, years_of_data: float = 3.0, seed: int = 1, rounds: int = 200) -> Result:
    rng = random.Random(seed)
    result = Result([], [], 0, batteries)
    for _ in range(batteries):
        ages, soh, true_age = simulate(rng, years_of_data)

        line = straight_line_forecast(ages, soh)
        result.line_errors.append(abs(line - true_age) if line is not None else math.inf)

        model = fit_degradation(ages, soh)
        curve = model.years_until(THRESHOLD)
        result.curve_errors.append(abs(curve - true_age) if curve is not None else math.inf)

        early, late = forecast_range(ages, soh, model, THRESHOLD, rounds=rounds)
        if early is not None and early <= true_age <= (late if late is not None else math.inf):
            result.covered += 1
    return result


def summary(errors: list[float]) -> str:
    finite = sorted(e for e in errors if math.isfinite(e))
    within_2 = sum(e <= 2 for e in finite) / len(errors) * 100
    return (f"median error {statistics.median(finite):4.1f} years, "
            f"within 2 years: {within_2:3.0f} %")


def main() -> None:
    print("Forecasting the age at which health reaches 80 %, from monthly readings")
    print("(150 simulated batteries for each case)\n")
    for years in (2, 3, 5):
        r = run(years_of_data=years)
        print(f"With {years} years of data:")
        print(f"  straight line : {summary(r.line_errors)}")
        print(f"  ageing curve  : {summary(r.curve_errors)}")
        print(f"  likely range contains the truth: {r.covered / r.count * 100:.0f} % of the time\n")


if __name__ == "__main__":
    main()
