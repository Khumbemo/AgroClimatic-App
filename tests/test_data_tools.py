"""Spreadsheet import, field descriptions, reports and labels."""

import io
import re
from datetime import datetime

import pandas as pd
import pytest

from agroclimatic.data import importer
from agroclimatic.data.fields import LABELS, TABULAR, fields_of
from agroclimatic.data.seed import seed_once
from agroclimatic.data.store import Store
from agroclimatic.reports import builders, labels
from agroclimatic.reports.render import render_docx, render_pdf


@pytest.fixture
def store():
    s = Store(":memory:")
    seed_once(s, examples=True)
    return s


def test_every_importable_field_has_a_kind_and_a_readable_heading():
    for col in TABULAR:
        specs = fields_of(col)
        assert specs, col
        for f in specs:
            assert f.kind in {"text", "int", "float", "date", "choice", "bool", "batch", "species", "seedLot"}
            assert f.name in LABELS, f"{col}.{f.name} has no heading"


def test_template_has_data_and_guide_sheets():
    book = pd.read_excel(io.BytesIO(importer.template("growthMeasurements")), sheet_name=None)
    assert list(book) == ["Data", "Guide"]
    assert list(book["Data"].columns)[:3] == ["Batch", "Date", "Sample size (n)"]
    assert set(book["Guide"]["Required"]) <= {"yes", "no"}


def test_preview_converts_matches_and_reports_row_problems(store):
    df = pd.DataFrame(
        {
            "batch": ["NB-2024-001", " nb-2024-002 ", "NB-9"],
            "Date": [datetime(2024, 6, 1), "2024-06-02", "02/06/2024"],
            "Sample size (n)": [30, 30.0, "x"],
            "HEIGHT (cm)": [9.1, "10.5", 3],
            "Root-collar diameter": [2.1, 2, 1],
            "Comment": ["a", "b", "c"],
        }
    )
    p = importer.preview("growthMeasurements", df, store)
    assert p.ignored == ["Comment"] and not p.missing
    ok, bad = p.valid, [r for r in p.rows if r.errors]
    assert [r.data["batchId"] for r in ok] == ["ex-nb-2024-001", "ex-nb-2024-002"]
    assert ok[0].data["date"] == "2024-06-01" and ok[1].data["avgHeightCm"] == 10.5
    assert bad[0].row == 4
    assert any("NB-9" in e for e in bad[0].errors)
    assert any("YYYY-MM-DD" in e for e in bad[0].errors)  # 02/06/2024 is never guessed
    assert any("not a number" in e for e in bad[0].errors)


def test_import_saves_valid_rows_and_skips_duplicates_on_reimport(store):
    df = pd.DataFrame({"Batch": ["NB-2024-001"], "Date": ["2024-06-01"], "Count": [12]})
    before = len(store.list("germinationCounts"))
    assert importer.commit(importer.preview("germinationCounts", df, store), store) == 1
    again = importer.preview("germinationCounts", df, store)
    assert again.rows[0].duplicate and importer.commit(again, store) == 0
    assert importer.commit(again, store, skip_duplicates=False) == 1
    assert len(store.list("germinationCounts")) == before + 2


def test_import_rules_derive_values_and_enforce_schema(store):
    climate = importer.preview(
        "climateReadings",
        pd.DataFrame(
            {
                "Date": ["2024-07-01", "2024-07-02"],
                "T min": [12, 30],
                "T max": [26, 20],
                "RH (%)": [70, 50],
            }
        ),
        store,
    )
    assert climate.rows[0].data["tempMean"] == 19.0 and climate.rows[0].data["lightIntensity"] == 0
    assert any("Minimum temperature is above the maximum" in e for e in climate.rows[1].errors)
    deaths = importer.preview(
        "mortalityEvents",
        pd.DataFrame(
            {
                "Batch": ["NB-2024-001"],
                "Date": ["2024-04-01"],
                "Count": [3],
                "Cause": ["Damping-off"],
            }
        ),
        store,
    )
    assert deaths.rows[0].data["sowingDate"] == "2024-03-10" and deaths.rows[0].data["daysToDeath"] == 22
    missing = importer.preview("germinationCounts", pd.DataFrame({"Batch": ["NB-2024-001"]}), store)
    assert set(missing.missing) == {"Date", "Count"}
    choice = importer.preview(
        "irrigationEvents", pd.DataFrame({"Date": ["2024-01-01"], "Method": ["DRIP"], "Volume (L)": [5]}), store
    )
    assert choice.rows[0].data["method"] == "drip"


def test_semicolon_csv_is_read():
    df = importer.read_table(b"Date;Count\n2024-01-01;5\n", "counts.csv")
    assert list(df.columns) == ["Date", "Count"] and df.iloc[0]["Count"] == "5"


@pytest.mark.parametrize("kind", ["nursery", "batch", "experiment", "survey"])
def test_reports_render_to_word_and_pdf(store, kind):
    rep = {
        "nursery": lambda: builders.nursery_report(store),
        "batch": lambda: builders.batch_report(store, "ex-nb-2024-001"),
        "experiment": lambda: builders.experiment_report(store, "ex-exp-1"),
        "survey": lambda: builders.survey_report(store, "ex-survey-1"),
    }[kind]()
    docx, pdf = render_docx(rep), render_pdf(rep)
    assert docx[:2] == b"PK" and pdf[:5] == b"%PDF-"
    assert any(getattr(b, "text", "") == "Methods" for b in rep.blocks) or kind == "nursery"


def test_reports_cope_with_records_that_have_no_data_yet(store):
    b = store.add("batches", {"batchNumber": "EMPTY", "status": "sown"})
    e = store.add(
        "experiments",
        {
            "name": "No results",
            "designType": "CRD",
            "blocks": 1,
            "replicates": 2,
            "treatments": ["A", "B"],
            "assignments": [{"block": 1, "position": 1, "treatment": "A", "code": "T1"}],
        },
    )
    u = [{"id": "Q1", "kind": "quadrat", "x": 0, "y": 0, "w": 1, "h": 1}]
    sv = store.add(
        "surveys", {"name": "Empty", "method": "random_quadrats", "widthM": 5, "lengthM": 5, "seed": 1, "units": u}
    )
    for rep in (
        builders.batch_report(store, b["id"]),
        builders.experiment_report(store, e["id"]),
        builders.survey_report(store, sv["id"]),
        builders.nursery_report(Store(":memory:")),
    ):
        assert render_pdf(rep)[:5] == b"%PDF-"


def test_experiment_report_matches_the_analysis(store):
    rep = builders.experiment_report(store, "ex-exp-1")
    anova = next(b for b in rep.blocks if getattr(b, "columns", None) and b.columns[0] == "Source")
    assert [r[0] for r in anova.rows] == ["Block", "Treatment", "Residual", "Total"]
    assert anova.rows[1][5] == "< 0.001"


def test_blind_plot_labels_never_show_treatment_names(store):
    exp = dict(store.get("experiments", "ex-exp-1"), blindMode=True)
    texts = labels.plot_label_texts(exp, show_treatments=False)
    names = set(exp["treatments"])
    assert len(texts) == 16
    assert not any(n in line for _, lines, _ in texts for line in lines for n in names)
    assert all(re.fullmatch(r"AgroClimatic plot ex-exp-1 \d+", qr) for _, _, qr in texts)
    assert any("Peat" in line for _, lines, _ in labels.plot_label_texts(exp, True) for line in lines)
    assert labels.plot_labels(exp, False)[:5] == b"%PDF-"


def _edit_app(db_path: str, collection: str, record_id: str):
    def app(db_path, collection, record_id):  # runs as its own script: everything it needs is passed in
        import streamlit as st

        from agroclimatic.data.store import Store
        from agroclimatic.ui.editing import edit_form

        s = Store(db_path)
        if edit_form(s, collection, s.get(collection, record_id), "t"):
            st.success("saved")

    from streamlit.testing.v1 import AppTest

    return AppTest.from_function(app, args=(db_path, collection, record_id), default_timeout=30)


def test_edit_form_saves_changes_and_reports_invalid_values(tmp_path):
    db = str(tmp_path / "e.db")
    s = Store(db)
    seed_once(s, examples=True)
    at = _edit_app(db, "seedLots", "ex-sl-001")
    at.run()
    stock = next(n for n in at.number_input if n.label.startswith("Stock (kg)"))
    stock.set_value(20.5)
    next(t for t in at.text_input if t.label.startswith("Lot number")).set_value("SL-001A")
    next(b for b in at.button if b.label == "Save changes").click().run()
    assert at.success and Store(db).get("seedLots", "ex-sl-001")["stockKg"] == 20.5
    assert Store(db).get("seedLots", "ex-sl-001")["lotNumber"] == "SL-001A"

    at = _edit_app(db, "climateReadings", "ex-cl-1")
    at.run()
    next(n for n in at.number_input if n.label == "T min (°C)").set_value(40.0)
    next(b for b in at.button if b.label == "Save changes").click().run()
    assert not at.success and any("Minimum temperature" in e.value for e in at.error)


def test_edit_form_clears_optional_values(tmp_path):
    db = str(tmp_path / "e.db")
    s = Store(db)
    seed_once(s, examples=True)
    s.update("batches", "ex-nb-2024-001", {"notes": "old note"})
    at = _edit_app(db, "batches", "ex-nb-2024-001")
    at.run()
    next(t for t in at.text_area if t.label.startswith("Notes")).set_value("")
    next(b for b in at.button if b.label == "Save changes").click().run()
    assert at.success and "notes" not in Store(db).get("batches", "ex-nb-2024-001")


def test_reports_carry_intervals_effect_sizes_and_references(store):
    from agroclimatic.science.intervals import wilson

    def tables(rep):
        return [b for b in rep.blocks if getattr(b, "columns", None)]

    batch = builders.batch_report(store, "ex-nb-2024-001")
    germ = next(t for t in tables(batch) if t.columns == ["Index", "Value"])
    ci = wilson(640, 1000)  # example batch: 640 of 1000 seeds germinated
    assert ["95 % confidence interval (Wilson)", f"{ci.low * 100:.1f}–{ci.high * 100:.1f} %"] in germ.rows
    assert any(getattr(b, "text", "") == "References" for b in batch.blocks)
    refs = next(b for b in batch.blocks if getattr(b, "items", None) and "Maguire JD" in " ".join(b.items))
    assert any(r.startswith("Wilson EB (1927)") for r in refs.items)

    exp = builders.experiment_report(store, "ex-exp-1")
    anova = next(t for t in tables(exp) if t.columns[0] == "Source")
    assert anova.columns[6:8] == ["η²p", "ω²p"]
    trt = anova.rows[1]
    assert trt[0] == "Treatment" and 0 < trt[7] <= trt[6] < 1  # ω²p is below η²p
    assert anova.rows[0][6] is None  # none for blocks

    nursery = builders.nursery_report(store)
    batches = next(t for t in tables(nursery) if t.columns[0] == "Batch")
    assert "Germination % (95 % CI)" in batches.columns
    assert any(t.columns[0] == "VPD class" for t in tables(nursery))
    climate = next(t for t in tables(nursery) if t.columns[:3] == ["Measure", "n", "Mean"])
    assert all(row[3] is None or float(row[3]) >= 0 for row in climate.rows)  # SD
    assert any(getattr(b, "text", "") == "Methods" for b in nursery.blocks)
