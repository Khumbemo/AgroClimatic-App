"""
Binomial (logistic) model for counts out of a total per plot: germinated of seeds sown, surviving
of seedlings planted.

Why: a percentage computed from a count has a variance that depends on its mean, p(1 − p)/n, so
ANOVA on percentages (raw or arcsine-transformed) gives biased tests and impossible predictions
near 0 and 100 %. Logistic regression models the counts directly (Warton & Hui 2011; McCullagh &
Nelder 1989).

Method
- Fit: logit(p) = Xβ by iteratively reweighted least squares (maximum likelihood), with the trial
  design's terms (blocks, rows/columns, treatments) in effect coding.
- Tests: Type II likelihood-ratio (deviance) tests: each term against the model without it,
  respecting marginality (A × B is not dropped when testing A), as in car::Anova (Fox & Weisberg).
- Overdispersion: plots usually vary more than the binomial allows (seeds within a plot are not
  independent). The dispersion φ = Pearson χ² / residual df is estimated; when φ > 1 the tests
  become quasi-binomial F tests, F = (ΔD / df) / φ on (df, residual df), and standard errors are
  multiplied by √φ (McCullagh & Nelder 1989, §4.5). When φ ≤ 1 the binomial χ² tests are used.
- Estimates: estimated marginal means on the logit scale (blocks averaged with equal weight),
  back-transformed to percentages with 95 % intervals computed on the logit scale, which keeps
  them inside 0–100 %. Pairwise comparisons are odds ratios with Holm-adjusted p-values (Holm 1979).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy import stats
from scipy.special import expit, xlogy

from agroclimatic.science.anova import compact_letters
from agroclimatic.science.design_matrix import (
    DESIGN_TERMS,
    Design,
    ModelError,
    Term,
    build,
    factor_values,
    marginal_terms,
)


@dataclass
class Fit:
    beta: np.ndarray
    cov_unscaled: np.ndarray
    """(X'WX)⁻¹ at convergence."""
    deviance: float
    pearson: float
    df_resid: int
    converged: bool
    max_abs_eta: float


@dataclass
class DevianceRow:
    source: str
    df: int
    deviance: float
    """Likelihood-ratio χ² (drop in deviance) for the term."""
    p_chisq: float
    f: float | None = None
    p_f: float | None = None


@dataclass
class LevelEstimate:
    level: str
    units: int
    successes: int
    trials: int
    estimate: float
    """Model-estimated percentage (blocks averaged)."""
    low: float
    high: float
    letters: str = ""


@dataclass
class OddsRatio:
    a: str
    b: str
    odds_ratio: float
    p: float
    """Holm-adjusted."""


@dataclass
class TermEstimates:
    term: str
    p: float
    levels: list[LevelEstimate]
    pairs: list[OddsRatio]


@dataclass
class BinomialResult:
    design: str
    units: int
    successes: int
    trials: int
    table: list[DevianceRow]
    residual_df: int
    residual_deviance: float
    dispersion: float | None
    """Pearson χ² / residual df; None when the residual df is 0."""
    quasi: bool
    estimates: list[TermEstimates]
    warnings: list[str] = field(default_factory=list)

    def row(self, source: str) -> DevianceRow:
        return next(r for r in self.table if r.source == source)


def _deviance(y: np.ndarray, n: np.ndarray, mu: np.ndarray) -> float:
    return float(2 * np.sum(xlogy(y, y / (n * mu)) + xlogy(n - y, (n - y) / (n * (1 - mu)))))


def fit(X: np.ndarray, y: np.ndarray, n: np.ndarray, max_iter: int = 100, tol: float = 1e-10) -> Fit:
    """Maximum-likelihood logistic regression by IRLS (Fisher scoring)."""
    if np.linalg.matrix_rank(X) < X.shape[1]:
        raise ModelError("The design has empty cells (a treatment combination with no plots), so it cannot be fitted.")
    mu = (y + 0.5) / (n + 1.0)
    eta = np.log(mu / (1 - mu))
    dev_old, converged = math.inf, False
    beta = np.zeros(X.shape[1])
    for _ in range(max_iter):
        w = n * mu * (1 - mu)
        z = eta + (y - n * mu) / np.maximum(w, 1e-300)
        sw = np.sqrt(w)
        beta = np.linalg.lstsq(X * sw[:, None], z * sw, rcond=None)[0]
        eta = np.clip(X @ beta, -30, 30)
        mu = np.clip(expit(eta), 1e-15, 1 - 1e-15)
        dev = _deviance(y, n, mu)
        if abs(dev - dev_old) <= tol * (abs(dev) + 0.1):
            converged = True
            break
        dev_old = dev
    w = n * mu * (1 - mu)
    cov = np.linalg.pinv(X.T @ (X * w[:, None]))
    pearson = float(np.sum((y - n * mu) ** 2 / np.maximum(w, 1e-300)))
    return Fit(beta, cov, dev, pearson, int(len(y) - X.shape[1]), converged, float(np.max(np.abs(X @ beta))))


def _holm(ps: Sequence[float]) -> list[float]:
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    adj, running = [0.0] * m, 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * ps[i]))
        adj[i] = running
    return adj


def analyse(design: str, units: Sequence[dict], confidence: float = 0.95) -> BinomialResult:
    """
    `units`: one dict per plot with the design's factors (block, row, col, treatment, subTreatment),
    `successes` and `trials`. Plots without both counts are left out by the caller.
    """
    terms = DESIGN_TERMS.get(design)
    if terms is None:
        raise ModelError("The binomial model is available for CRD, RCBD, Latin square and factorial trials.")
    rows = []
    for u in units:
        s, t = u.get("successes"), u.get("trials")
        if s is None or t is None:
            continue
        if t <= 0 or s < 0 or s > t or s != int(s) or t != int(t):
            raise ModelError(f"Counts must be whole numbers with 0 ≤ successes ≤ total (plot with {s:g} of {t:g}).")
        rows.append({**factor_values(u), "y": float(s), "n": float(t)})
    if len(rows) < 3:
        raise ModelError("Enter counts for more plots before analysing.")
    full = build(rows, terms)
    y = np.array([r["y"] for r in rows])
    n = np.array([r["n"] for r in rows])
    f_full = fit(full.X, y, n)
    df_res = f_full.df_resid
    if df_res < 0:
        raise ModelError("More model terms than plots: record more plots.")
    phi = f_full.pearson / df_res if df_res > 0 else None
    quasi = phi is not None and phi > 1
    warnings = []
    if not f_full.converged or f_full.max_abs_eta > 12:
        warnings.append(
            "Some treatment had (almost) all or none of its seeds succeed, so its estimate is at the edge of the "
            "scale (complete separation). Tests remain usable; the interval for that level is very wide."
        )
    table = []
    for t in terms:
        if t.nuisance:
            continue
        reduced = marginal_terms(terms, t)
        d_red = fit(build(rows, reduced).X, y, n).deviance
        d_with = fit(build(rows, [*reduced, t]).X, y, n).deviance
        lr = max(0.0, d_red - d_with)
        df = full.slices[t.name].stop - full.slices[t.name].start
        r = DevianceRow(t.name, df, lr, float(stats.chi2.sf(lr, df)))
        if quasi:
            r.f = lr / df / phi
            r.p_f = float(stats.f.sf(r.f, df, df_res))
        table.append(r)
    scale = phi if quasi else 1.0
    cov = f_full.cov_unscaled * scale
    crit = stats.t.ppf(0.5 + confidence / 2, df_res) if quasi else stats.norm.ppf(0.5 + confidence / 2)
    estimates = [
        _estimates(t, full, f_full.beta, cov, rows, quasi, df_res, crit, next(r for r in table if r.source == t.name))
        for t in terms
        if not t.nuisance
    ]
    return BinomialResult(
        design,
        len(rows),
        int(y.sum()),
        int(n.sum()),
        table,
        df_res,
        f_full.deviance,
        phi,
        quasi,
        estimates,
        warnings,
    )


def _estimates(
    term: Term, design: Design, beta, cov, rows, quasi: bool, df_res: int, crit: float, test: DevianceRow
) -> TermEstimates:
    combos = list(itertools.product(*(design.levels[f] for f in term.factors)))
    Ls, levels = {}, []
    for combo in combos:
        lv = dict(zip(term.factors, combo, strict=True))
        label = " · ".join(combo)
        L = design.row_for(lv, term)
        Ls[label] = L
        eta, se = float(L @ beta), float(math.sqrt(max(0.0, L @ cov @ L)))
        sub = [r for r in rows if all(r[f] == v for f, v in lv.items())]
        levels.append(
            LevelEstimate(
                label,
                len(sub),
                int(sum(r["y"] for r in sub)),
                int(sum(r["n"] for r in sub)),
                100 * float(expit(eta)),
                100 * float(expit(eta - crit * se)),
                100 * float(expit(eta + crit * se)),
            )
        )
    labels = list(Ls)
    raw, pairs = [], []
    for a, b in itertools.combinations(labels, 2):
        d = Ls[a] - Ls[b]
        diff, se = float(d @ beta), float(math.sqrt(max(0.0, d @ cov @ d)))
        stat = diff / se if se > 0 else 0.0
        p = 2 * float(stats.t.sf(abs(stat), df_res) if quasi else stats.norm.sf(abs(stat)))
        raw.append(p)
        pairs.append(OddsRatio(a, b, math.exp(diff), p))
    for pr, adj in zip(pairs, _holm(raw), strict=True):
        pr.p = adj
    p_term = test.p_f if test.p_f is not None else test.p_chisq
    sig = {(pr.a, pr.b) for pr in pairs if pr.p < 0.05} | {(pr.b, pr.a) for pr in pairs if pr.p < 0.05}
    order = sorted(labels, key=lambda lab: -next(lv.estimate for lv in levels if lv.level == lab))
    letters = compact_letters(order, lambda a, b: (a, b) in sig)
    for lv in levels:
        lv.letters = letters.get(lv.level, "")
    return TermEstimates(term.name, p_term, levels, pairs)
