"""
Binomial (logistic) model and repeated-measures / mixed-model analysis.

Reference values in models-reference.json come from statsmodels 0.15 (GLM Binomial, MixedLM REML)
run on the same data; hand formulas below are independent textbook computations.
"""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from agroclimatic.science import glm_binomial, repeated
from agroclimatic.science.design_matrix import ModelError

REF = json.loads((Path(__file__).parent / "models-reference.json").read_text())


def test_binomial_rcbd_matches_statsmodels():
    r = glm_binomial.analyse("RCBD", REF["rcbd_rows"])
    t = r.row("Treatment")
    assert t.df == 3
    assert t.deviance == pytest.approx(REF["rcbd"]["lr"], rel=1e-9)
    assert r.residual_deviance == pytest.approx(REF["rcbd"]["deviance"], rel=1e-9)
    assert r.dispersion == pytest.approx(REF["rcbd"]["phi"], rel=1e-9)
    assert r.quasi  # φ ≈ 1.88: quasi-binomial F test
    assert t.f == pytest.approx(REF["rcbd"]["lr"] / 3 / REF["rcbd"]["phi"], rel=1e-9)
    est = {lv.level: lv for lv in r.estimates[0].levels}
    for level, pct in REF["emm"].items():
        assert est[level].estimate == pytest.approx(pct, rel=1e-8)
        assert est[level].low < est[level].estimate < est[level].high
    assert {lv.level: lv.letters for lv in r.estimates[0].levels} == {
        "Control": "b",
        "Cold strat": "a",
        "GA3": "a",
        "Scarified": "ab",
    }


def test_binomial_factorial_type2_tests_match_statsmodels():
    r = glm_binomial.analyse("Factorial", REF["fact_rows"])
    for term, lr in REF["fact"].items():
        assert r.row(term).deviance == pytest.approx(lr, rel=1e-8)
    assert not r.quasi  # φ < 1: binomial χ² tests
    assert all(t.f is None for t in r.table)
    assert [e.term for e in r.estimates] == ["Factor A", "Factor B", "A × B"]
    assert len(r.estimates[2].levels) == 6


def test_binomial_rejects_impossible_counts_and_split_plot():
    rows = [{"treatment": t, "successes": 5, "trials": 10} for t in "ABAB"]
    with pytest.raises(ModelError, match="0 ≤ successes ≤ total"):
        glm_binomial.analyse("CRD", [*rows, {"treatment": "A", "successes": 12, "trials": 10}])
    with pytest.raises(ModelError, match="CRD, RCBD"):
        glm_binomial.analyse("Split_Plot", rows)


def test_binomial_complete_separation_is_flagged_not_crashing():
    rows = [{"treatment": "A", "successes": 0, "trials": 20} for _ in range(3)] + [
        {"treatment": "B", "successes": s, "trials": 20} for s in (12, 14, 9)
    ]
    r = glm_binomial.analyse("CRD", rows)
    assert r.warnings and "separation" in r.warnings[0]
    assert r.row("Treatment").p_chisq < 0.001
    a = next(lv for lv in r.estimates[0].levels if lv.level == "A")
    assert a.estimate < 0.01 and a.low >= 0.0


def _textbook_split_plot_in_time(plots, series):
    """Gomez & Gomez (1984) split-plot-in-time sums of squares from cell means (RCBD, complete)."""
    plots_n = len(plots)
    y = np.array([[s[str(p["plotNo"])] for s in series] for p in plots])
    trts = sorted({p["treatment"] for p in plots})
    gm = y.mean()
    tmeans = y.mean(axis=0)
    within_total = float(((y - y.mean(axis=1, keepdims=True)) ** 2).sum())
    ss_time = plots_n * float(((tmeans - gm) ** 2).sum())
    ss_tt = 0.0
    for t in trts:
        rows = y[[p["treatment"] == t for p in plots]]
        r = rows.shape[0]
        ss_tt += r * float(((rows.mean(axis=0) - rows.mean() - tmeans + gm) ** 2).sum())
    return ss_time, ss_tt, within_total - ss_time - ss_tt


def test_repeated_measures_anova_matches_textbook_and_mixed_model():
    plots, series = REF["rm"]["plots"], REF["rm"]["series"]
    r = repeated.analyse("RCBD", plots, series, ["d30", "d60", "d90"])
    t = {x.source: x for x in r.anova.table}
    ss_time, ss_tt, ss_b = _textbook_split_plot_in_time(plots, series)
    assert t["Time"].ss == pytest.approx(ss_time, rel=1e-10)
    assert t["Time × Treatment"].ss == pytest.approx(ss_tt, rel=1e-10)
    assert t["Error (b): within plots"].ss == pytest.approx(ss_b, rel=1e-10)
    assert t["Error (b): within plots"].df == 24  # t(r − 1)(p − 1): Block × Time pooled
    assert t["Error (a): plots"].df == 9
    assert 1 / 2 <= r.anova.eps_gg <= r.anova.eps_hf <= 1  # ε bounds: 1/(k − 1) ≤ ε ≤ 1
    # With complete balanced data the REML mixed model's F tests equal the uncorrected ANOVA.
    m = {x.source: x for x in r.mixed.table}
    for src in ("Treatment", "Time", "Time × Treatment"):
        assert m[src].f == pytest.approx(t[src].f, rel=1e-6)
    assert (m["Treatment"].den_df, m["Time"].den_df) == (9, 24)


def test_greenhouse_geisser_matches_box_formula():
    plots, series = REF["rm"]["plots"], REF["rm"]["series"]
    r = repeated.analyse("RCBD", plots, series, ["d30", "d60", "d90"])
    y = np.array([[s[str(p["plotNo"])] for s in series] for p in plots])
    trts = sorted({p["treatment"] for p in plots})
    resid = np.vstack(
        [y[[p["treatment"] == t for p in plots]] - y[[p["treatment"] == t for p in plots]].mean(0) for t in trts]
    )
    S = resid.T @ resid / (len(plots) - len(trts))
    k = S.shape[0]
    md, ma, rm = np.trace(S) / k, S.mean(), S.mean(axis=1)
    gg = k**2 * (md - ma) ** 2 / ((k - 1) * ((S**2).sum() - 2 * k * (rm**2).sum() + k**2 * ma**2))
    assert r.anova.eps_gg == pytest.approx(gg, rel=1e-10)


def test_mixed_model_with_missing_values_matches_statsmodels_reml():
    plots, series = REF["rm"]["plots"], [dict(s) for s in REF["rm"]["series"]]
    for i, plot in [(2, "3"), (1, "8"), (2, "13")]:
        series[i].pop(plot)
    r = repeated.analyse("RCBD", plots, series, ["d30", "d60", "d90"])
    assert r.mixed.observations == 45
    assert r.anova.excluded == 3 and r.anova_note
    # statsmodels MixedLM(reml=True) on the same design matrix
    assert r.mixed.var_resid == pytest.approx(1.50472609, rel=2e-6)
    assert r.mixed.var_plot == pytest.approx(0.77694708, rel=2e-5)
    assert r.mixed.reml_loglik == pytest.approx(-73.365458, abs=1e-5)


def test_repeated_rejects_too_few_times_and_split_plot():
    plots = [{"plotNo": i, "treatment": "AB"[i % 2], "block": 1} for i in range(1, 7)]
    with pytest.raises(ModelError, match="at least two"):
        repeated.analyse("CRD", plots, [{"1": 1.0}], ["d1"])
    with pytest.raises(ModelError, match="CRD, RCBD"):
        repeated.analyse("Split_Plot", plots, [{}, {}], ["a", "b"])
    assert math.isfinite(
        repeated.analyse(
            "CRD",
            plots,
            [{str(i): float(i) for i in range(1, 7)}, {str(i): i * 1.5 + (i % 3) for i in range(1, 7)}],
            ["a", "b"],
        ).mixed.var_resid
    )
