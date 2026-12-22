"""Confidence intervals and ANOVA effect sizes against published and independent reference values."""

import pytest

from agroclimatic.science.anova import analyse
from agroclimatic.science.intervals import mean_ci, wilson


@pytest.mark.parametrize(
    "k, n, low, high",
    [  # Newcombe (1998) Statistics in Medicine 17:857–872, Table I, method 3 (Wilson score)
        (81, 263, 0.2553, 0.3662),
        (15, 148, 0.0624, 0.1605),
        (0, 20, 0.0000, 0.1611),
        (1, 29, 0.0061, 0.1718),
        (29, 29, 0.8830, 1.0000),
    ],
)
def test_wilson_interval_matches_newcombe_1998(k, n, low, high):
    ci = wilson(k, n)
    assert ci.low == pytest.approx(low, abs=5e-5) and ci.high == pytest.approx(high, abs=5e-5)
    assert ci.estimate == pytest.approx(k / n)


def test_wilson_edge_cases():
    assert wilson(5, 0) is None
    assert wilson(640, 1000).pct() == "64.0 % (95 % CI 61.0–66.9)"


def test_mean_ci_uses_the_t_distribution():
    m = mean_ci([1, 2, 3, 4, 5])
    assert (m.mean, m.n) == (3.0, 5)
    assert m.sd == pytest.approx(1.5811388, rel=1e-7) and m.se == pytest.approx(0.7071068, rel=1e-7)
    # t(0.975, 4) = 2.776445
    assert m.low == pytest.approx(3 - 2.776445 * 0.7071068, rel=1e-6)
    assert mean_ci([4.2]).sd is None and mean_ci([]) is None


# Fixed 3 × 2 factorial in 3 blocks; reference values from statsmodels 0.15 OLS + anova_lm (type I SS,
# balanced data) with η²p = SS/(SS + SS_res), ω²p = (SS − df·MS_res)/(SS + (N − df)·MS_res).
FACTORIAL = [12.1, 14.3, 13.0, 16.8, 15.2, 19.9, 11.4, 13.9, 12.2, 15.1, 14.8, 18.7, 13.0, 15.6, 13.8, 17.2, 16.1, 21.0]
REFERENCE = {
    "Factor A": (56.43111111111119, 351.717451523546, 0.9859833042127742, 0.9749803631659197),
    "Factor B": (53.04500000000001, 661.2257617728529, 0.9851018828991489, 0.9734601647201534),
    "A × B": (3.2133333333333236, 20.02770083102486, 0.8002213613724399, 0.6788891085194695),
}


def test_factorial_effect_sizes_match_statsmodels():
    obs, i = [], 0
    for b in range(3):
        for a in range(3):
            for c in range(2):
                obs.append({"treatment": f"A{a}", "subTreatment": f"B{c}", "block": f"R{b}", "value": FACTORIAL[i]})
                i += 1
    res = analyse("Factorial", obs)
    for source, (ss, f, eta, omega) in REFERENCE.items():
        row = res.row(source)
        assert row.ss == pytest.approx(ss, rel=1e-9) and row.f == pytest.approx(f, rel=1e-9)
        assert row.partial_eta2 == pytest.approx(eta, rel=1e-9)
        assert row.partial_omega2 == pytest.approx(omega, rel=1e-9)
    assert res.row("Block").partial_eta2 is None  # no effect size for blocking terms


def test_crd_effect_sizes_are_the_classical_eta_and_omega_squared():
    obs = [
        {"treatment": t, "value": v} for t, vs in {"a": [4, 5, 6], "b": [6, 7, 8], "c": [9, 9, 10]}.items() for v in vs
    ]
    res = analyse("CRD", obs)
    trt, mse, total = res.row("Treatment"), res.row("Residual").ms, res.row("Total").ss
    assert trt.partial_eta2 == pytest.approx(trt.ss / total)
    assert trt.partial_omega2 == pytest.approx((trt.ss - trt.df * mse) / (total + mse))  # Hays (1963)


def test_split_plot_reports_eta_but_not_omega():
    obs = []
    for r in range(3):
        for a in range(2):
            for b in range(2):
                obs.append(
                    {
                        "block": f"R{r}",
                        "treatment": f"A{a}",
                        "subTreatment": f"B{b}",
                        "value": 10 + a + 2 * b + r * 0.5 + (r * a + b) % 3 * 0.3,
                    }
                )
    res = analyse("Split_Plot", obs)
    assert res.row("Sub-plot (B)").partial_eta2 is not None and res.row("Sub-plot (B)").partial_omega2 is None


def test_published_reference_values_script_passes(capsys):
    import runpy
    from pathlib import Path

    mod = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "validate_accuracy.py"))
    assert mod["main"]() == 0
    assert "29 of 29 checks within tolerance" in capsys.readouterr().out
