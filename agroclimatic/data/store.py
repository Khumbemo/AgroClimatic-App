"""
Validated record storage in SQLite (default) or PostgreSQL (when DATABASE_URL is set).

Each record is stored as JSON under (collection, id). Every write is validated against the
collection schema first, so invalid data never reaches the database.

With accounts, data is kept per workspace: in PostgreSQL by a workspace column, in SQLite by a
separate file per workspace next to the main one. The main database also holds the accounts.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .schema import COLLECTIONS, validate

DEFAULT_WORKSPACE = "default"
KEEP_META = "auth-secret"  # meta key kept by clear()
DEFAULT_PATH = Path(os.environ.get("AGROCLIMATIC_DB", Path(__file__).resolve().parents[2] / "data" / "agroclimatic.db"))


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class _Records:
    """Shared record logic; subclasses provide `_run`, `transaction` and the workspace SQL."""

    # SQL fragments that scope a query to the workspace (empty for SQLite, which uses files).
    _w = ""  # "workspace = ? AND "
    _wc = ""  # "workspace, "
    _wp = ""  # "?, "
    workspace = DEFAULT_WORKSPACE

    def __init__(self, now: Callable[[], str]):
        self.now = now
        self._lock = threading.RLock()

    @property
    def _wv(self) -> tuple:
        return (self.workspace,) if self._w else ()

    def _run(self, sql: str, params: tuple = ()) -> list[tuple]:
        raise NotImplementedError

    def transaction(self):
        raise NotImplementedError

    def _create_tables(self) -> None:
        w = "workspace TEXT NOT NULL, " if self._w else ""
        self._run(
            f"CREATE TABLE IF NOT EXISTS records ({w}collection TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL,"
            f" created_at TEXT NOT NULL, PRIMARY KEY ({self._wc}collection, id))"
        )
        self._run(
            f"CREATE TABLE IF NOT EXISTS meta ({w}key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY ({self._wc}key))"
        )
        self._run("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, data TEXT NOT NULL)")

    # -- reads -------------------------------------------------------------

    def list(self, collection: str) -> list[dict]:
        _check(collection)
        rows = self._run(
            f"SELECT data FROM records WHERE {self._w}collection = ? ORDER BY created_at, id", (*self._wv, collection)
        )
        return [json.loads(r[0]) for r in rows]

    def get(self, collection: str, record_id: str) -> dict | None:
        _check(collection)
        rows = self._run(
            f"SELECT data FROM records WHERE {self._w}collection = ? AND id = ?", (*self._wv, collection, record_id)
        )
        return json.loads(rows[0][0]) if rows else None

    def count(self, collection: str) -> int:
        _check(collection)
        return self._run(f"SELECT COUNT(*) FROM records WHERE {self._w}collection = ?", (*self._wv, collection))[0][0]

    # -- writes ------------------------------------------------------------

    def put(self, collection: str, record: dict) -> dict:
        """Insert or replace a complete record, keeping its id and timestamps."""
        _check(collection)
        clean = validate(collection, record)
        self._run(
            f"INSERT INTO records ({self._wc}collection, id, data, created_at) VALUES ({self._wp}?, ?, ?, ?)"
            f" ON CONFLICT ({self._wc}collection, id) DO UPDATE SET data = excluded.data",
            (*self._wv, collection, clean["id"], json.dumps(clean, ensure_ascii=False), clean["createdAt"]),
        )
        return clean

    def add(self, collection: str, data: dict) -> dict:
        ts = self.now()
        return self.put(collection, {**data, "id": str(uuid.uuid4()), "createdAt": ts, "updatedAt": ts})

    def update(self, collection: str, record_id: str, patch: dict) -> dict:
        existing = self.get(collection, record_id)
        if existing is None:
            raise KeyError(f"No {collection} record with id {record_id}")
        # An example that has been changed holds the user's own data, so it stops being an example.
        return self.put(
            collection,
            {
                **existing,
                "isExample": None,
                **patch,
                "id": record_id,
                "createdAt": existing["createdAt"],
                "updatedAt": self.now(),
            },
        )

    def remove(self, collection: str, record_id: str) -> None:
        _check(collection)
        self._run(f"DELETE FROM records WHERE {self._w}collection = ? AND id = ?", (*self._wv, collection, record_id))

    def clear(self) -> None:
        """Remove every record and flag of this workspace (accounts are kept)."""
        where = f"WHERE {self._w[:-5]}" if self._w else ""
        self._run(f"DELETE FROM records {where}", self._wv)
        # The sign-in key survives, so removing records does not sign everyone out.
        self._run(f"DELETE FROM meta WHERE {self._w}key <> ?", (*self._wv, KEEP_META))

    # -- one-off flags and settings ------------------------------------------

    def get_meta(self, key: str) -> str | None:
        rows = self._run(f"SELECT value FROM meta WHERE {self._w}key = ?", (*self._wv, key))
        return rows[0][0] if rows else None

    def set_meta(self, key: str, value: str) -> None:
        self._run(
            f"INSERT INTO meta ({self._wc}key, value) VALUES ({self._wp}?, ?)"
            f" ON CONFLICT ({self._wc}key) DO UPDATE SET value = excluded.value",
            (*self._wv, key, value),
        )

    # -- accounts (shared by all workspaces) ----------------------------------

    def list_users(self) -> list[dict]:
        return [json.loads(r[0]) for r in self._run("SELECT data FROM users ORDER BY username")]

    def get_user(self, username: str) -> dict | None:
        rows = self._run("SELECT data FROM users WHERE username = ?", (username,))
        return json.loads(rows[0][0]) if rows else None

    def put_user(self, user: dict) -> None:
        self._run(
            "INSERT INTO users (username, data) VALUES (?, ?) ON CONFLICT (username) DO UPDATE SET data = excluded.data",
            (user["username"], json.dumps(user)),
        )

    def delete_user(self, username: str) -> None:
        self._run("DELETE FROM users WHERE username = ?", (username,))


class Store(_Records):
    """SQLite file (or ":memory:")."""

    backend = "SQLite"

    def __init__(self, path: str | Path = DEFAULT_PATH, now: Callable[[], str] = utc_now):
        super().__init__(now)
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.execute("PRAGMA journal_mode=WAL" if self.path != ":memory:" else "PRAGMA journal_mode=MEMORY")
        self._create_tables()

    def _run(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                yield
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    def describe(self) -> str:
        return f"a SQLite file on the server running this app (`{self.path}`)"


class PostgresStore(_Records):
    """PostgreSQL (e.g. Supabase or Neon) holding every workspace, scoped by a workspace column."""

    backend = "PostgreSQL"
    _w, _wc, _wp = "workspace = ? AND ", "workspace, ", "?, "

    def __init__(self, url: str, workspace: str = DEFAULT_WORKSPACE, now: Callable[[], str] = utc_now):
        super().__init__(now)
        self.url = url
        self.workspace = workspace
        self._conn = None
        self._in_tx = False
        self._connect()
        self._create_tables()

    def _connect(self) -> None:
        import psycopg

        # prepare_threshold=None: no server-side prepared statements, which connection poolers
        # in transaction mode (Supabase port 6543, Neon "-pooler" hosts) do not support.
        self._conn = psycopg.connect(self.url, autocommit=True, prepare_threshold=None, connect_timeout=15)

    def _run(self, sql: str, params: tuple = ()) -> list[tuple]:
        import psycopg

        sql = sql.replace("?", "%s")
        with self._lock:
            for attempt in (1, 2):
                try:
                    cur = self._conn.execute(sql, params)
                    return cur.fetchall() if cur.description else []
                except psycopg.OperationalError:
                    # A dropped idle connection: reconnect once, unless inside a transaction.
                    if attempt == 2 or self._in_tx:
                        raise
                    self._connect()
        return []

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self._lock, self._conn.transaction():
            self._in_tx = True
            try:
                yield
            finally:
                self._in_tx = False

    def for_workspace(self, workspace: str) -> PostgresStore:
        return PostgresStore(self.url, workspace, self.now)

    def describe(self) -> str:
        return "a PostgreSQL database (permanent: it survives app restarts)"


WORKSPACE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


def open_store(workspace: str = DEFAULT_WORKSPACE, url: str | None = None, path: str | Path = DEFAULT_PATH):
    """PostgreSQL when `url` is given, else a SQLite file (one per non-default workspace)."""
    if not WORKSPACE_RE.match(workspace):
        raise ValueError(f"Invalid workspace name: {workspace!r}")
    if url:
        return PostgresStore(url, workspace)
    path = Path(path)
    if workspace != DEFAULT_WORKSPACE:
        path = path.with_name(f"{path.stem}-{workspace}{path.suffix}")
    return Store(path)


def _check(collection: str) -> None:
    if collection not in COLLECTIONS:
        raise KeyError(f"Unknown collection: {collection}")
