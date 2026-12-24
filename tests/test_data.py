import json
import os
import uuid
from datetime import date

import pytest

from agroclimatic.data.backup import export_backup, restore_backup
from agroclimatic.data.schema import RecordInvalid
from agroclimatic.data.seed import load_examples, remove_examples, seed_once
from agroclimatic.data.store import PostgresStore, Store

# Set to a PostgreSQL URL (e.g. a local test server) to run the storage tests on PostgreSQL too.
PG_URL = os.environ.get("AGROCLIMATIC_TEST_PG")


@pytest.fixture(params=["sqlite"] + (["postgres"] if PG_URL else []))
def store(request):
    ticks = iter(f"2024-05-01T00:00:{i:02d}.000Z" for i in range(60))
    if request.param == "sqlite":
        yield Store(":memory:", now=lambda: next(ticks))
        return
    s = PostgresStore(PG_URL, "t" + uuid.uuid4().hex[:12], now=lambda: next(ticks))
    yield s
    s.clear()


def test_add_update_remove(store):
    b = store.add("batches", {"batchNumber": " NB-1 ", "status": "sown", "seedsSown": 100})
    assert b["batchNumber"] == "NB-1" and b["createdAt"] == b["updatedAt"]
    u = store.update("batches", b["id"], {"status": "growing"})
    assert u["status"] == "growing" and u["createdAt"] == b["createdAt"] and u["updatedAt"] > b["updatedAt"]
    assert store.list("batches") == [u]
    store.remove("batches", b["id"])
    assert store.list("batches") == []


def test_invalid_records_never_reach_the_database(store):
    with pytest.raises(RecordInvalid) as e:
        store.add("batches", {"batchNumber": "", "status": "sown", "sowingDate": "2024-02-31"})
    fields = dict(e.value.issues)
    assert fields["batchNumber"] == "is required"
    assert fields["sowingDate"] == "Not a valid calendar date"
    with pytest.raises(RecordInvalid, match="Minimum temperature"):
        store.add(
            "climateReadings",
            {
                "date": "2024-01-01",
                "tempMin": 20,
                "tempMax": 10,
                "tempMean": 15,
                "humidity": 50,
                "lightIntensity": 0,
                "photoperiod": 12,
            },
        )
    with pytest.raises(RecordInvalid, match="add up to 100"):
        store.add("substrateMixes", {"name": "Mix", "components": [{"name": "Peat", "pct": 60}]})
    assert store.count("batches") == 0


def test_seed_once_is_idempotent_and_examples_are_removable(store):
    seed_once(store, examples=True, today=date(2026, 10, 7))
    seed_once(store, examples=True, today=date(2026, 10, 7))
    assert store.count("species") == 3
    assert store.count("batches") == 2 and store.count("climateReadings") == 7
    assert store.list("climateReadings")[-1]["date"] == "2026-10-07"
    assert store.count("trialVariables") == 1
    removed, kept = remove_examples(store)
    assert removed > 0 and kept == 0 and store.count("batches") == 0 and store.count("species") == 3


def test_removing_examples_keeps_what_the_users_own_records_need(store):
    seed_once(store, examples=True, today=date(2026, 10, 7))
    own = store.add("germinationCounts", {"batchId": "ex-nb-2024-001", "date": "2024-04-02", "count": 7})
    trial = store.list("trialVariables")[0]
    mine = store.add("trialVariables", {"experimentId": trial["experimentId"], "name": "Mine", "values": {"1": 2.5}})
    lot = store.get("batches", "ex-nb-2024-001")["seedLotId"]

    remove_examples(store)
    # the count's batch, that batch's seed lot, and the variable's experiment stay, as the user's own
    assert [b["id"] for b in store.list("batches")] == ["ex-nb-2024-001"]
    assert [x["id"] for x in store.list("seedLots")] == [lot]
    assert [e["id"] for e in store.list("experiments")] == [trial["experimentId"]]
    # the examples beside them go
    assert [c["id"] for c in store.list("germinationCounts")] == [own["id"]]
    assert [v["id"] for v in store.list("trialVariables")] == [mine["id"]]
    assert store.count("surveys") == store.count("climateReadings") == store.count("growthMeasurements") == 0
    assert not any(r.get("isExample") for c in ("batches", "seedLots", "experiments") for r in store.list(c))
    assert remove_examples(store) == (0, 0)


def test_removing_examples_keeps_a_batch_on_the_users_own_bench(store):
    seed_once(store, examples=True, today=date(2026, 10, 7))
    place = {"row": 0, "col": 0, "batchId": "ex-nb-2024-002", "status": "sown"}
    store.add("greenhouses", {"name": "GH 1", "rows": 2, "cols": 2, "placements": [place]})
    remove_examples(store)
    assert [b["id"] for b in store.list("batches")] == ["ex-nb-2024-002"]


def test_an_edited_example_becomes_the_users_own(store):
    seed_once(store, examples=True, today=date(2026, 10, 7))
    store.update("batches", "ex-nb-2024-001", {"batchNumber": "MY-1"})
    assert not store.get("batches", "ex-nb-2024-001").get("isExample")
    # edited with an older version, which left the example mark in place
    old = store.get("batches", "ex-nb-2024-002")
    store.put("batches", {**old, "batchNumber": "MY-2", "updatedAt": "2026-11-01T08:00:00.000Z"})
    remove_examples(store)
    assert sorted(b["batchNumber"] for b in store.list("batches")) == ["MY-1", "MY-2"]


def test_examples_do_not_touch_existing_records(store):
    store.add("batches", {"batchNumber": "MINE", "status": "sown"})
    load_examples(store)
    assert [b["batchNumber"] for b in store.list("batches")] == ["MINE"]


def test_backup_round_trip(store):
    seed_once(store, examples=True, today=date(2026, 10, 7))
    backup = json.loads(json.dumps(export_backup(store, now="2026-10-07T00:00:00Z")))
    other = Store(":memory:")
    report = restore_backup(other, backup)
    assert report.skipped == [] and report.restored == sum(len(v) for v in backup["collections"].values())
    assert restore_backup(other, backup).restored == report.restored  # upsert, no duplicates
    assert other.count("batches") == 2


def test_restore_reports_invalid_rows_and_rejects_other_files(store):
    report = restore_backup(
        store,
        {
            "format": "agroclimatic-backup",
            "version": 2,
            "collections": {
                "batches": [
                    {"id": "a", "createdAt": "t", "updatedAt": "t", "batchNumber": "OK", "status": "sown"},
                    {"id": "b", "createdAt": "t", "updatedAt": "t", "batchNumber": "", "status": "sown"},
                ]
            },
        },
    )
    assert report.restored == 1 and report.skipped[0][:2] == ("batches", "b")
    with pytest.raises(ValueError, match="not an AgroClimatic backup"):
        restore_backup(store, {"hello": 1})
    with pytest.raises(ValueError, match="newer version"):
        restore_backup(store, {"format": "agroclimatic-backup", "version": 99})


def test_backup_from_the_previous_javascript_app_imports_completely(store):
    """tests/js-backup.json was exported by the React version of the app."""
    from pathlib import Path

    raw = json.loads((Path(__file__).parent / "js-backup.json").read_text())
    report = restore_backup(store, raw)
    assert report.skipped == []
    assert report.restored == sum(len(v) for v in raw["collections"].values())
    gh = store.list("greenhouses")[0]
    assert gh["placements"][0]["batchId"] == "ex-nb-2024-001"
