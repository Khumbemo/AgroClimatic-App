# Generates tests/stats2-reference.json (factorial ANOVA, ANCOVA, Dunn's test, ANOVA power) with
# statsmodels and scikit-posthocs:
#   pip install numpy pandas scipy statsmodels scikit-posthocs
#   python scripts/stats2_reference.py > tests/stats2-reference.json
import itertools
import json

import numpy as np
import pandas as pd
import scikit_posthocs as sp
import statsmodels.formula.api as smf
from scipy import stats
from statsmodels.stats.anova import anova_lm
from statsmodels.stats.power import FTestAnovaPower

rng = np.random.default_rng(1125)
out = {}

# Two-factor factorial in 3 blocks: substrate (3) × fertiliser (2)
A, B = ["Peat", "Coir", "Bark"], ["Low N", "High N"]
eff_a = {"Peat": 0, "Coir": 1.0, "Bark": -1.5}
eff_b = {"Low N": 0, "High N": 2.0}
rows = []
for blk in range(1, 4):
    for a in A:
        for b in B:
            inter = 1.2 if (a, b) == ("Coir", "High N") else 0
            rows.append({"block": blk, "treatment": a, "subTreatment": b,
                         "value": round(15 + eff_a[a] + eff_b[b] + inter + 0.4 * blk + rng.normal(0, 0.6), 2)})
df = pd.DataFrame(rows)
fit = smf.ols("value ~ C(block) + C(treatment) * C(subTreatment)", df).fit()
t = anova_lm(fit)
mse, dfe = float(t.loc["Residual", "mean_sq"]), float(t.loc["Residual", "df"])


def tukey(col, n):
    means = df.groupby(col)["value"].mean().to_dict()
    k = len(means)
    return [[a, b, float(stats.studentized_range.sf(abs(means[a] - means[b]) / np.sqrt(mse / n), k, dfe))]
            for a, b in itertools.combinations(sorted(means), 2)]


df["combo"] = df.treatment + " · " + df.subTreatment
out["factorial"] = {
    "obs": rows,
    "ss": [float(t.loc[k, "sum_sq"]) for k in ["C(block)", "C(treatment)", "C(subTreatment)", "C(treatment):C(subTreatment)", "Residual"]],
    "df": [float(t.loc[k, "df"]) for k in ["C(block)", "C(treatment)", "C(subTreatment)", "C(treatment):C(subTreatment)", "Residual"]],
    "p": [float(t.loc[k, "PR(>F)"]) for k in ["C(treatment)", "C(subTreatment)", "C(treatment):C(subTreatment)"]],
    "tukeyA": tukey("treatment", 6), "tukeyB": tukey("subTreatment", 9), "tukeyAB": tukey("combo", 3),
}

def _contrast(fit, a, b):
    """Contrast vector for treatment a minus treatment b (treatment coding, T1 is the reference)."""
    c = np.zeros(len(fit.params))
    for level, sign in ((a, 1), (b, -1)):
        name = f"C(treatment)[T.{level}]"
        if name in fit.params.index:
            c[list(fit.params.index).index(name)] += sign
    return c


# ANCOVA: initial height as covariate
for design in ("CRD", "RCBD"):
    rows = []
    for blk in range(1, 5):
        for trt, e in {"T1": 0, "T2": 1.5, "T3": 3.0}.items():
            x = round(rng.normal(10, 1.5), 2)
            y = round(5 + e + 0.8 * x + (0.5 * blk if design == "RCBD" else 0) + rng.normal(0, 0.7), 2)
            rows.append({"block": blk if design == "RCBD" else 1, "treatment": trt, "x": x, "value": y})
    d = pd.DataFrame(rows)
    formula = "value ~ C(treatment) + x" + (" + C(block)" if design == "RCBD" else "")
    fit = smf.ols(formula, d).fit()
    t2 = anova_lm(fit, typ=2)
    beta = float(fit.params["x"])
    adj = {k: float(g.value.mean() - beta * (g.x.mean() - d.x.mean())) for k, g in d.groupby("treatment")}
    out[f"ancova_{design}"] = {
        "obs": rows, "beta": beta, "adjusted": adj,
        "f_treatment": float(t2.loc["C(treatment)", "F"]), "p_treatment": float(t2.loc["C(treatment)", "PR(>F)"]),
        "f_covariate": float(t2.loc["x", "F"]), "p_covariate": float(t2.loc["x", "PR(>F)"]),
        "df_resid": float(fit.df_resid), "mse": float(fit.mse_resid),
        # SE of each difference between adjusted means, from the fitted model's covariance matrix
        "se_diff": [[a, b, float(np.sqrt(fit.t_test(_contrast(fit, a, b)).sd.item()**2))]
                    for a, b in itertools.combinations(sorted(adj), 2)],
    }

# Kruskal–Wallis with Dunn's test (Holm) — includes ties
groups = {"A": [3, 5, 4, 6, 5, 7], "B": [8, 9, 7, 10, 9, 11], "C": [4, 5, 5, 6, 3, 4], "D": [12, 9, 10, 13, 11, 10]}
long = pd.DataFrame([{"g": g, "v": v} for g, vs in groups.items() for v in vs])
dunn = sp.posthoc_dunn(long, val_col="v", group_col="g", p_adjust="holm")
kw = stats.kruskal(*groups.values())
out["kruskal"] = {"groups": groups, "H": float(kw.statistic), "p": float(kw.pvalue),
                  "dunn_holm": [[a, b, float(dunn.loc[a, b])] for a, b in itertools.combinations(sorted(groups), 2)]}

# Friedman (blocks × treatments)
block_data = [[5.1, 6.2, 4.8, 7.0], [4.9, 6.8, 5.0, 7.4], [5.6, 6.1, 5.2, 6.9], [5.0, 7.1, 4.7, 7.8], [5.3, 6.4, 5.5, 7.2]]
fr = stats.friedmanchisquare(*np.array(block_data).T)
out["friedman"] = {"blocks": block_data, "chi2": float(fr.statistic), "p": float(fr.pvalue)}

# Power of one-way ANOVA (CRD), least-favourable configuration: two means Δ apart, others at the middle
power = []
for t_, r, delta, sd in [(4, 4, 2.0, 1.5), (3, 6, 1.0, 1.0), (5, 3, 3.0, 2.0), (6, 10, 0.8, 1.2)]:
    f = np.sqrt(delta**2 / (2 * t_ * sd**2))
    power.append([t_, r, delta, sd, float(FTestAnovaPower().power(effect_size=f, nobs=t_ * r, alpha=0.05, k_groups=t_))])
out["power_crd"] = power
print(json.dumps(out, default=float))
