"""
Independent accuracy check: app formulas against published reference values.

Run `python scripts/validate_accuracy.py`; prints a Markdown table (used in docs/test-report.md)
and exits non-zero if any value falls outside its tolerance. References are printed tables and
textbook values, not output of the app's own libraries.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scipy import stats  # noqa: E402

from agroclimatic.science.anova import tukey_p  # noqa: E402
from agroclimatic.science.calculations import (  # noqa: E402
    daily_light_integral,
    dew_point,
    dickson_quality_index,
    germination_speed_index,
    mean_germination_time,
    saturation_vapour_pressure,
    sturdiness_quotient,
)
from agroclimatic.science.intervals import mean_ci, wilson  # noqa: E402
from agroclimatic.science.power import anova_power  # noqa: E402
from agroclimatic.science.vegetation import diversity  # noqa: E402

CHECKS: list[tuple[str, float, float, float, str]] = []  # (quantity, reference, app value, tolerance, source)


def check(name: str, reference: float, value: float, tol: float, source: str) -> None:
    CHECKS.append((name, reference, value, tol, source))


# Saturation vapour pressure, FAO-56 Annex 2 Table 2.3 (kPa)
for t, ref in [(10, 1.228), (15, 1.705), (20, 2.338), (25, 3.168), (30, 4.243), (35, 5.623)]:
    check(f"e°({t} °C), kPa", ref, saturation_vapour_pressure(t), 0.0015, "Allen et al. 1998, FAO-56 Table 2.3")

check("Dew point at 25 °C, 60 % RH, °C", 16.7, dew_point(25, 60), 0.05, "Psychrometric tables (Magnus form)")
check("DLI for 500 µmol m⁻² s⁻¹ over 12 h, mol m⁻² d⁻¹", 21.6, daily_light_integral(500, 12), 1e-9, "Definition")

counts = [{"date": "2024-01-04", "count": 10}, {"date": "2024-01-06", "count": 20}]  # days 3 and 5
check(
    "Mean germination time, days",
    13 / 3,
    mean_germination_time(counts, "2024-01-01"),
    1e-9,
    "Hand-worked: (3·10 + 5·20)/30",
)
check(
    "Germination speed index, seeds d⁻¹",
    10 / 3 + 4,
    germination_speed_index(counts, "2024-01-01"),
    1e-9,
    "Hand-worked: 10/3 + 20/5 (Maguire 1962)",
)
check("Sturdiness quotient", 5.0, sturdiness_quotient(20, 4), 1e-12, "Hand-worked: 20 cm / 4 mm")
check(
    "Dickson quality index",
    4.5 / 7,
    dickson_quality_index(20, 4, 3, 1.5),
    1e-12,
    "Hand-worked: 4.5/(5 + 2) (Dickson et al. 1960)",
)

# Wilson score intervals, Newcombe (1998) Table I
for k, n, lo, hi in [
    (81, 263, 0.2553, 0.3662),
    (15, 148, 0.0624, 0.1605),
    (0, 20, 0.0, 0.1611),
    (1, 29, 0.0061, 0.1718),
]:
    ci = wilson(k, n)
    check(f"Wilson lower, {k}/{n}", lo, ci.low, 5e-5, "Newcombe 1998, Table I")
    check(f"Wilson upper, {k}/{n}", hi, ci.high, 5e-5, "Newcombe 1998, Table I")

# Distribution quantiles used by the tests (printed statistical tables)
check(
    "Studentized range q(0.05; 3, 12)",
    3.773,
    float(stats.studentized_range.ppf(0.95, 3, 12)),
    0.002,
    "Tukey tables (e.g. Gomez & Gomez 1984, App. J)",
)
check("Studentized range q(0.05; 4, 20)", 3.958, float(stats.studentized_range.ppf(0.95, 4, 20)), 0.002, "Tukey tables")
check("Tukey p at q = 3.773, k = 3, df = 12", 0.05, tukey_p(3.773, 3, 12), 0.0005, "Same table, inverted")
check("F(0.05; 2, 12)", 3.885, float(stats.f.ppf(0.95, 2, 12)), 0.001, "F tables")
check(
    "t(0.975; 4) via 95 % CI of 1..5",
    3 + 2.776 * 0.7071068,
    mean_ci([1, 2, 3, 4, 5]).high,
    0.0005,
    "t tables: t = 2.776",
)

# Power of a two-group F test (= two-sided t test), d = 1, n = 17 per group: 0.807 (G*Power; Cohen 1988)
check("Power, 2 groups, Δ/σ = 1, r = 17", 0.807, anova_power(2, 17, 1.0, 1.0), 0.002, "Cohen 1988; G*Power 3")

d = diversity([10, 10, 10, 10])
check("Shannon H′, 4 equal species", 1.386294, d.shannon, 1e-6, "ln 4")
check("Simpson 1 − D (unbiased), 4 × 10", 1 - 360 / 1560, d.simpson, 1e-12, "Hand-worked: 1 − Σn(n−1)/N(N−1)")
check("Pielou J′, 4 equal species", 1.0, d.pielou, 1e-12, "Maximum evenness")


def main() -> int:
    print("| Quantity | Reference | App | Difference | Tolerance | Result | Source |")
    print("|---|---|---|---|---|---|---|")
    failed = 0
    for name, ref, val, tol, src in CHECKS:
        ok = abs(val - ref) <= tol
        failed += not ok
        print(
            f"| {name} | {ref:.6g} | {val:.6g} | {abs(val - ref):.2g} | {tol:g} | {'pass' if ok else 'FAIL'} | {src} |"
        )
    print(f"\n{len(CHECKS) - failed} of {len(CHECKS)} checks within tolerance.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
