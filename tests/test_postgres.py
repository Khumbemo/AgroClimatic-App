"""PostgreSQL backend: workspaces, accounts table, transactions and reconnects (needs AGROCLIMATIC_TEST_PG)."""

import os
import uuid

import pytest

from agroclimatic.data.store import PostgresStore, Store, open_store

PG_URL = os.environ.get("AGROCLIMATIC_TEST_PG")
pg = pytest.mark.skipif(not PG_URL, reason="set AGROCLIMATIC_TEST_PG to a PostgreSQL URL")


@pytest.fixture
def ws():
    names = ["a" + uuid.uuid4().hex[:10], "b" + uuid.uuid4().hex[:10]]
    yield names
    if PG_URL:
        for n in names:
            PostgresStore(PG_URL, n).clear()


@pg
def test_workspaces_are_isolated(ws):
    a, b = (open_store(n, url=PG_URL) for n in ws)
    a.add("species", {"botanicalName": "Pinus kesiya"})
    a.set_meta("k", "1")
    assert a.count("species") == 1 and b.count("species") == 0
    assert b.get_meta("k") is None and a.get_meta("k") == "1"
    a.set_meta("k", "2")
    assert a.get_meta("k") == "2"
    b.clear()
    assert a.count("species") == 1  # clearing one workspace leaves the other


@pg
def test_transaction_rolls_back_on_error(ws):
    s = open_store(ws[0], url=PG_URL)
    with pytest.raises(RuntimeError), s.transaction():
        s.add("species", {"botanicalName": "Toona ciliata"})
        raise RuntimeError
    assert s.count("species") == 0
    with s.transaction():
        s.add("species", {"botanicalName": "Toona ciliata"})
    assert s.count("species") == 1


@pg
def test_reconnects_after_a_dropped_connection(ws):
    s = open_store(ws[0], url=PG_URL)
    s._conn.close()
    s.add("species", {"botanicalName": "Alnus nepalensis"})
    assert s.count("species") == 1


@pg
def test_accounts_table_is_shared_by_workspaces(ws):
    a, b = (open_store(n, url=PG_URL) for n in ws)
    name = "u" + uuid.uuid4().hex[:8]
    a.put_user({"username": name, "workspace": ws[0], "role": "user", "hash": "x"})
    try:
        assert b.get_user(name)["workspace"] == ws[0]
        assert name in [u["username"] for u in b.list_users()]
    finally:
        a.delete_user(name)
    assert b.get_user(name) is None


def test_sqlite_workspaces_use_separate_files(tmp_path):
    main = open_store(path=tmp_path / "agro.db")
    other = open_store("lab-2", path=tmp_path / "agro.db")
    assert isinstance(other, Store) and other.path.endswith("agro-lab-2.db")
    main.add("species", {"botanicalName": "Pinus kesiya"})
    assert other.count("species") == 0
    with pytest.raises(ValueError):
        open_store("../etc", path=tmp_path / "agro.db")
