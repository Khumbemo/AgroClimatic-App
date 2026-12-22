"""Report contents for a batch, an experiment, a field survey and the whole nursery."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

import scipy

from ..data.store import Store
from ..science import vegetation as veg
from ..science.anova import AnalysisError, analyse
from ..science.calculations import (
    VPD_BANDS,
    cumulative_germination,
    daily_light_integral,
    days_after_sowing,
    dickson_quality_index,
    germination_energy,
    germination_percent,
    germination_speed_index,
    growing_degree_days,
    mean_germination_time,
    reading_vpd,
    relative_growth_rate,
    sturdiness_quotient,
    vpd_band,
)
from ..science.germination_curve import coolbear_t50, fit_log_logistic
from ..science.intervals import mean_ci, wilson
from ..science.sampling import METHODS, QUADRAT_METHODS
from ..science.trial_design import DESIGN_LABELS
from ..science.trial_records import observations, plots_of
from . import figures
from .model import Bullets, Figure, Heading, Para, Report, Table
from .references import reference_list


def _p(p: float | None) -> str:
    return "–" if p is None else ("< 0.001" if p < 0.001 else f"{p:.3f}")


def _species(store: Store, species_id: str | None) -> str:
    sp = store.get("species", species_id) if species_id else None
    return sp["botanicalName"] if sp else "species not set"


# ---------------------------------------------------------------------------
# Batch
# ---------------------------------------------------------------------------


def batch_report(store: Store, batch_id: str) -> Report:
    b = store.get("batches", batch_id)
    if b is None:
        raise KeyError("That batch no longer exists.")
    sown, sowing = b.get("seedsSown") or 0, b.get("sowingDate")
    lot = store.get("seedLots", b["seedLotId"]) if b.get("seedLotId") else None
    r = Report(f"Batch {b['batchNumber']}", f"{_species(store, b.get('speciesId'))} · stage: {b['status']}")
    r.add(
        Heading("Sowing record"),
        Table(
            ["Item", "Value"],
            [
                ["Sowing date", sowing],
                ["Seeds sown", sown or None],
                ["Seed lot", lot["lotNumber"] if lot else None],
                ["Bed / tray", b.get("bedTrayNumber")],
                ["Substrate", b.get("substrateMix")],
                ["Area sown (m²)", b.get("areaSownM2")],
                ["Notes", b.get("notes")],
            ],
        ),
    )

    counts = sorted(
        (c for c in store.list("germinationCounts") if c.get("batchId") == batch_id), key=lambda c: c["date"]
    )
    r.add(Heading("Germination"))
    if counts:

        def d(v, n=1):
            return None if v is None else f"{v:.{n}f}"

        rows = [["Germination (%)", d(germination_percent(counts, sown))]]
        ci = wilson(sum(c["count"] for c in counts), sown) if sown else None
        if ci:
            rows.append(["95 % confidence interval (Wilson)", f"{ci.low * 100:.1f}–{ci.high * 100:.1f} %"])
        if sowing:
            rows += [
                ["Mean germination time (days)", d(mean_germination_time(counts, sowing), 2)],
                ["Germination speed index (seeds d⁻¹)", d(germination_speed_index(counts, sowing), 2)],
                ["Germination energy, day 7 (%)", d(germination_energy(counts, sown, sowing, 7))],
                ["T50, interpolated (days)", d(coolbear_t50(counts, sowing), 2)],
            ]
            fit = fit_log_logistic(counts, sowing, sown) if sown else None
            if fit:
                rows += [
                    ["Fitted maximum germination (%)", d(fit.gmax)],
                    ["Fitted T50 (days)", d(fit.t50, 2)],
                    ["Uniformity, t10 to t90 (days)", d(fit.uniformity, 2)],
                    ["Curve fit R²", d(fit.r2, 3)],
                ]
        r.add(Table(["Index", "Value"], rows, f"{sum(c['count'] for c in counts)} germinants in {len(counts)} counts."))
        if sown:
            x = [days_after_sowing(c["date"], sowing) if sowing else c["date"] for c in counts]
            r.add(
                Figure(
                    figures.lines(
                        x,
                        {"Cumulative": cumulative_germination(counts, sown)},
                        "Germination (% of sown)",
                        "Days after sowing" if sowing else "Date",
                    ),
                    "Cumulative germination.",
                )
            )
    else:
        r.add(Para("No germination counts recorded."))

    growth = sorted(
        (g for g in store.list("growthMeasurements") if g.get("batchId") == batch_id), key=lambda g: g["date"]
    )
    r.add(Heading("Growth and seedling quality"))
    if growth:
        r.add(
            Table(
                ["Date", "n", "Height (cm)", "RCD (mm)", "H/D", "Shoot dry (g)", "Root dry (g)", "DQI"],
                [
                    [
                        g["date"],
                        g["sampleSize"],
                        g["avgHeightCm"],
                        g["avgRCDmm"],
                        None if (hd := sturdiness_quotient(g["avgHeightCm"], g["avgRCDmm"])) is None else round(hd, 2),
                        g.get("shootDryWeight"),
                        g.get("rootDryWeight"),
                        dickson_quality_index(g["avgHeightCm"], g["avgRCDmm"], g["shootDryWeight"], g["rootDryWeight"])
                        if g.get("shootDryWeight") and g.get("rootDryWeight")
                        else None,
                    ]
                    for g in growth
                ],
            )
        )
        span = days_after_sowing(growth[-1]["date"], growth[0]["date"])
        if span > 0:
            rgr = relative_growth_rate(growth[0]["avgHeightCm"], growth[-1]["avgHeightCm"], span)
            r.add(
                Para(
                    f"Relative height growth rate: {rgr:.4f} cm cm⁻¹ d⁻¹ over {span} days "
                    f"({growth[0]['date']} to {growth[-1]['date']}), from sample means."
                )
            )
        if len(growth) >= 2:
            r.add(
                Figure(
                    figures.lines(
                        [g["date"] for g in growth], {"Height": [g["avgHeightCm"] for g in growth]}, "Mean height (cm)"
                    ),
                    "Mean seedling height.",
                )
            )
    else:
        r.add(Para("No growth measurements recorded."))

    deaths = [m for m in store.list("mortalityEvents") if m.get("batchId") == batch_id]
    r.add(Heading("Mortality"))
    if deaths:
        germinated = sum(c["count"] for c in counts)
        base = germinated or sown
        dead = sum(m["count"] for m in deaths)
        causes = Counter()
        for m in deaths:
            causes[m["causeCode"]] += m["count"]
        if base:
            ci = wilson(base - dead, base)
            r.add(
                Para(
                    f"Survival {ci.estimate * 100:.1f} % (95 % CI {ci.low * 100:.1f}–{ci.high * 100:.1f} %, Wilson): "
                    f"{dead} deaths of {base} {'emerged seedlings' if germinated else 'seeds sown'}."
                )
            )
        r.add(Table(["Cause", "Deaths", "% of deaths"], [[c, n, n / dead * 100] for c, n in causes.most_common()]))
    else:
        r.add(Para("No mortality recorded."))

    treat = []
    for col, label, fmt in (
        ("fertigationEvents", "Fertigation", lambda e: f"{e['npkRatio']} at {e['dosage']:g} mg L⁻¹"),
        (
            "pestObservations",
            "Pest/disease",
            lambda e: (
                f"{e['pestDiseaseName']}, {e['incidencePercentage']:g} % incidence, severity {e['severityScale']}/5"
            ),
        ),
        (
            "preSowingTreatments",
            "Pre-sowing",
            lambda e: (
                f"{e['treatmentType'].replace('_', ' ')} {e.get('duration', '')} {e.get('concentration', '')}".strip()
            ),
        ),
        ("irrigationEvents", "Irrigation", lambda e: f"{e['method']}, {e['volumeL']:g} L"),
    ):
        treat += [[e["date"], label, fmt(e)] for e in store.list(col) if e.get("batchId") == batch_id]
    if treat:
        r.add(Heading("Treatments and observations"), Table(["Date", "Type", "Details"], sorted(treat)))
    r.add(
        Heading("Methods"),
        Para(
            "Germination percentage = Σnᵢ/N × 100; mean germination time = Σ(tᵢnᵢ)/Σnᵢ; germination speed index = "
            "Σ(nᵢ/tᵢ) (Maguire 1962); germination energy = % of seeds sown germinated by day 7 after sowing (definitions as "
            "in Ranal & Santana 2006). T50 is interpolated between counts (Coolbear, Francis & Grierson 1984); fitted "
            "values come from a three-parameter log-logistic curve G(t) = Gmax/(1 + (t/T50)^−b) fitted by nonlinear "
            "least squares, with uniformity = t90 − t10. Sturdiness quotient = height (cm)/root-collar diameter (mm); Dickson quality index = "
            "total dry mass/(H/D + shoot/root dry mass) (Dickson, Leaf & Hosner 1960); relative growth rate = "
            "(ln H₂ − ln H₁)/Δt (Hunt 1982), here on mean height. Survival is calculated on emerged seedlings where "
            "germination counts exist. 95 % confidence intervals for germination and survival proportions are Wilson "
            "score intervals (Wilson 1927), which keep their coverage for small samples and values near 0 or 100 % "
            "(Newcombe 1998). They assume seeds or seedlings fail independently; when they are grouped in trays or "
            "beds, use replicated units and the analysis of variance for inference.",
            small=True,
        ),
        *reference_list(["maguire", "ranal", "coolbear", "dickson", "hunt", "wilson", "newcombe"]),
    )
    return r


# ---------------------------------------------------------------------------
# Experiment
# ---------------------------------------------------------------------------


def experiment_report(store: Store, experiment_id: str) -> Report:
    exp = store.get("experiments", experiment_id)
    if exp is None:
        raise KeyError("That experiment no longer exists.")
    design = exp["designType"]
    plots = plots_of(exp)
    r = Report(exp["name"], f"{DESIGN_LABELS[design]} · {len(plots)} plots · randomisation seed {exp.get('seed', '–')}")
    levels = [
        [{"Split_Plot": "Main plot", "Factorial": "Factor A"}.get(design, "Treatment"), f"T{i + 1}", t]
        for i, t in enumerate(exp["treatments"])
    ]
    sub_name = "Factor B" if design == "Factorial" else "Sub-plot"
    levels += [[sub_name, f"S{i + 1}", t] for i, t in enumerate(exp.get("subTreatments") or [])]
    r.add(Heading("Design"), Table(["Factor", "Code", "Level"], levels))
    reps = len(exp["treatments"]) if design == "Latin_Square" else exp["replicates"]
    r.add(
        Para(
            {
                "CRD": f"Completely randomised design with {reps} replicates per treatment.",
                "RCBD": f"Randomised complete block design with {reps} blocks; each block holds every treatment once.",
                "Latin_Square": f"{reps} × {reps} Latin square; each treatment occurs once in every row and column.",
                "Split_Plot": f"Split-plot design in {reps} blocks: main-plot levels randomised within blocks, sub-plot levels "
                "within main plots.",
                "Factorial": f"Two-factor factorial in {reps} randomised complete blocks; every combination of the "
                "levels of A and B occurs once in each block.",
            }[design]
        )
    )
    r.add(
        Table(
            ["Plot", "Block", "Row", "Col", "Treatment", "Sub-plot"],
            [
                [p["plotNo"], p["block"], p.get("row"), p.get("col"), p["treatment"], p.get("subTreatment")]
                for p in plots
            ],
            "Field layout (plots in field order).",
        )
    )

    variables = sorted(
        (v for v in store.list("trialVariables") if v["experimentId"] == experiment_id), key=lambda v: v["createdAt"]
    )
    for var in variables:
        unit = f" ({var['unit']})" if var.get("unit") else ""
        r.add(Heading(f"{var['name']}{unit}"))
        try:
            res = analyse(design, observations(exp, var))
        except AnalysisError as e:
            r.add(Para(f"Not analysed: {e}"))
            continue
        r.add(
            Table(
                ["Source", "df", "SS", "MS", "F", "p", "η²p", "ω²p", "Error term"],
                [
                    [row.source, row.df, row.ss, row.ms, row.f, _p(row.p), row.partial_eta2, row.partial_omega2]
                    + [row.error_term]
                    for row in res.table
                ],
                f"Analysis of variance. n = {res.n}; grand mean {res.grand_mean:.4g}; "
                + "; ".join(f"{lbl} {v:.1f} %" for lbl, v in res.cv)
                + ". η²p, ω²p: partial eta and omega squared effect sizes.",
            )
        )
        inter = next((x for x in res.table if x.source == "A × B"), None)
        if inter and inter.p is not None and inter.p < 0.05:
            r.add(
                Para(
                    f"The A × B interaction is significant (p {_p(inter.p)}); main-effect means should be "
                    "interpreted with care."
                )
            )
        for comp in res.comparisons:
            r.add(
                Table(
                    [comp.factor, "Mean", "SE", "n", "Group"],
                    [[m.level, m.mean, m.se, m.n, m.letters] for m in comp.means],
                    f"{comp.factor} means; means sharing a letter do not differ (Tukey HSD, α = 0.05, error df "
                    f"{comp.error_df}). ANOVA p {_p(comp.anova_p)}.",
                )
            )
            r.add(
                Figure(
                    figures.bars(
                        [m.level for m in comp.means],
                        [m.mean for m in comp.means],
                        f"Mean{unit}",
                        se=[m.se for m in comp.means],
                        letters=[m.letters for m in comp.means],
                    ),
                    f"{comp.factor} means ± 1 SE with Tukey groups.",
                )
            )
        checks = []
        if res.normality:
            checks.append(
                f"Shapiro–Wilk W = {res.normality.statistic:.3f}, p = {_p(res.normality.p)} "
                f"({'no evidence against normal residuals' if res.normality.p >= 0.05 else 'residuals depart from normality'})"
            )
        if res.equal_variance:
            checks.append(
                f"Brown–Forsythe F = {res.equal_variance.statistic:.3f}, p = {_p(res.equal_variance.p)} "
                f"({'variances similar' if res.equal_variance.p >= 0.05 else 'variances differ'})"
            )
        if checks:
            r.add(Bullets(checks))
    if not variables:
        r.add(Para("No results recorded yet."))
    r.add(
        Heading("Methods"),
        Para(
            f"Plots were randomised with a seeded generator (seed {exp.get('seed', '–')}), so the layout can be reproduced. "
            "Data were analysed by fixed-effects analysis of variance appropriate to the design"
            + (
                " with main plots tested against error (a) and sub-plots and their interaction against error (b)"
                if design == "Split_Plot"
                else ""
            )
            + ". Means were separated by Tukey's HSD (Tukey–Kramer for unequal replication) at α = 0.05 and summarised "
            "with a compact letter display (Piepho 2004). Effect sizes are partial eta squared (η²p = SS_effect/"
            "(SS_effect + SS_error)) and partial omega squared (ω²p, Olejnik & Algina 2003), the less biased estimate "
            "of the population value; about 0.01, 0.06 and 0.14 are conventionally small, medium and large (Cohen "
            "1988). Residuals were checked for normality (Shapiro–Wilk) and group variances for homogeneity "
            f"(Brown–Forsythe). Computed with AgroClimatic using SciPy {scipy.__version__}.",
            small=True,
        ),
        *reference_list(["gomez", "tukey", "kramer", "piepho", "olejnik", "cohen", "shapiro-wilk", "brown-forsythe"]),
    )
    return r


# ---------------------------------------------------------------------------
# Field survey
# ---------------------------------------------------------------------------


PARAM_LABELS = {
    "size": "Quadrat side (m)",
    "n": "Quadrats",
    "spacing": "Grid spacing (m)",
    "strata": "Strata",
    "per_stratum": "Quadrats per stratum",
    "transects": "Transects",
    "interval": "Distance between points (m)",
    "smallest": "Smallest quadrat side (m)",
    "count": "Quadrat sizes",
    "locations": "Locations",
    "points": "Points read per line",
}


def survey_report(store: Store, survey_id: str) -> Report:
    sv = store.get("surveys", survey_id)
    if sv is None:
        raise KeyError("That survey no longer exists.")
    m, units = sv["method"], sv["units"]
    r = Report(sv["name"], " · ".join(x for x in [METHODS[m], sv.get("site"), sv.get("date")] if x))
    r.add(
        Heading("Sampling"),
        Table(
            ["Item", "Value"],
            [
                ["Method", METHODS[m]],
                ["Site (m)", f"{sv['widthM']:g} × {sv['lengthM']:g}"],
                ["Sampling units", len(units)],
                ["Randomisation seed", sv["seed"]],
                *[[PARAM_LABELS.get(k, k), v] for k, v in sv.get("params", {}).items()],
            ],
        ),
    )
    refs = ""
    try:
        if m in QUADRAT_METHODS:
            res = veg.analyse_quadrats(units, sv["observations"])
            ci = res.total_density
            r.add(
                Heading("Density and diversity"),
                Table(
                    ["Measure", "Value"],
                    [
                        ["Quadrats / area sampled (m²)", f"{res.quadrats} / {res.area_m2:g}"],
                        [
                            "Density, all species (ha⁻¹)",
                            f"{ci.mean:,.0f} (95 % CI {ci.low:,.0f}–{ci.high:,.0f})" if ci else None,
                        ],
                        [
                            "Species (Chao2 estimate)",
                            f"{res.diversity.richness} ({res.chao2:.1f})" if res.chao2 else res.diversity.richness,
                        ],
                        ["Shannon H′", res.diversity.shannon],
                        ["Simpson 1 − D", res.diversity.simpson],
                        ["Pielou J′", res.diversity.pielou],
                        ["Margalef d", res.diversity.margalef],
                        [
                            "Quadrats for ±10 % / ±20 % precision",
                            f"{res.n_for_10pct or '–'} / {res.n_for_20pct or '–'}",
                        ],
                    ],
                ),
            )
            r.add(
                Heading("Phytosociological attributes"),
                Table(
                    [
                        "Species",
                        "Density (ha⁻¹)",
                        "Freq. (%)",
                        "Abund.",
                        "A/F",
                        "Pattern",
                        "BA (m² ha⁻¹)",
                        "RD",
                        "RF",
                        "RDo",
                        "IVI",
                    ],
                    [
                        [
                            x.species,
                            x.density_ha,
                            x.frequency_pct,
                            x.abundance,
                            x.af_ratio,
                            x.dispersion_pattern or x.distribution,
                            x.basal_area_m2_ha,
                            x.rel_density,
                            x.rel_frequency,
                            x.rel_dominance,
                            x.ivi,
                        ]
                        for x in res.species
                    ],
                    f"IVI = {res.ivi_basis}. Pattern from the variance-to-mean χ² test where available, otherwise A/F.",
                ),
            )
            top = res.species[:15]
            r.add(
                Figure(
                    figures.hbars([x.species for x in top], [x.ivi for x in top], "Importance Value Index"),
                    "IVI by species.",
                )
            )
            refs = (
                "Density, frequency, abundance and IVI follow Curtis & McIntosh (1950, 1951); A/F after Whitford (1949); "
                "dispersion by the variance-to-mean ratio with a χ²(n − 1) test; diversity as Shannon H′ (natural log), "
                "Simpson 1 − D (unbiased), Pielou J′ and Margalef d; richness by exact sample-based rarefaction and "
                "bias-corrected Chao2 (Chao 1987); sample size for a target precision after Krebs (1999)."
            )
        elif m == "pcq":
            res = veg.analyse_pcq(sv["observations"])
            r.add(
                Heading("Tree density"),
                Para(
                    f"Density {res.density_ha:,.0f} trees ha⁻¹ (95 % CI {res.density_low_ha:,.0f}–{res.density_high_ha:,.0f}) "
                    f"from {res.points} points; mean point-to-tree distance {res.mean_distance_m:.2f} m. "
                    f"The Cottam & Curtis (1956) estimate 1/r̄² is {res.cottam_curtis_ha:,.0f} ha⁻¹."
                ),
            )
            r.add(
                Table(
                    ["Species", "Trees", "RD", "Density (ha⁻¹)", "Freq. (%)", "RF", "BA (m² ha⁻¹)", "RDo", "IVI"],
                    [
                        [
                            x.species,
                            x.trees,
                            x.rel_density,
                            x.density_ha,
                            x.frequency_pct,
                            x.rel_frequency,
                            x.basal_area_m2_ha,
                            x.rel_dominance,
                            x.ivi,
                        ]
                        for x in res.species
                    ],
                    f"IVI = {res.ivi_basis}.",
                )
            )
            r.add(
                Figure(
                    figures.hbars(
                        [x.species for x in res.species[:15]],
                        [x.ivi for x in res.species[:15]],
                        "Importance Value Index",
                    ),
                    "IVI by species.",
                )
            )
            refs = (
                "Point-centred quarter method (Cottam & Curtis 1956); density by Pollard's (1971) unbiased estimator "
                "4(4n − 1)/(πΣr²) with an exact χ²(8n) confidence interval, valid for a random spatial pattern; "
                "species values as in Mitchell (2007)."
            )
        elif m == "nested_quadrats":
            curve = veg.species_area(units, sv["observations"])
            r.add(
                Heading("Species–area curve"),
                Table(["Area (m²)", "Mean species", "SD"], [[a, s, sd] for a, s, sd in curve]),
                Figure(
                    figures.lines(
                        [a for a, _, _ in curve], {"Species": [s for _, s, _ in curve]}, "Species", "Quadrat area (m²)"
                    ),
                    "Mean cumulative species with quadrat area.",
                ),
            )
            refs = "Nested quadrats doubling in area (Mueller-Dombois & Ellenberg 1974)."
        else:
            cover = (
                veg.line_intercept(units, sv["observations"])
                if m == "line_intercept"
                else veg.point_intercept(units, sv["observations"], int(sv["params"].get("points", 0)))
            )
            r.add(
                Heading("Cover"),
                Table(
                    ["Species", "Cover (%)", "SE", "Lines present"],
                    [[x.species, x.cover_pct, x.se, x.transects_present] for x in cover],
                ),
                Figure(
                    figures.hbars([x.species for x in cover[:15]], [x.cover_pct for x in cover[:15]], "Cover (%)"),
                    "Mean cover by species.",
                ),
            )
            refs = (
                "Line intercept: cover = Σ intercept length / line length × 100 (Canfield 1941)."
                if m == "line_intercept"
                else "Point intercept: cover = hits / points × 100 (Levy & Madden 1933)."
            ) + " Means and SE over lines."
    except veg.SurveyError as e:
        r.add(Para(f"Not analysed: {e}"))
    r.add(
        Heading("Methods"),
        Para(
            f"Sampling units were placed with a seeded generator (seed {sv['seed']}) so the layout can be reproduced. "
            + refs,
            small=True,
        ),
    )
    return r


# ---------------------------------------------------------------------------
# Nursery summary
# ---------------------------------------------------------------------------


def _ci_text(k: float, n: float) -> str | None:
    ci = wilson(k, n)
    return f"{ci.estimate * 100:.1f} ({ci.low * 100:.1f}–{ci.high * 100:.1f})" if ci else None


def nursery_report(store: Store, today: date | None = None) -> Report:
    today = today or date.today()
    r = Report("Nursery report", f"Status on {today.isoformat()} · AgroClimatic")
    counts = store.list("germinationCounts")
    deaths = store.list("mortalityEvents")
    growth = store.list("growthMeasurements")
    rows = []
    for b in sorted(store.list("batches"), key=lambda b: b["batchNumber"]):
        c = [x for x in counts if x.get("batchId") == b["id"]]
        germinated = sum(x["count"] for x in c)
        dead = sum(x["count"] for x in deaths if x.get("batchId") == b["id"])
        sown = b.get("seedsSown") or 0
        g = max((x for x in growth if x.get("batchId") == b["id"]), key=lambda x: x["date"], default=None)
        rows.append(
            [
                b["batchNumber"],
                _species(store, b.get("speciesId")),
                b["status"],
                b.get("sowingDate"),
                sown or None,
                _ci_text(germinated, sown) if c and sown else None,
                _ci_text(max(0, germinated - dead), germinated) if germinated else None,
                g["avgHeightCm"] if g else None,
            ]
        )
    r.add(
        Heading("Batches"),
        Table(
            [
                "Batch",
                "Species",
                "Stage",
                "Sown",
                "Seeds",
                "Germination % (95 % CI)",
                "Survival % (95 % CI)",
                "Height (cm)",
            ],
            rows,
            "Germination is germinated/sown; survival is (emerged − dead)/emerged, shown once germination has been "
            "counted. Intervals: Wilson score, 95 %. Height: latest sample mean.",
        )
        if rows
        else Para("No batches."),
    )

    since = (today - timedelta(days=30)).isoformat()
    recent = sorted(
        (x for x in store.list("climateReadings") if since <= x["date"] <= today.isoformat()), key=lambda x: x["date"]
    )
    r.add(Heading("Greenhouse climate, last 30 days"))
    if recent:
        lit = [x for x in recent if x["lightIntensity"] and x["photoperiod"]]
        vpds = [reading_vpd(x) for x in recent]
        series = {
            "Mean temperature (°C)": [x["tempMean"] for x in recent],
            "Minimum temperature (°C)": [x["tempMin"] for x in recent],
            "Maximum temperature (°C)": [x["tempMax"] for x in recent],
            "Relative humidity (%)": [x["humidity"] for x in recent],
            "VPD (kPa)": vpds,
            "PAR (µmol m⁻² s⁻¹)": [x["lightIntensity"] for x in lit],
            "DLI (mol m⁻² d⁻¹)": [daily_light_integral(x["lightIntensity"], x["photoperiod"]) for x in lit],
            "CO₂ (ppm)": [x["co2"] for x in recent if x.get("co2")],
        }
        digits = {"Relative humidity (%)": 0, "VPD (kPa)": 2, "PAR (µmol m⁻² s⁻¹)": 0, "CO₂ (ppm)": 0}
        table = []
        for name, vals in series.items():
            m = mean_ci(vals)
            if m:
                d = digits.get(name, 1)
                f = lambda v, d=d: None if v is None else f"{v:.{d}f}"  # noqa: E731
                table.append(
                    [name, m.n, f(m.mean), f(m.sd + 0.0) if m.sd is not None else None, f(min(vals)), f(max(vals))]
                )
        r.add(
            Table(
                ["Measure", "n", "Mean", "SD", "Min", "Max"],
                table,
                f"{len(recent)} daily readings, {recent[0]['date']} to {recent[-1]['date']}.",
            )
        )
        classes = Counter(vpd_band(v).label for v in vpds)
        order = [b.label for b in VPD_BANDS]
        r.add(
            Table(
                ["VPD class", "Days", "% of days"],
                [
                    [label, classes[label], f"{classes[label] / len(vpds) * 100:.1f}"]
                    for label in order
                    if classes[label]
                ],
                "Daily VPD classes (horticultural guidance ranges, not species thresholds).",
            )
        )
        gdd = sum(growing_degree_days(x["tempMax"], x["tempMin"], 10) for x in recent)
        r.add(
            Para(
                f"Growing degree-days (base 10 °C, daily mean method): {gdd:.0f} °C·d over {len(recent)} recorded days. "
                f"Coldest minimum {min(x['tempMin'] for x in recent):g} °C; hottest maximum "
                f"{max(x['tempMax'] for x in recent):g} °C."
            )
        )
    else:
        r.add(Para("No climate readings in the last 30 days."))

    wx = sorted(
        (d for d in store.list("weatherDays") if since <= d["date"] <= today.isoformat() and not d.get("forecast")),
        key=lambda d: d["date"],
    )
    if wx:
        rain = sum(d.get("precipitation") or 0 for d in wx)
        et0 = sum(d.get("et0") or 0 for d in wx)
        r.add(
            Heading("Outdoor weather, last 30 days"),
            Table(
                ["Measure", "Value"],
                [
                    ["Days with data", len(wx)],
                    ["Mean daily minimum (°C)", sum(d["tempMin"] for d in wx) / len(wx)],
                    ["Mean daily maximum (°C)", sum(d["tempMax"] for d in wx) / len(wx)],
                    ["Days with frost (minimum ≤ 0 °C)", sum(d["tempMin"] <= 0 for d in wx)],
                    ["Rainfall (mm)", rain],
                    ["Reference evapotranspiration ET₀ (mm)", et0],
                    ["Climatic water balance, rain − ET₀ (mm)", rain - et0],
                ],
                "Open-Meteo daily values for the nursery site (modelled, not measured on site); ET₀ is FAO-56 "
                "Penman–Monteith.",
            ),
        )
    latest: dict[str, dict] = {}
    for cal in sorted(store.list("calibrations"), key=lambda c: c["calibrationDate"]):
        latest[cal["instrumentName"].strip().lower()] = cal
    overdue = [c for c in latest.values() if c.get("nextDueDate") and c["nextDueDate"] < today.isoformat()]
    r.add(
        Heading("Instrument calibration"),
        Bullets([f"Overdue: {c['instrumentName']} (due {c['nextDueDate']})" for c in overdue])
        if overdue
        else Para("No instruments overdue for calibration."),
        Heading("Methods"),
        Para(
            "Germination percentage = germinated/sown × 100; survival = (emerged − dead)/emerged × 100. 95 % "
            "confidence intervals for these proportions are Wilson score intervals (Wilson 1927; Newcombe 1998), which "
            "assume independent seeds; for inference between treatments use replicated trials. Daily vapour pressure "
            "deficit is computed from the daily mean temperature and relative humidity with the Tetens (1930) "
            "saturation vapour pressure, es = 0.61078·exp(17.27T/(T + 237.3)) kPa; because es is convex in T this "
            "tends to underestimate the mean of instantaneous VPD on days with a wide temperature range (FAO-56 "
            "averages es at Tmax and Tmin; Allen et al. 1998). For days imported from a data logger, VPD is instead "
            "computed for every reading and time-averaged, and the light integral is the time integral of PAR, which "
            "avoids that bias. Daily light integral = PAR × photoperiod × 3600/10⁶ "
            "mol m⁻² d⁻¹. Growing degree-days = max(0, (Tmax + Tmin)/2 − 10 °C) summed over days. SD is the sample "
            "standard deviation (n − 1).",
            small=True,
        ),
        *reference_list(["wilson", "newcombe", "tetens", "allen"]),
    )
    return r
