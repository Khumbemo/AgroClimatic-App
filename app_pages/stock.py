import math
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from agroclimatic.science.forecast import batch_stock, lot_outlook, ready_estimate
from agroclimatic.ui.common import fmt, header, row, store

s = store()
today = date.today().isoformat()
header("Stock & forecasts", "Live seedlings, expected losses and ready dates per batch, and how long seed stocks last.")

batches = s.list("batches")
lots = s.list("seedLots")
counts = s.list("germinationCounts")
deaths = s.list("mortalityEvents")
growth = s.list("growthMeasurements")
species = {x["id"]: x["botanicalName"] for x in s.list("species")}

# --- Seedlings -----------------------------------------------------------------
st.subheader("Seedlings", anchor=False)
c = row(2)
target = c[0].number_input(
    "Target height for dispatch (cm)",
    1.0,
    500.0,
    30.0,
    1.0,
    key="st-target",
    help="Common nursery targets are 20–40 cm for many tree species; use your species standard.",
)
horizon = c[1].selectbox("Project ahead", [30, 60, 90], format_func=lambda d: f"{d} days", key="st-horizon")


def reach_text(est) -> str:
    if est.days == 0:
        return "reached"
    if not est.date:
        return "not growing"
    return f"{est.date} (past: measure again)" if est.date < today else est.date


active = sorted((b for b in batches if b["status"] != "outplanted"), key=lambda b: b["batchNumber"])
rows, live_now, live_then, ready_soon = [], 0, 0, 0
for b in active:
    st_ = batch_stock(b, counts, deaths, today)
    est = ready_estimate([g for g in growth if g.get("batchId") == b["id"]], target)
    if st_.live is not None:
        live_now += st_.live
        live_then += st_.projected(horizon) or 0
    by = (date.fromisoformat(today) + timedelta(days=horizon)).isoformat()
    if est and (est.days == 0 or (est.date and today <= est.date <= by)):
        ready_soon += 1
    rows.append(
        {
            "Batch": b["batchNumber"],
            "Species": species.get(b.get("speciesId"), ""),
            "Status": b["status"],
            "Germinated": st_.germinated,
            "Deaths": st_.deaths,
            "Live now": st_.live,
            "Deaths per day (%)": round(100 * (1 - math.exp(-st_.daily_hazard)), 2)
            if st_.daily_hazard is not None
            else None,
            f"Live in {horizon} d": st_.projected(horizon),
            "Height (cm)": est.height if est else None,
            "RGR (d⁻¹)": round(est.rgr, 4) if est else None,
            "Reaches target": None if not est else reach_text(est),
        }
    )
m = row(3)
m[0].metric("Live seedlings", f"{live_now:,}", help="Germinated − recorded deaths, active batches with counts")
m[1].metric(
    f"Expected in {horizon} days", f"{live_then:,}", help="If each batch's death rate of the last 30 days continues"
)
m[2].metric(
    f"Ready within {horizon} days",
    ready_soon,
    help=f"Measured at or above {target:g} cm, or estimated to reach it within {horizon} days",
)
if rows:
    df = pd.DataFrame(rows)
    ints = ["Germinated", "Deaths", "Live now", f"Live in {horizon} d"]
    st.dataframe(df.astype(dict.fromkeys(ints, "Int64")), hide_index=True, placeholder="—")
    st.caption(
        "Live = germinated − deaths. Losses ahead assume the death rate of the last 30 days continues (constant daily "
        "hazard). Ready dates extend the relative growth rate (RGR) between the last two growth measurements; RGR "
        "normally falls as seedlings grow, so treat them as the earliest likely dates."
    )
else:
    st.info("No active batches.", icon=":material/potted_plant:")

# --- Seed lots -------------------------------------------------------------------
st.subheader("Seed lots", anchor=False)
outlooks = {x["id"]: lot_outlook(x, batches, counts, deaths, today) for x in lots}
if lots:
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Lot": x["lotNumber"],
                    "Species": species.get(x.get("speciesId"), ""),
                    "Stock (kg)": x.get("stockKg"),
                    "Seeds in stock": o.seeds_in_stock,
                    "Used, last 12 months (kg)": round(o.used_kg_year, 3) if o.used_kg_year is not None else None,
                    "Months left": round(o.months_left, 1) if o.months_left is not None else None,
                    "Germination (%)": round(100 * o.germination, 1) if o.germination is not None else None,
                    "Survival (%)": round(100 * o.survival, 1) if o.survival is not None else None,
                }
                for x in sorted(lots, key=lambda x: x["lotNumber"])
                for o in [outlooks[x["id"]]]
            ]
        ).astype({"Seeds in stock": "Int64"}),
        hide_index=True,
        placeholder="—",
    )
    st.caption(
        "Seeds in stock = stock (kg) × 10⁶ / thousand-seed weight (g). Use = seeds sown from the lot in the last "
        "12 months × seed weight. Germination and survival come from this lot's batches, or the viability test "
        "when no batch has counts."
    )

    st.markdown("**How much seed do I need?**")
    c = row(3)
    lot_id = c[0].selectbox(
        "Seed lot", [x["id"] for x in lots], format_func=lambda i: next(x["lotNumber"] for x in lots if x["id"] == i)
    )
    want = int(c[1].number_input("Seedlings wanted", 1, 10_000_000, 1000, 100))
    margin = c[2].number_input("Safety margin (%)", 0, 200, 10, 5, help="Extra seed for culling and losses")
    lot = next(x for x in lots if x["id"] == lot_id)
    o = outlooks[lot_id]
    need = o.seeds_needed(want)
    if need is None:
        st.info("Record a viability test or germination counts for this lot to estimate seed needs.")
    else:
        need = math.ceil(need * (1 + margin / 100))
        tsw = lot.get("thousandSeedWeightG")
        kg = need * tsw / 1e6 if tsw else None
        m = row(3)
        m[0].metric("Seeds to sow", f"{need:,}")
        m[1].metric("Seed weight", fmt(kg * 1000, 1, "g") if kg is not None else "—", help="Needs thousand-seed weight")
        if kg is not None and lot.get("stockKg") is not None:
            short = kg - lot["stockKg"]
            m[2].metric(
                "Stock after sowing",
                fmt(lot["stockKg"] - kg, 3, "kg"),
                delta="short" if short > 0 else None,
                delta_color="inverse",
            )
            if short > 0:
                st.warning(f"This lot is {short:.3f} kg short; collect or buy more seed.", icon=":material/warning:")
        st.caption(
            f"Seeds = {want:,} ÷ (germination {100 * o.germination:.0f} % from {o.germination_source}"
            + (f" × survival {100 * o.survival:.0f} %" if o.survival is not None else "")
            + f") × (1 + {margin:g} % margin)."
        )
else:
    st.info("No seed lots recorded.", icon=":material/inventory_2:")
