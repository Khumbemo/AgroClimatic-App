import streamlit as st

from agroclimatic.science.calculations import (
    cumulative_germination,
    days_after_sowing,
    germination_energy,
    germination_percent,
    germination_speed_index,
    late_counts,
    mean_germination_time,
)
from agroclimatic.science.germination_curve import coolbear_t50, fit_log_logistic
from agroclimatic.science.intervals import wilson
from agroclimatic.services.ai import ai_enabled, interpret
from agroclimatic.ui import charts
from agroclimatic.ui.common import BatchIndex, by_date_desc, fmt, header, iso, record_table, row, save, store, today

s = store()
idx = BatchIndex(s)
all_counts = s.list("germinationCounts")
header("Germination tracker", "Daily emergence counts per batch, with standard germination indices.")

if not idx.batches:
    st.info("Germination counts belong to a sowing batch. Create a batch first.")
    st.page_link("app_pages/batches.py", label="Create a batch")
    st.stop()

# Default to the batch with the most recent count, else the newest batch.
recent = by_date_desc(all_counts)
default = (recent[0].get("batchId") if recent else None) or sorted(idx.batches, key=lambda b: b["batchNumber"])[-1][
    "id"
]
batch_id = idx.select("Batch", "germ-batch", value=st.session_state.get("germ-batch", default), required=True)
batch = idx.by_id.get(batch_id)
if not batch:
    st.stop()

counts = sorted((c for c in all_counts if c.get("batchId") == batch_id), key=lambda c: (c["date"], c["createdAt"]))
n0, sowing = batch.get("seedsSown") or 0, batch.get("sowingDate")
c = row(2)
c[0].caption(f"Seeds sown (N): **{n0 or '—'}**")
c[1].caption(f"Sowing date: **{sowing or '—'}**")
if not batch.get("seedsSown"):
    with st.form("seeds"):
        n = st.number_input("Enter seeds sown for this batch", min_value=1, step=1, value=None)
        if st.form_submit_button("Save") and n:
            if save(lambda: s.update("batches", batch_id, {"seedsSown": int(n)})):
                st.rerun()
if not sowing:
    st.warning(
        "No sowing date on this batch, so timing indices can't be calculated. Add it on the batch page.",
    )

total = sum(c["count"] for c in counts)
gp = germination_percent(counts, n0)
ge = germination_energy(counts, n0, sowing, 7) if sowing else None
gsi = germination_speed_index(counts, sowing) if sowing and counts else None
mgt = mean_germination_time(counts, sowing) if sowing else None
m = row(4)
m[0].metric("Germination", fmt(gp, 1, "%"), help=f"Σn / N × 100 · {total} seeds")
m[1].metric("Energy (day 7)", fmt(ge, 1, "%"), help="% of seeds sown that germinated by day 7 after sowing")
m[2].metric("Speed index", fmt(gsi, 2, "seeds d⁻¹"), help="Maguire (1962): Σ(nᵢ / tᵢ)")
m[3].metric("Mean germination time", fmt(mgt, 1, "days"), help="Σ(tᵢ·nᵢ) / Σnᵢ")
late = late_counts(counts, sowing) if sowing else []


def lateness(day: int, gap: int | None) -> str:
    return f"{day} days after sowing" + (f" and {gap} days after the count before it" if gap is not None else "")


if late:
    st.warning(
        "Check the date of "
        + "; ".join(f"the count on {d}, {lateness(day, gap)}" for d, day, gap in late)
        + ". A late count raises the mean germination time and changes the fitted curve. "
        "If a date is wrong, correct it in the table below."
    )
ci = wilson(total, n0) if n0 and counts else None
if ci:
    st.caption(
        f"Germination 95 % confidence interval: {ci.low * 100:.1f}–{ci.high * 100:.1f} % (Wilson score, n = {n0}). "
        "It treats seeds as independent; compare treatments with replicated trays in Experimental design."
    )

t50 = coolbear_t50(counts, sowing) if sowing and counts else None
fit = fit_log_logistic(counts, sowing, n0) if sowing and n0 and counts else None
if t50 is not None:
    m = row(4)
    m[0].metric(
        "T50",
        fmt(t50, 1, "days"),
        help="Days to 50 % of final germination, interpolated between counts (Coolbear et al. 1984)",
    )
    if fit:
        m[1].metric("Fitted maximum", fmt(fit.gmax, 1, "%"), help="Gmax of the log-logistic curve (% of seeds sown)")
        m[2].metric("Fitted T50", fmt(fit.t50, 1, "days"), help=f"± {fmt(fit.se[1], 2)} days (standard error)")
        m[3].metric(
            "Uniformity (t10–t90)",
            fmt(fit.uniformity, 1, "days"),
            help="Days from 10 % to 90 % of final germination; smaller means more even emergence",
        )
        st.caption(
            f"Three-parameter log-logistic curve G(t) = Gmax / (1 + (t / T50)^−b), b = {fmt(fit.b, 2)}, "
            f"R² = {fmt(fit.r2, 3)}; t10 = {fmt(fit.t10, 1)} d, t90 = {fmt(fit.t90, 1)} d. Curve fits need "
            "counts that cover the rise and the plateau; trust them less while germination is still climbing."
        )
    else:
        st.caption(
            "A germination curve is fitted once there are at least five counts after sowing (three parameters need spare points to estimate their error)."
        )


def save_count(record: dict) -> None:
    if save(lambda: s.add("germinationCounts", record), "Count saved"):
        st.session_state.pop("late-count", None)
        st.rerun()


pending = st.session_state.get("late-count")
if pending and (pending["batchId"] != batch_id or not sowing):
    del st.session_state["late-count"]  # the question no longer applies
    pending = None

with st.form("new-count", clear_on_submit=True):
    st.markdown(f"**New count · {batch['batchNumber']}**")
    c = row(3, align="bottom")
    d = c[0].date_input("Count date", today(), format="YYYY-MM-DD")
    n = c[1].number_input("Newly germinated since last count", min_value=0, step=1, value=None, placeholder="0")
    if c[2].form_submit_button("Save count", type="primary"):
        if n is None:
            st.error("Enter the number of newly germinated seeds.")
        elif sowing and days_after_sowing(iso(d), sowing) < 0:
            st.error("The count date is before the batch was sown.")
        else:
            record = {"batchId": batch_id, "date": iso(d), "count": int(n)}
            pending = None
            st.session_state.pop("late-count", None)
            if sowing and any(x[0] == record["date"] for x in late_counts([*counts, record], sowing)):
                pending = st.session_state["late-count"] = record
            else:
                save_count(record)

if pending:
    day = days_after_sowing(pending["date"], sowing)
    before = max((c["date"] for c in counts if c["date"] <= pending["date"]), default=None)
    gap = days_after_sowing(pending["date"], before) if before else None
    with st.container(border=True):
        st.warning(
            f"Not saved yet. {pending['count']} germinated on {pending['date']} is {lateness(day, gap)}. "
            "Is the date right?"
        )
        c = st.columns(2)
        if c[0].button("Save with this date", type="primary", width="stretch"):
            save_count(pending)
        if c[1].button("Discard this count", width="stretch"):
            del st.session_state["late-count"]
            st.rerun()

if counts:
    labels = [f"D{days_after_sowing(c['date'], sowing)}" if sowing else c["date"] for c in counts]
    x_title = "Days after sowing" if sowing else "Date"
    cum = cumulative_germination(counts, n0)
    c = st.columns(2)
    with c[0]:
        st.markdown("**New germinants per count**")
        charts.show(charts.bar(labels, [c["count"] for c in counts], "Seeds", x_title, hover="%{y} seeds"))
    with c[1]:
        st.markdown("**Cumulative germination**")
        if n0:
            charts.show(
                charts.lines(
                    labels,
                    {"Cumulative": [round(x, 1) for x in cum]}
                    | (
                        {
                            "Fitted curve": [
                                round(float(fit.at(max(days_after_sowing(c["date"], sowing), 1e-9))), 1) for c in counts
                            ]
                        }
                        if fit
                        else {}
                    ),
                    "Germination (% of sown)",
                    x_title,
                    hover_unit=" %",
                )
            )
        else:
            st.caption("Needs seeds sown.")
    if ai_enabled():
        if st.button("Interpret with AI"):
            with st.spinner("Asking Gemini…"):
                daily = ", ".join(f"{c['date']} +{c['count']}" for c in counts)
                try:
                    st.info(
                        interpret(
                            f"Batch {batch['batchNumber']}: {n0} seeds sown on {sowing}. Final germination {fmt(gp)} %, "
                            f"germination energy (day 7) {fmt(ge)} %, speed index {fmt(gsi, 2)} seeds/day, mean germination "
                            f"time {fmt(mgt)} days. Daily counts: {daily}."
                        )
                    )
                except Exception as e:  # network or API error
                    st.error(f"Could not get an interpretation: {e}")

    cum_by_id = {c["id"]: cum[i] for i, c in enumerate(sorted(counts, key=lambda c: c["date"]))}
    record_table(
        list(reversed(counts)),
        {
            "Date": "date",
            "Day after sowing": lambda c: days_after_sowing(c["date"], sowing) if sowing else None,
            "New germinants": "count",
            "Cumulative (%)": lambda c: round(cum_by_id[c["id"]], 1) if n0 else None,
        },
        "germinationCounts",
        "counts",
    )
else:
    st.info(
        "No counts for this batch yet. Count newly emerged seedlings at regular intervals (e.g. every 2–3 days).",
    )
