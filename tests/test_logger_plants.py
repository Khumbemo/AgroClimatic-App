"""Data-logger daily aggregation, logger file reading, and individual-plant summaries."""

import math
from datetime import datetime, timedelta

import pytest

from agroclimatic.science.calculations import saturation_vapour_pressure, vpd
from agroclimatic.science.logger import LUX_PER_PAR_SUN, Reading, daily
from agroclimatic.science.plants import growth_rate, summarise
from agroclimatic.ui.logger_import import _day_first, _rows_from_upload, find_table


def _log(days=2, step_min=10, temp=lambda t: 20.0, rh=lambda t: 50.0, par=lambda t: 500.0 if 6 <= t.hour < 18 else 0.0):
    start = datetime(2025, 3, 1)
    out, t = [], start
    while t < start + timedelta(days=days):
        out.append(Reading(t, temp(t), rh(t), par(t) if par else None))
        t += timedelta(minutes=step_min)
    return out


def test_constant_conditions_give_exact_daily_values():
    days, skipped = daily(_log())
    assert len(days) == 2 and not skipped
    d = days[0]
    assert d.readings == 144 and d.coverage == pytest.approx(100.0)
    assert d.temp_mean == pytest.approx(20.0) and d.rh_mean == pytest.approx(50.0)
    assert d.vpd_mean == pytest.approx(0.5 * saturation_vapour_pressure(20.0))
    assert d.dli == pytest.approx(500 * 12 * 3600 / 1e6)  # 21.6 mol m⁻² d⁻¹
    assert d.photoperiod == pytest.approx(12.0)
    assert d.par_light_mean == pytest.approx(500.0)
    rec = d.record()
    assert rec["lightIntensity"] * rec["photoperiod"] * 3600 / 1e6 == pytest.approx(21.6)


def test_vpd_from_readings_exceeds_vpd_at_mean_temperature():
    """Jensen's inequality: es(T) is convex, so mean VPD > VPD(mean T) when temperature varies."""
    days, _ = daily(
        _log(temp=lambda t: 25 + 10 * math.sin(2 * math.pi * (t.hour + t.minute / 60) / 24), rh=lambda t: 60.0)
    )
    d = days[0]
    assert d.temp_mean == pytest.approx(25.0, abs=1e-6)
    assert d.vpd_mean > vpd(d.temp_mean, 60.0) * 1.05
    assert d.temp_min == pytest.approx(15.0, abs=0.01) and d.temp_max == pytest.approx(35.0, abs=0.01)


def test_partial_days_and_gaps_are_excluded_not_filled():
    readings = [r for r in _log(days=3) if not (r.time.day == 2 and 9 <= r.time.hour < 12)]  # 3 h gap on day 2
    readings = [r for r in readings if not (r.time.day == 3 and r.time.hour >= 6)]  # day 3: only 6 h logged
    days, skipped = daily(readings, min_coverage=90)
    assert [d.date for d in days] == ["2025-03-01"]
    assert skipped == ["2025-03-02", "2025-03-03"]
    days, _ = daily(readings, min_coverage=80)
    d2 = next(d for d in days if d.date == "2025-03-02")
    assert d2.coverage == pytest.approx((24 - 3) / 24 * 100 + 10 / 60 / 24 * 100, abs=0.01)  # gap capped at 2 intervals
    assert d2.dli == pytest.approx(500 * (9 + 10 / 60) * 3600 / 1e6, rel=1e-9)  # light hours logged only


def test_logger_csv_with_preamble_fahrenheit_and_day_first_dates():
    lines = ["Plot Title: Greenhouse 1", "Serial 12345", "#,Date Time,Temp (°F),RH (%),Intensity (lux)"]
    t = datetime(2025, 3, 13, 0, 0)
    for i in range(3):
        lines.append(f"{i + 1},{(t + timedelta(minutes=15 * i)).strftime('%d/%m/%Y %H:%M')},68.0,55.5,{5400 * i}")
    table = find_table(_rows_from_upload("hobo.csv", "\n".join(lines).encode()))
    assert list(table.columns) == ["#", "Date Time", "Temp (°F)", "RH (%)", "Intensity (lux)"]
    assert len(table) == 3
    assert _day_first(list(table["Date Time"]))
    assert 5400 / LUX_PER_PAR_SUN == pytest.approx(100.0)


def test_logger_file_without_dates_is_refused():
    with pytest.raises(ValueError, match="No column of dates"):
        find_table([["a", "b"], ["1", "2"], ["3", "4"]])


PLANTS = [
    {"date": "2025-04-01", "plant": p, "heightCm": h, "rcdMm": d}
    for p, h, d in [("1", 4.0, 1.0), ("2", 5.0, 1.25), ("3", 6.0, 1.2), ("4", 5.0, 1.0)]
] + [
    {"date": "2025-04-11", "plant": p, "heightCm": h * 2, "rcdMm": d * 1.5, "shootDryWeight": 0.4, "rootDryWeight": 0.2}
    for p, h, d in [("1", 4.0, 1.0), ("2", 5.0, 1.25), ("3", 6.0, 1.2)]
]


def test_per_plant_summary_statistics():
    first, second = summarise(PLANTS)
    assert first.n == 4 and first.height.mean == pytest.approx(5.0)
    assert first.height.sd == pytest.approx(math.sqrt(2 / 3))
    t = 3.182446305284263  # t(0.975, 3)
    assert first.height.low == pytest.approx(5.0 - t * math.sqrt(2 / 3) / 2)
    assert first.cv(first.height) == pytest.approx(math.sqrt(2 / 3) / 5 * 100)
    # H/D is averaged per plant (mean of ratios), not mean H / mean D
    assert first.sturdiness.mean == pytest.approx((4 + 4 + 5 + 5) / 4)
    assert first.dqi is None and second.dqi.n == 3


def test_per_plant_growth_rate_uses_paired_plants():
    g = growth_rate(PLANTS, "2025-04-01", "2025-04-11")
    assert g.plants == 3 and g.days == 10  # plant 4 was not re-measured
    assert g.rgr.mean == pytest.approx(math.log(2) / 10)
    assert g.rgr.sd == pytest.approx(0.0, abs=1e-12)
    assert growth_rate(PLANTS, "2025-04-11", "2025-04-01") is None


def test_ambiguous_dates_resolved_by_continuity():
    """No day above 12: the order that keeps a 10-minute log on consecutive days is chosen."""
    start = datetime(2026, 12, 10)
    times = [start + timedelta(minutes=10 * i) for i in range(3 * 144)]
    assert _day_first([t.strftime("%d/%m/%Y %H:%M") for t in times])
    assert not _day_first([t.strftime("%m/%d/%Y %H:%M") for t in times])
    assert not _day_first([t.strftime("%Y-%m-%d %H:%M") for t in times])
