import sqlite3
from datetime import datetime, timezone

import pytest

from clothesline import db


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOTHESLINE_DB", str(tmp_path / "clothesline.db"))
    c = db.connect()
    yield c
    c.close()


def test_migrations_are_idempotent(conn):
    assert db.apply_migrations(conn) == ["001_sqlite.sql"]
    assert db.apply_migrations(conn) == []
    rows = conn.execute("SELECT filename FROM schema_migrations").fetchall()
    assert rows == [("001_sqlite.sql",)]


def test_foreign_keys_are_enforced(conn):
    conn.executescript(
        "CREATE TABLE parent (id INTEGER PRIMARY KEY);"
        "CREATE TABLE child (pid INTEGER NOT NULL REFERENCES parent(id));"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO child (pid) VALUES (1)")


def test_purge_uses_injected_clock(conn):
    db.apply_migrations(conn)
    frozen = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)
    old = db.format_ts(frozen.replace(year=2026, month=8, day=1))
    new = db.format_ts(frozen.replace(day=24))
    for fetched in (old, new):
        conn.execute(
            "INSERT INTO forecast_hourly (source, target_hour, fetched_at) "
            "VALUES ('open_meteo', ?, ?)",
            (fetched, fetched),
        )
    conn.commit()
    assert db.purge_hourly(conn, 90, now=frozen) == 1
    remaining = conn.execute("SELECT fetched_at FROM forecast_hourly").fetchall()
    assert remaining == [(new,)]


def test_claim_is_atomic(conn):
    db.apply_migrations(conn)
    assert db.claim_notification(conn, "report:2026-11-25", "report", {}) is True
    assert db.claim_notification(conn, "report:2026-11-25", "report", {}) is False
