"""Runs every page of the Streamlit app headlessly and fails on any exception."""

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "app_pages").glob("*.py"))


@pytest.fixture(scope="module", autouse=True)
def isolated_db(tmp_path_factory):
    os.environ["AGROCLIMATIC_DB"] = str(tmp_path_factory.mktemp("db") / "test.db")
    os.environ.pop("APP_PASSWORD", None)
    os.environ["AGROCLIMATIC_NO_LOGIN"] = "1"  # page tests; sign-in is tested in test_accounts.py
    os.environ.pop("GEMINI_API_KEY", None)
    import agroclimatic.data.store as store_mod

    old = store_mod.DEFAULT_PATH
    store_mod.DEFAULT_PATH = Path(os.environ["AGROCLIMATIC_DB"])
    import agroclimatic.ui.common as common

    common.DEFAULT_PATH = store_mod.DEFAULT_PATH
    yield
    os.environ.pop("AGROCLIMATIC_NO_LOGIN", None)
    store_mod.DEFAULT_PATH = old
    common.DEFAULT_PATH = old


def run(page: str, query: dict | None = None):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    if query:
        at.query_params.update(query)
    at.switch_page(page)
    at.run()
    return at


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_errors(page):
    at = run(page)
    assert not at.exception, [e.value for e in at.exception]
    assert at.title, "page has no title"


def test_batch_detail_renders():
    at = run("app_pages/batches.py", {"batch": "ex-nb-2024-001"})
    assert not at.exception, [e.value for e in at.exception]
    assert at.title[0].value == "NB-2024-001"


def test_example_trial_shows_anova_and_assumption_checks():
    at = run("app_pages/experiments.py")
    text = " ".join(m.value for m in at.markdown)
    assert "Analysis of variance" in text and "Tukey HSD" in text and "Shapiro–Wilk" in text


def test_create_batch_then_record_a_germination_count():
    at = run("app_pages/batches.py")
    at.text_input[0].set_value("NB-TEST-777")
    at.number_input[0].set_value(400)
    at.button(key="FormSubmitter:bf-new-Create batch").click().run()
    assert not at.exception, [e.value for e in at.exception]
    batch_id = at.query_params["batch"]
    assert batch_id
    assert at.title[0].value == "NB-TEST-777"

    at = run("app_pages/germination.py")
    at.selectbox(key="germ-batch").set_value(batch_id).run()
    at.number_input[0].set_value(100)
    at.button(key="FormSubmitter:new-count-Save count").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("25.0 %" in m.value for m in at.metric)


def test_a_very_late_germination_count_is_saved_only_after_confirmation():
    from datetime import date

    def enter():
        at = run("app_pages/germination.py")
        at.selectbox(key="germ-batch").set_value("ex-nb-2024-001").run()
        at.date_input[0].set_value(date(2025, 3, 28))
        at.number_input[0].set_value(7)
        return at.button(key="FormSubmitter:new-count-Save count").click().run()

    def shown(at):
        return next(m.value for m in at.metric if m.label == "Germination")

    def press(at, label):
        return next(b for b in at.button if b.label == label).click().run()

    at = enter()
    assert any("Not saved yet" in w.value and "383 days after sowing" in w.value for w in at.warning)
    assert shown(at) == "64.0 %"
    at = press(at, "Discard this count")
    assert not at.warning and shown(at) == "64.0 %"

    at = press(enter(), "Save with this date")
    assert not at.exception, [e.value for e in at.exception]
    assert shown(at) == "64.7 %"
    assert any("Check the date of the count on 2025-03-28" in w.value for w in at.warning)
    assert not any("Not saved yet" in w.value for w in at.warning)

    from agroclimatic.ui.common import store  # leave the example data as the other tests expect it

    s = store()
    for r in s.list("germinationCounts"):
        if r["date"] == "2025-03-28":
            s.remove("germinationCounts", r["id"])


def test_invalid_input_is_reported_not_saved():
    at = run("app_pages/batches.py")
    at.text_input[0].set_value("   ")
    at.button(key="FormSubmitter:bf-new-Create batch").click().run()
    assert any("Batch number" in e.value or "batchNumber" in e.value for e in at.error)


def test_agrobot_offline_answers_from_records():
    at = run("app_pages/agrobot.py")
    at.chat_input[0].set_value("Report on batch NB-2024-001").run()
    assert not at.exception
    replies = [m.value for m in at.markdown if "germination" in m.value]
    assert replies and "640 seeds" in replies[-1]  # 120 + 300 + 180 + 40 example counts


def test_new_trial_variable_is_selected_after_saving():
    at = run("app_pages/experiments.py")
    radio = at.radio(key="var-ex-exp-1")
    radio.set_value("New variable").run()
    at.text_input(key="vn-ex-exp-1-New variable").set_value("Root-collar diameter")
    at.text_input(key="vu-ex-exp-1-New variable").set_value("mm")
    at.button(key="vs-ex-exp-1-New variable").click().run()
    assert not at.exception, [e.value for e in at.exception]
    chosen = at.radio(key="var-ex-exp-1")
    assert chosen.value != "New variable"
    assert "Root-collar diameter" in chosen.format_func(chosen.value)
    assert any("Enter values for more plots" in i.value for i in at.info)  # no values entered yet


def test_example_survey_shows_ivi_and_diversity():
    at = run("app_pages/surveys.py")
    assert not at.exception, [e.value for e in at.exception]
    text = " ".join(m.value for m in at.markdown)
    assert "Importance Value Index" in text and "Phytosociological attributes" in text
    assert any(m.label == "Shannon H′" for m in at.metric)


def test_every_survey_method_can_be_created_from_the_page():
    from agroclimatic.science.sampling import METHODS

    for method in METHODS:
        at = run("app_pages/surveys.py")
        at.selectbox(key="survey-method").set_value(method).run()
        at.text_input(key="sv-name").set_value(f"Test {method}")
        next(b for b in at.button if b.label == "Create layout").click().run()
        assert not at.exception, (method, [e.value for e in at.exception])
        assert not at.error, (method, [e.value for e in at.error])
        assert at.subheader[0].value == f"Test {method}"


def test_method_guide_hands_the_choice_to_the_survey_page():
    at = run("app_pages/method_guide.py")
    at.radio(key="mg-objective").set_value("trees").run()
    assert any("Point-centred quarter" in h.value for h in at.subheader)
    next(b for b in at.button if b.label == "Set up this survey").click().run()
    assert not at.exception
    assert at.session_state["survey-method"] == "pcq"


def test_design_chosen_in_the_guide_opens_without_widget_warnings(monkeypatch):
    """Guide → "Set up this experiment" → the form shows that design, with no widget-state warning."""
    from streamlit.elements.lib import policies

    warnings: list[str] = []
    monkeypatch.setattr(policies, "_shown_default_value_warning", False)  # Streamlit warns once per process
    monkeypatch.setattr(policies._LOGGER, "warning", lambda msg, *args, **kw: warnings.append(msg % args))
    at = run("app_pages/method_guide.py")
    at.radio(key="mg-objective").set_value("compare").run()
    at.selectbox[0].set_value(2).run()  # two crossing gradients → Latin square
    next(b for b in at.button if b.label == "Set up this experiment").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.title[0].value == "Experimental design"
    assert at.selectbox(key="exp-design").value == "Latin_Square"
    assert not [w for w in warnings if "created with a default value" in w]


def test_measurement_is_saved_to_the_batch_chosen_at_the_top_of_the_page():
    import os

    from agroclimatic.data.store import Store

    at = run("app_pages/morphometrics.py")
    at.selectbox(key="morph-batch").set_value("ex-nb-2024-002").run()
    assert "growth-batch" not in [s.key for s in at.selectbox]  # no second batch box to disagree
    heights = [n for n in at.number_input if n.label == "Height (cm)"][0]
    rcd = [n for n in at.number_input if n.label == "Root-collar Ø (mm)"][0]
    heights.set_value(6.5)
    rcd.set_value(1.4)
    next(b for b in at.button if b.label == "Save measurement").click().run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    saved = [g for g in Store(os.environ["AGROCLIMATIC_DB"]).list("growthMeasurements") if g["avgHeightCm"] == 6.5]
    assert [g["batchId"] for g in saved] == ["ex-nb-2024-002"]
    assert at.selectbox(key="morph-batch").value == "ex-nb-2024-002"


def test_new_experiment_is_shown_after_creating_it():
    at = run("app_pages/experiments.py")
    at.text_input(key="exp-name").set_value("Fresh trial")
    at.text_area(key="exp-treatments").set_value("A\nB\nC")
    next(b for b in at.button if b.label == "Create and randomise").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.subheader[0].value == "Fresh trial"


def test_agrobot_suggestions_disappear_once_a_question_is_asked():
    at = run("app_pages/agrobot.py")
    assert any(b.label == "Seed lot SL-001" for b in at.button)
    next(b for b in at.button if b.label == "Seed lot SL-001").click().run()
    assert not at.exception
    assert any("Seed lot SL-001" in m.value for m in at.markdown)  # answered
    assert not any(b.label.startswith("Seed lot SL-001") for b in at.button)  # suggestions gone


def test_factorial_trial_with_transformation_and_extra_analyses():
    from agroclimatic.data.store import Store
    from agroclimatic.science.trial_design import generate_layout

    s = Store(os.environ["AGROCLIMATIC_DB"])
    plots = generate_layout("Factorial", ["Peat", "Coir"], 3, 11, ["0 N", "50 N"])
    exp = s.add(
        "experiments",
        {
            "name": "Factorial check",
            "designType": "Factorial",
            "treatments": ["Peat", "Coir"],
            "subTreatments": ["0 N", "50 N"],
            "replicates": 3,
            "blocks": 3,
            "assignments": plots,
            "blindMode": True,
            "seed": 11,
            "layoutVersion": 2,
        },
    )
    for name, f in [("Height", lambda i: 10 + i % 4 + i * 0.3), ("Initial height", lambda i: 3 + i * 0.1)]:
        s.add(
            "trialVariables",
            {
                "experimentId": exp["id"],
                "name": name,
                "unit": "cm",
                "values": {str(p.get("plot") or i + 1): f(i) for i, p in enumerate(plots)},
            },
        )
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.switch_page("app_pages/experiments.py")
    at.session_state["exp-pick"] = exp["id"]
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    text = " ".join(m.value for m in at.markdown)
    assert "A × B combinations means" in text and "Factor B means" in text
    next(w for w in at.selectbox if w.label == "Transformation").set_value("log10").run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Back-transformed" in df.value.columns for df in at.dataframe)
    assert any("Rank-based tests are offered for CRD" in c.value for c in at.caption)
    assert any("Covariance analysis is offered for CRD and RCBD" in c.value for c in at.caption)
    assert any(m.label == "Spearman ρ" for m in at.metric)  # regression on the other variable
    planner = [m for m in at.metric if m.label.startswith("Needed")]
    assert planner and int(planner[0].value) >= 2


def test_weather_page_and_home_show_stored_forecast_and_alerts():
    from datetime import date, timedelta

    from agroclimatic.data.store import Store
    from agroclimatic.services import weather as svc

    s = Store(os.environ["AGROCLIMATIC_DB"])
    svc.set_site(s, svc.Site("Test nursery", 25.67, 94.11))
    today = date.today()
    times = [(today + timedelta(days=i)).isoformat() for i in range(-10, 4)]
    payload = {
        "daily": {
            "time": times,
            "temperature_2m_min": [8.0] * 11 + [-1.5, 9.0, 9.0],
            "temperature_2m_max": [20.0] * 14,
            "relative_humidity_2m_mean": [70] * 14,
            "precipitation_sum": [1.0] * 14,
            "shortwave_radiation_sum": [15.0] * 14,
            "et0_fao_evapotranspiration": [3.0] * 14,
            "wind_speed_10m_max": [12.0] * 14,
        }
    }
    svc.save_days(s, svc.parse_daily(payload, today.isoformat()))
    s.set_meta("weather-updated", f"{today.isoformat()}|{today.isoformat()}")
    at = run("app_pages/weather.py")
    assert not at.exception, [e.value for e in at.exception]
    assert any("Frost forecast" in e.value for e in at.error)
    assert any(m.label == "Outdoor VPD" for m in at.metric)
    assert any("deficit 14 mm" in m.value for m in at.markdown)  # 7 × (3 − 1)
    home = run("app_pages/home.py")
    assert not home.exception, [e.value for e in home.exception]
    assert any(h.value == "Outdoor weather · Test nursery" for h in home.subheader)
    assert any("Frost forecast" in m.value for m in home.markdown)


def test_binomial_and_repeated_measures_sections_on_a_trial():
    from agroclimatic.data.store import Store
    from agroclimatic.science.trial_design import generate_layout

    s = Store(os.environ["AGROCLIMATIC_DB"])
    trts = ["Control", "GA3", "Cold"]
    plots = generate_layout("RCBD", trts, 4, 5)
    exp = s.add(
        "experiments",
        {
            "name": "Count and time check",
            "designType": "RCBD",
            "treatments": trts,
            "replicates": 4,
            "blocks": 4,
            "assignments": plots,
            "seed": 5,
            "layoutVersion": 2,
        },
    )
    effect = {"Control": 0, "GA3": 12, "Cold": 6}
    nos = [str(p.get("plot") or i + 1) for i, p in enumerate(plots)]
    variables = {
        "Germinated": {
            n: 20 + effect[p["treatment"]] + (i % 3) for i, (n, p) in enumerate(zip(nos, plots, strict=True))
        },
        "Seeds sown": dict.fromkeys(nos, 50),
        "Height d30": {
            n: 4 + effect[p["treatment"]] / 10 + (i % 4) * 0.2 for i, (n, p) in enumerate(zip(nos, plots, strict=True))
        },
        "Height d60": {
            n: 7 + effect[p["treatment"]] / 5 + (i % 3) * 0.3 for i, (n, p) in enumerate(zip(nos, plots, strict=True))
        },
    }
    ids = {}
    for name, values in variables.items():
        ids[name] = s.add("trialVariables", {"experimentId": exp["id"], "name": name, "unit": "", "values": values})[
            "id"
        ]
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.switch_page("app_pages/experiments.py")
    at.session_state["exp-pick"] = exp["id"]
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    # One box at a time, as in the browser: "Out of" lists every variable except the chosen count.
    at.selectbox(key=f"bin-s-{exp['id']}").set_value(ids["Germinated"]).run()
    at.selectbox(key=f"bin-t-{exp['id']}").set_value(ids["Seeds sown"])
    at.multiselect(key=f"rm-{exp['id']}").set_value([ids["Height d30"], ids["Height d60"]])
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    text = " ".join(m.value for m in at.markdown)
    assert "Analysis of deviance" in text and "estimated percentages" in text
    assert "Repeated-measures ANOVA" in text and "Linear mixed model" in text
    assert any("dispersion φ" in c.value for c in at.caption)
    assert any("Greenhouse–Geisser" in c.value for c in at.caption)
    # the same total on every plot gives the same deviance table
    at.selectbox(key=f"bin-t-{exp['id']}").set_value("fixed")
    at.run()
    at.number_input(key=f"bin-n-{exp['id']}").set_value(50)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Deviance (χ²)" in df.value.columns for df in at.dataframe)


def test_individual_plants_summary_growth_rate_and_logger_reading():
    from agroclimatic.data.store import Store

    s = Store(os.environ["AGROCLIMATIC_DB"])
    for day, factor in [("2025-04-01", 1.0), ("2025-04-15", 1.6)]:
        for i in range(1, 9):
            s.add(
                "plantMeasurements",
                {
                    "batchId": "ex-nb-2024-002",
                    "date": day,
                    "plant": f"P{i}",
                    "heightCm": (4 + i * 0.2) * factor,
                    "rcdMm": 1 + i * 0.05,
                },
            )
    s.add(
        "climateReadings",
        {
            "date": "2099-01-01",
            "tempMin": 15.0,
            "tempMax": 35.0,
            "tempMean": 25.0,
            "humidity": 60.0,
            "lightIntensity": 500.0,
            "photoperiod": 12.0,
            "vpdMean": 1.5,
            "readings": 144,
            "coverage": 100.0,
        },
    )
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.switch_page("app_pages/morphometrics.py")
    at.session_state["morph-batch"] = "ex-nb-2024-002"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any(t.label == "Individual plants" for t in at.tabs)
    rgr = next(m for m in at.metric if m.label == "Relative height growth rate")
    assert float(rgr.value.split()[0]) == pytest.approx(__import__("math").log(1.6) / 14, abs=5e-5)
    add = next(b for b in at.button if b.label.startswith("Add the 2025-04-15 means"))
    add.click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any(g.get("date") == "2025-04-15" and g["sampleSize"] == 8 for g in s.list("growthMeasurements"))

    at = run("app_pages/environment.py")
    assert not at.exception, [e.value for e in at.exception]
    vpd_metric = next(m for m in at.metric if m.label == "VPD")
    assert vpd_metric.value == "1.50 kPa"  # the logged mean, not VPD at the mean temperature (1.27 kPa)
    assert any(e.label == "Import a data-logger file" for e in at.expander)
