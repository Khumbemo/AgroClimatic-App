"""
Germination time-course analysis.

- T50 by interpolation (Coolbear, Francis & Grierson 1984):
  T50 = tᵢ + (N/2 − nᵢ)(tⱼ − tᵢ)/(nⱼ − nᵢ), N = final number germinated, nᵢ < N/2 ≤ nⱼ cumulative
  counts at days tᵢ and tⱼ.
- Three-parameter log-logistic curve fitted by nonlinear least squares to cumulative germination
  (% of seeds sown): G(t) = Gmax / (1 + (t / T50)^(−b)). From it, the times to 10 % and 90 % of
  Gmax, t_p = T50 · (p / (1 − p))^(1/b), and uniformity t90 − t10.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import curve_fit

from .calculations import days_after_sowing


def _cumulative(counts: list[dict], sowing_date: str) -> tuple[list[float], list[float]]:
    days: dict[int, float] = {}
    for c in counts:
        d = days_after_sowing(c["date"], sowing_date)
        days[d] = days.get(d, 0) + c["count"]
    t = sorted(days)
    cum, total = [], 0.0
    for d in t:
        total += days[d]
        cum.append(total)
    return [float(x) for x in t], cum


def coolbear_t50(counts: list[dict], sowing_date: str) -> float | None:
    """Days to 50 % of final germination, interpolated between counts (sowing = day 0, none germinated)."""
    t, cum = _cumulative(counts, sowing_date)
    if not cum or cum[-1] <= 0:
        return None
    half = cum[-1] / 2
    prev_t, prev_n = 0.0, 0.0
    for ti, ni in zip(t, cum, strict=True):
        if ni >= half:
            return prev_t + (half - prev_n) * (ti - prev_t) / (ni - prev_n)
        prev_t, prev_n = ti, ni
    return None


def log_logistic(t, gmax, t50, b):
    t = np.asarray(t, float)
    return gmax / (1 + (t / t50) ** (-b))


@dataclass
class CurveFit:
    gmax: float
    t50: float
    b: float
    se: tuple[float, float, float]
    r2: float
    t10: float
    t90: float

    @property
    def uniformity(self) -> float:
        """Days from 10 % to 90 % of final germination (smaller = more uniform)."""
        return self.t90 - self.t10

    def at(self, t) -> np.ndarray:
        return log_logistic(t, self.gmax, self.t50, self.b)


def fit_log_logistic(counts: list[dict], sowing_date: str, seeds_sown: int) -> CurveFit | None:
    """Fit to cumulative % of seeds sown; needs at least five counts after sowing (two residual degrees of freedom)."""
    t, cum = _cumulative(counts, sowing_date)
    pts = [(ti, c / seeds_sown * 100) for ti, c in zip(t, cum, strict=True) if ti > 0]
    if seeds_sown <= 0 or len(pts) < 5 or pts[-1][1] <= 0:
        return None
    x, y = np.array([p[0] for p in pts]), np.array([p[1] for p in pts])
    final = y[-1]
    t50_guess = float(np.interp(final / 2, y, x)) if y[0] < final / 2 else float(x[0])
    try:
        popt, pcov = curve_fit(
            log_logistic,
            x,
            y,
            p0=[final, max(t50_guess, 0.1), 4.0],
            bounds=([0, 1e-3, 1e-3], [100, 10 * x.max(), 100]),
            maxfev=20000,
        )
    except (RuntimeError, ValueError):
        return None
    gmax, t50, b = (float(v) for v in popt)
    se = tuple(float(math.sqrt(v)) if v >= 0 and math.isfinite(v) else float("nan") for v in np.diag(pcov))
    resid = y - log_logistic(x, *popt)
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1 - float((resid**2).sum()) / ss_tot if ss_tot > 0 else float("nan")

    def t_at(p: float) -> float:
        return t50 * (p / (1 - p)) ** (1 / b)

    return CurveFit(gmax, t50, b, se, r2, t_at(0.10), t_at(0.90))
