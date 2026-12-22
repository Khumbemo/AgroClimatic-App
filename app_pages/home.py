import math
from datetime import date, timedelta

import streamlit as st

from agroclimatic.science.calculations import (
    daily_light_integral,
    days_after_sowing,
    germination_percent,
    vpd,
    vpd_band,
)
from agroclimatic.science.forecast import batch_stock, lot_outlook
from agroclimatic.science.weather import alerts as weather_alerts
from agroclimatic.services.weather import get_site
from agroclimatic.ui.common import by_date_desc, fmt, header, row, store

s = store()
today = date.today()
today_iso = today.isoformat()
climate = by_date_desc(s.list("climateReadings"))
batches = s.list("batches")
lots = s.list("seedLots")
counts = s.list("germinationCounts")
calibrations = s.list("calibrations")
pests = s.list("pestObservations")
deaths = s.list("mortalityEvents")
weather = sorted(s.list("weatherDays"), key=lambda d: d["date"])
site = get_site(s)


def window_mean(rows: list[dict], end: date, key) -> float | None:
    """Mean over the 7 days ending on `end`."""
    start = (end - timedelta(days=6)).isoformat()
    vals = [key(r) for r in rows if start <= r["date"] <= end.isoformat()]
    return sum(vals) / len(vals) if vals else None


header("Overview", f"{today:%A %d %B %Y}")

# Display order; each section is computed further down and written into its box.
summary_box, attention_box, climate_box, weather_box = (st.container() for _ in range(4))

# --- Greenhouse climate -----------------------------------------------------
reading = climate[0] if climate else None
with climate_box, st.container(border=True):
    st.subheader("Greenhouse climate", anchor=False)
    if reading:
        v = vpd(reading["tempMean"], reading["humidity"])
        band = vpd_band(v)
        st.caption(f"Latest reading · {reading['date']}" + (" · example data" if reading.get("isExample") else ""))
        c = row(4)
        c[0].metric(
            "Air temperature",
            fmt(reading["tempMean"], 1, "°C"),
            help=f"Daily range {reading['tempMin']:g}–{reading['tempMax']:g} °C",
        )
        c[1].metric("Relative humidity", fmt(reading["humidity"], 0, "%"))
        dli = (
            daily_light_integral(reading["lightIntensity"], reading["photoperiod"])
            if reading["lightIntensity"]
            else None
        )
        c[2].metric(
            "PAR (µmol m⁻² s⁻¹)",
            fmt(reading["lightIntensity"], 0) if reading["lightIntensity"] else "—",
            help="Photosynthetically active radiation",
        )
        c[3].metric("VPD", fmt(v, 2, "kPa"), help="Tetens equation at the daily mean temperature")
        if dli is not None:
            st.caption(f"Daily light integral {dli:.1f} mol m⁻² d⁻¹ over {reading['photoperiod']:g} h.")
        st.markdown(f"VPD class: **{band.label}** ({v:.2f} kPa)")
        st.caption(
            "Classes (kPa): <0.4 low · 0.4–0.8 propagation · 0.8–1.2 optimal vegetative · 1.2–1.6 high · >1.6 stress. "
            "Horticultural guidance ranges, not species-specific thresholds."
        )
        last = date.fromisoformat(reading["date"])
        prev = last - timedelta(days=7)
        t_now, t_prev = (window_mean(climate, d, lambda r: r["tempMean"]) for d in (last, prev))
        v_now, v_prev = (window_mean(climate, d, lambda r: vpd(r["tempMean"], r["humidity"])) for d in (last, prev))
        if t_prev is not None:
            c = row(2)
            c[0].metric(
                "7-day mean temperature",
                fmt(t_now, 1, "°C"),
                delta=f"{t_now - t_prev:+.1f} °C",
                delta_color="off",
                help="Mean of daily means over the 7 days to the latest reading, against the 7 days before",
            )
            c[1].metric("7-day mean VPD", fmt(v_now, 2, "kPa"), delta=f"{v_now - v_prev:+.2f} kPa", delta_color="off")
    else:
        st.write("Record a daily reading to see temperature, humidity, light and VPD here.")
        st.page_link("app_pages/environment.py", label="Open greenhouse climate")

# --- Outdoor weather ---------------------------------------------------------
if site and weather:
    wx_today = next((d for d in weather if d["date"] == today_iso), None)
    ahead = [d for d in weather if d["date"] > today_iso][:3]
    with weather_box, st.container(border=True):
        st.subheader(f"Outdoor weather · {site.name}", anchor=False)
        if wx_today or ahead:
            c = row(4)
            for i, d in enumerate(([wx_today] if wx_today else []) + ahead):
                c[i].metric(
                    "Today" if d is wx_today else f"{date.fromisoformat(d['date']):%a %d}",
                    f"{d['tempMin']:.0f}–{d['tempMax']:.0f} °C",
                    help=f"Rain {fmt(d.get('precipitation'), 1, 'mm')} · ET₀ {fmt(d.get('et0'), 1, 'mm')}",
                )
        else:
            st.caption("No forecast for today stored; update it on the weather page.")
        st.page_link("app_pages/weather.py", label="Open outdoor weather")
elif not site:
    weather_box.caption("Set the nursery location on the Outdoor weather page to see the forecast here.")

# --- Key figures -----------------------------------------------------------
active = [b for b in batches if b["status"] != "outplanted"]
in_stock = [x for x in lots if (x.get("stockKg") or 0) > 0]
germ = [
    g
    for g in (
        germination_percent([c for c in counts if c.get("batchId") == b["id"]], b.get("seedsSown") or 0) for b in active
    )
    if g
]
stocks = [batch_stock(b, counts, deaths, today_iso) for b in active]
live = [x.live for x in stocks if x.live is not None]
with summary_box:
    st.subheader("Nursery summary", anchor=False)
    k = row(4)
k[0].metric("Active batches", len(active), help=f"{len(batches) - len(active)} outplanted")
k[1].metric("Seed lots in stock", len(in_stock), help=f"{sum(x.get('stockKg') or 0 for x in in_stock):.1f} kg in total")
k[2].metric(
    "Mean germination",
    fmt(sum(germ) / len(germ), 1, "%") if germ else "—",
    help=f"Unweighted mean across {len(germ)} batches with counts" if germ else "No counts yet",
)
k[3].metric(
    "Live seedlings",
    f"{sum(live):,}" if live else "—",
    help="Germinated minus recorded deaths, summed over active batches with counts",
)

# --- Needs attention -------------------------------------------------------
alerts: list[tuple[str, str, str]] = []  # (level, text, page)
review = sum(1 for b in batches if b.get("needsReview"))
if review:
    alerts.append(
        (
            "warn",
            f"{review} batch{'es' if review > 1 else ''} need species, sowing date and seeds sown",
            "app_pages/batches.py",
        )
    )
latest_cal: dict[str, dict] = {}
for c in sorted(calibrations, key=lambda c: c["calibrationDate"]):
    latest_cal[c["instrumentName"].strip().lower()] = c
overdue = [c for c in latest_cal.values() if c.get("nextDueDate") and c["nextDueDate"] < today_iso]
due_soon = [
    c
    for c in latest_cal.values()
    if c.get("nextDueDate") and today_iso <= c["nextDueDate"] <= (today + timedelta(days=14)).isoformat()
]
if overdue:
    alerts.append(
        ("critical", "Calibration overdue: " + ", ".join(c["instrumentName"] for c in overdue), "app_pages/audit.py")
    )
if due_soon:
    alerts.append(
        (
            "warn",
            "Calibration due within 14 days: " + ", ".join(c["instrumentName"] for c in due_soon),
            "app_pages/audit.py",
        )
    )
if reading:
    v = vpd(reading["tempMean"], reading["humidity"])
    band = vpd_band(v)
    if band.tone in ("critical", "water"):
        alerts.append(
            (
                "critical" if band.tone == "critical" else "warn",
                f"Latest VPD {v:.2f} kPa: {band.label.lower()}",
                "app_pages/environment.py",
            )
        )
    recent = [r for r in climate[:7] if days_after_sowing(reading["date"], r["date"]) < 7]
    outside = [r for r in recent if not 0.4 <= vpd(r["tempMean"], r["humidity"]) <= 1.6]
    if len(outside) >= 3:
        alerts.append(
            (
                "warn",
                f"VPD outside 0.4–1.6 kPa on {len(outside)} of the last {len(recent)} readings: adjust ventilation, "
                "shading or misting",
                "app_pages/environment.py",
            )
        )
    age = days_after_sowing(today_iso, reading["date"])
    if age > 3:
        alerts.append(("warn", f"No climate reading for {age} days", "app_pages/environment.py"))
no_counts = [
    b
    for b in active
    if b.get("sowingDate")
    and b["status"] in ("sown", "germinating")
    and days_after_sowing(today_iso, b["sowingDate"]) > 14
    and not any(c.get("batchId") == b["id"] for c in counts)
]
if no_counts:
    alerts.append(
        (
            "warn",
            "No germination counts yet for "
            + ", ".join(b["batchNumber"] for b in no_counts)
            + " (sown over 14 days ago)",
            "app_pages/germination.py",
        )
    )
severe = [p for p in pests if p["severityScale"] >= 4 and 0 <= days_after_sowing(today_iso, p["date"]) <= 14]
if severe:
    alerts.append(
        (
            "critical",
            "Severe pest or disease in the last 14 days: " + ", ".join(sorted({p["pestDiseaseName"] for p in severe})),
            "app_pages/treatments.py",
        )
    )

if weather:
    for a in weather_alerts(weather, today_iso):
        alerts.append((a.level, a.text, "app_pages/weather.py"))
for b in active:
    stk = batch_stock(b, counts, deaths, today_iso)
    if stk.daily_hazard and 1 - math.exp(-30 * stk.daily_hazard) >= 0.10:
        alerts.append(
            (
                "warn",
                f"{b['batchNumber']}: over 10 % of seedlings died in the last 30 days",
                "app_pages/mortality.py",
            )
        )
low = [
    x["lotNumber"]
    for x in lots
    if (o := lot_outlook(x, batches, counts, deaths, today_iso)).months_left is not None and o.months_left < 3
]
if low:
    alerts.append(
        ("warn", "Seed stock lasts under 3 months at the current rate: " + ", ".join(low), "app_pages/stock.py")
    )

with attention_box, st.container(border=True):
    st.subheader("Needs attention", anchor=False)
    if not alerts:
        st.success("Nothing flagged from your records.")
    titles = {
        "app_pages/batches.py": "nursery batches",
        "app_pages/audit.py": "instrument calibration",
        "app_pages/environment.py": "greenhouse climate",
        "app_pages/germination.py": "germination tracker",
        "app_pages/treatments.py": "treatment logs",
        "app_pages/weather.py": "outdoor weather",
        "app_pages/mortality.py": "survival & mortality",
        "app_pages/stock.py": "stock & forecasts",
    }
    for level, text, page in alerts:
        # Text in markdown wraps on phones; link labels would be cut off.
        st.markdown(f"**{'Critical' if level == 'critical' else 'Warning'}.** {text}")
        st.page_link(page, label=f"Open {titles[page]}")

# --- Quick entry -----------------------------------------------------------
st.subheader("Record new data", anchor=False)
q = row(4)
q[0].page_link("app_pages/germination.py", label="Germination count")
q[1].page_link("app_pages/environment.py", label="Climate reading")
q[2].page_link("app_pages/morphometrics.py", label="Growth measurement")
q[3].page_link("app_pages/batches.py", label="New batch")
