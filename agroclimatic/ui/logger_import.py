"""Greenhouse climate page: import a data-logger export and save it as daily climate readings."""

from __future__ import annotations

import csv
import io
import re
import warnings

import pandas as pd
import streamlit as st

from agroclimatic.science.logger import LUX_PER_PAR_SUN, Reading, daily, fahrenheit_to_celsius, finite
from agroclimatic.ui.common import row, save

GUESS = {
    "time": r"date|time|stamp",
    "temp": r"temp|°\s*[cf]\b|\bt\s*\(",
    "rh": r"\brh\b|humid",
    "par": r"\bpar\b|ppfd|light|lux|µmol|umol|quantum",
    "co2": r"co2|co₂|carbon",
}


def _rows_from_upload(name: str, data: bytes) -> list[list[str]]:
    if name.lower().endswith((".xlsx", ".xls")):
        df = pd.read_excel(io.BytesIO(data), header=None, dtype=str)
        return [["" if pd.isna(v) else str(v) for v in r] for r in df.itertuples(index=False)]
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = "\n".join(text.splitlines()[:40])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]


def _is_time(v: str) -> bool:
    v = v.strip()
    if not re.search(r"\d{1,4}[-/.:]\d{1,2}", v):
        return False
    with warnings.catch_warnings():  # pandas warns when it has to guess the order of day and month
        warnings.simplefilter("ignore")
        return any(not pd.isna(pd.to_datetime(v, errors="coerce", dayfirst=df)) for df in (False, True))


def find_table(rows: list[list[str]]) -> pd.DataFrame:
    """Locate the header row (loggers often write a few lines of metadata first) and return the table."""
    for h in range(min(30, len(rows) - 1)):
        header, body = rows[h], rows[h + 1 : h + 4]
        if len([c for c in header if c.strip()]) < 2 or not body:
            continue
        if any(all(j < len(b) and _is_time(b[j]) for b in body) for j in range(len(header))):
            names, seen = [], {}
            for i, c in enumerate(header):
                c = c.strip() or f"Column {i + 1}"
                seen[c] = seen.get(c, 0) + 1
                names.append(c if seen[c] == 1 else f"{c} ({seen[c]})")
            width = len(names)
            data = [(r + [""] * width)[:width] for r in rows[h + 1 :]]
            return pd.DataFrame(data, columns=names)
    raise ValueError("No column of dates and times was found. Export the logger data as CSV or Excel with headings.")


def _guess(columns: list[str], kind: str, used: set[str]) -> str | None:
    for c in columns:
        if c not in used and re.search(GUESS[kind], c, re.I):
            return c
    return None


def _day_first(values: list[str]) -> bool:
    """
    Whether dates are written day first (DD/MM). A day above 12 settles it; otherwise both readings are
    tried and the one with more valid dates, then the shorter span, is kept: a continuous log covers
    consecutive days, while the wrong order spreads them over months.
    """
    sample = [str(v) for v in values]
    for v in sample[:500]:
        m = re.match(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-]\d{2,4}", v)
        if m and int(m.group(1)) > 12:
            return True
        if m and int(m.group(2)) > 12:
            return False
    if not any(re.match(r"\s*\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}", v) for v in sample[:50]):
        return False  # ISO dates (YYYY-MM-DD) are unambiguous

    def score(day_first: bool) -> tuple[int, float]:
        t = pd.to_datetime(pd.Series(sample), errors="coerce", dayfirst=day_first, format="mixed")
        valid = t.dropna()
        span = (valid.max() - valid.min()).total_seconds() if len(valid) else float("inf")
        return (-len(valid), span)

    return score(True) < score(False)


def logger_import(s, existing: list[dict]) -> None:
    st.caption(
        "Upload the CSV or Excel export of a temperature / humidity logger (optionally with a PAR or light "
        "sensor and CO₂). Readings are combined into one climate record per day: time-weighted means, minimum "
        "and maximum, VPD averaged over the readings, and the daily light integral summed from PAR."
    )
    up = st.file_uploader("Logger file", type=["csv", "txt", "tsv", "xlsx"], key="logger-file")
    if not up:
        return
    try:
        table = find_table(_rows_from_upload(up.name, up.getvalue()))
    except (ValueError, UnicodeDecodeError) as e:
        st.error(str(e))
        return
    cols = list(table.columns)
    st.dataframe(table.head(5), hide_index=True)
    st.caption(f"{len(table)} rows found. Check which column holds what:")
    used: set[str] = set()
    guesses = {}
    for kind in ("time", "temp", "rh", "par", "co2"):
        guesses[kind] = _guess(cols, kind, used)
        if guesses[kind]:
            used.add(guesses[kind])
    none = "(none)"

    def pick(col, label, kind, optional=False, help=None):
        opts = ([none] if optional else []) + cols
        g = guesses.get(kind)
        return col.selectbox(label, opts, index=opts.index(g) if g in opts else 0, key=f"lg-{kind}", help=help)

    c = row(3)
    tcol = pick(c[0], "Date and time", "time")
    time2 = c[1].selectbox(
        "Separate time column", [none, *cols], key="lg-time2", help="Only if date and time are in two columns"
    )
    day_first = c[2].checkbox(
        "Day before month (DD/MM)",
        value=_day_first(list(table[tcol].astype(str))),
        key="lg-dayfirst",
        help="Set automatically when a day above 12 appears first",
    )
    c = row(3)
    temp_col = pick(c[0], "Temperature", "temp")
    temp_unit = c[1].selectbox(
        "Temperature unit",
        ["°C", "°F"],
        index=1 if re.search(r"°?\s*F\b", temp_col or "") and "°C" not in (temp_col or "") else 0,
        key="lg-tunit",
    )
    rh_col = pick(c[2], "Relative humidity (%)", "rh")
    c = row(3)
    par_col = pick(c[0], "Light", "par", optional=True)
    light_unit = c[1].selectbox(
        "Light unit",
        ["PAR (µmol m⁻² s⁻¹)", "Illuminance (lux), sunlight"],
        index=1 if re.search(r"lux", par_col or "", re.I) else 0,
        key="lg-lunit",
        help=f"Lux is converted with 1 µmol m⁻² s⁻¹ ≈ {LUX_PER_PAR_SUN:g} lux, valid for sunlight only "
        "(Thimijan & Heins 1983). A quantum (PAR) sensor is preferable.",
    )
    co2_col = pick(c[2], "CO₂ (ppm)", "co2", optional=True)
    coverage = st.slider(
        "Keep days with at least this share of 24 h logged (%)",
        50,
        100,
        90,
        5,
        key="lg-cov",
        help="Partly logged days give biased means and light integrals (only some hours counted).",
    )

    stamp = table[tcol].astype(str) + ("" if time2 == none else " " + table[time2].astype(str))
    times = pd.to_datetime(stamp, errors="coerce", dayfirst=day_first, format="mixed")
    readings, bad, clipped = [], 0, 0
    for t, row_ in zip(times, table.itertuples(index=False), strict=True):
        rec = dict(zip(cols, row_, strict=True))
        temp, rh = finite(rec[temp_col]), finite(rec[rh_col])
        par = finite(rec[par_col]) if par_col != none else None
        co2 = finite(rec[co2_col]) if co2_col != none else None
        if pd.isna(t) or temp is None or rh is None or (par_col != none and par is None):
            bad += 1
            continue
        if temp_unit == "°F":
            temp = fahrenheit_to_celsius(temp)
        if not 0 <= rh <= 100:
            clipped += 1
            rh = min(max(rh, 0.0), 100.0)
        if par is not None and light_unit.startswith("Illuminance"):
            par = par / LUX_PER_PAR_SUN
        readings.append(Reading(t.to_pydatetime(), temp, rh, par, co2))
    try:
        days, skipped = daily(readings, coverage)
    except ValueError as e:
        st.error(str(e))
        return
    notes = []
    if bad:
        notes.append(f"{bad} rows without a valid time or value were skipped")
    if clipped:
        notes.append(f"{clipped} humidity values outside 0–100 % were set to the nearest limit")
    if skipped:
        notes.append(
            f"{len(skipped)} partly logged day(s) left out: {', '.join(skipped[:6])}{'…' if len(skipped) > 6 else ''}"
        )
    if not days:
        st.warning("No complete days in this file. " + "; ".join(notes))
        return
    preview = pd.DataFrame(
        [
            {
                "Date": d.date,
                "Readings": d.readings,
                "Covered %": round(d.coverage, 1),
                "T min": round(d.temp_min, 1),
                "T mean": round(d.temp_mean, 1),
                "T max": round(d.temp_max, 1),
                "RH %": round(d.rh_mean, 1),
                "VPD (kPa)": round(d.vpd_mean, 2),
                "DLI (mol m⁻² d⁻¹)": round(d.dli, 2) if d.dli is not None else None,
                "Light hours": round(d.photoperiod, 1) if d.photoperiod is not None else None,
                "CO₂": round(d.co2_mean) if d.co2_mean is not None else None,
            }
            for d in days
        ]
    )
    st.markdown(f"**{len(days)} day(s) ready to save**")
    st.caption(
        f"Dates read as {'day/month' if day_first else 'month/day'} · logged from {min(r.time for r in readings):%Y-%m-%d %H:%M} "
        f"to {max(r.time for r in readings):%Y-%m-%d %H:%M}. Check these dates before saving."
    )
    st.dataframe(preview, hide_index=True, placeholder="—")
    if notes:
        st.caption("; ".join(notes).capitalize() + ".")
    have = {r["date"]: r for r in existing}
    clash = [d for d in days if d.date in have]
    replace = False
    if clash:
        replace = st.checkbox(
            f"Replace the {len(clash)} reading(s) already recorded for these dates",
            key="lg-replace",
            help="Otherwise those dates are skipped.",
        )
    if st.button("Save daily readings", type="primary", key="lg-save"):

        def write():
            n = 0
            for d in days:
                rec = d.record()
                if d.date in have:
                    if replace:
                        s.update("climateReadings", have[d.date]["id"], {**rec, "isExample": None})
                        n += 1
                else:
                    s.add("climateReadings", rec)
                    n += 1
            return n

        if save(write, "Logger readings saved"):
            st.rerun()
