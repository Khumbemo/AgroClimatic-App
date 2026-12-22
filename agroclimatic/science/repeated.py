"""
Repeated measurements of the same plots over time (e.g. height at 30, 60 and 90 days).

Measurements on one plot are correlated, so analysing each date separately, or pooling dates as if
independent, misstates the evidence. Two standard analyses are given:

1. Repeated-measures ANOVA ("split-plot in time"; Gomez & Gomez 1984, §6.3; Maxwell & Delaney
   2004, ch. 12–14), on plots measured at every time. Between-plot terms are tested against the
   plot error (a) with plot means; Time and Time × treatment against the within-plot error (b).
   Block × Time (and Row/Column × Time) is pooled into error (b). Because the within-plot tests
   assume sphericity, their degrees of freedom are also given with the Greenhouse–Geisser (1959)
   and Huynh–Feldt (1976; Lecoutre 1991 correction) ε corrections, computed from the error (b)
   covariance matrix of orthonormal time contrasts.
   Sums of squares are Type II (equal to Type I and III when every plot is complete and the
   layout balanced).

2. Linear mixed model, y = Xβ + Zu + e with a random intercept per plot, u ~ N(0, σ²_plot),
   e ~ N(0, σ²), fitted by restricted maximum likelihood (REML; Patterson & Thompson 1971). It
   uses every recorded value, so plots with a missing date stay in. Fixed effects are tested with
   Wald F statistics (Type III, effect coding) on "between–within" denominator df (Schluchter &
   Elashoff 1990): plot count minus between-plot parameters for between-plot terms, and
   observations minus the rank of [X Z] for time terms. With complete balanced data these F tests
   equal the uncorrected repeated-measures ANOVA (compound symmetry).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy import optimize, stats

from agroclimatic.science.design_matrix import DESIGN_TERMS, ModelError, Term, build, factor_values, marginal_terms


@dataclass
class RMRow:
    source: str
    df: float
    ss: float
    ms: float | None = None
    f: float | None = None
    p: float | None = None
    p_gg: float | None = None
    p_hf: float | None = None
    error_term: str | None = None


@dataclass
class RMAnova:
    plots: int
    times: int
    table: list[RMRow]
    eps_gg: float
    eps_hf: float
    excluded: int
    """Plots left out because they miss at least one time."""


@dataclass
class MixedRow:
    source: str
    num_df: int
    den_df: int
    f: float
    p: float


@dataclass
class MixedModel:
    observations: int
    plots: int
    var_plot: float
    var_resid: float
    icc: float
    """σ²_plot / (σ²_plot + σ²): correlation between two measurements of the same plot."""
    reml_loglik: float
    table: list[MixedRow]
    beta: np.ndarray = field(repr=False)


@dataclass
class CellMean:
    group: str
    time: str
    n: int
    mean: float
    se: float | None


@dataclass
class RepeatedResult:
    design: str
    time_labels: list[str]
    means: list[CellMean]
    anova: RMAnova | None
    anova_note: str | None
    mixed: MixedModel


def _within_terms(between: Sequence[Term]) -> list[Term]:
    return [Term("Time", ("time",))] + [
        Term(f"Time × {t.name}", ("time", *t.factors)) for t in between if not t.nuisance
    ]


def _rss(X: np.ndarray, Y: np.ndarray) -> np.ndarray:
    """Residual SSCP matrix of the (multivariate) least-squares fit of Y on X."""
    B = np.linalg.lstsq(X, Y, rcond=None)[0]
    R = Y - X @ B
    return R.T @ R


def _contrasts(k: int) -> np.ndarray:
    """k × (k − 1) orthonormal contrasts (columns orthogonal to the unit vector)."""
    q, _ = np.linalg.qr(np.column_stack([np.ones(k), np.eye(k)[:, : k - 1]]))
    return q[:, 1:]


def rm_anova(plots: Sequence[dict], Y: np.ndarray, terms: Sequence[Term], excluded: int = 0) -> RMAnova:
    n, k = Y.shape
    rows = [factor_values(p) for p in plots]
    full = build(rows, terms)
    rank_b = np.linalg.matrix_rank(full.X)
    df_a = n - rank_b
    if df_a < 1:
        raise ModelError("Too few complete plots for the repeated-measures ANOVA.")
    means = Y.mean(axis=1, keepdims=True)
    W = Y @ _contrasts(k)  # within-plot contrasts, n × (k − 1)
    p = k - 1
    # Within plots, blocking terms interact with Time only as error: Block × Time is pooled into
    # error (b), as in the split-plot-in-time analysis (Gomez & Gomez 1984, §6.3).
    wterms = [t for t in terms if not t.nuisance]
    Xw = build(rows, wterms).X
    df_w = n - np.linalg.matrix_rank(Xw)

    def ss_between(t: Term) -> float:
        red = marginal_terms(terms, t)
        return float(k * (_rss(build(rows, red).X, means) - _rss(build(rows, [*red, t]).X, means))[0, 0])

    def ss_within(t: Term | None) -> float:
        if t is None:  # Time: the intercept of the contrast model
            return (
                float(np.trace(_rss(Xw[:, 1:], W) - _rss(Xw, W)))
                if Xw.shape[1] > 1
                else float(np.trace(W.T @ W - _rss(Xw, W)))
            )
        red = marginal_terms(wterms, t)
        return float(np.trace(_rss(build(rows, red).X, W) - _rss(build(rows, [*red, t]).X, W)))

    ss_a = float(k * _rss(full.X, means)[0, 0])
    E = _rss(Xw, W)
    ss_b = float(np.trace(E))
    df_b = p * df_w
    S = E / df_w
    eps_gg = float(np.trace(S) ** 2 / (p * np.trace(S @ S))) if p > 1 else 1.0
    eps_hf = min(1.0, ((df_w + 1) * p * eps_gg - 2) / (p * (df_w - p * eps_gg))) if p > 1 else 1.0
    if not math.isfinite(eps_hf) or eps_hf <= 0:
        eps_hf = 1.0
    eps_hf = max(eps_hf, eps_gg)
    ms_a, ms_b = ss_a / df_a, ss_b / df_b
    table: list[RMRow] = []
    for t in terms:
        df = full.slices[t.name].stop - full.slices[t.name].start
        ss = ss_between(t)
        f = (ss / df) / ms_a if ms_a > 0 else None
        table.append(
            RMRow(
                t.name,
                df,
                ss,
                ss / df,
                f,
                float(stats.f.sf(f, df, df_a)) if f is not None else None,
                None,
                None,
                "Error (a)",
            )
        )
    table.append(RMRow("Error (a): plots", df_a, ss_a, ms_a))
    for t, wt in zip([None, *[t for t in terms if not t.nuisance]], _within_terms(terms), strict=True):
        df = p * (1 if t is None else full.slices[t.name].stop - full.slices[t.name].start)
        ss = ss_within(t)
        f = (ss / df) / ms_b if ms_b > 0 else None
        ps = [None if f is None else float(stats.f.sf(f, df * e, df_b * e)) for e in (1.0, eps_gg, eps_hf)]
        table.append(RMRow(wt.name, df, ss, ss / df, f, *ps, "Error (b)"))
    table.append(RMRow("Error (b): within plots", df_b, ss_b, ms_b))
    return RMAnova(n, k, table, eps_gg, eps_hf, excluded)


def _reml(X: np.ndarray, Z: np.ndarray, y: np.ndarray):
    """Profile REML over λ = σ²_plot / σ²; returns (λ, σ², β, (X'V⁻¹X)⁻¹, log-likelihood)."""
    N, p = X.shape
    ZZ = Z @ Z.T

    def parts(lam: float):
        V = np.eye(N) + lam * ZZ
        Vi = np.linalg.inv(V)
        XtViX = X.T @ Vi @ X
        A = np.linalg.inv(XtViX)
        beta = A @ X.T @ Vi @ y
        r = y - X @ beta
        s2 = float(r @ Vi @ r) / (N - p)
        ll = -0.5 * (
            (N - p) * math.log(s2)
            + np.linalg.slogdet(V)[1]
            + np.linalg.slogdet(XtViX)[1]
            + (N - p) * (1 + math.log(2 * math.pi))
        )
        return beta, A, s2, ll

    res = optimize.minimize_scalar(
        lambda t: -parts(math.exp(t))[3], bounds=(-15, 8), method="bounded", options={"xatol": 1e-10}
    )
    lam = math.exp(res.x)
    if parts(0.0)[3] >= parts(lam)[3]:
        lam = 0.0
    beta, A, s2, ll = parts(lam)
    return lam, s2, beta, A, ll


def mixed_model(long: Sequence[dict], terms: Sequence[Term], plot_ids: Sequence[str]) -> MixedModel:
    between_terms = list(terms)
    all_terms = [*between_terms, *_within_terms(between_terms)]
    d = build([{**factor_values(r), "time": r["time"]} for r in long], all_terms)
    y = np.array([r["value"] for r in long], dtype=float)
    plots = list(dict.fromkeys(plot_ids))
    Z = np.array([[1.0 if pid == q else 0.0 for q in plots] for pid in plot_ids])
    N = len(y)
    if np.linalg.matrix_rank(d.X) < d.X.shape[1]:
        raise ModelError("Some treatment × time combinations have no values, so the mixed model cannot be fitted.")
    lam, s2, beta, A, ll = _reml(d.X, Z, y)
    rank_xz = np.linalg.matrix_rank(np.hstack([d.X, Z]))
    nb = 1 + sum(d.slices[t.name].stop - d.slices[t.name].start for t in between_terms)
    den_between, den_within = len(plots) - nb, N - rank_xz
    if den_between < 1 or den_within < 1:
        raise ModelError("Too few plots or measurements for the mixed model.")
    table = []
    for t in all_terms:
        sl = d.slices[t.name]
        b = beta[sl]
        cov = s2 * A[sl, sl]
        df = sl.stop - sl.start
        f = float(b @ np.linalg.solve(cov, b)) / df
        den = den_within if "time" in t.factors else den_between
        table.append(MixedRow(t.name, df, den, f, float(stats.f.sf(f, df, den))))
    var_plot = lam * s2
    return MixedModel(N, len(plots), var_plot, s2, var_plot / (var_plot + s2), ll, table, beta)


def analyse(
    design: str, plots: Sequence[dict], series: Sequence[dict[str, float]], time_labels: Sequence[str]
) -> RepeatedResult:
    """
    `plots`: plot dicts with factors and "plotNo"; `series`: one {plot number (str) → value} dict per
    time, in time order; `time_labels`: names of the times (e.g. variable names).
    """
    terms = DESIGN_TERMS.get(design)
    if terms is None:
        raise ModelError("Repeated-measures analysis is available for CRD, RCBD, Latin square and factorial trials.")
    if len(series) < 2:
        raise ModelError("Choose at least two measurement times.")
    labels = list(time_labels)
    if len(set(labels)) != len(labels):
        raise ModelError("Each time needs a different name.")
    long, ids = [], []
    for p in plots:
        for lab, values in zip(labels, series, strict=True):
            v = values.get(str(p["plotNo"]))
            if v is not None and math.isfinite(v):
                long.append({**p, "time": lab, "value": float(v)})
                ids.append(str(p["plotNo"]))
    if len({i for i in ids}) < 3:
        raise ModelError("Enter values for more plots before analysing.")
    group_term = next(t for t in terms if not t.nuisance and len(t.factors) == 1)
    gkey = group_term.factors[0]

    def group_of(r):
        return (
            " · ".join(str(r[f]) for f in ("treatment", "subTreatment") if r.get(f))
            if design == "Factorial"
            else str(r[gkey])
        )

    means = []
    for g in dict.fromkeys(group_of(r) for r in long):
        for lab in labels:
            vals = [r["value"] for r in long if group_of(r) == g and r["time"] == lab]
            if vals:
                se = float(np.std(vals, ddof=1) / math.sqrt(len(vals))) if len(vals) > 1 else None
                means.append(CellMean(g, lab, len(vals), float(np.mean(vals)), se))
    mixed = mixed_model(long, terms, ids)
    complete = [p for p in plots if all(str(p["plotNo"]) in s for s in series)]
    anova, note = None, None
    try:
        Y = np.array([[s[str(p["plotNo"])] for s in series] for p in complete], dtype=float)
        anova = rm_anova(complete, Y, terms, excluded=len({*ids}) - len(complete))
        if anova.excluded:
            note = (
                f"{anova.excluded} plot(s) with a missing time are left out of this table; the mixed model uses them."
            )
    except ModelError as e:
        note = str(e)
    return RepeatedResult(design, labels, means, anova, note, mixed)
