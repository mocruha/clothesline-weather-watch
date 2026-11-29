from datetime import datetime, timedelta, timezone

from clothesline import db
from scripts import watchdog

NOW = datetime(2026, 11, 25, 21, 0, tzinfo=timezone.utc)  # 18:00 local


def _fresh_db(tmp_path, monkeypatch, *, age=timedelta(0), reports=()):
    path = tmp_path / "clothesline.db"
    monkeypatch.setenv("CLOTHESLINE_DB", str(path))
    with db.connect() as conn:
        db.apply_migrations(conn)
        db.record_heartbeat(conn, "ok", "teste", now=NOW - age)
        for key in reports:
            db.claim_notification(conn, key, "report", {})
    return path


def test_heartbeat_fresh_and_old():
    last = db.format_ts(NOW - timedelta(minutes=30))
    old = db.format_ts(NOW - timedelta(minutes=91))
    assert watchdog.heartbeat_fresh(NOW, last) is True
    assert watchdog.heartbeat_fresh(NOW, old) is False
    assert watchdog.heartbeat_fresh(NOW, None) is False


def test_watchdog_all_ok(tmp_path, monkeypatch, capsys):
    _fresh_db(
        tmp_path,
        monkeypatch,
        reports=("report:2026-11-25", "report-evening:2026-11-24"),
    )
    assert watchdog.run(now=NOW) == 0
    out = capsys.readouterr().out
    assert "✅ heartbeat" in out
    assert "❌" not in out


def test_watchdog_old_heartbeat(tmp_path, monkeypatch, capsys):
    _fresh_db(
        tmp_path,
        monkeypatch,
        age=timedelta(hours=2),
        reports=("report:2026-11-25", "report-evening:2026-11-24"),
    )
    assert watchdog.run(now=NOW) != 0
    assert "❌ heartbeat" in capsys.readouterr().out


def test_watchdog_missing_db(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("CLOTHESLINE_DB", raising=False)
    assert watchdog.run(now=NOW, db_path=str(tmp_path / "nope.db")) != 0
    assert "banco: arquivo ausente" in capsys.readouterr().out


def test_watchdog_missing_report(tmp_path, monkeypatch, capsys):
    _fresh_db(tmp_path, monkeypatch, reports=("report:2026-11-25",))
    assert watchdog.run(now=NOW) != 0
    out = capsys.readouterr().out
    assert "✅ heartbeat" in out
    assert "report-evening:2026-11-24: AUSENTE" in out
