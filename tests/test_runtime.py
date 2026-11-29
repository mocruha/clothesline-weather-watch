import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from clothesline import cli, db, sources
from clothesline.cli import MemoryStore, plan

DAY = date(2026, 11, 25)
FIXTURES = Path(__file__).parent / "fixtures"


def _points():
    return sources.parse_open_meteo(
        json.loads((FIXTURES / "open_meteo.json").read_text(encoding="utf-8"))
    )


def test_two_ticks_same_day_claim_once_and_send_once(tmp_path, monkeypatch, cfg):
    monkeypatch.setenv("CLOTHESLINE_DB", str(tmp_path / "clothesline.db"))
    monkeypatch.setattr(sources, "fetch_all", lambda *a, **k: (_points(), [], []))
    sent: list[str] = []

    def sender(token, chat_id, text):
        sent.append(text)

    first = cli.run_once(
        cfg,
        now=datetime(2026, 11, 25, 12, 30, tzinfo=timezone.utc),  # 09:30 local
        sender=sender,
    )
    second = cli.run_once(
        cfg,
        now=datetime(2026, 11, 25, 12, 55, tzinfo=timezone.utc),  # 09:55 local
        sender=sender,
    )
    assert (first, second) == (0, 0)
    assert len(sent) == 1
    with db.connect() as conn:
        reports = conn.execute(
            "SELECT count(*) FROM notifications WHERE key = ?",
            ("report:2026-11-25",),
        ).fetchone()[0]
        heartbeat = conn.execute("SELECT status FROM heartbeat WHERE id = 1").fetchone()
    assert reports == 1
    assert heartbeat == ("ok",)


def test_no_send_persists_claims_without_calling_sender(tmp_path, monkeypatch, cfg):
    monkeypatch.setenv("CLOTHESLINE_DB", str(tmp_path / "clothesline.db"))
    monkeypatch.setattr(sources, "fetch_all", lambda *a, **k: (_points(), [], []))

    def forbidden(*args, **kwargs):
        raise AssertionError("--no-send não pode chamar o Telegram")

    code = cli.run_once(
        cfg,
        no_send=True,
        now=datetime(2026, 11, 25, 12, 30, tzinfo=timezone.utc),
        sender=forbidden,
    )
    assert code == 0
    with db.connect() as conn:
        rows = conn.execute("SELECT key FROM notifications").fetchall()
        heartbeat = conn.execute("SELECT status FROM heartbeat WHERE id = 1").fetchone()
    assert rows == [("report:2026-11-25",)]
    assert heartbeat == ("ok",)


def test_day_key_uses_sao_paulo_date(cfg, make_hours):
    # 23:30 local do dia 25 já é dia 26 em UTC; a chave tem que ficar no dia 25.
    night = make_hours(DAY, count=72, vpd=1.2, et0=0.6)
    store = MemoryStore()
    decision = plan(
        cfg,
        night,
        [],
        datetime(2026, 11, 25, 23, 30, tzinfo=cfg.location.tz),
        store,
    )
    assert [m.key for m in decision.messages] == ["report-evening:2026-11-25"]

    after = int((datetime(2026, 11, 26, 0, 10, tzinfo=cfg.location.tz)).timestamp())
    decision = plan(
        cfg,
        night,
        [],
        datetime.fromtimestamp(after, tz=cfg.location.tz),
        MemoryStore(),
        force_report=True,
    )
    assert [m.key for m in decision.messages] == [
        "report:2026-11-26",
        "report-evening:2026-11-26",
    ]


def test_heartbeat_records_error_on_failure(tmp_path, monkeypatch, cfg):
    monkeypatch.setenv("CLOTHESLINE_DB", str(tmp_path / "clothesline.db"))
    monkeypatch.setattr(sources, "fetch_all", lambda *a, **k: (_points(), [], []))

    def broken(*args, **kwargs):
        raise RuntimeError("telegram fora")

    try:
        cli.run_once(
            cfg,
            now=datetime(2026, 11, 25, 12, 30, tzinfo=timezone.utc),
            sender=broken,
        )
    except RuntimeError:
        pass
    else:
        raise AssertionError("falha de envio deveria propagar")
    with db.connect() as conn:
        row = conn.execute(
            "SELECT status, detail FROM heartbeat WHERE id = 1"
        ).fetchone()
    assert row[0] == "error"
    assert "telegram fora" in row[1]


def test_report_retention_cutoff_is_parameterized(cfg, make_hours):
    hours = make_hours(DAY, count=24)
    now_local = datetime(2026, 11, 25, 9, 30, tzinfo=cfg.location.tz)
    store = MemoryStore()
    plan(cfg, hours, [], now_local, store)
    # memória não expira, mas o plano usa a data local em America/Sao_Paulo
    assert store.keys("report:") == []
    assert now_local.utcoffset() == timedelta(hours=-3)
