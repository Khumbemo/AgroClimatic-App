import streamlit as st

from agroclimatic.reports import builders, labels
from agroclimatic.reports.render import render_docx, render_pdf
from agroclimatic.science.sampling import METHODS
from agroclimatic.ui.common import BatchIndex, header, store

s = store()
idx = BatchIndex(s)
header("Reports & labels", "Word and PDF reports for theses and records, and printable labels with QR codes.")

reports_tab, labels_tab = st.tabs([":material/description: Reports", ":material/qr_code_2: Labels"])

with reports_tab:
    kind = st.radio(
        "Report", ["Nursery summary", "Batch", "Experiment", "Field survey"], horizontal=True, key="rep-kind"
    )
    target = None
    if kind == "Batch":
        target = idx.select("Batch", "rep-batch", required=True)
    elif kind == "Experiment":
        exps = sorted(s.list("experiments"), key=lambda e: e["createdAt"], reverse=True)
        names = {e["id"]: e["name"] for e in exps}
        target = st.selectbox("Experiment", list(names), format_func=names.get, key="rep-exp") if exps else None
    elif kind == "Field survey":
        svs = sorted(s.list("surveys"), key=lambda e: e["createdAt"], reverse=True)
        names = {x["id"]: f"{x['name']} ({METHODS[x['method']]})" for x in svs}
        target = st.selectbox("Survey", list(names), format_func=names.get, key="rep-survey") if svs else None
    if kind != "Nursery summary" and not target:
        st.info(f"There is no {kind.lower()} to report on yet.")
        st.stop()
    st.caption(
        "Reports include an automatically written Methods paragraph with the formulas, tests and references used."
    )
    if st.button("Prepare report", type="primary", icon=":material/description:"):
        with st.spinner("Preparing…"):
            try:
                rep = {
                    "Nursery summary": lambda: builders.nursery_report(s),
                    "Batch": lambda: builders.batch_report(s, target),
                    "Experiment": lambda: builders.experiment_report(s, target),
                    "Field survey": lambda: builders.survey_report(s, target),
                }[kind]()
                st.session_state["rep-ready"] = (kind, target, rep.title, render_docx(rep), render_pdf(rep))
            except KeyError as e:
                st.error(str(e))
    ready = st.session_state.get("rep-ready")
    if ready and ready[:2] == (kind, target):
        _, _, title, docx_bytes, pdf_bytes = ready
        stem = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in title).strip().replace(" ", "-")
        with st.container(horizontal=True, gap="small"):
            st.download_button(
                "Word (.docx)",
                docx_bytes,
                file_name=f"{stem}.docx",
                icon=":material/download:",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
            st.download_button(
                "PDF", pdf_bytes, file_name=f"{stem}.pdf", mime="application/pdf", icon=":material/download:"
            )

with labels_tab:
    st.caption(
        "A4 sheets of 24 labels (3 × 8, 70 × 37 mm). QR codes hold only record identifiers, so blind trials stay blind."
    )
    exps = sorted(s.list("experiments"), key=lambda e: e["createdAt"], reverse=True)
    st.markdown("**Plot labels for an experiment**")
    if exps:
        names = {e["id"]: e["name"] for e in exps}
        exp_id = st.selectbox("Experiment", list(names), format_func=names.get, key="lab-exp")
        exp = next(e for e in exps if e["id"] == exp_id)
        show = True
        if exp.get("blindMode"):
            show = st.toggle("Print treatment names (otherwise blind codes)", value=False, key="lab-show")
        st.download_button(
            f"Plot labels ({len(exp['assignments'])} plots, PDF)",
            labels.plot_labels(exp, show),
            file_name=f"{exp['name']}-plot-labels.pdf",
            mime="application/pdf",
            icon=":material/download:",
        )
    else:
        st.caption("No experiments yet.")
    st.markdown("**Batch labels**")
    active = [b for b in idx.batches if b["status"] != "outplanted"]
    chosen = st.multiselect(
        "Batches",
        [b["id"] for b in idx.batches],
        default=[b["id"] for b in active],
        format_func=lambda i: idx.label(i),
        key="lab-batches",
    )
    if chosen:
        species = {k: v["botanicalName"] for k, v in idx.species.items()}
        picked = [idx.by_id[i] for i in chosen]
        st.download_button(
            f"Batch labels ({len(picked)}, PDF)",
            labels.batch_labels(picked, species),
            file_name="batch-labels.pdf",
            mime="application/pdf",
            icon=":material/download:",
        )
