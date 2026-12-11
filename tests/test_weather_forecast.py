"""Outdoor weather (Open-Meteo parsing, FAO-56 quantities, alerts) and stock forecasts."""

import math

import pytest

from agroclimatic.data.store import Store
from agroclimatic.science import weather as wx
from agroclimatic.science.forecast import batch_stock, lot_outlook, ready_estimate
from agroclimatic.services import weather as svc


def test_fao56_saturation_vapour_pressure_and_vpd():
    # FAO-56 Annex 2 table 2.3: e°(15 °C) = 1.705, e°(24.5 °C) = 3.075 kPa
    assert wx.sat_vp(15) == pytest.approx(1.705, abs=5e-4)
    assert wx.sat_vp(24.5) == pytest.approx(3.075, abs=5e-4)
    # FAO-56 example 3: es = (3.075 + 1.705)/2 = 2.39 kPa; at RHmean 68 %, ea = 1.625, VPD = 0.765
    assert wx.daily_vpd(15, 24.5, 68) == pytest.approx(2.39 * 0.32, abs=2e-3)


def test_dli_and_degree_days():
    assert wx.dli_from_radiation(20) == pytest.approx(20 * 0.45 * 4.57)
    assert wx.gdd(8, 20, 10) == 4 and wx.gdd(2, 9, 10) == 0


def body(times, tmin, tmax, **extra):
    daily = {"time": times, "temperature_2m_min": tmin, "temperature_2m_max": tmax}
    daily.update(extra)
    return {"latitude": 25.6, "longitude": 94.1, "daily": daily}


def test_parse_daily_fills_mean_marks_forecast_and_skips_empty_days():
    b = body(
        ["2026-12-10", "2026-12-11", "2026-12-12"],
        [5.0, 6.0, None],
        [15.0, 16.5, None],
        precipitation_sum=[0.0, 12.3, None],
        relative_humidity_2m_mean=[70, None, None],
    )
    rows = svc.parse_daily(b, "2026-12-11")
    assert [r["date"] for r in rows] == ["2026-12-10", "2026-12-11"]
    assert rows[0]["tempMean"] == 10.0 and rows[0]["forecast"] is False and rows[1]["forecast"] is True
    assert rows[1]["precipitation"] == 12.3 and rows[1]["humidity"] is None and rows[0]["id"] == "wx-2026-12-10"


class FakeResponse:
    def __init__(self, status, payload):
        self.status_code, self.payload = status, payload

    def json(self):
        return self.payload


def test_fetch_recent_requests_all_variables_and_finds_today(monkeypatch):
    seen = {}

    def fake_get(url, params, timeout):
        seen.update(url=url, params=params)
        times = ["2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12"]
        return FakeResponse(200, body(times, [1.0, 2, 3, -1], [10.0, 11, 12, 9]))

    monkeypatch.setattr(svc.requests, "get", fake_get)
    rows, today = svc.fetch_recent(svc.Site("Test", 25.6, 94.1), past_days=2, forecast_days=2)
    assert seen["url"] == svc.FORECAST_URL and set(seen["params"]["daily"].split(",")) == set(svc.DAILY)
    assert today == "2026-12-11" and [r["forecast"] for r in rows] == [False, False, True, True]


def test_open_meteo_errors_are_reported(monkeypatch):
    monkeypatch.setattr(
        svc.requests, "get", lambda *a, **k: FakeResponse(400, {"error": True, "reason": "Latitude out of range"})
    )
    with pytest.raises(svc.WeatherError, match="Latitude out of range"):
        svc.fetch_history(svc.Site("x", 0, 0), "2024-01-01", "2024-01-31")

    def offline(*a, **k):
        raise svc.requests.ConnectionError("down")

    monkeypatch.setattr(svc.requests, "get", offline)
    with pytest.raises(svc.WeatherError, match="Could not reach"):
        svc.search_places("Kohima")
    with pytest.raises(svc.WeatherError):
        svc.set_site(Store(":memory:"), svc.Site("bad", 95, 0))


def test_saving_days_replaces_by_date_and_keeps_site():
    s = Store(":memory:")
    svc.set_site(s, svc.Site("Kohima", 25.67, 94.11, "Asia/Kolkata"))
    assert svc.get_site(s).name == "Kohima"
    rows = svc.parse_daily(body(["2026-12-11"], [4.0], [14.0]), "2026-12-11")
    svc.save_days(s, rows)
    first = s.get("weatherDays", "wx-2026-12-11")
    rows = svc.parse_daily(body(["2026-12-11"], [3.0], [13.0]), "2026-12-10")
    svc.save_days(s, rows)
    again = s.list("weatherDays")
    assert len(again) == 1 and again[0]["tempMin"] == 3.0 and again[0]["createdAt"] == first["createdAt"]


def day(d, lo, hi, rain=0.0, wind=10.0, et0=3.0, forecast=True):
    return {
        "date": d,
        "tempMin": lo,
        "tempMax": hi,
        "precipitation": rain,
        "windMax": wind,
        "et0": et0,
        "forecast": forecast,
    }


def test_weather_alerts_look_ahead_only():
    days = [
        day("2026-12-09", -3, 5, forecast=False),  # past frost: no alert
        day("2026-12-11", 1.5, 12),
        day("2026-12-12", -0.5, 10),
        day("2026-12-13", 20, 36, rain=80, wind=55),
    ]
    a = wx.alerts(days, "2026-12-11")
    text = " | ".join(x.text for x in a)
    assert a[0].level == "critical" and "12-12" in a[0].text and "12-09" not in text
    assert "Ground frost possible (12-11" in text and "Heat" in text and "Heavy rain" in text and "Strong wind" in text
    assert wx.alerts([day("2026-12-11", 10, 25)], "2026-12-11") == []


def test_water_balance_uses_observed_days():
    days = [day(f"2026-12-0{i}", 10, 20, rain=2.0, et0=4.0, forecast=False) for i in range(1, 10)]
    days.append(day("2026-12-10", 10, 20, rain=50, et0=1))  # forecast, ignored
    assert wx.water_balance(days, "2026-12-10") == (14.0, 28.0, 7)


# ---------------------------------------------------------------------------
# Forecasts
# ---------------------------------------------------------------------------


def test_batch_stock_and_constant_hazard_projection():
    b = {"id": "b1"}
    counts = [{"batchId": "b1", "count": 600}, {"batchId": "b1", "count": 400}]
    deaths = [
        {"batchId": "b1", "count": 100, "date": "2026-10-01"},  # older than 30 days
        {"batchId": "b1", "count": 90, "date": "2026-12-01"},
    ]
    st = batch_stock(b, counts, deaths, "2026-12-11")
    assert (st.germinated, st.deaths, st.live) == (1000, 190, 810)
    h = -math.log(1 - 90 / 900) / 30
    assert st.daily_hazard == pytest.approx(h)
    assert st.projected(30) == round(810 * 0.9)  # the last 30 days' loss of 10 % repeats
    assert batch_stock({"id": "x"}, counts, deaths, "2026-12-11").live is None


def test_ready_estimate_from_relative_growth_rate():
    g = [{"date": "2026-11-01", "avgHeightCm": 10.0}, {"date": "2026-11-11", "avgHeightCm": 12.0}]
    est = ready_estimate(g, 20)
    r = math.log(1.2) / 10
    assert est.rgr == pytest.approx(r) and est.days == math.ceil(math.log(20 / 12) / r)
    assert ready_estimate(g, 11).days == 0
    assert ready_estimate([g[1], {"date": "2026-11-20", "avgHeightCm": 11.0}], 20).date is None  # shrinking
    assert ready_estimate(g[:1], 20) is None


def test_seed_lot_outlook_and_requirement():
    lot = {"id": "L", "stockKg": 2.0, "thousandSeedWeightG": 50.0, "viabilityPct": 80}
    batches = [{"id": "b", "seedLotId": "L", "sowingDate": "2026-06-01", "seedsSown": 10000}]
    counts = [{"batchId": "b", "count": 6000}]
    deaths = [{"batchId": "b", "count": 600}]
    o = lot_outlook(lot, batches, counts, deaths, "2026-12-11")
    assert o.seeds_in_stock == 40000  # 2 kg × 10⁶ / 50 g
    assert o.used_kg_year == pytest.approx(0.5) and o.months_left == pytest.approx(48)
    assert o.germination == 0.6 and o.survival == 0.9 and "1 batch" in o.germination_source
    assert o.seeds_needed(540) == 1000
    o2 = lot_outlook(lot, [], [], [], "2026-12-11")
    assert o2.germination == 0.8 and o2.germination_source == "viability test" and o2.months_left is None
