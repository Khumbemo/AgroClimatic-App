import pandas as pd
import streamlit as st

from agroclimatic.data import importer
from agroclimatic.data.fields import COLLECTION_LABELS, TABULAR, fields_of
from agroclimatic.ui.common import flash, header, store

s = store()
header("Import data", "Bring field sheets in from Excel or CSV. Every row is checked before anything is saved.")

collection = st.selectbox("What are you importing?", TABULAR, format_func=COLLECTION_LABELS.get, key="imp-collection")
st.download_button(
    "Download the Excel template",
    importer.template(collection),
    file_name=f"agroclimatic-{collection}-template.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    icon=":material/download:",
    help="The 'Data' sheet has the column headings; the 'Guide' sheet says what each column takes.",
)
st.caption(
    "Batches, species and seed lots are matched by batch number, botanical name and lot number. Dates must be "
    "YYYY-MM-DD or real spreadsheet dates, so a day and month can never be swapped."
)

upload = st.file_uploader("Spreadsheet (.xlsx or .csv)", type=["xlsx", "xlsm", "csv"], key=f"imp-file-{collection}")
if upload is None:
    st.stop()
try:
    df = importer.read_table(upload.getvalue(), upload.name)
except Exception as e:  # unreadable file: say so rather than crash
    st.error(f"Could not read that file: {e}")
    st.stop()

preview = importer.preview(collection, df, s)
labels = {f.name: f.label for f in fields_of(collection)}
st.caption("Columns used: " + ", ".join(f"{c} → {labels[f]}" for c, f in preview.columns.items()))
if preview.ignored:
    st.caption("Columns ignored (not recognised): " + ", ".join(preview.ignored))
if preview.missing:
    st.error("Required columns are missing: " + ", ".join(preview.missing) + ". Use the template's headings.")
    st.stop()

bad = [r for r in preview.rows if r.errors]
dups = [r for r in preview.valid if r.duplicate]
c = st.columns(3)
c[0].metric("Rows ready", len(preview.valid))
c[1].metric("Rows with problems", len(bad))
c[2].metric("Already in the app", len(dups), help="Identical to an existing record")

if bad:
    st.markdown("**Rows that will not be imported**")
    st.dataframe(pd.DataFrame([{"Row": r.row, "Problems": "; ".join(r.errors)} for r in bad]), hide_index=True)
if preview.valid:
    st.markdown("**Rows ready to import**")
    st.dataframe(
        pd.DataFrame([{"Row": r.row, **{labels.get(k, k): v for k, v in r.data.items()}} for r in preview.valid[:200]]),
        hide_index=True,
        placeholder="—",
    )
    skip = st.checkbox("Skip rows identical to existing records", value=True, disabled=not dups)
    n = len(preview.valid) - (len(dups) if skip else 0)
    if st.button(f"Import {n} row{'s' if n != 1 else ''}", type="primary", disabled=n == 0, icon=":material/upload:"):
        added = importer.commit(preview, s, skip_duplicates=skip)
        st.session_state.pop(f"imp-file-{collection}", None)
        flash(f"Imported {added} {COLLECTION_LABELS[collection].lower()}.")
        st.rerun()
