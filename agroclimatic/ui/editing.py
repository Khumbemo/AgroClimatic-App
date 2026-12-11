"""Edit form for one record of any flat collection, generated from its schema."""

from __future__ import annotations

from datetime import date

import streamlit as st

from ..data.fields import FieldSpec, fields_of
from ..data.schema import RecordInvalid
from ..data.store import Store

LONG_TEXT = {"notes", "genotypeMarkers", "phenotypeTraits"}


def _options(store: Store, kind: str) -> dict[str | None, str]:
    if kind == "batch":
        rows = sorted(store.list("batches"), key=lambda b: b["batchNumber"])
        return {None: "Whole nursery / none", **{b["id"]: b["batchNumber"] for b in rows}}
    if kind == "species":
        rows = sorted(store.list("species"), key=lambda s: s["botanicalName"])
        return {None: "Not set", **{s["id"]: s["botanicalName"] for s in rows}}
    rows = sorted(store.list("seedLots"), key=lambda x: x["lotNumber"])
    return {None: "Not linked", **{x["id"]: x["lotNumber"] for x in rows}}


def _widget(store: Store, f: FieldSpec, value, key: str):
    label = f.label + ("" if f.required else " (optional)")
    if f.kind in ("batch", "species", "seedLot"):
        opts = _options(store, f.kind)
        keys = list(opts)
        return st.selectbox(label, keys, index=keys.index(value) if value in keys else 0, format_func=opts.get, key=key)
    if f.kind == "choice":
        keys = ([] if f.required else [None]) + list(f.choices)
        return st.selectbox(
            label,
            keys,
            index=keys.index(value) if value in keys else 0,
            format_func=lambda c: "—" if c is None else str(c),
            key=key,
        )
    if f.kind == "date":
        current = date.fromisoformat(value) if value else None
        d = st.date_input(label, value=current, format="YYYY-MM-DD", key=key)
        return d.isoformat() if d else None
    if f.kind == "int":
        return st.number_input(
            label,
            value=value,
            step=1,
            min_value=int(f.lo) if f.lo is not None else None,
            max_value=int(f.hi) if f.hi is not None else None,
            key=key,
        )
    if f.kind == "float":
        v = float(value) if value is not None else None
        return st.number_input(
            label,
            value=v,
            min_value=float(f.lo) if f.lo is not None else None,
            max_value=float(f.hi) if f.hi is not None else None,
            format="%g",
            key=key,
        )
    if f.kind == "bool":
        return st.checkbox(label, value=bool(value), key=key)
    if f.name in LONG_TEXT:
        return st.text_area(label, value=value or "", height=80, key=key)
    return st.text_input(label, value=value or "", key=key)


def edit_form(store: Store, collection: str, record: dict, key: str) -> bool:
    """Form to change one record; returns True once a change has been saved."""
    specs = fields_of(collection)
    with st.form(f"edit-{key}-{record['id']}"):
        values = {}
        for i in range(0, len(specs), 3):  # three fields per row, wrapping on narrow screens
            with st.container(horizontal=True, gap="medium"):
                for f in specs[i : i + 3]:
                    values[f.name] = _widget(store, f, record.get(f.name), f"ed-{key}-{record['id']}-{f.name}")
        submitted = st.form_submit_button("Save changes", type="primary", icon=":material/save:")
    if not submitted:
        return False
    patch = {
        name: (None if v == "" and spec.nullable else v) for (name, v), spec in zip(values.items(), specs, strict=True)
    }
    try:
        store.update(collection, record["id"], patch)
    except RecordInvalid as e:
        labels = {f.name: f.label for f in specs}
        st.error(
            "Not saved. Please correct:\n"
            + "\n".join(f"- **{labels.get(p, p) or 'Record'}**: {m}" for p, m in e.issues)
        )
        return False
    return True
