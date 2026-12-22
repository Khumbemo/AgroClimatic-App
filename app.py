"""AgroClimatic: nursery and greenhouse research app. Run with `streamlit run app.py`."""

import streamlit as st

st.set_page_config(
    page_title="AgroClimatic", page_icon="assets/icon.svg", layout="wide", initial_sidebar_state="expanded"
)

from agroclimatic.ui import shell, theme  # noqa: E402
from agroclimatic.ui.auth import require_password  # noqa: E402

theme.apply()  # logo and colours chosen in this browser
require_password()

P = "app_pages/"
# Grouped by workflow: what the nursery holds, data recorded from it, growing conditions,
# research design and analysis, then tools (reports, import, assistant, settings).
pages = {
    "Overview": [
        st.Page(P + "home.py", title="Overview", default=True),
    ],
    "Nursery": [
        st.Page(P + "batches.py", title="Nursery batches"),
        st.Page(P + "seed_lots.py", title="Seed lots"),
        st.Page(P + "species.py", title="Species database"),
        st.Page(P + "provenance.py", title="Provenance & lineage"),
        st.Page(P + "stock.py", title="Stock & forecasts"),
        st.Page(P + "spatial.py", title="Spatial mapping"),
    ],
    "Measurements": [
        st.Page(P + "germination.py", title="Germination tracker"),
        st.Page(P + "morphometrics.py", title="Growth & morphometrics"),
        st.Page(P + "mortality.py", title="Survival & mortality"),
        st.Page(P + "treatments.py", title="Treatment logs"),
        st.Page(P + "irrigation.py", title="Irrigation log"),
        st.Page(P + "substrate.py", title="Substrate & nutrients"),
    ],
    "Environment": [
        st.Page(P + "environment.py", title="Greenhouse climate"),
        st.Page(P + "weather.py", title="Outdoor weather"),
        st.Page(P + "audit.py", title="Instrument calibration"),
    ],
    "Research": [
        st.Page(P + "method_guide.py", title="Method guide"),
        st.Page(P + "experiments.py", title="Experimental design"),
        st.Page(P + "surveys.py", title="Field surveys"),
        st.Page(P + "calculators.py", title="Calculators"),
    ],
    "Tools": [
        st.Page(P + "reports.py", title="Reports & labels"),
        st.Page(P + "import_data.py", title="Import data"),
        st.Page(P + "agrobot.py", title="Research assistant"),
        st.Page(P + "settings.py", title="Settings"),
    ],
}

# Streamlit only routes here; the rail, section tabs and phone bar are drawn by ui/shell.py.
page = st.navigation(pages, position="hidden")
theme.sync()  # after navigation, so a theme change keeps the page that was asked for
shell.frame(pages, page)
page.run()
