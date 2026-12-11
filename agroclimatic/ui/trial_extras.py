"""Extra analyses on the experiment page: rank tests, covariance analysis, regression and a replicate planner."""

from __future__ import annotations

import math

import pandas as pd
import streamlit as st

from agroclimatic.science.ancova import ancova, regression
from agroclimatic.science.anova import AnalysisError
from agroclimatic.science.nonparametric import friedman, kruskal_dunn
from agroclimatic.science.power import anova_power, replicates_for
from agroclimatic.science.trial_records import plots_of
from agroclimatic.ui import charts
from agroclimatic.ui.common import row


def _p(p):
    return "" if p is None else ("< 0.001" if p < 0.001 else f"{p:.3f}")


def _g(v, d=4):
    return float("nan") if v is None or not math.isfinite(v) else float(f"{v:.{d}g}")


def _name(v: dict) -> str:
    return v["name"] + (f" ({v['unit']})" if v.get("unit") else "")


def rank_tests(exp: dict, obs: list[dict], label) -> None:
    """Kruskal–Wallis with Dunn's test (CRD) or Friedman's test (RCBD) on the raw values."""
    design = exp["designType"]
    try:
        if design == "CRD":
            groups: dict[str, list[float]] = {}
            for o in obs:
                groups.setdefault(o["treatment"], []).append(o["value"])
            r = kruskal_dunn(groups)
        elif design == "RCBD":
            blocks: dict = {}
            for o in obs:
                blocks.setdefault(o["block"], {})[o["treatment"]] = o["value"]
            r = friedman(blocks, list(exp["treatments"]))
        else:
            st.caption(
                "Rank-based tests are offered for CRD (Kruskal–Wallis) and RCBD (Friedman) trials. For other "
                "designs, try a transformation instead."
            )
            return
    except AnalysisError as e:
        st.info(str(e), icon=":material/info:")
        return
    stat = "H" if r.name == "Kruskal–Wallis" else "χ²"
    st.markdown(f"**{r.name}**: {stat} = {r.statistic:.3f}, df = {r.df}, p = {_p(r.p)}")
    st.dataframe(
        pd.DataFrame(
            [
                {"Treatment": label(lvl), "Median": _g(med), "n": n} | ({"Group": r.letters[lvl]} if r.letters else {})
                for lvl, med, n in r.medians
            ]
        ),
        hide_index=True,
        placeholder="",
    )
    if r.name == "Kruskal–Wallis":
        st.caption(
            "Groups from Dunn's test with Holm-adjusted p-values (α = 0.05); medians sharing a letter do not "
            "differ. Rank tests compare distributions without assuming normality, at some cost in power."
        )
    else:
        st.caption(
            f"Uses the {r.medians[0][2]} blocks that have every treatment. Friedman's test ranks treatments "
            "within each block; with few blocks there is too little information for pairwise tests, so none are "
            "shown."
        )


def covariance(exp: dict, var: dict, others: list[dict], label) -> None:
    """ANCOVA of `var` adjusted for another recorded variable."""
    if exp["designType"] not in ("CRD", "RCBD"):
        st.caption("Covariance analysis is offered for CRD and RCBD trials.")
        return
    if not others:
        st.caption("Record a second variable (e.g. initial height) to use it as a covariate.")
        return
    cov = st.selectbox(
        "Covariate",
        [v["id"] for v in others],
        format_func=lambda i: _name(next(v for v in others if v["id"] == i)),
        key=f"cov-{var['id']}",
    )
    x = next(v for v in others if v["id"] == cov)
    rows = [
        {"block": p["block"], "treatment": p["treatment"], "x": x["values"][k], "value": var["values"][k]}
        for p in plots_of(exp)
        if (k := str(p["plotNo"])) in var["values"] and k in x["values"]
    ]
    try:
        r = ancova(exp["designType"], rows)
    except AnalysisError as e:
        st.info(str(e), icon=":material/info:")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Source": "Treatment (adjusted)",
                    "df": r.df_treatment,
                    "F": _g(r.f_treatment, 3),
                    "p": _p(r.p_treatment),
                },
                {"Source": f"Covariate: {x['name']}", "df": 1, "F": _g(r.f_covariate, 3), "p": _p(r.p_covariate)},
                {"Source": "Residual", "df": r.df_resid, "F": float("nan"), "p": ""},
            ]
        ),
        hide_index=True,
        placeholder="",
    )
    st.caption(f"Common slope b = {_g(r.beta)} per unit of {x['name']} · error mean square {_g(r.mse)}")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Treatment": label(m.level),
                    "Mean": _g(m.mean),
                    "Covariate mean": _g(m.covariate_mean),
                    "Adjusted mean": _g(m.adjusted),
                    "n": m.n,
                    "Group": m.letters,
                }
                for m in r.means
            ]
        ),
        hide_index=True,
        placeholder="",
    )
    st.caption(
        "Means adjusted to the overall covariate mean; groups from Tukey–Kramer tests on adjusted means (α = 0.05). "
        "Use a covariate measured before treatments took effect (e.g. initial size), or one the treatments cannot "
        "change; otherwise the adjustment removes part of the treatment effect."
    )
    if r.slopes_p is not None and r.slopes_p < 0.05:
        st.warning(
            f"The slopes differ between treatments (p {_p(r.slopes_p)}), so a common adjustment is not appropriate.",
            icon=":material/warning:",
        )


def scatter_fit(exp: dict, var: dict, others: list[dict]) -> None:
    """Linear regression of `var` on another variable, plot by plot."""
    if not others:
        st.caption("Record a second variable to relate the two.")
        return
    xid = st.selectbox(
        "x variable",
        [v["id"] for v in others],
        format_func=lambda i: _name(next(v for v in others if v["id"] == i)),
        key=f"reg-{var['id']}",
    )
    x = next(v for v in others if v["id"] == xid)
    keys = [k for p in plots_of(exp) if (k := str(p["plotNo"])) in var["values"] and k in x["values"]]
    xs = [x["values"][k] for k in keys]
    ys = [var["values"][k] for k in keys]
    try:
        r = regression(xs, ys)
    except AnalysisError as e:
        st.info(str(e), icon=":material/info:")
        return
    lo, hi = min(xs), max(xs)
    charts.show(
        charts.scatter(
            xs, ys, _name(x), _name(var), ref_line=((lo, r.intercept + r.slope * lo), (hi, r.intercept + r.slope * hi))
        )
    )
    m = row(4)
    m[0].metric("Slope", f"{_g(r.slope)}")
    m[1].metric("R²", f"{r.r2:.3f}")
    m[2].metric("p (slope)", _p(r.p))
    m[3].metric("Spearman ρ", f"{r.spearman_rho:.3f}")
    st.caption(
        f"{var['name']} = {_g(r.intercept)} + {_g(r.slope)} × {x['name']} · 95 % CI for the slope "
        f"{_g(r.slope_ci[0])} to {_g(r.slope_ci[1])} · n = {r.n} plots · Spearman p {_p(r.spearman_p)}. "
        "Plots from different treatments are pooled, so the line describes the trial as a whole."
    )


def replicate_planner() -> None:
    """How many replicates a CRD or RCBD needs to detect a given difference."""
    st.caption(
        "Power is the chance that the ANOVA detects a real difference. It is worked out for the hardest case: "
        "two treatments differ by the difference you enter and the others lie midway between them."
    )
    c = row(3)
    t = int(c[0].number_input("Treatments", min_value=2, max_value=60, value=4, step=1, key="pw-t"))
    design = c[1].selectbox(
        "Design", ["RCBD", "CRD"], format_func={"RCBD": "RCBD (blocks)", "CRD": "CRD"}.get, key="pw-d"
    )
    alpha = c[2].selectbox("Significance level α", [0.05, 0.01], key="pw-a")
    c = row(3)
    delta = c[0].number_input(
        "Smallest difference worth detecting",
        min_value=0.0,
        value=2.0,
        step=0.5,
        format="%g",
        key="pw-delta",
        help="In the units of the variable, e.g. 2 cm of height.",
    )
    sd = c[1].number_input(
        "Expected standard deviation",
        min_value=0.0,
        value=1.5,
        step=0.1,
        format="%g",
        key="pw-sd",
        help="Plot-to-plot SD: √(error mean square) from an earlier trial, or the SD within one treatment.",
    )
    target = c[2].selectbox("Target power", [0.8, 0.9], format_func=lambda v: f"{v:.0%}", key="pw-target")
    if delta <= 0 or sd <= 0:
        st.info("Enter a difference and a standard deviation above zero.")
        return
    need = replicates_for(t, delta, sd, design, alpha, target)
    if need is None:
        st.warning("More than 200 replicates would be needed; consider a larger difference or reducing variation.")
        return
    word = "blocks" if design == "RCBD" else "replicates per treatment"
    st.metric(f"Needed: {word}", need, help=f"Gives at least {target:.0%} power at α = {alpha}.")
    rs = sorted({2, 3, 4, 5, 6, 8, 10, need, need + 2})
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Replicates": r,
                    "Plots": r * t,
                    "Power": f"{anova_power(t, r, delta, sd, design, alpha):.0%}",
                }
                for r in rs
            ]
        ),
        hide_index=True,
    )
    st.caption(
        "For a two-factor factorial, count every A × B combination as a treatment; main effects are then tested "
        "with more replication than this. Based on the noncentral F distribution (Cohen 1988)."
    )
