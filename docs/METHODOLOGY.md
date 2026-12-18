# Methodology

This document explains each step the tool takes and why it was chosen over
simpler alternatives.

## 1. State of Health (SoH)

```
SoH(%) = measured usable capacity / rated capacity × 100
```

If `--rated` is not given, the first reading is taken as "new". That is
convenient but optimistic for second-hand cars whose first reading is already
below the rated figure, so passing the manufacturer's usable capacity is better.

"Current health" is the **median of the last three readings**, not the last
reading, so one odd measurement cannot swing the headline number.

## 2. Estimating capacity from charging sessions

A session adds energy `E` (as metered by the charger) and moves the displayed
state of charge from `s₀` to `s₁`:

```
capacity ≈ E × η / ((s₁ − s₀) / 100)
```

`η` is charging efficiency: the share of metered energy that ends up stored.
AC home charging typically loses 8-12 % (on-board charger, cabling, battery
heating), so the default is 0.90. DC fast charging bypasses the on-board
charger and is closer to 0.93.

Two error sources dominate, and the pipeline is built around them:

| error source | effect | mitigation |
|---|---|---|
| Displayed SoC is rounded to whole % | ±1 % on a 10 % window is ±10 % on capacity | ignore sessions with a window under 30 % |
| Efficiency varies with temperature and power | ±2-3 % per session | median of all sessions in a calendar month |

The month's reading takes the date of its last session and the highest odometer
value, so the series stays in time order.

## 3. The ageing curve

Lithium-ion capacity fade has two main contributions:

* **Calendar ageing**, dominated by growth of the solid-electrolyte interphase
  (SEI) on the anode. SEI growth is diffusion-limited, so lost lithium grows
  roughly with **√t**: fast in the first year, slower after.
* **Cycle ageing**, from use, which accumulates roughly **linearly** with
  energy throughput, and therefore with time for a car driven steadily.

Hence the model:

```
health(t) = c − a·√t − b·t        t in years since the first reading
```

`c` absorbs the fact that the first reading may not be exactly 100 %.

### Fitting

The model is linear in its parameters, so ordinary least squares applies:
minimise `Σ (yᵢ − c + a√tᵢ + b tᵢ)²`. The tool builds the 3×3 normal equations
`XᵀX β = Xᵀy` and solves them with Gaussian elimination with partial pivoting
(`model.solve_linear`), keeping the package free of NumPy.

### Physical constraints

`a < 0` or `b < 0` would mean capacity growing back, which doesn't happen. If
the unconstrained fit gives a negative term, the tool also tries the √t-only
and linear-only shapes and keeps the best fit among those with non-negative
terms. If none qualifies (for example capacity readings rising throughout), it
reports no measurable wear rather than an invented forecast.

### Crossing the threshold

Substituting `u = √t` turns `c − a·u − b·u² = threshold` into a quadratic with
one positive root:

```
u = (−a + √(a² + 4b(c − threshold))) / 2b        (b > 0)
u = (c − threshold) / a                           (b = 0)
t = u²
```

Forecasts more than 100 years out are reported as "too slow to predict" (this
also avoids calendar overflow beyond year 9999).

## 4. Forecast range: residual bootstrap

The fitted curve gives one date. To show how much that date depends on noise:

1. Compute the residuals (reading − curve).
2. Make a synthetic data set: curve + residuals drawn at random with replacement.
3. Refit and record the crossing age. Repeat 400 times.
4. Report the 10th and 90th percentiles.

A fixed random seed makes results reproducible. Runs where the synthetic data
shows no wear count as "never", so a late bound can legitimately be open-ended.

## 5. Outlier detection

Readings can be wrong: a capacity estimate taken on a freezing morning, a
mistyped value, a BMS recalibration. Squared-error fitting is sensitive to
them, so before the final fit:

1. Fit the curve; compute residuals `r`.
2. Score each point with the **modified z-score**
   `0.6745 × |r − median(r)| / MAD`, where MAD is the median absolute deviation.
   Unlike the standard deviation, the MAD is barely moved by the outliers
   themselves. 3.5 is the conventional cut-off (Iglewicz & Hoaglin).
3. Remove only the single worst point above 3.5, refit, and repeat. Removing
   one at a time stops a large glitch from bending the curve and making
   neighbouring good points look bad.

Safeguards: the MAD has a floor of 0.05 % points (otherwise near-perfect data
flags rounding noise), at most 20 % of readings may be removed, and at least
six readings are needed before any are.

## 6. Accuracy benchmark

`python -m evbattery.benchmark` draws 150 batteries per scenario with
`a ~ U(1.5, 3.5)`, `b ~ U(0.3, 1.4)` and measurement noise `σ ~ U(0.2, 0.7)` %
points, gives the tool monthly readings for 2, 3 or 5 years, and compares the
forecast age at 80 % with the known truth. See the README for results.

This shows that the fitting and range work as intended *when the curve family
is right*. It does not show that every real battery follows the curve:
chemistries (NMC vs LFP), climate and charging habits all shape the curve, and
some packs show a late "knee" of accelerated fade that this model can't foresee.

## 7. Input validation

Every rejection names the line and the problem: missing columns, unparseable
dates (ISO `YYYY-MM-DD` only, to avoid day/month ambiguity), non-numeric,
`nan`/`inf`, negative or zero values, SoC outside 0-100 or not increasing, and
odometers that go backwards. Files are decoded as UTF-8 (with or without BOM),
falling back to Windows-1252. The delimiter (comma, semicolon or tab) is detected
from the header.
