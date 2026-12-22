"""
Summaries of individual-plant measurements: variation within a batch on each date, and growth
rates computed per tagged plant.

- Per date: n, mean, SD, SE, 95 % t-interval and coefficient of variation (CV = SD / mean) for
  height and root-collar diameter; sturdiness (H/D) and the Dickson quality index are computed per
  plant and then averaged, which is the correct order for ratios (mean of ratios ≠ ratio of means).
- Relative height growth rate per tagged plant measured on both dates:
  RGRᵢ = (ln H₂ᵢ − ln H₁ᵢ) / Δt, then the mean with a 95 % t-interval. With paired plants this is
  the unbiased "classical" estimator; computing ln of mean heights instead is biased
  (Hoffmann & Poorter 2002, Annals of Botany 90: 37–42).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from agroclimatic.science.calculations import dickson_quality_index
from agroclimatic.science.intervals import MeanSummary, mean_ci


@dataclass
class DateSummary:
    date: str
    n: int
    height: MeanSummary
    rcd: MeanSummary | None
    sturdiness: MeanSummary | None
    dqi: MeanSummary | None
    shoot_dry: MeanSummary | None
    root_dry: MeanSummary | None

    def cv(self, s: MeanSummary | None) -> float | None:
        return s.sd / s.mean * 100 if s and s.sd is not None and s.mean else None


@dataclass
class GrowthRate:
    first: str
    second: str
    days: int
    plants: int
    rgr: MeanSummary


def summarise(records: Sequence[dict]) -> list[DateSummary]:
    """One summary per date, oldest first."""
    out = []
    for d in sorted({r["date"] for r in records}):
        rows = [r for r in records if r["date"] == d]
        both = [r for r in rows if r.get("rcdMm")]
        mass = [r for r in both if r.get("shootDryWeight") and r.get("rootDryWeight")]
        out.append(
            DateSummary(
                d,
                len(rows),
                mean_ci([r["heightCm"] for r in rows]),
                mean_ci([r["rcdMm"] for r in both]) if both else None,
                mean_ci([r["heightCm"] / r["rcdMm"] for r in both]) if both else None,
                mean_ci(
                    [
                        dickson_quality_index(r["heightCm"], r["rcdMm"], r["shootDryWeight"], r["rootDryWeight"])
                        for r in mass
                    ]
                )
                if mass
                else None,
                mean_ci([r["shootDryWeight"] for r in mass]) if mass else None,
                mean_ci([r["rootDryWeight"] for r in mass]) if mass else None,
            )
        )
    return out


def growth_rate(records: Sequence[dict], first: str, second: str) -> GrowthRate | None:
    """Mean per-plant relative height growth rate (d⁻¹) between two dates, over plants measured on both."""
    days = (date.fromisoformat(second) - date.fromisoformat(first)).days
    if days <= 0:
        return None
    h1 = {r["plant"]: r["heightCm"] for r in records if r["date"] == first}
    h2 = {r["plant"]: r["heightCm"] for r in records if r["date"] == second}
    rates = [(math.log(h2[p]) - math.log(h1[p])) / days for p in h1 if p in h2]
    if len(rates) < 2:
        return None
    return GrowthRate(first, second, days, len(rates), mean_ci(rates))
