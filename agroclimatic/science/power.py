"""
Power of a one-way ANOVA F-test for planning replicates (CRD or RCBD).

Uses the least favourable configuration: two treatment means differ by Δ and the rest lie midway,
so the noncentrality is λ = rΔ²/(2σ²) (Cohen's f² = Δ²/(2tσ²)). Error df are t(r − 1) for a CRD and
(t − 1)(r − 1) for an RCBD. Checked against statsmodels FTestAnovaPower.
"""

from __future__ import annotations

from scipy import stats


def anova_power(
    treatments: int, replicates: int, delta: float, sd: float, design: str = "CRD", alpha: float = 0.05
) -> float:
    t, r = treatments, replicates
    df2 = t * (r - 1) if design == "CRD" else (t - 1) * (r - 1)
    if t < 2 or r < 2 or df2 < 1 or sd <= 0:
        return float("nan")
    lam = r * delta**2 / (2 * sd**2)
    crit = stats.f.ppf(1 - alpha, t - 1, df2)
    return float(stats.ncf.sf(crit, t - 1, df2, lam))


def replicates_for(
    treatments: int,
    delta: float,
    sd: float,
    design: str = "CRD",
    alpha: float = 0.05,
    target: float = 0.8,
    max_r: int = 200,
) -> int | None:
    """Smallest number of replicates (blocks) giving at least `target` power."""
    for r in range(2, max_r + 1):
        if anova_power(treatments, r, delta, sd, design, alpha) >= target:
            return r
    return None
