"""Shared Streamlit helpers: the store, batch pickers, forms, record tables and number formatting."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Sequence
from datetime import date

import pandas as pd
import streamlit as st

from ..data.fields import TABULAR
from ..data.schema import RecordInvalid
from ..data.seed import seed_once
from ..data.store import DEFAULT_PATH, DEFAULT_WORKSPACE, Store, open_store
from . import theme

# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------


@st.cache_resource(show_spinner=False)
def _open_store(workspace: str, url: str, path: str) -> Store:
    store = open_store(workspace, url=url or None, path=path)
    seed_once(store, examples=os.environ.get("AGROCLIMATIC_EXAMPLES", "1") != "0")
    return store


def database_url() -> str:
    """DATABASE_URL (PostgreSQL) from the environment or Streamlit secrets; empty for SQLite."""
    from .auth import setting

    return setting("DATABASE_URL") or ""


def store() -> Store:
    """The signed-in user's data (everything, without accounts)."""
    from .auth import current_workspace

    return _open_store(current_workspace(), database_url(), str(DEFAULT_PATH))


def accounts_store() -> Store:
    """The main database, which also holds the accounts."""
    return _open_store(DEFAULT_WORKSPACE, database_url(), str(DEFAULT_PATH))


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


def row(n: int, align: str = "top") -> list:
    """
    A row of metrics or form fields that wraps onto more lines on narrow screens, so nothing is
    squeezed or cut off on phones and portrait tablets (fixed st.columns keep every item in one row).

    Returns `n` handles to the same horizontal container so call sites read like st.columns:
    `c = row(3); c[0].metric(...); c[1].metric(...)`. Items appear in the order they are written.
    """
    box = st.container(horizontal=True, gap="medium", vertical_alignment=align)
    return [box] * n


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def fmt(v, digits: int = 1, unit: str = "", dash: str = "—") -> str:
    """Number with fixed decimals and an optional unit; dash for missing values."""
    if v is None or (isinstance(v, float) and v != v):
        return dash
    if isinstance(v, (int, float)):
        text = f"{v:,.{digits}f}" if isinstance(v, float) or digits else f"{v:,}"
        return f"{text} {unit}".rstrip() if unit else text
    return str(v)


def today() -> date:
    return date.today()


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def parse_date(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Batches
# ---------------------------------------------------------------------------


class BatchIndex:
    """Batch and species lookups for labels and pickers."""

    def __init__(self, s: Store):
        self.batches = s.list("batches")
        self.by_id = {b["id"]: b for b in self.batches}
        self.species = {sp["id"]: sp for sp in s.list("species")}

    def species_name(self, species_id: str | None) -> str | None:
        sp = self.species.get(species_id) if species_id else None
        return sp["botanicalName"] if sp else None

    def label(self, batch_id: str | None, legacy: str | None = None, whole: str = "Whole nursery") -> str:
        if batch_id and batch_id in self.by_id:
            b = self.by_id[batch_id]
            sp = self.species_name(b.get("speciesId"))
            return f"{b['batchNumber']} · {sp}" if sp else b["batchNumber"]
        if batch_id:
            return "Deleted batch"
        return legacy or whole

    def select(
        self, label: str, key: str, value: str | None = None, allow_whole: bool = False, required: bool = False
    ) -> str | None:
        """Selectbox of batches (newest number first); returns the batch id or None."""
        ordered = sorted(self.batches, key=lambda b: b["batchNumber"], reverse=True)
        options: list[str | None] = ([] if required and not allow_whole else [None]) + [b["id"] for b in ordered]
        none_label = "Whole nursery" if allow_whole else "Select a batch"
        index = options.index(value) if value in options else 0

        def name(bid):
            if bid is None:
                return none_label
            suffix = " (needs review)" if self.by_id[bid].get("needsReview") else ""
            return self.label(bid) + suffix

        if key in st.session_state:
            if st.session_state[key] in options:
                # value already held (by the widget, or set by the page, e.g. after saving): passing a
                # default as well would make Streamlit warn and could override it
                return st.selectbox(label, options, format_func=name, key=key)
            del st.session_state[key]  # the batch it pointed to was deleted
        return st.selectbox(label, options, index=index, format_func=name, key=key)


def seed_lot_select(s: Store, label: str, key: str, value: str | None = None) -> str | None:
    lots = sorted(s.list("seedLots"), key=lambda x: x["lotNumber"])
    idx = BatchIndex(s)
    options: list[str | None] = [None] + [x["id"] for x in lots]
    names = {
        x["id"]: x["lotNumber"] + (f" · {idx.species_name(x.get('speciesId'))}" if x.get("speciesId") else "")
        for x in lots
    }
    return st.selectbox(
        label,
        options,
        index=options.index(value) if value in options else 0,
        format_func=lambda v: "Not linked" if v is None else names[v],
        key=key,
    )


def species_select(s: Store, label: str, key: str, value: str | None = None) -> str | None:
    species = sorted(s.list("species"), key=lambda x: x["botanicalName"])
    options: list[str | None] = [None] + [x["id"] for x in species]
    names = {x["id"]: x["botanicalName"] for x in species}
    return st.selectbox(
        label,
        options,
        index=options.index(value) if value in options else 0,
        format_func=lambda v: "Not set" if v is None else names[v],
        key=key,
    )


# ---------------------------------------------------------------------------
# Saving and record tables
# ---------------------------------------------------------------------------


def save(action: Callable[[], object], success: str = "Saved") -> bool:
    """Run a store write; show field errors on validation failure. Returns True on success."""
    try:
        action()
    except RecordInvalid as e:
        lines = "\n".join(f"- **{field or 'Record'}**: {msg}" for field, msg in e.issues)
        st.error(f"Not saved. Please correct:\n{lines}")
        return False
    except (ValueError, KeyError) as e:
        st.error(f"Not saved: {e}")
        return False
    st.toast(success)
    return True


def flash(message: str) -> None:
    """Show a message after the next rerun (st.rerun clears normal output)."""
    st.session_state["_flash"] = message


def show_flash() -> None:
    msg = st.session_state.pop("_flash", None)
    if msg:
        st.success(msg)


def record_table(
    rows: Sequence[dict],
    columns: dict[str, str | tuple],
    collection: str,
    key: str,
    empty: str = "No records yet.",
    on_delete: Callable[[str], None] | None = None,
    height: int | str = "auto",
) -> None:
    """
    Records as a sortable table (with CSV download in its toolbar). Select rows to delete them.
    `columns` maps a table heading to a field name or to (callable(row) -> value).
    """
    if not rows:
        st.info(empty)
        return
    data = []
    for r in rows:
        line = {}
        for heading, src in columns.items():
            line[heading] = src(r) if callable(src) else r.get(src)
        if any(x.get("isExample") for x in rows):
            line["Example"] = "yes" if r.get("isExample") else ""
        data.append(line)
    event = st.dataframe(
        pd.DataFrame(data),
        placeholder="—",  # not recorded
        hide_index=True,
        on_select="rerun",
        selection_mode="multi-row",
        key=f"{key}-table",
        height=height,
    )
    selected = [rows[i]["id"] for i in event.selection.rows] if event and event.selection else []
    if selected:
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        c1.warning(
            f"Delete {len(selected)} selected record{'s' if len(selected) > 1 else ''}? This can't be undone.",
        )
        if c2.button("Delete", type="primary", key=f"{key}-delete"):
            s = store()
            for rid in selected:
                (on_delete or (lambda i: s.remove(collection, i)))(rid)
            flash(f"Deleted {len(selected)} record{'s' if len(selected) > 1 else ''}.")
            st.rerun()
        if len(selected) == 1 and collection in TABULAR:
            from .editing import edit_form  # imported here: editing imports this module's store()

            record = store().get(collection, selected[0])
            if record:
                with st.expander("Edit the selected record", expanded=True):
                    if edit_form(store(), collection, record, key):
                        flash("Changes saved.")
                        st.rerun()
    else:
        st.caption("Select rows to edit or delete them; search and CSV download are in the table toolbar.")


def observations_from_table(df: pd.DataFrame, columns: dict[str, str]) -> tuple[list[dict], int]:
    """
    Rows of an edited data table → (observation dicts keyed by field name, number of rows skipped).
    Rows without a species are skipped (and counted when they hold other values), empty cells are
    left out, numpy scalars become plain Python values and whole-number fields (quarter, hits)
    become ints, so the records validate and serialise cleanly.
    """
    records, skipped = [], 0
    for _, r in df.iterrows():
        rec = {}
        for col, field in columns.items():
            v = r[col]
            if v is None or (not isinstance(v, str) and pd.isna(v)):
                continue
            v = v.item() if hasattr(v, "item") else v
            if isinstance(v, str):
                v = " ".join(v.split())  # trim and collapse repeated spaces
                if not v:
                    continue
            rec[field] = int(v) if field in ("quarter", "hits") else v
        if rec.get("species"):
            records.append(rec)
        elif any(k != "unit" for k in rec):
            skipped += 1
    return records, skipped


def by_date_desc(rows: Iterable[dict], field: str = "date") -> list[dict]:
    return sorted(rows, key=lambda r: (r.get(field) or "", r.get("createdAt", "")), reverse=True)


def header(title: str, subtitle: str | None = None, point: tuple[float, float] | None = None) -> None:
    """Page cover: title and one-line description over the psychrometric chart, optionally marking a reading."""
    theme.cover(point)
    with st.container(key="page-header"):
        st.title(title, anchor=False)
        if subtitle:
            st.caption(subtitle)
    show_flash()


def example_note(rows: Iterable[dict]) -> None:
    if any(r.get("isExample") for r in rows):
        st.caption(
            "Some records are examples included with the app. "
            "Remove them all in Settings when you start real recording."
        )


def num(v):
    """number_input value → float or None."""
    return None if v is None else float(v)


def whole(v):
    return None if v is None else int(v)
