"""
model.py - a battery-ageing curve that is fitted to your readings.

Why not a straight line?
    Lithium-ion cells lose capacity fastest when new. A thin protective film
    (the "SEI layer") grows on the electrode, quickly at first and then more
    slowly - its growth follows the square root of time. Normal use adds a
    slow, steady extra loss. So a good everyday model is:

        health(t) = c - a * sqrt(t) - b * t        (t = age in years)

    c ~ starting health (about 100 %), a = early "settling-in" wear,
    b = steady wear per year. a and b can't be negative: batteries don't heal.

How the curve is fitted:
    "Least squares" picks the c, a, b that make the curve pass as close as
    possible to all the points (the smallest total squared miss). That boils
    down to solving 3 equations with 3 unknowns, done by solve_linear() below.

How sure is the forecast?
    "Bootstrapping": we pretend the measurement noise had come out
    differently, refit the curve many times, and see how much the predicted
    date moves. The middle 80 % of those dates is the range we report.
"""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass

MIN_SPREAD = 0.05     # smallest believable measurement scatter, in % points

# Which shapes we try, as (uses sqrt term, uses linear term). When two fit
# equally well (e.g. only 2 readings), the earlier one wins, so the straight
# line - the more cautious forecast - comes before sqrt-only.
SHAPES = [(True, True), (False, True), (True, False)]


@dataclass(frozen=True)
class DegradationModel:
    """A fitted curve: health(t) = c - a*sqrt(t) - b*t."""
    c: float
    a: float
    b: float
    rmse: float            # typical distance between the curve and the readings, in % points

    def health_at(self, years: float) -> float:
        return self.c - self.a * math.sqrt(max(years, 0.0)) - self.b * years

    def years_until(self, threshold: float) -> float | None:
        """Age (in years) at which the curve falls to `threshold`, or None if never.

        Writing u = sqrt(t) turns the curve into a quadratic,
        b*u^2 + a*u - (c - threshold) = 0, which the school formula solves.
        """
        drop = self.c - threshold
        if drop <= 0:
            return 0.0
        if self.b > 1e-12:
            u = (-self.a + math.sqrt(self.a ** 2 + 4 * self.b * drop)) / (2 * self.b)
        elif self.a > 1e-12:
            u = drop / self.a
        else:
            return None                         # no wear at all -> never
        return u * u

    def describe(self) -> str:
        return f"health = {self.c:.1f} - {self.a:.2f}*sqrt(years) - {self.b:.2f}*years"


def solve_linear(matrix: list[list[float]], rhs: list[float]) -> list[float] | None:
    """Solve the equations  matrix * x = rhs  by Gaussian elimination.

    This is the method taught in school for simultaneous equations: use one
    equation to eliminate a variable from the others, repeat, then work
    backwards. Returns None if the equations have no single answer.
    """
    n = len(rhs)
    m = [row[:] + [value] for row, value in zip(matrix, rhs, strict=True)]   # work on a copy
    for col in range(n):
        sizes = [abs(m[r][col]) for r in range(col, n)]
        pivot = col + sizes.index(max(sizes))      # use the largest value: most accurate
        if abs(m[pivot][col]) < 1e-12:
            return None
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(col + 1, n):
            factor = m[r][col] / m[col][col]
            for k in range(col, n + 1):
                m[r][k] -= factor * m[col][k]
    x = [0.0] * n
    for r in reversed(range(n)):
        x[r] = (m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))) / m[r][r]
    return x


def _fit_shape(ages: list[float], soh: list[float], use_sqrt: bool, use_linear: bool):
    """Least-squares fit of one curve shape. Returns (model, sse) or None."""
    def features(t: float) -> list[float]:
        row = [1.0]
        if use_sqrt:
            row.append(-math.sqrt(t))
        if use_linear:
            row.append(-t)
        return row

    rows = [features(t) for t in ages]
    k = len(rows[0])
    if len(set(ages)) < k:                 # need at least as many dates as unknowns
        return None
    # "Normal equations": (X^T X) coef = X^T y
    xtx = [[sum(r[i] * r[j] for r in rows) for j in range(k)] for i in range(k)]
    xty = [sum(r[i] * y for r, y in zip(rows, soh, strict=True)) for i in range(k)]
    coef = solve_linear(xtx, xty)
    if coef is None:
        return None
    c = coef[0]
    a = coef[1] if use_sqrt else 0.0
    b = coef[-1] if use_linear else 0.0
    if a < 0 or b < 0:                     # would mean the battery is healing - reject
        return None
    model = DegradationModel(c, a, b, 0.0)
    sse = sum((model.health_at(t) - y) ** 2 for t, y in zip(ages, soh, strict=True))
    return model, sse


def fit_degradation(ages: list[float], soh: list[float]) -> DegradationModel:
    """Fit the best physically sensible curve to (age in years, health %) points.

    Tries sqrt+linear, sqrt only and linear only, keeping the closest fit whose
    wear terms are not negative. If none qualifies, returns a flat "no wear" line.
    """
    best = None
    for use_sqrt, use_linear in SHAPES:
        result = _fit_shape(ages, soh, use_sqrt, use_linear)
        if result and (best is None or result[1] < best[1] - 1e-9):
            best = result
    if best is None:
        mean = sum(soh) / len(soh)
        best = DegradationModel(mean, 0.0, 0.0, 0.0), sum((y - mean) ** 2 for y in soh)
    model, sse = best
    rmse = math.sqrt(sse / len(soh))
    return DegradationModel(model.c, model.a, model.b, rmse)


def outlier_scores(ages: list[float], soh: list[float], model: DegradationModel) -> list[float]:
    """How unusual each reading is, as a "modified z-score".

    The score counts how many *typical* distances a point is from the curve,
    where "typical" is the median distance (MAD). Medians ignore extreme
    values, so one wild reading can't hide by stretching the scale.
    """
    residuals = [y - model.health_at(t) for t, y in zip(ages, soh, strict=True)]
    middle = statistics.median(residuals)
    # Real measurements are never more precise than ~0.05 % points. Without this
    # floor, near-perfect data has a tiny MAD and rounding errors look "huge".
    mad = max(statistics.median(abs(r - middle) for r in residuals), MIN_SPREAD)
    return [0.6745 * abs(r - middle) / mad for r in residuals]


def find_outliers(ages: list[float], soh: list[float], cutoff: float = 3.5,
                  max_fraction: float = 0.2) -> list[int]:
    """Return the positions of readings that sit unusually far from the curve.

    Removes the single worst reading, refits, and repeats while anything
    scores above `cutoff` (3.5 is the textbook rule). Going one at a time
    stops a big glitch from bending the curve and making good readings look
    bad. At most `max_fraction` of the data can be set aside.
    """
    keep = list(range(len(ages)))
    removed: list[int] = []
    while len(removed) < max_fraction * len(ages) and len(keep) >= 5:
        sub_ages = [ages[i] for i in keep]
        sub_soh = [soh[i] for i in keep]
        scores = outlier_scores(sub_ages, sub_soh, fit_degradation(sub_ages, sub_soh))
        worst = scores.index(max(scores))
        if scores[worst] <= cutoff:
            break
        removed.append(keep.pop(worst))
    return sorted(removed)


def forecast_range(
    ages: list[float],
    soh: list[float],
    model: DegradationModel,
    threshold: float,
    rounds: int = 400,
    seed: int = 7,
) -> tuple[float | None, float | None]:
    """Bootstrap the age at which health reaches `threshold`.

    Returns (early, late): the 10th and 90th percentile ages in years.
    None means "not within the data's reach" (no crossing in that scenario).
    A fixed seed keeps results identical from run to run.
    """
    rng = random.Random(seed)
    fitted = [model.health_at(t) for t in ages]
    residuals = [y - f for y, f in zip(soh, fitted, strict=True)]
    crossings: list[float] = []
    for _ in range(rounds):
        fake = [f + rng.choice(residuals) for f in fitted]     # same curve, reshuffled noise
        age = fit_degradation(ages, fake).years_until(threshold)
        crossings.append(age if age is not None else math.inf)
    crossings.sort()

    def percentile(p: float) -> float | None:
        value = crossings[min(len(crossings) - 1, int(p * len(crossings)))]
        return None if math.isinf(value) else value

    return percentile(0.10), percentile(0.90)
