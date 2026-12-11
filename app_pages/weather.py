from datetime import date, timedelta

import pandas as pd
import streamlit as st

from agroclimatic.science.weather import alerts, daily_vpd, dli_from_radiation, gdd, water_balance
from agroclimatic.services.weather import (
    Site,
    WeatherError,
    fetch_history,
    fetch_recent,
    get_site,
    save_days,
    search_places,
    set_site,
)
from agroclimatic.ui import charts
from agroclimatic.ui.common import flash, fmt, header, row, store

s = store()
header(
    "Outdoor weather", "Daily weather and forecast for the nursery site, with alerts for frost, heat and heavy rain."
)
site = get_site(s)


def refresh(site: Site) -> None:
    with st.spinner("Fetching weather from Open-Meteo…"):
        try:
            rows, today = fetch_recent(site)
        except WeatherError as e:
            st.error(str(e))
            return
    n = save_days(s, rows)
    s.set_meta("weather-updated", f"{date.today().isoformat()}|{today}")
    flash(f"Weather updated: {n} days for {site.name}.")
    st.rerun()


# --- Site ------------------------------------------------------------------
with st.expander(
    f"Site: {site.name} ({site.latitude:.3f}, {site.longitude:.3f})" if site else "Set the nursery location",
    icon=":material/location_on:",
    expanded=site is None,
):
    c = row(2, align="bottom")
    query = c[0].text_input("Search for a place", placeholder="Kohima", key="wx-q")
    if c[1].button("Search", icon=":material/search:") and query:
        try:
            st.session_state["wx-results"] = search_places(query)
        except WeatherError as e:
            st.error(str(e))
    results = st.session_state.get("wx-results")
    if results:
        pick = st.radio(
            "Matching places",
            range(len(results)),
            format_func=lambda i: (
                ", ".join(x for x in (results[i].get("name"), results[i].get("admin1"), results[i].get("country")) if x)
                + f" ({results[i]['latitude']:.2f}, {results[i]['longitude']:.2f})"
            ),
        )
        if st.button("Use this place", type="primary"):
            r = results[pick]
            set_site(s, Site(r["name"], r["latitude"], r["longitude"], r.get("timezone") or "auto"))
            st.session_state.pop("wx-results", None)
            refresh(get_site(s))
    elif results == []:
        st.caption("No places found; enter the coordinates instead.")
    st.caption("Or enter the coordinates (decimal degrees, from a GPS or a map):")
    with st.form("wx-site"):
        c = row(3)
        name = c[0].text_input("Site name", site.name if site else "")
        lat = c[1].number_input(
            "Latitude", -90.0, 90.0, site.latitude if site else None, step=0.0001, format="%.4f", placeholder="25.6751"
        )
        lon = c[2].number_input(
            "Longitude",
            -180.0,
            180.0,
            site.longitude if site else None,
            step=0.0001,
            format="%.4f",
            placeholder="94.1086",
        )
        if st.form_submit_button("Save location"):
            if lat is None or lon is None:
                st.error("Enter both latitude and longitude.")
            else:
                set_site(s, Site(name.strip() or "Nursery", lat, lon))
                refresh(get_site(s))

if not site:
    st.info("Set the nursery location to load its weather. No account or key is needed.", icon=":material/cloud:")
    st.stop()

days = sorted(s.list("weatherDays"), key=lambda d: d["date"])
updated = (s.get_meta("weather-updated") or "|").split("|")
today = updated[1] or date.today().isoformat()
c = row(2, align="center")
if c[0].button("Update weather", type="primary", icon=":material/refresh:"):
    refresh(site)
c[1].caption(f"Last updated {updated[0]}" if updated[0] else "Not updated yet")
if not days:
    st.info("Press “Update weather” to load the last three months and the coming week.", icon=":material/cloud:")
    st.stop()
if updated[0] and updated[0] < date.today().isoformat():
    st.caption(":material/schedule: The forecast below is from the last update; update for the latest.")

# --- Alerts ----------------------------------------------------------------
for a in alerts(days, today):
    (st.error if a.level == "critical" else st.warning)(a.text, icon=":material/warning:")

# --- Today and the week ahead ---------------------------------------------
now = next((d for d in days if d["date"] == today), days[-1])
m = row(4)
m[0].metric(
    "Today", f"{now['tempMin']:.0f}–{now['tempMax']:.0f} °C", help=f"{now['date']} · minimum–maximum air temperature"
)
m[1].metric("Rain", fmt(now.get("precipitation"), 1, "mm"))
m[2].metric(
    "Outdoor VPD",
    fmt(daily_vpd(now["tempMin"], now["tempMax"], now["humidity"]), 2, "kPa")
    if now.get("humidity") is not None
    else "—",
    help="FAO-56: mean of saturation vapour pressure at Tmax and Tmin, less actual vapour pressure from mean RH",
)
m[3].metric(
    "Outdoor DLI",
    fmt(dli_from_radiation(now["radiation"]), 0, "mol m⁻² d⁻¹") if now.get("radiation") is not None else "—",
    help="≈ 2.06 × solar radiation (MJ m⁻² d⁻¹); PAR ≈ 45 % of sunlight energy, 4.57 µmol J⁻¹ (McCree 1972). "
    "Inside a greenhouse or under shade cloth it is lower by the cover's transmission.",
)
ahead = [d for d in days if d["date"] > today][:7]
if ahead:
    st.markdown("**Coming days**")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Date": f"{date.fromisoformat(d['date']):%a %d %b}",
                    "Min (°C)": d["tempMin"],
                    "Max (°C)": d["tempMax"],
                    "Rain (mm)": d.get("precipitation"),
                    "ET₀ (mm)": d.get("et0"),
                    "Wind max (km/h)": d.get("windMax"),
                }
                for d in ahead
            ]
        ),
        hide_index=True,
    )

bal = water_balance(days, today)
if bal:
    rain, et0, n = bal
    deficit = et0 - rain
    st.markdown(
        f":material/water_drop: Last {n} days: rain {rain:.0f} mm, reference evapotranspiration ET₀ {et0:.0f} mm → "
        + (
            f"**deficit {deficit:.0f} mm**; outdoor beds need irrigation."
            if deficit > 0
            else f"surplus {-deficit:.0f} mm."
        )
    )

# --- Trends ------------------------------------------------------------------
st.subheader("Trends", anchor=False)
span = st.segmented_control("Period", [30, 92, 365], default=30, format_func=lambda d: f"{d} days", key="wx-span")
start = (date.fromisoformat(today) - timedelta(days=(span or 30) - 1)).isoformat()
past = [d for d in days if start <= d["date"] <= today]
if len(past) >= 2:
    dates = [d["date"] for d in past]
    charts.show(
        charts.lines(
            dates,
            {"T max": [d["tempMax"] for d in past], "T min": [d["tempMin"] for d in past]},
            "Temperature (°C)",
            hover_unit=" °C",
        )
    )
    c = st.columns(2)
    with c[0]:
        st.markdown("**Rain**")
        charts.show(charts.bar(dates, [d.get("precipitation") or 0 for d in past], "mm", hover="%{y:.1f} mm"))
    with c[1]:
        base = st.number_input("Base temperature for degree days (°C)", 0.0, 20.0, 10.0, 0.5, key="wx-base")
        total, cum = 0.0, []
        for d in past:
            total += gdd(d["tempMin"], d["tempMax"], base)
            cum.append(round(total, 1))
        st.markdown(f"**Growing degree days** · {total:.0f} °C·d")
        charts.show(charts.lines(dates, {"GDD": cum}, "°C·d (cumulative)", height=240))
else:
    st.caption("Not enough days in this period; load history below.")

with st.expander("Load past weather (ERA5 archive)", icon=":material/history:"):
    st.caption(
        "Reanalysis from 1940 to about five days ago, for matching weather to past trials or sowings. Large ranges "
        "take a few seconds."
    )
    with st.form("wx-hist"):
        c = row(2)
        h_start = c[0].date_input("From", date.fromisoformat(today) - timedelta(days=365), format="YYYY-MM-DD")
        h_end = c[1].date_input("To", date.fromisoformat(today) - timedelta(days=6), format="YYYY-MM-DD")
        if st.form_submit_button("Load"):
            if (h_end - h_start).days > 3660:
                st.error("Load at most ten years at a time.")
            else:
                try:
                    with st.spinner("Fetching…"):
                        n = save_days(s, fetch_history(site, h_start.isoformat(), h_end.isoformat()))
                except WeatherError as e:
                    st.error(str(e))
                else:
                    flash(f"Loaded {n} days of past weather.")
                    st.rerun()

st.download_button(
    "Download weather (CSV)",
    pd.DataFrame(
        [
            {
                k: d.get(k)
                for k in (
                    "date",
                    "tempMin",
                    "tempMax",
                    "tempMean",
                    "humidity",
                    "precipitation",
                    "radiation",
                    "et0",
                    "windMax",
                    "forecast",
                    "source",
                )
            }
            for d in days
        ]
    ).to_csv(index=False),
    file_name=f"weather-{site.name}.csv",
    mime="text/csv",
    icon=":material/download:",
)
st.caption(
    "Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0): modelled for a grid cell of about 1–25 km "
    "around the site, not measured at the nursery. Greenhouse conditions belong in Environmental logs."
)
