"""
Analysis of covariance (one covariate) for CRD and RCBD trials, and simple linear regression.

ANCOVA model: y = μ (+ block) + treatment + β(x − x̄) + ε, fitted by least squares. Treatment and
covariate F-tests are adjusted for each other (Type II, as statsmodels anova_lm(typ=2)); adjusted
means are ȳᵢ − β(x̄ᵢ − x̄). Homogeneity of slopes is checked with the treatment × covariate
interaction. Verified against statsmodels in tests/test_stats2.py.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np
from scipy import stats

from .anova import AnalysisError, compact_letters, tukey_p


@dataclass
class AdjustedMean:
    level: str
    mean: float
    adjusted: float
    covariate_mean: float
    n: int
    letters: str


@dataclass
class AncovaResult:
    beta: float
    f_treatment: float
    p_treatment: float
    df_treatment: int
    f_covariate: float
    p_covariate: float
    df_resid: int
    mse: float
    means: list[AdjustedMean]
    pairs: list[tuple[str, str, float, float, float]]
    """(a, b, adjusted difference, SE of difference, Tukey–Kramer p)."""
    slopes_p: float | None
    """p of the treatment × covariate interaction (homogeneity of slopes); None when it can't be tested."""


def _design(rows, blocks: bool, treatment: bool, covariate: bool, interaction: bool = False) -> np.ndarray:
    cols = [np.ones(len(rows))]
    if blocks:
        levels = sorted({r["block"] for r in rows})
        cols += [np.array([r["block"] == lv for r in rows], float) for lv in levels[1:]]
    trts = sorted({r["treatment"] for r in rows})
    if treatment:
        cols += [np.array([r["treatment"] == lv for r in rows], float) for lv in trts[1:]]
    x = np.array([r["x"] for r in rows], float)
    if covariate:
        cols.append(x)
    if interaction:
        cols += [x * np.array([r["treatment"] == lv for r in rows], float) for lv in trts[1:]]
    return np.column_stack(cols)


def _rss(X: np.ndarray, y: np.ndarray) -> tuple[float, np.ndarray, int]:
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ coef
    return float(resid @ resid), coef, int(np.linalg.matrix_rank(X))


def ancova(design: str, rows: list[dict]) -> AncovaResult:
    """rows: {"block", "treatment", "x" (covariate), "value"}; design "CRD" or "RCBD"."""
    if design not in ("CRD", "RCBD"):
        raise AnalysisError("Covariance analysis is available for CRD and RCBD trials.")
    rows = [r for r in rows if all(isinstance(r.get(k), (int, float)) and math.isfinite(r[k]) for k in ("x", "value"))]
    trts = sorted({r["treatment"] for r in rows})
    if len(trts) < 2 or len(rows) < len(trts) + 3:
        raise AnalysisError("Enter the response and the covariate for more plots before analysing.")
    blocks = design == "RCBD" and len({r["block"] for r in rows}) > 1
    y = np.array([r["value"] for r in rows], float)
    rss_full, coef, rank = _rss(_design(rows, blocks, True, True), y)
    df_resid = len(rows) - rank
    if df_resid < 1:
        raise AnalysisError("Too few plots to estimate error after fitting the covariate.")
    mse = rss_full / df_resid
    if mse <= 0:
        raise AnalysisError("The data fit perfectly; there is no error to test against.")
    rss_no_t, *_ = _rss(_design(rows, blocks, False, True), y)
    rss_no_x, *_ = _rss(_design(rows, blocks, True, False), y)
    df_t = len(trts) - 1
    f_t = (rss_no_t - rss_full) / df_t / mse
    f_x = (rss_no_x - rss_full) / mse
    beta = float(coef[-1])
    slopes_p = None
    rss_int, _, rank_int = _rss(_design(rows, blocks, True, True, interaction=True), y)
    df_int_resid = len(rows) - rank_int
    if df_int_resid > 0 and rank_int > rank and rss_int > 0:
        f_int = (rss_full - rss_int) / (rank_int - rank) / (rss_int / df_int_resid)
        slopes_p = float(stats.f.sf(f_int, rank_int - rank, df_int_resid))
    x_all = float(np.mean([r["x"] for r in rows]))
    groups = {t: [r for r in rows if r["treatment"] == t] for t in trts}
    stats_by = {
        t: (float(np.mean([r["value"] for r in g])), float(np.mean([r["x"] for r in g])), len(g))
        for t, g in groups.items()
    }
    adjusted = {t: m - beta * (xm - x_all) for t, (m, xm, _) in stats_by.items()}
    # Error sum of squares of the covariate after blocks and treatments: Var(β̂) = MSE / Exx
    rss_x, *_ = _rss(_design(rows, blocks, True, False), np.array([r["x"] for r in rows], float))
    order = sorted(trts, key=lambda t: -adjusted[t])
    pairs = []
    for a, b in itertools.combinations(order, 2):
        (_, xa, na), (_, xb, nb) = stats_by[a], stats_by[b]
        se = math.sqrt(mse * (1 / na + 1 / nb + (xa - xb) ** 2 / rss_x)) if rss_x > 0 else float("nan")
        diff = adjusted[a] - adjusted[b]
        q = abs(diff) / (se / math.sqrt(2)) if se > 0 else 0.0
        pairs.append((a, b, diff, se, tukey_p(q, len(trts), df_resid) if se > 0 else 1.0))
    sig = {frozenset((a, b)): p < 0.05 for a, b, _, _, p in pairs}
    letters = compact_letters(order, lambda a, b: sig.get(frozenset((a, b)), False))
    return AncovaResult(
        beta=beta,
        f_treatment=f_t,
        p_treatment=float(stats.f.sf(f_t, df_t, df_resid)),
        df_treatment=df_t,
        f_covariate=f_x,
        p_covariate=float(stats.f.sf(f_x, 1, df_resid)),
        df_resid=df_resid,
        mse=mse,
        means=[AdjustedMean(t, stats_by[t][0], adjusted[t], stats_by[t][1], stats_by[t][2], letters[t]) for t in order],
        pairs=pairs,
        slopes_p=slopes_p,
    )


@dataclass
class Regression:
    n: int
    slope: float
    intercept: float
    r: float
    r2: float
    p: float
    slope_ci: tuple[float, float]
    spearman_rho: float
    spearman_p: float


def regression(x: list[float], y: list[float]) -> Regression:
    """Ordinary least-squares line y = a + bx with a 95 % CI for the slope, plus Spearman's ρ."""
    pts = [(a, b) for a, b in zip(x, y, strict=True) if math.isfinite(a) and math.isfinite(b)]
    if len(pts) < 3:
        raise AnalysisError("A regression needs at least three pairs of values.")
    xs, ys = zip(*pts, strict=True)
    if len(set(xs)) < 2:
        raise AnalysisError("The x values are all the same.")
    lr = stats.linregress(xs, ys)
    t = stats.t.ppf(0.975, len(pts) - 2)
    sp = stats.spearmanr(xs, ys)
    return Regression(
        len(pts),
        float(lr.slope),
        float(lr.intercept),
        float(lr.rvalue),
        float(lr.rvalue**2),
        float(lr.pvalue),
        (float(lr.slope - t * lr.stderr), float(lr.slope + t * lr.stderr)),
        float(sp.statistic),
        float(sp.pvalue),
    )
