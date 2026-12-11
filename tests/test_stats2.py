"""Factorial ANOVA, ANCOVA, rank tests, power, transformations and germination curves.

Reference values from statsmodels 0.15 and scikit-posthocs 0.19 (scripts/stats2_reference.py)."""

import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from agroclimatic.science.ancova import ancova, regression
from agroclimatic.science.anova import AnalysisError, analyse
from agroclimatic.science.germination_curve import coolbear_t50, fit_log_logistic, log_logistic
from agroclimatic.science.nonparametric import friedman, holm, kruskal_dunn
from agroclimatic.science.power import anova_power, replicates_for
from agroclimatic.science.transforms import TransformError, back, forward
from agroclimatic.science.trial_design import design_problem, generate_layout

REF = json.loads((Path(__file__).parent / "stats2-reference.json").read_text())


def close(a, b, tol=1e-8):
    assert abs(a - b) <= tol * max(1, abs(b)), (a, b)


# ---------------------------------------------------------------------------
# Factorial
# ---------------------------------------------------------------------------


def test_factorial_anova_matches_statsmodels():
    f = REF["factorial"]
    r = analyse("Factorial", f["obs"])
    for source, ss, df in zip(["Block", "Factor A", "Factor B", "A × B", "Residual"], f["ss"], f["df"], strict=True):
        close(r.row(source).ss, ss)
        assert r.row(source).df == df
    for source, p in zip(["Factor A", "Factor B", "A × B"], f["p"], strict=True):
        close(r.row(source).p, p, 1e-7)
    for comp, key in zip(r.comparisons, ["tukeyA", "tukeyB", "tukeyAB"], strict=True):
        got = {frozenset((x.a, x.b)): x.p for x in comp.pairs}
        for a, b, p in f[key]:
            close(got[frozenset((a, b))], p, 1e-6)


def test_factorial_layout_has_every_combination_once_per_block():
    plots = generate_layout("Factorial", ["A1", "A2", "A3"], 4, 7, ["B1", "B2"])
    assert len(plots) == 24
    for blk in range(1, 5):
        combos = Counter((p["treatment"], p["subTreatment"]) for p in plots if p["block"] == blk)
        assert len(combos) == 6 and set(combos.values()) == {1}
    assert "factor B" in design_problem("Factorial", ["A", "B"], 3, ["x"])


def test_factorial_needs_complete_blocks():
    with pytest.raises(AnalysisError, match="every plot"):
        analyse("Factorial", REF["factorial"]["obs"][1:])


# ---------------------------------------------------------------------------
# ANCOVA and regression
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("design", ["CRD", "RCBD"])
def test_ancova_matches_statsmodels(design):
    ref = REF[f"ancova_{design}"]
    r = ancova(design, ref["obs"])
    close(r.beta, ref["beta"])
    close(r.f_treatment, ref["f_treatment"])
    close(r.p_treatment, ref["p_treatment"], 1e-7)
    close(r.f_covariate, ref["f_covariate"])
    close(r.p_covariate, ref["p_covariate"], 1e-7)
    assert r.df_resid == ref["df_resid"]
    close(r.mse, ref["mse"])
    for m in r.means:
        close(m.adjusted, ref["adjusted"][m.level])
    se = {frozenset((a, b)): s for a, b, _, s, _ in r.pairs}
    for a, b, s in ref["se_diff"]:
        close(se[frozenset((a, b))], s, 1e-7)
    assert r.slopes_p is not None and 0 <= r.slopes_p <= 1


def test_regression():
    x = [1, 2, 3, 4, 5]
    y = [2.1, 3.9, 6.2, 7.8, 10.1]
    r = regression(x, y)
    close(r.slope, 1.99)
    close(r.intercept, 0.05)
    assert r.r2 > 0.99 and r.slope_ci[0] < r.slope < r.slope_ci[1] and r.spearman_rho == pytest.approx(1)
    with pytest.raises(AnalysisError):
        regression([1, 1, 1], [1, 2, 3])


# ---------------------------------------------------------------------------
# Rank tests
# ---------------------------------------------------------------------------


def test_holm_adjustment():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_kruskal_wallis_and_dunn_match_scikit_posthocs():
    ref = REF["kruskal"]
    r = kruskal_dunn(ref["groups"])
    close(r.statistic, ref["H"])
    close(r.p, ref["p"], 1e-10)
    got = {frozenset((a, b)): p for a, b, p in r.pairs}
    for a, b, p in ref["dunn_holm"]:
        close(got[frozenset((a, b))], p, 1e-10)
    assert r.medians[0][0] == "D" and r.letters["D"] != r.letters["A"]


def test_friedman_matches_scipy():
    ref = REF["friedman"]
    blocks = {i: dict(zip("ABCD", row, strict=True)) for i, row in enumerate(ref["blocks"])}
    r = friedman(blocks, list("ABCD"))
    close(r.statistic, ref["chi2"])
    close(r.p, ref["p"], 1e-10)


# ---------------------------------------------------------------------------
# Power
# ---------------------------------------------------------------------------


def test_anova_power_matches_statsmodels():
    for t, r, delta, sd, p in REF["power_crd"]:
        close(anova_power(t, r, delta, sd, "CRD"), p, 1e-6)


def test_replicates_for_target_power():
    r = replicates_for(4, 2.0, 1.5, "RCBD")
    assert anova_power(4, r, 2.0, 1.5, "RCBD") >= 0.8 > anova_power(4, r - 1, 2.0, 1.5, "RCBD")
    assert anova_power(4, 10, 2.0, 1.5, "RCBD") < anova_power(4, 10, 2.0, 1.5, "CRD")  # fewer error df


# ---------------------------------------------------------------------------
# Transformations
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name,x", [("log10", 12.5), ("log10p1", 0), ("sqrt", 3), ("arcsine", 37.5), ("none", -2)])
def test_transforms_round_trip(name, x):
    assert back(name, forward(name, x)) == pytest.approx(x)


def test_transform_values_and_domain_errors():
    assert forward("arcsine", 50) == pytest.approx(45)
    assert forward("arcsine", 100) == pytest.approx(90)
    assert forward("log10", 100) == 2
    with pytest.raises(TransformError, match="above zero"):
        forward("log10", 0)
    with pytest.raises(TransformError, match="between 0 and 100"):
        forward("arcsine", 120)


# ---------------------------------------------------------------------------
# Germination curves
# ---------------------------------------------------------------------------


def counts_from(days_counts, sowing="2024-03-01"):
    from datetime import date, timedelta

    s = date.fromisoformat(sowing)
    return [{"date": (s + timedelta(days=d)).isoformat(), "count": n} for d, n in days_counts]


def test_coolbear_t50_hand_worked():
    # cumulative 10, 40, 70, 80 at days 3, 5, 7, 9 → N/2 = 40 is reached exactly at day 5
    assert coolbear_t50(counts_from([(3, 10), (5, 30), (7, 30), (9, 10)]), "2024-03-01") == pytest.approx(5)
    # cumulative 10, 30, 70, 80 → 40 lies between day 5 (30) and day 7 (70): 5 + (40 − 30)(2)/40 = 5.5
    assert coolbear_t50(counts_from([(3, 10), (5, 20), (7, 40), (9, 10)]), "2024-03-01") == pytest.approx(5.5)
    assert coolbear_t50([], "2024-03-01") is None


def test_log_logistic_fit_recovers_known_parameters():
    gmax, t50, b, sown = 82.0, 7.5, 5.0, 1000
    days = list(range(2, 22, 2))
    cum = [round(sown * float(log_logistic(d, gmax, t50, b)) / 100) for d in days]
    counts = counts_from([(d, c - p) for d, c, p in zip(days, cum, [0] + cum[:-1], strict=True)])
    fit = fit_log_logistic(counts, "2024-03-01", sown)
    assert fit.gmax == pytest.approx(gmax, abs=0.5)
    assert fit.t50 == pytest.approx(t50, abs=0.1)
    assert fit.b == pytest.approx(b, rel=0.05)
    assert fit.r2 > 0.999
    assert fit.t10 == pytest.approx(fit.t50 * (1 / 9) ** (1 / fit.b), rel=1e-9)
    assert fit.uniformity == pytest.approx(fit.t90 - fit.t10)
    assert fit_log_logistic(counts[:4], "2024-03-01", sown) is None  # too few counts


def test_log_logistic_fit_with_noise_is_close():
    rng = np.random.default_rng(3)
    days = list(range(1, 25))
    true = [400 * float(log_logistic(d, 70, 9, 4)) / 100 for d in days]
    cum = np.maximum.accumulate([max(0, round(v + rng.normal(0, 3))) for v in true])
    counts = counts_from([(d, int(c - p)) for d, c, p in zip(days, cum, [0, *cum[:-1]], strict=True)])
    fit = fit_log_logistic(counts, "2024-03-01", 400)
    assert math.isclose(fit.t50, 9, rel_tol=0.08) and math.isclose(fit.gmax, 70, rel_tol=0.05)
