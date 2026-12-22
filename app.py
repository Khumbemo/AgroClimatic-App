"""AgroClimatic: nursery and greenhouse research app. Run with `streamlit run app.py`."""

import streamlit as st

st.set_page_config(page_title="AgroClimatic", page_icon="assets/icon.svg", layout="wide", initial_sidebar_state="auto")

from agroclimatic.ui.auth import require_password  # noqa: E402

require_password()

P = "app_pages/"
# Grouped by workflow: what the nursery holds, data recorded from it, growing conditions,
# research design and analysis, then outputs and tools.
pages = {
    "": [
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
    "Research & analysis": [
        st.Page(P + "method_guide.py", title="Method guide"),
        st.Page(P + "experiments.py", title="Experimental design"),
        st.Page(P + "surveys.py", title="Field surveys"),
        st.Page(P + "calculators.py", title="Calculators"),
    ],
    "Reports & data": [
        st.Page(P + "reports.py", title="Reports & labels"),
        st.Page(P + "import_data.py", title="Import data"),
    ],
    "Help & settings": [
        st.Page(P + "agrobot.py", title="Research assistant"),
        st.Page(P + "settings.py", title="Settings"),
    ],
}

# Keep lines and tables readable on wide desktop monitors; phones and tablets use the full width.
# On touch screens, give the 16 px "?" help icons (formulas, units) a 40 px tap area without moving them.
st.html(
    """<style>
[data-testid='stMainBlockContainer'] { max-width: 1280px; margin: 0 auto; }
@media (pointer: coarse) {
  [data-testid='stTooltipHoverTarget'] button { position: relative; }
  [data-testid='stTooltipHoverTarget'] button::after { content: ''; position: absolute; inset: -12px; }
}
</style>"""
)
st.logo("assets/logo.svg", icon_image="assets/icon.svg", size="large")
# Top navigation: section menus across the top on tablets and laptops, so the content gets the full
# screen width; on phones Streamlit folds the same menu into a slide-out panel.
st.navigation(pages, position="top").run()
