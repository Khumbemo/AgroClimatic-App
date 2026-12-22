"""
Daily climate from data-logger files (readings every few minutes: temperature, humidity, PAR, CO₂).

Each reading represents the time until the next reading, capped at twice the typical (median)
logging interval so that gaps in the record are not filled in; the last reading of the file gets
one typical interval. Per calendar day:

- temperature mean, humidity mean and CO₂ mean are time-weighted means; minimum and maximum are of
  the readings;
- VPD is computed for every reading (Tetens) and then time-averaged. This avoids the bias of VPD at
  the daily mean temperature, which underestimates the mean VPD because saturation vapour pressure is
  convex in temperature (Jensen's inequality);
- the daily light integral is the time integral of PAR, Σ PARᵢ·Δtᵢ / 10⁶ (mol m⁻² d⁻¹), not mean
  PAR × day length. It is stored as the photoperiod (hours with PAR above 1 µmol m⁻² s⁻¹) and the
  mean PAR during those hours, whose product × 0.0036 equals the integral exactly;
- coverage is the share of the 24 h covered by readings. Days below the chosen coverage are left
  out, because their means and integrals would be biased towards the hours that were logged.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from agroclimatic.science.calculations import vpd

DARK_PAR = 1.0  # µmol m⁻² s⁻¹; below this a quantum sensor reads darkness (sensor noise)
LUX_PER_PAR_SUN = 54.0
"""Lux per µmol m⁻² s⁻¹ of PAR for sunlight (Thimijan & Heins 1983, HortScience 18: 818–822)."""
_EPOCH = datetime(1970, 1, 1)


def _secs(t: datetime) -> float:
    """Seconds since 1970 for a logger's wall-clock time (no time-zone or daylight-saving shifts)."""
    return (t.replace(tzinfo=None) - _EPOCH).total_seconds()


@dataclass
class Reading:
    time: datetime
    temp: float
    rh: float
    par: float | None = None
    co2: float | None = None


@dataclass
class Day:
    date: str
    readings: int
    coverage: float
    """Percent of 24 h covered by readings."""
    temp_min: float
    temp_max: float
    temp_mean: float
    rh_mean: float
    vpd_mean: float
    dli: float | None
    photoperiod: float | None
    par_light_mean: float | None
    co2_mean: float | None

    def record(self) -> dict:
        """As a climateReadings record."""
        return {
            "date": self.date,
            "tempMin": round(self.temp_min, 2),
            "tempMax": round(self.temp_max, 2),
            "tempMean": round(min(max(self.temp_mean, self.temp_min), self.temp_max), 2),
            "humidity": round(self.rh_mean, 1),
            "lightIntensity": round(self.par_light_mean, 1) if self.par_light_mean else 0.0,
            "photoperiod": round(self.photoperiod, 3) if self.photoperiod else 0.0,
            "co2": round(self.co2_mean, 0) if self.co2_mean is not None else None,
            "vpdMean": round(self.vpd_mean, 3),
            "readings": self.readings,
            "coverage": round(self.coverage, 1),
        }


def durations(times: Sequence[datetime]) -> tuple[np.ndarray, float]:
    """Seconds each reading stands for, and the typical (median) interval in seconds."""
    t = np.array([_secs(x) for x in times])
    gaps = np.diff(t)
    if len(gaps) == 0 or np.median(gaps) <= 0:
        raise ValueError("The file needs at least two readings at different times.")
    typical = float(np.median(gaps))
    dur = np.append(np.minimum(gaps, 2 * typical), typical)
    return dur, typical


def daily(readings: Sequence[Reading], min_coverage: float = 90.0) -> tuple[list[Day], list[str]]:
    """Daily summaries (complete days only) and the dates left out for low coverage."""
    rs = sorted(readings, key=lambda r: r.time)
    if len(rs) < 2:
        raise ValueError("The file needs at least two readings.")
    dur, _ = durations([r.time for r in rs])
    days: dict[str, list[int]] = {}
    for i, r in enumerate(rs):
        days.setdefault(r.time.date().isoformat(), []).append(i)
    out, skipped = [], []
    for d, idx in days.items():
        w = dur[idx]
        # a reading near midnight may run past it; count only the part inside the day
        end_of_day = _secs(datetime.fromisoformat(d)) + 86400
        w = np.array([min(wi, end_of_day - _secs(rs[i].time)) for wi, i in zip(w, idx, strict=True)])
        covered = float(w.sum()) / 86400 * 100
        if covered < min_coverage:
            skipped.append(d)
            continue
        temp = np.array([rs[i].temp for i in idx])
        rh = np.array([rs[i].rh for i in idx])
        v = np.array([vpd(rs[i].temp, rs[i].rh) for i in idx])
        par = [rs[i].par for i in idx]
        co2 = [rs[i].co2 for i in idx]
        dli = photo = par_light = None
        if all(p is not None for p in par):
            p = np.maximum(np.array(par, dtype=float), 0.0)
            dli = float((p * w).sum()) / 1e6
            lit = p > DARK_PAR
            photo = float(w[lit].sum()) / 3600
            par_light = dli * 1e6 / (photo * 3600) if photo > 0 else 0.0
        co2_mean = float(np.average(np.array(co2, dtype=float), weights=w)) if all(c is not None for c in co2) else None
        out.append(
            Day(
                d,
                len(idx),
                min(covered, 100.0),
                float(temp.min()),
                float(temp.max()),
                float(np.average(temp, weights=w)),
                float(np.average(rh, weights=w)),
                float(np.average(v, weights=w)),
                dli,
                photo,
                par_light,
                co2_mean,
            )
        )
    return out, skipped


def fahrenheit_to_celsius(f: float) -> float:
    return (f - 32) * 5 / 9


def finite(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None
