"""
Confidence intervals used across the app.

- Proportions (germination %, survival %): Wilson (1927) score interval. It keeps good coverage for
  small samples and for proportions near 0 or 1, where the normal-approximation (Wald) interval
  fails; it is the interval recommended by Newcombe (1998) and Brown, Cai & DasGupta (2001).
- Means: Student's t interval, mean ± t(1 − α/2, n − 1) · s/√n.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from scipy import stats


@dataclass(frozen=True)
class Interval:
    estimate: float
    low: float
    high: float

    def pct(self, digits: int = 1) -> str:
        """For proportions: "64.0 % (95 % CI 61.0–66.9)"."""
        e, lo, hi = (100 * v for v in (self.estimate, self.low, self.high))
        return f"{e:.{digits}f} % (95 % CI {lo:.{digits}f}–{hi:.{digits}f})"


def wilson(successes: float, n: float, confidence: float = 0.95) -> Interval | None:
    """Wilson score interval for a binomial proportion; None when n is 0."""
    if n <= 0:
        return None
    k = min(max(successes, 0), n)
    z = float(stats.norm.ppf(1 - (1 - confidence) / 2))
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z / denom * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    # At k = 0 or k = n the bound is exactly 0 or 1; clamp rounding error.
    return Interval(p, 0.0 if k == 0 else max(0.0, centre - half), 1.0 if k == n else min(1.0, centre + half))


@dataclass(frozen=True)
class MeanSummary:
    n: int
    mean: float
    sd: float | None
    se: float | None
    low: float | None
    high: float | None


def mean_ci(values: Sequence[float], confidence: float = 0.95) -> MeanSummary | None:
    """Mean, sample SD (n − 1), standard error and t-based confidence interval."""
    xs = [float(v) for v in values if v is not None and math.isfinite(v)]
    n = len(xs)
    if n == 0:
        return None
    m = sum(xs) / n
    if n < 2:
        return MeanSummary(n, m, None, None, None, None)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    se = sd / math.sqrt(n)
    t = float(stats.t.ppf(1 - (1 - confidence) / 2, n - 1))
    return MeanSummary(n, m, sd, se, m - t * se, m + t * se)
