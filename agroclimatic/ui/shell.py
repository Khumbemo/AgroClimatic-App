"""
The frame around every page: where you are and how to get elsewhere.

One list of six destinations, named in plain words, shown in the form that suits the screen (CSS decides, so nothing
depends on guessing the device):
- 1100 px and wider: a left rail with labels; the open section lists its pages underneath
- 768–1099 px: a narrower rail; the section's pages are tabs above the page
- phones: the six destinations as a bar at the bottom; the section's pages are tabs above the page
"""

from __future__ import annotations

import streamlit as st

# What people record most often: (label, page file)
ENTRY = [
    ("Germination count", "germination.py"),
    ("Climate reading", "environment.py"),
    ("Growth measurement", "morphometrics.py"),
    ("Seedling deaths", "mortality.py"),
    ("Irrigation", "irrigation.py"),
    ("New batch", "batches.py"),
]

CSS = """
/* page frame */
[data-testid='stMainBlockContainer'] { max-width: 1160px; margin: 0 auto; padding: 1rem 2rem 4rem; }
/* Streamlit's top bar is empty here; let clicks through to the tabs beneath it */
[data-testid='stHeader'], [data-testid='stHeader'] * { background: transparent; pointer-events: none; }
[data-testid='stHeader'] button, [data-testid='stHeader'] a { pointer-events: auto; }
[data-testid='stMainBlockContainer'] h1 { font-size: 1.9rem; letter-spacing: -0.02em; padding: 0; line-height: 1.15; }
[data-testid='stMainBlockContainer'] h2 { font-size: 1.5rem; }
[data-testid='stMainBlockContainer'] h3 { font-size: 1.2rem; letter-spacing: -0.01em; padding-top: 0.5rem; }
[data-testid='stMetricValue'] { font-size: 1.6rem; font-variant-numeric: tabular-nums; }
[data-testid='stMetricLabel'] p { font-size: 0.9rem; opacity: 0.8; }

/* rail */
[data-testid='stSidebar'] {
  background: var(--ac-bg); border-right: 1px solid var(--ac-border);
  transform: none !important; min-width: 256px !important; max-width: 256px !important; width: 256px !important;
}
[data-testid='stSidebarCollapseButton'], [data-testid='stSidebar'] > div:last-child:not([data-testid]) { display: none; }
[data-testid='stSidebarContent'] { background: var(--ac-bg); }
[data-testid='stSidebarContent'] { padding: 0 !important; scrollbar-width: thin; }
[data-testid='stSidebarHeader'] { padding-left: 1.9rem; }
[data-testid='stSidebarUserContent'] { padding-left: 1rem !important; padding-right: 1rem !important; }
.st-key-rail { gap: 0.15rem; }
.st-key-rail [data-testid='stElementContainer'], .st-key-section-tabs [data-testid='stElementContainer'], .st-key-phone-bar [data-testid='stElementContainer'] { margin: 0; }
.st-key-section-tabs [data-testid='stPageLink-NavLink'], .st-key-phone-bar [data-testid='stPageLink-NavLink'] { margin: 0; }
.st-key-rail [data-testid='stPageLink-NavLink'] { border-radius: 999px; padding: 0.4rem 0.9rem; background: transparent; }
.st-key-rail [data-testid='stPageLink-NavLink']:hover { background: var(--ac-soft); }
.st-key-rail [data-testid='stPageLink-NavLink'] p { font-size: 1.12rem; font-weight: 420; color: var(--ac-text); }
.st-key-rail .st-key-rail-on [data-testid='stPageLink-NavLink'] p { font-weight: 750; }
.st-key-rail-pages { gap: 0; margin: 0 0 0.5rem 0.9rem; border-left: 1px solid var(--ac-border); padding-left: 0.3rem; }
.st-key-rail-pages [data-testid='stPageLink-NavLink'] { padding: 0.12rem 0.6rem; }
.st-key-rail-pages [data-testid='stPageLink-NavLink'] p { font-size: 0.95rem; }
.st-key-rail-pages .st-key-page-on [data-testid='stPageLink-NavLink'] p { font-weight: 700; color: var(--ac-accent); }
.st-key-rail-record { margin-top: 1rem; }
.st-key-rail-record button { min-height: 3rem; justify-content: center; }
[data-testid^='stBaseButton-primary'], [data-testid^='stBaseButton-primary'] p { color: var(--ac-bg); }
.st-key-rail-record button p { font-size: 1.05rem; font-weight: 700; }

/* menus for small screens; frame() gives them a native height of 1 px */
[data-testid='stLayoutWrapper']:has(> .st-key-small-nav) { display: none; }
.st-key-small-nav { height: auto !important; overflow: visible !important; padding: 0; }

/* the section's pages as tabs, and the phone bar: hidden while the wide rail shows them */
.st-key-section-tabs, .st-key-phone-bar, .st-key-phone-entry { display: none; }
[data-testid='stLayoutWrapper']:has(> .st-key-section-tabs), [data-testid='stLayoutWrapper']:has(> .st-key-phone-entry) { display: none; }
.st-key-section-tabs { flex-wrap: nowrap; overflow-x: auto; gap: 0; scrollbar-width: none; border-bottom: 1px solid var(--ac-border); }
.st-key-section-tabs > div { flex: 0 0 auto; width: auto !important; }
[data-testid='stMainBlockContainer'] .st-key-section-tabs [data-testid='stPageLink-NavLink'] { background: transparent; border-radius: 0; padding: 0.75rem 0.9rem; }
[data-testid='stMainBlockContainer'] .st-key-section-tabs [data-testid='stPageLink-NavLink'] p { font-size: 0.97rem; white-space: nowrap; overflow: visible; color: var(--ac-text); font-weight: 420; }
[data-testid='stMainBlockContainer'] .st-key-section-tabs .st-key-tab-on [data-testid='stPageLink-NavLink'] { box-shadow: inset 0 -3px 0 var(--ac-accent); }
[data-testid='stMainBlockContainer'] .st-key-section-tabs .st-key-tab-on [data-testid='stPageLink-NavLink'] p { font-weight: 700; }

/* cover */
.st-key-page-header { min-height: 7.25rem; padding: 1.15rem 1.4rem; border-radius: 16px; background-color: var(--ac-soft); gap: 0.65rem; margin-bottom: 0.5rem; }
.st-key-page-header [data-testid='stCaptionContainer'] { margin: 0; }
.st-key-page-header [data-testid='stHeading'] { margin-bottom: 0.3rem; }
.st-key-page-header [data-testid='stCaptionContainer'] p { font-size: 1rem; line-height: 1.4; text-wrap: balance; color: var(--ac-text); }
.st-key-page-header [data-testid='stCaptionContainer'] { opacity: 1; color: var(--ac-text); }
.st-key-page-header > div { max-width: 60%; }

/* links read as links */
[data-testid='stMainBlockContainer'] [data-testid='stPageLink-NavLink'] { padding-left: 0; background: transparent; }
[data-testid='stMainBlockContainer'] [data-testid='stPageLink-NavLink'] p { color: var(--ac-accent); font-weight: 600; }
[data-testid='stMainBlockContainer'] [data-testid='stPageLink-NavLink']:hover p { text-decoration: underline; }

[data-testid='stDialog'] [data-testid='stPageLink-NavLink'] p { font-size: 1.05rem; color: var(--ac-accent); font-weight: 600; }

/* overview: counts in a line, a feed divided by hairlines, a side column */
.st-key-counts { row-gap: 0.35rem; }
.st-key-counts p { font-size: 1.05rem; }
.st-key-counts strong { font-size: 1.2rem; font-variant-numeric: tabular-nums; }
.st-key-feed [class*='st-key-feed-'] { border-top: 1px solid var(--ac-border); padding: 0.75rem 0; flex-wrap: nowrap; justify-content: space-between; }
.st-key-feed [data-testid='stHeading'] { padding-bottom: 0.7rem; }
.st-key-feed [data-testid='stMarkdownContainer'] p { line-height: 1.45; }
.st-key-side-climate, .st-key-side-weather { border: 1px solid var(--ac-border); border-radius: 16px; padding: 0.75rem 1.1rem 1.1rem; }

a:focus-visible, button:focus-visible { outline: 3px solid var(--ac-accent) !important; outline-offset: 2px; }

@media (max-width: 1099px) {
  [data-testid='stLayoutWrapper']:has(> .st-key-small-nav) { display: block; height: auto !important; overflow: visible !important; }
  .st-key-page-header { min-height: 10rem; }
  .st-key-section-tabs { display: flex; }
  [data-testid='stLayoutWrapper']:has(> .st-key-section-tabs) { display: block; }
  .st-key-overview > [data-testid='stLayoutWrapper'] > [data-testid='stHorizontalBlock'] { flex-direction: column; }
  .st-key-overview [data-testid='stColumn'] { width: 100%; flex: 1 1 auto; }
  .st-key-rail-pages { display: none; }
  [data-testid='stSidebar'] { min-width: 168px !important; max-width: 168px !important; width: 168px !important; }
  [data-testid='stSidebarUserContent'] { padding-left: 0.5rem !important; padding-right: 0.5rem !important; }
  [data-testid='stSidebarHeader'] { padding-left: 1rem; padding-right: 0; }
  [data-testid='stSidebarHeader'] img { width: 34px; max-width: 34px; object-fit: cover; object-position: left; }
  .st-key-rail [data-testid='stPageLink-NavLink'] { padding: 0.6rem 0.5rem; }
  .st-key-rail [data-testid='stPageLink-NavLink'] p { font-size: 0.98rem; }
  .st-key-rail-record button { padding: 0.25rem; min-height: 2.75rem; }
  .st-key-rail-record button p { font-size: 0.95rem; white-space: nowrap; }
}
@media (max-width: 768px) {  /* Streamlit starts with the sidebar closed here and offers to open it */
  [data-testid='stHeaderLogo'], [data-testid='stHeader'] [data-testid='stLogo'], [data-testid='stExpandSidebarButton'] { display: none !important; }
}
@media (max-width: 767px) {
  [data-testid='stSidebar'] { display: none !important; }
  [data-testid='stMainBlockContainer'] { padding: 0.5rem 1rem 6.5rem; }
  [data-testid='stMainBlockContainer'] h1 { font-size: 1.55rem; }
  [data-testid='stMetricValue'] { font-size: 1.4rem; }
  .st-key-page-header { padding: 1rem 1rem 5rem; background-size: 100% 5rem !important; background-position: bottom !important; }
  .st-key-page-header > div { max-width: 100%; }
  [data-testid='stBottom'] { bottom: 3.4rem; }
  .st-key-phone-entry { display: flex; }
  [data-testid='stLayoutWrapper']:has(> .st-key-phone-entry) { display: block; }
  .st-key-phone-bar {
    display: flex; position: fixed; left: 0; right: 0; bottom: 0; width: 100% !important; z-index: 1000; flex-wrap: nowrap; gap: 0;
    justify-content: space-around; background: var(--ac-bg); border-top: 1px solid var(--ac-border);
    padding: 0 0.2rem calc(0.2rem + env(safe-area-inset-bottom));
  }
  .st-key-phone-bar > div { flex: 0 1 auto; width: auto !important; min-width: 0; }
  [data-testid='stMainBlockContainer'] .st-key-phone-bar [data-testid='stPageLink-NavLink'] { flex-direction: column; gap: 0; padding: 0.25rem 0.15rem; min-width: 44px; min-height: 48px; background: transparent; justify-content: center; align-items: center; }
  [data-testid='stMainBlockContainer'] .st-key-phone-bar [data-testid='stPageLink-NavLink'] p { font-size: 0.75rem; color: var(--ac-text); overflow: visible; letter-spacing: -0.01em; font-weight: 420; }
  [data-testid='stMainBlockContainer'] .st-key-phone-bar .st-key-bar-on [data-testid='stPageLink-NavLink'] { border-radius: 0; box-shadow: inset 0 3px 0 var(--ac-accent); }
  [data-testid='stMainBlockContainer'] .st-key-phone-bar .st-key-bar-on [data-testid='stPageLink-NavLink'] p { font-weight: 750; }
}
@media (pointer: coarse) {
  /* 40 px tap area for the 16 px "?" help icons, without moving them */
  [data-testid='stTooltipHoverTarget'] button { position: relative; }
  [data-testid='stTooltipHoverTarget'] button::after { content: ''; position: absolute; inset: -12px; }
}
"""


def _section_of(pages: dict[str, list], page) -> str:
    return next((name for name, items in pages.items() if any(p.url_path == page.url_path for p in items)), "Overview")


def frame(pages: dict[str, list], page) -> None:
    """Rail, section tabs and phone bar around `page`. `pages` maps each destination to its pages."""
    st.html(f"<style>{CSS}</style>")
    here = _section_of(pages, page)

    with st.sidebar, st.container(key="rail"):
        for name, items in pages.items():
            with st.container(key="rail-on" if name == here else f"rail-{name.lower()}"):
                st.page_link(items[0], label=name, width="stretch")
            if name == here and len(items) > 1:
                with st.container(key="rail-pages"):
                    for i, p in enumerate(items):
                        on = p.url_path == page.url_path
                        with st.container(key="page-on" if on else f"page-{i}"):
                            st.page_link(p, label=p.title, width="stretch")
        with st.container(key="rail-record"):
            if st.button("Record data", type="primary", width="stretch", key="record-data"):
                record_dialog()

        # on phones the open page's tab can start beyond the edge; kept in here so it adds no gap to the page
        st.html(
            "<script>setTimeout(() => document.querySelector('.st-key-tab-on')"
            "?.scrollIntoView({inline: 'center', block: 'nearest'}), 400)</script>",
            unsafe_allow_javascript=True,
        )

    # CSS reaches the browser a moment after the page is drawn. The native 1 px height keeps these
    # small-screen menus out of sight until then; the CSS lifts it where they are wanted.
    small = st.container(key="small-nav", height=1, border=False)
    if len(pages[here]) > 1:
        with small.container(key="section-tabs", horizontal=True):
            for i, p in enumerate(pages[here]):
                with st.container(key="tab-on" if p.url_path == page.url_path else f"tab-{i}", width="content"):
                    st.page_link(p, label=p.title)
    with small.container(key="phone-bar", horizontal=True):
        for name, items in pages.items():
            with st.container(key="bar-on" if name == here else f"bar-{name.lower()}", width="content"):
                st.page_link(items[0], label=name)


@st.dialog("Record data")
def record_dialog() -> None:
    entry_links()


def entry_links() -> None:
    for label, file in ENTRY:
        st.page_link(f"app_pages/{file}", label=label)
