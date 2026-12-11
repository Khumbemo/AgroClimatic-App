"""
Spreadsheet import: templates per record type, column matching, row-by-row conversion and
validation with a preview, then saving the valid rows.

Batches, species and seed lots are referred to by their batch number, botanical name and lot
number. Dates must be ISO (YYYY-MM-DD) text or real spreadsheet dates, so 03/04/2025 can never be
read as the wrong month.
"""

from __future__ import annotations

import io
import json
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

from ..science.calculations import days_after_sowing
from .fields import ALIASES, FieldSpec, fields_of
from .schema import RecordInvalid, validate
from .store import Store

_SYSTEM = ("id", "createdAt", "updatedAt", "isExample")


def _norm(text: str) -> str:
    """Heading key: lower case, units in brackets and punctuation removed."""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", str(text).lower()))


def _name_key(text) -> str:
    return " ".join(str(text).split()).casefold()


def _format_hint(f: FieldSpec) -> str:
    if f.kind == "date":
        return "Date (YYYY-MM-DD or a spreadsheet date)"
    if f.kind == "choice":
        return "One of: " + ", ".join(map(str, f.choices))
    if f.kind == "batch":
        return "Batch number, e.g. NB-2024-001 (blank = whole nursery where allowed)"
    if f.kind == "species":
        return "Botanical name as in the species database"
    if f.kind == "seedLot":
        return "Lot number, e.g. SL-001"
    if f.kind in ("int", "float"):
        rng = ""
        if f.lo is not None and f.hi is not None:
            rng = f" from {f.lo:g} to {f.hi:g}"
        return ("Whole number" if f.kind == "int" else "Number") + rng
    return "Text"


DERIVED = {
    "climateReadings": {
        "tempMean": "blank = (T min + T max) / 2",
        "lightIntensity": "blank = 0",
        "photoperiod": "blank = 0",
    },
    "mortalityEvents": {"sowingDate": "blank = the batch's sowing date", "daysToDeath": "blank = date − sowing date"},
    "batches": {"status": "blank = sown"},
}


def template(collection: str) -> bytes:
    """Excel workbook with a 'Data' sheet (headings) and a 'Guide' sheet (what each column takes)."""
    specs = fields_of(collection)
    derived = DERIVED.get(collection, {})
    guide = pd.DataFrame(
        [
            {
                "Column": f.label,
                "Required": "yes" if f.required and f.name not in derived else "no",
                "What to enter": _format_hint(f) + (f"; {derived[f.name]}" if f.name in derived else ""),
            }
            for f in specs
        ]
    )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xl:
        pd.DataFrame(columns=[f.label for f in specs]).to_excel(xl, sheet_name="Data", index=False)
        guide.to_excel(xl, sheet_name="Guide", index=False)
        for ws in xl.book.worksheets:
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = max(
                    14, min(60, max(len(str(c.value or "")) for c in col) + 2)
                )
    return buf.getvalue()


def read_table(data: bytes, filename: str) -> pd.DataFrame:
    """First sheet named 'Data' (else the first sheet) of an .xlsx, or a CSV (UTF-8, comma or semicolon)."""
    if filename.lower().endswith((".xlsx", ".xlsm")):
        sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, dtype=object)
        return sheets.get("Data", next(iter(sheets.values())))
    text = data.decode("utf-8-sig")
    sep = ";" if text.splitlines()[0].count(";") > text.splitlines()[0].count(",") else ","
    return pd.read_csv(io.StringIO(text), sep=sep, dtype=object)


@dataclass
class RowResult:
    row: int
    """Spreadsheet row number (the heading is row 1)."""
    data: dict
    errors: list[str] = field(default_factory=list)
    duplicate: bool = False


@dataclass
class ImportPreview:
    collection: str
    columns: dict[str, str]
    """Spreadsheet heading → field name."""
    ignored: list[str]
    missing: list[str]
    """Required columns that are absent from the sheet."""
    rows: list[RowResult]

    @property
    def valid(self) -> list[RowResult]:
        return [r for r in self.rows if not r.errors]


def _blank(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v)) or (isinstance(v, str) and not v.strip())


def _convert(f: FieldSpec, v, lookups: dict) -> tuple[object, str | None]:
    """(value, error) for one cell."""
    if f.kind == "date":
        if isinstance(v, (datetime, pd.Timestamp)):
            return v.date().isoformat(), None
        if isinstance(v, date):
            return v.isoformat(), None
        s = str(v).strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}( 00:00:00)?", s):
            return s[:10], None
        return None, "use a date in YYYY-MM-DD format"
    if f.kind in ("int", "float"):
        try:
            x = float(str(v).strip()) if isinstance(v, str) else float(v)
        except (TypeError, ValueError):
            return None, "not a number"
        if f.kind == "int":
            if x != int(x):
                return None, "must be a whole number"
            return int(x), None
        return x, None
    if f.kind == "choice":
        for c in f.choices:
            if _name_key(c) == _name_key(v):
                return c, None
        return None, "must be one of " + ", ".join(map(str, f.choices))
    if f.kind in ("batch", "species", "seedLot"):
        found = lookups[f.kind].get(_name_key(v))
        what = {"batch": "batch number", "species": "species", "seedLot": "seed lot"}[f.kind]
        return (found, None) if found else (None, f"no {what} called “{v}”")
    if isinstance(v, float) and v.is_integer():
        v = int(v)  # e.g. a bed number typed as 12 in Excel
    return " ".join(str(v).split()), None


def _derive(collection: str, rec: dict, store: Store) -> None:
    if collection == "climateReadings":
        if rec.get("tempMean") is None and rec.get("tempMin") is not None and rec.get("tempMax") is not None:
            rec["tempMean"] = round((rec["tempMin"] + rec["tempMax"]) / 2, 2)
        rec.setdefault("lightIntensity", 0.0)
        rec.setdefault("photoperiod", 0.0)
    elif collection == "mortalityEvents":
        batch = store.get("batches", rec["batchId"]) if rec.get("batchId") else None
        if rec.get("sowingDate") is None and batch and batch.get("sowingDate"):
            rec["sowingDate"] = batch["sowingDate"]
        if rec.get("daysToDeath") is None and rec.get("sowingDate") and rec.get("date"):
            rec["daysToDeath"] = days_after_sowing(rec["date"], rec["sowingDate"])
    elif collection == "batches":
        rec.setdefault("status", "sown")


def _fingerprint(rec: dict) -> str:
    return json.dumps({k: v for k, v in rec.items() if k not in _SYSTEM}, sort_keys=True, default=str)


def preview(collection: str, df: pd.DataFrame, store: Store) -> ImportPreview:
    specs = fields_of(collection)
    keys = {}
    for f in specs:
        for k in (_norm(f.label), _norm(f.name), *(_norm(a) for a in ALIASES.get(f.name, ()))):
            keys.setdefault(k, f.name)
    columns, ignored = {}, []
    for col in df.columns:
        name = keys.get(_norm(col))
        if name and name not in columns.values():
            columns[str(col)] = name
        else:
            ignored.append(str(col))
    derived = DERIVED.get(collection, {})
    present = set(columns.values())
    missing = [f.label for f in specs if f.required and f.name not in present and f.name not in derived]
    lookups = {
        "batch": {_name_key(b["batchNumber"]): b["id"] for b in store.list("batches")},
        "species": {_name_key(s["botanicalName"]): s["id"] for s in store.list("species")},
        "seedLot": {_name_key(x["lotNumber"]): x["id"] for x in store.list("seedLots")},
    }
    by_name = {f.name: f for f in specs}
    existing = {_fingerprint(r) for r in store.list(collection)}
    rows = []
    for i, (_, line) in enumerate(df.iterrows()):
        cells = {columns[c]: line[c] for c in df.columns if str(c) in columns}
        if all(_blank(v) for v in cells.values()):
            continue
        rec, errors = {}, []
        for name, v in cells.items():
            if _blank(v):
                continue
            value, err = _convert(by_name[name], v, lookups)
            if err:
                errors.append(f"{by_name[name].label}: {err}")
            else:
                rec[name] = value
        if not errors:
            _derive(collection, rec, store)
            try:
                clean = validate(collection, {**rec, "id": "import", "createdAt": "", "updatedAt": ""})
                rec = {k: v for k, v in clean.items() if k not in _SYSTEM}
            except RecordInvalid as e:
                labels = {f.name: f.label for f in specs}
                errors += [f"{labels.get(p.split('.')[0], p) or 'Row'}: {m}" if p else m for p, m in e.issues]
        result = RowResult(row=i + 2, data=rec, errors=errors)
        result.duplicate = not errors and _fingerprint(rec) in existing
        rows.append(result)
    return ImportPreview(collection, columns, ignored, missing, rows)


def commit(p: ImportPreview, store: Store, skip_duplicates: bool = True) -> int:
    """Save the valid rows (optionally leaving out rows identical to existing records); returns how many."""
    added = 0
    for r in p.valid:
        if skip_duplicates and r.duplicate:
            continue
        store.add(p.collection, r.data)
        added += 1
    return added
