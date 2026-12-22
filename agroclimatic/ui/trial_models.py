"""Experiment page sections: binomial model for counts, and repeated measurements over time."""

from __future__ import annotations

import math

import pandas as pd
import streamlit as st

from agroclimatic.science import glm_binomial, repeated
from agroclimatic.science.design_matrix import ModelError
from agroclimatic.science.trial_records import plots_of
from agroclimatic.ui import charts
from agroclimatic.ui.common import row


def _p(p):
    return "" if p is None else ("< 0.001" if p < 0.001 else f"{p:.3f}")


def _g(v, d=4):
    return float("nan") if v is None or not math.isfinite(v) else float(f"{v:.{d}g}")


def _name(v: dict) -> str:
    return v["name"] + (f" ({v['unit']})" if v.get("unit") else "")


def _combo_label(label, text: str) -> str:
    return " · ".join(label(part) for part in text.split(" · "))


def binomial_section(exp: dict, variables: list[dict], label) -> None:
    """Logistic model for counts out of a total per plot (germinated of sown, alive of planted)."""
    st.caption(
        "For counts out of a known total on each plot, such as seeds germinated out of seeds sown or seedlings "
        "alive out of seedlings planted. The model works on the counts themselves, so it respects the 0–100 % "
        "limits and the extra uncertainty of small totals; this is preferred over ANOVA on percentages "
        "(Warton & Hui 2011)."
    )
    if exp["designType"] == "Split_Plot":
        st.info(
            "Split-plot counts need a generalised linear mixed model (main plots as a random effect), which "
            "this app does not fit. Use R (lme4::glmer) for split-plot germination counts."
        )
        return
    if not variables:
        st.caption("Record the counts as variables first (e.g. “Germinated”).")
        return
    names = {v["id"]: _name(v) for v in variables}
    c = row(2)
    succ_id = c[0].selectbox(
        "Count (successes)", list(names), format_func=names.get, key=f"bin-s-{exp['id']}", help="E.g. seeds germinated"
    )
    total_opts = ["fixed", *[i for i in names if i != succ_id]]
    total_id = c[1].selectbox(
        "Out of (total)",
        total_opts,
        format_func=lambda o: "The same number on every plot" if o == "fixed" else names[o],
        key=f"bin-t-{exp['id']}",
        help="E.g. seeds sown per plot",
    )
    fixed = None
    if total_id == "fixed":
        fixed = st.number_input(
            "Total per plot", min_value=1, step=1, value=None, placeholder="50", key=f"bin-n-{exp['id']}"
        )
        if fixed is None:
            st.caption("Enter how many seeds or seedlings each plot started with.")
            return
    succ = next(v for v in variables if v["id"] == succ_id)
    tot = None if total_id == "fixed" else next(v for v in variables if v["id"] == total_id)
    units = []
    for p in plots_of(exp):
        key = str(p["plotNo"])
        s = succ["values"].get(key)
        t = fixed if tot is None else tot["values"].get(key)
        if s is not None and t is not None:
            units.append({**p, "successes": s, "trials": t})
    try:
        r = glm_binomial.analyse(exp["designType"], units)
    except ModelError as e:
        st.info(str(e))
        return
    st.markdown("**Analysis of deviance** · logistic regression, Type II likelihood-ratio tests")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Source": t.source,
                    "df": t.df,
                    "Deviance (χ²)": _g(t.deviance),
                    "p (χ²)": _p(t.p_chisq),
                    "F (quasi)": _g(t.f, 3) if t.f is not None else None,
                    "p (F)": _p(t.p_f),
                }
                for t in r.table
            ]
            + [
                {
                    "Source": "Residual",
                    "df": r.residual_df,
                    "Deviance (χ²)": _g(r.residual_deviance),
                    "p (χ²)": "",
                    "F (quasi)": None,
                    "p (F)": "",
                }
            ]
        ),
        hide_index=True,
        placeholder="",
    )
    disp = (
        f"dispersion φ = {r.dispersion:.2f}"
        + (
            " > 1: plots vary more than binomial sampling alone allows, so tests use quasi-binomial F and "
            "intervals are widened by √φ (use p (F))"
            if r.quasi
            else " ≤ 1: binomial χ² tests are used (use p (χ²))"
        )
        if r.dispersion is not None
        else "no residual df to estimate overdispersion; binomial χ² tests are used"
    )
    st.caption(f"{r.units} plots · {r.successes} of {r.trials} ({100 * r.successes / r.trials:.1f} %) · {disp}.")
    for w in r.warnings:
        st.warning(w)
    for est in r.estimates:
        st.markdown(f"**{est.term}: estimated percentages** · 95 % intervals, Holm-adjusted comparisons")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Level": _combo_label(label, lv.level),
                        "Plots": lv.units,
                        "Observed": f"{lv.successes}/{lv.trials}",
                        "Estimate %": round(lv.estimate, 1),
                        "95 % CI": f"{lv.low:.1f}–{lv.high:.1f}",
                        "Group": lv.letters if est.p < 0.05 else "",
                    }
                    for lv in sorted(est.levels, key=lambda x: -x.estimate)
                ]
            ),
            hide_index=True,
        )
        if est.p >= 0.05:
            st.caption(f"{est.term} is not significant (p {_p(est.p)}), so no groups are shown.")
        with st.expander(f"{est.term}: odds ratios"):
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Comparison": f"{_combo_label(label, pr.a)} vs {_combo_label(label, pr.b)}",
                            "Odds ratio": _g(pr.odds_ratio, 3),
                            "p (Holm)": _p(pr.p),
                        }
                        for pr in est.pairs
                    ]
                ),
                hide_index=True,
            )
            st.caption("Odds ratio > 1: the first level has higher odds of success than the second.")
    st.caption(
        "Estimates average over blocks with equal weight and are back-transformed from the logit scale. "
        "Levels sharing a letter do not differ (Holm-adjusted p ≥ 0.05). Method: maximum-likelihood logistic "
        "regression (McCullagh & Nelder 1989); overdispersion by Pearson χ²/df."
    )


def repeated_section(exp: dict, variables: list[dict], label) -> None:
    """Repeated-measures ANOVA and REML mixed model for the same variable recorded at several times."""
    st.caption(
        "For the same plots measured at several times, e.g. height at 30, 60 and 90 days. Record each time as "
        "its own variable, then choose them here in time order. Measurements of one plot are correlated, so "
        "the analysis tests Time and Time × treatment within plots."
    )
    if exp["designType"] == "Split_Plot":
        st.info("Repeated measurements in split-plot trials need a three-stratum model, which this app does not fit.")
        return
    if len(variables) < 2:
        st.caption("Record at least two variables (one per measurement time) first.")
        return
    names = {v["id"]: _name(v) for v in variables}
    chosen = st.multiselect(
        "Measurement times, earliest first",
        list(names),
        format_func=names.get,
        key=f"rm-{exp['id']}",
        placeholder="Choose two or more variables",
    )
    if len(chosen) < 2:
        return
    vs = [next(v for v in variables if v["id"] == i) for i in chosen]
    units = {v.get("unit", "") for v in vs}
    if len(units) > 1:
        st.warning("The chosen variables have different units. Choose the same measurement at different times.")
    try:
        r = repeated.analyse(exp["designType"], plots_of(exp), [v["values"] for v in vs], [v["name"] for v in vs])
    except ModelError as e:
        st.info(str(e))
        return
    unit = next(iter(units)) if len(units) == 1 else ""
    groups = list(dict.fromkeys(m.group for m in r.means))
    charts.show(
        charts.lines(
            r.time_labels,
            {
                _combo_label(label, g): [
                    next((m.mean for m in r.means if m.group == g and m.time == t), None) for t in r.time_labels
                ]
                for g in groups
            },
            f"Mean ({unit})" if unit else "Mean",
            hover_unit=f" {unit}" if unit else "",
            height=280,
        )
    )
    if r.anova:
        a = r.anova
        st.markdown("**Repeated-measures ANOVA** · split-plot in time")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Source": x.source,
                        "df": x.df,
                        "SS": _g(x.ss),
                        "MS": _g(x.ms),
                        "F": _g(x.f, 3) if x.f is not None else None,
                        "p": _p(x.p),
                        "p (G–G)": _p(x.p_gg),
                        "p (H–F)": _p(x.p_hf),
                        "Error term": x.error_term or "",
                    }
                    for x in a.table
                ]
            ),
            hide_index=True,
            placeholder="",
        )
        advice = (
            "sphericity holds well enough; the uncorrected p is acceptable"
            if a.eps_gg >= 0.95
            else (
                "use the Greenhouse–Geisser p (ε < 0.75)"
                if a.eps_gg < 0.75
                else "use the Huynh–Feldt p (ε ≥ 0.75; Girden 1992)"
            )
        )
        st.caption(
            f"{a.plots} plots × {a.times} times · sphericity ε: Greenhouse–Geisser {a.eps_gg:.3f}, "
            f"Huynh–Feldt {a.eps_hf:.3f} — {advice}. Between-plot terms use plot means against error (a); "
            "Time terms use error (b), which includes Block × Time."
        )
    if r.anova_note:
        st.caption(r.anova_note)
    m = r.mixed
    st.markdown("**Linear mixed model** · REML, random intercept per plot")
    st.dataframe(
        pd.DataFrame(
            [
                {"Source": x.source, "num df": x.num_df, "den df": x.den_df, "F": _g(x.f, 3), "p": _p(x.p)}
                for x in m.table
            ]
        ),
        hide_index=True,
    )
    st.caption(
        f"{m.observations} values from {m.plots} plots · plot variance {_g(m.var_plot, 3)}, residual variance "
        f"{_g(m.var_resid, 3)}, intra-plot correlation {m.icc:.2f} · Wald F tests (Type III) with between–within "
        "df. The mixed model keeps plots with a missing time; it assumes equal correlation between times "
        "(compound symmetry), so when ε is well below 1 prefer the corrected ANOVA p-values."
    )
    with st.expander("Means by treatment and time"):
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Treatment": _combo_label(label, x.group),
                        "Time": x.time,
                        "n": x.n,
                        "Mean": _g(x.mean),
                        "SE": _g(x.se, 3) if x.se is not None else None,
                    }
                    for x in r.means
                ]
            ),
            hide_index=True,
        )
