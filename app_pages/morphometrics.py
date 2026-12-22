import re

import pandas as pd
import streamlit as st

from agroclimatic.science.calculations import (
    days_after_sowing,
    dickson_quality_index,
    relative_growth_rate,
    sturdiness_quotient,
)
from agroclimatic.science.plants import growth_rate, summarise
from agroclimatic.ui import charts
from agroclimatic.ui.common import (
    BatchIndex,
    by_date_desc,
    example_note,
    fmt,
    header,
    iso,
    num,
    record_table,
    row,
    save,
    store,
    today,
)

s = store()


def natural(tag: str) -> list:
    """Sort key so plant 2 comes before plant 10."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(tag))]


idx = BatchIndex(s)
items = s.list("growthMeasurements")
header("Growth & morphometrics", "Seedling height, root-collar diameter and biomass, with quality indices.")

if not idx.batches:
    st.info("Measurements belong to a sowing batch. Create a batch first.")
    st.stop()

recent = by_date_desc(items)
default = recent[0].get("batchId") if recent else None
if "_morph_show" in st.session_state:  # after saving, show the batch that was measured
    st.session_state["morph-batch"] = st.session_state.pop("_morph_show")
batch_id = idx.select("Batch", "morph-batch", value=st.session_state.get("morph-batch", default))
rows = by_date_desc(g for g in items if not batch_id or g.get("batchId") == batch_id)
series = list(reversed(rows))
means_tab, plants_tab = st.tabs(["Sample means", "Individual plants"])

with means_tab:

    def dqi(g):
        return (
            dickson_quality_index(g["avgHeightCm"], g["avgRCDmm"], g["shootDryWeight"], g["rootDryWeight"])
            if g.get("shootDryWeight") and g.get("rootDryWeight")
            else None
        )

    if rows:
        latest, first = rows[0], series[0]
        span = days_after_sowing(latest["date"], first["date"])
        rgr = relative_growth_rate(first["avgHeightCm"], latest["avgHeightCm"], span) if span > 0 else None
        with_mass = next((g for g in rows if dqi(g) is not None), None)
        c = row(3)
        c[0].metric(
            "Height", fmt(latest["avgHeightCm"], 1, "cm"), help=f"n = {latest['sampleSize']} · {latest['date']}"
        )
        c[1].metric("Root-collar diameter", fmt(latest["avgRCDmm"], 2, "mm"))
        c[2].metric("Sturdiness H/D", fmt(sturdiness_quotient(latest["avgHeightCm"], latest["avgRCDmm"]), 1, "cm mm⁻¹"))
        c = row(3)
        c[0].metric(
            "RGR (height)",
            fmt(rgr, 3, "d⁻¹"),
            help=f"(ln H₂ − ln H₁)/Δt over {span} days" if span > 0 else "Needs two measurement dates",
        )
        c[1].metric(
            "Shoot : root (dry)", fmt(with_mass["shootDryWeight"] / with_mass["rootDryWeight"], 2) if with_mass else "—"
        )
        c[2].metric(
            "Dickson quality index",
            fmt(dqi(with_mass), 2) if with_mass else "—",
            help="Total dry mass / (H/D + shoot/root), Dickson et al. (1960)"
            + (f" · {with_mass['date']}" if with_mass else " · needs dry masses"),
        )

    if batch_id and len(series) >= 2:
        dates = [g["date"] for g in series]
        c = st.columns(2)
        with c[0]:
            st.markdown("**Mean height**")
            charts.show(
                charts.lines(
                    dates, {"Height": [g["avgHeightCm"] for g in series]}, "Height (cm)", hover_unit=" cm", height=260
                )
            )
        with c[1]:
            st.markdown("**Mean root-collar diameter**")
            charts.show(
                charts.lines(dates, {"RCD": [g["avgRCDmm"] for g in series]}, "RCD (mm)", hover_unit=" mm", height=260)
            )
    elif not batch_id and rows:
        st.caption("Select a batch to see its growth curves.")

    with st.expander("New measurement", expanded=not items):
        with st.form("growth", clear_on_submit=True):
            # The form records against the batch chosen at the top of the page, so the two cannot differ.
            if batch_id:
                b = batch_id
                st.markdown(f"Recording for **{idx.label(batch_id)}** · change the batch at the top of the page")
            else:
                b = idx.select("Batch", "growth-batch")
            c = row(2)
            d = c[0].date_input("Date", today(), format="YYYY-MM-DD")
            n = c[1].number_input("Sample size (n)", min_value=1, step=1, value=30)
            st.markdown("**Non-destructive (means per seedling)**")
            c = row(5)
            h = c[0].number_input("Height (cm)", min_value=0.0, step=0.1, value=None, placeholder="15.2")
            rcd = c[1].number_input("Root-collar Ø (mm)", min_value=0.0, step=0.01, value=None, placeholder="4.20")
            leaves = c[2].number_input("Leaves (count)", min_value=0.0, step=1.0, value=None)
            spad = c[3].number_input("SPAD", min_value=0.0, max_value=100.0, step=0.1, value=None)
            lai = c[4].number_input("Leaf area index", min_value=0.0, step=0.01, value=None)
            st.markdown(
                "**Destructive sample (optional)** · mean mass per seedling; dry mass after oven-drying to constant weight"
            )
            c = row(4)
            sfw = c[0].number_input("Shoot fresh (g)", min_value=0.0, step=0.001, value=None, format="%.3f")
            rfw = c[1].number_input("Root fresh (g)", min_value=0.0, step=0.001, value=None, format="%.3f")
            sdw = c[2].number_input("Shoot dry (g)", min_value=0.0, step=0.001, value=None, format="%.3f")
            rdw = c[3].number_input("Root dry (g)", min_value=0.0, step=0.001, value=None, format="%.3f")
            if st.form_submit_button("Save measurement", type="primary"):
                if not b:
                    st.error("Select the batch you measured.")
                elif h is None or rcd is None:
                    st.error("Enter the mean height and root-collar diameter.")
                elif save(
                    lambda: s.add(
                        "growthMeasurements",
                        {
                            "batchId": b,
                            "date": iso(d),
                            "sampleSize": int(n),
                            "avgHeightCm": h,
                            "avgRCDmm": rcd,
                            "avgLeaves": num(leaves),
                            "leafAreaIndex": num(lai),
                            "spadValue": num(spad),
                            "shootFreshWeight": num(sfw) or None,
                            "rootFreshWeight": num(rfw) or None,
                            "shootDryWeight": num(sdw) or None,
                            "rootDryWeight": num(rdw) or None,
                        },
                    ),
                    "Measurement saved",
                ):
                    st.session_state["_morph_show"] = b
                    st.rerun()

    record_table(
        rows,
        {
            "Date": "date",
            "Batch": lambda g: idx.label(g.get("batchId"), g.get("legacyBatchLabel")),
            "n": "sampleSize",
            "Height (cm)": "avgHeightCm",
            "RCD (mm)": "avgRCDmm",
            "H/D": lambda g: round(sq, 1) if (sq := sturdiness_quotient(g["avgHeightCm"], g["avgRCDmm"])) else None,
            "Shoot dry (g)": "shootDryWeight",
            "Root dry (g)": "rootDryWeight",
            "DQI": lambda g: round(q, 3) if (q := dqi(g)) is not None else None,
            "SPAD": "spadValue",
            "LAI": "leafAreaIndex",
        },
        "growthMeasurements",
        "growth",
        empty="No measurements yet. Measure a sample of seedlings (e.g. n = 30) and record "
        "the means. Add dry masses after destructive sampling to get the Dickson index.",
    )
    example_note(rows)


with plants_tab:
    st.caption(
        "Tag seedlings and measure each one, so the variation within the batch (SD, 95 % interval, CV) is known and "
        "growth rates are computed plant by plant. Re-measure the same tags on later dates."
    )
    if not batch_id:
        st.info("Select a batch at the top of the page to record or view individual plants.")
        st.stop()

    plants = [p for p in s.list("plantMeasurements") if p.get("batchId") == batch_id]
    plant_dates = sorted({p["date"] for p in plants})

    with st.expander("Measure plants", expanded=not plants):
        d = st.date_input("Date", today(), format="YYYY-MM-DD", key="plant-date")
        tags = sorted({p["plant"] for p in plants if p["date"] == plant_dates[-1]}, key=natural) if plant_dates else []
        if f"plant-grid-{batch_id}" not in st.session_state:
            names = tags or [str(i) for i in range(1, 11)]
            blank = [None] * len(names)
            st.session_state[f"plant-grid-{batch_id}"] = pd.DataFrame(
                {"Plant": names, "Height (cm)": blank, "RCD (mm)": blank, "Shoot dry (g)": blank, "Root dry (g)": blank}
            ).astype(
                {"Plant": str, "Height (cm)": float, "RCD (mm)": float, "Shoot dry (g)": float, "Root dry (g)": float}
            )
        grid = st.data_editor(
            st.session_state[f"plant-grid-{batch_id}"],
            num_rows="dynamic",
            hide_index=True,
            column_config={
                "Plant": st.column_config.TextColumn("Plant", help="Tag or label of the seedling", required=True),
                "Height (cm)": st.column_config.NumberColumn(min_value=0.0, format="%.2f"),
                "RCD (mm)": st.column_config.NumberColumn(min_value=0.0, format="%.2f"),
                "Shoot dry (g)": st.column_config.NumberColumn(min_value=0.0, format="%.4f"),
                "Root dry (g)": st.column_config.NumberColumn(min_value=0.0, format="%.4f"),
            },
            key=f"plant-editor-{batch_id}",
        )
        st.caption(
            "One row per seedling; leave rows without a height blank. Tags from the last date are filled in so the same "
            "plants are re-measured. Dry masses come from destructive samples (optional). You can paste from a spreadsheet."
        )
        if st.button("Save plant measurements", type="primary", key="plant-save"):
            day = iso(d)
            entered = [
                r
                for _, r in grid.iterrows()
                if str(r["Plant"] or "").strip() and r["Height (cm)"] is not None and not pd.isna(r["Height (cm)"])
            ]
            names = [str(r["Plant"]).strip() for r in entered]
            if not entered:
                st.error("Enter at least one plant with a height.")
            elif len(set(names)) != len(names):
                st.error("Each plant tag can appear only once per date.")
            else:
                existing = {p["plant"]: p for p in plants if p["date"] == day}

                def write():
                    for r, name in zip(entered, names, strict=True):
                        rec = {
                            "batchId": batch_id,
                            "date": day,
                            "plant": name,
                            "heightCm": float(r["Height (cm)"]),
                            "rcdMm": num(r["RCD (mm)"]) or None,
                            "shootDryWeight": num(r["Shoot dry (g)"]) or None,
                            "rootDryWeight": num(r["Root dry (g)"]) or None,
                        }
                        if name in existing:
                            s.update("plantMeasurements", existing[name]["id"], rec)
                        else:
                            s.add("plantMeasurements", rec)

                if save(write, f"Saved {len(entered)} plants for {day}"):
                    st.session_state.pop(f"plant-grid-{batch_id}", None)
                    st.rerun()

    if plants:
        summary = summarise(plants)

        def ci(m, d=2):
            return f"{m.low:.{d}f}–{m.high:.{d}f}" if m and m.low is not None else None

        st.markdown("**Summary by date** · mean, SD, 95 % confidence interval and coefficient of variation")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Date": x.date,
                        "n": x.n,
                        "Height (cm)": round(x.height.mean, 2),
                        "SD": round(x.height.sd, 2) if x.height.sd is not None else None,
                        "95 % CI": ci(x.height),
                        "CV %": round(v, 1) if (v := x.cv(x.height)) is not None else None,
                        "RCD (mm)": round(x.rcd.mean, 2) if x.rcd else None,
                        "RCD 95 % CI": ci(x.rcd),
                        "RCD CV %": round(v, 1) if (v := x.cv(x.rcd)) is not None else None,
                        "H/D": round(x.sturdiness.mean, 2) if x.sturdiness else None,
                        "DQI": round(x.dqi.mean, 3) if x.dqi else None,
                        "DQI n": x.dqi.n if x.dqi else None,
                    }
                    for x in reversed(summary)
                ]
            ),
            hide_index=True,
            placeholder="—",
        )
        st.caption(
            "SD and CV describe plant-to-plant variation; the 95 % interval (t-distribution) is the uncertainty of the "
            "batch mean. H/D and the Dickson index are computed for each plant, then averaged."
        )
        if len(plant_dates) >= 2:
            c = row(2)
            first = c[0].selectbox("From", plant_dates, index=0, key="rgr-from")
            second = c[1].selectbox("To", plant_dates, index=len(plant_dates) - 1, key="rgr-to")
            g = growth_rate(plants, first, second)
            if g:
                st.metric(
                    "Relative height growth rate",
                    f"{g.rgr.mean:.4f} d⁻¹",
                    help="Mean of (ln H₂ − ln H₁)/Δt over plants measured on both dates (Hoffmann & Poorter 2002)",
                )
                st.caption(
                    f"{g.plants} tagged plants measured on both dates, {g.days} days apart · 95 % CI "
                    f"{g.rgr.low:.4f}–{g.rgr.high:.4f} d⁻¹ · SD {g.rgr.sd:.4f}."
                )
            else:
                st.caption("Choose two dates, the second later, with at least two plants measured on both.")
        latest = summary[-1]
        already = any(m["date"] == latest.date for m in rows)
        if not already and latest.rcd and latest.rcd.n == latest.n:
            if st.button(f"Add the {latest.date} means to the sample-mean records", key="plant-to-mean"):
                mass = latest.shoot_dry is not None and latest.shoot_dry.n == latest.n
                if save(
                    lambda: s.add(
                        "growthMeasurements",
                        {
                            "batchId": batch_id,
                            "date": latest.date,
                            "sampleSize": latest.n,
                            "avgHeightCm": round(latest.height.mean, 3),
                            "avgRCDmm": round(latest.rcd.mean, 3),
                            "shootDryWeight": round(latest.shoot_dry.mean, 5) if mass else None,
                            "rootDryWeight": round(latest.root_dry.mean, 5) if mass else None,
                        },
                    ),
                    "Sample means added",
                ):
                    st.rerun()
            st.caption("Adds the means to the Sample means tab, so charts, the batch page and reports include them.")
        record_table(
            sorted(plants, key=lambda p: (p["date"], natural(p["plant"])), reverse=True),
            {
                "Date": "date",
                "Plant": "plant",
                "Height (cm)": "heightCm",
                "RCD (mm)": "rcdMm",
                "H/D": lambda p: round(p["heightCm"] / p["rcdMm"], 2) if p.get("rcdMm") else None,
                "Shoot dry (g)": "shootDryWeight",
                "Root dry (g)": "rootDryWeight",
            },
            "plantMeasurements",
            "plants",
        )
