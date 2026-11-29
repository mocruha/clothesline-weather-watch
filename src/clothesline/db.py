"""SQLite local: migrations idempotentes e upserts append-only."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from clothesline.config import REPO_ROOT
from clothesline.sources import DailyPoint, HourlyPoint

log = logging.getLogger(__name__)
MIGRATIONS_DIR = REPO_ROOT / "migrations"
TS_FORMAT = "%Y-%m-%dT%H:%M:%S+00:00"

HOURLY_COLUMNS = (
    "source",
    "target_hour",
    "temperature_c",
    "humidity_pct",
    "precip_mm",
    "precip_prob_pct",
    "wind_kmh",
    "gust_kmh",
    "uv_index",
    "cloud_pct",
    "vpd_kpa",
    "et0_mm",
    "radiation_wm2",
)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def format_ts(value: datetime) -> str:
    """Formato fixo do schema; converte qualquer tz-aware para UTC."""
    return value.astimezone(timezone.utc).strftime(TS_FORMAT)


def db_path() -> str:
    path = os.environ.get("CLOTHESLINE_DB")
    if not path:
        raise RuntimeError(
            "CLOTHESLINE_DB ausente no ambiente (caminho do arquivo SQLite)"
        )
    return path


def connect(path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or db_path(), timeout=5.0)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA synchronous = FULL")
    # WAL é persistente no arquivo; em :memory: o SQLite mantém "memory".
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def apply_migrations(conn: sqlite3.Connection) -> list[str]:
    """Roda migrations/*.sql em ordem; cada arquivo roda no máximo uma vez."""
    applied_now: list[str] = []
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " filename TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    applied = {row[0] for row in conn.execute("SELECT filename FROM schema_migrations")}
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in applied:
            continue
        conn.executescript(path.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO schema_migrations (filename, applied_at) VALUES (?, ?)",
            (path.name, format_ts(now_utc())),
        )
        applied_now.append(path.name)
    conn.commit()
    if applied_now:
        log.info("migrations aplicadas: %s", ", ".join(applied_now))
    return applied_now


def upsert_hourly(
    conn: sqlite3.Connection,
    points: Iterable[HourlyPoint],
    *,
    fetched_at: str | None = None,
) -> int:
    fetched = fetched_at or format_ts(now_utc())
    rows = [
        (
            p.source,
            format_ts(p.hour),
            fetched,
            p.temperature_c,
            p.humidity_pct,
            p.precip_mm,
            p.precip_prob_pct,
            p.wind_kmh,
            p.gust_kmh,
            p.uv_index,
            p.cloud_pct,
            p.vpd_kpa,
            p.et0_mm,
            p.radiation_wm2,
        )
        for p in points
    ]
    if not rows:
        return 0
    placeholders = ", ".join(["?"] * (len(HOURLY_COLUMNS) + 1))
    sql = (
        f"INSERT INTO forecast_hourly (fetched_at, {', '.join(HOURLY_COLUMNS)}) "
        f"VALUES ({placeholders}) ON CONFLICT DO NOTHING"
    )
    conn.executemany(sql, rows)
    conn.commit()
    return len(rows)


def upsert_daily(
    conn: sqlite3.Connection,
    points: Iterable[DailyPoint],
    *,
    fetched_at: str | None = None,
) -> int:
    fetched = fetched_at or format_ts(now_utc())
    rows = [
        (
            p.city_code,
            p.day.isoformat(),
            fetched,
            p.condicao,
            p.condicao_desc,
            p.tmin_c,
            p.tmax_c,
            p.indice_uv,
        )
        for p in points
    ]
    if not rows:
        return 0
    sql = (
        "INSERT INTO forecast_daily_cptec "
        "(city_code, day, fetched_at, condicao, condicao_desc, tmin_c, tmax_c, indice_uv) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING"
    )
    conn.executemany(sql, rows)
    conn.commit()
    return len(rows)


def upsert_scores(
    conn: sqlite3.Connection,
    rows: Iterable[dict[str, Any]],
    *,
    computed_at: str | None = None,
) -> int:
    """rows: hour, good, dry_rate_mm_h, vpd_kpa, precip_prob_pct, features"""
    computed = computed_at or format_ts(now_utc())
    payload = [
        (
            format_ts(r["hour"]),
            computed,
            bool(r["good"]),
            r.get("dry_rate_mm_h"),
            r.get("vpd_kpa"),
            r.get("precip_prob_pct"),
            json.dumps(r["features"], default=_json_default),
        )
        for r in rows
    ]
    if not payload:
        return 0
    sql = (
        "INSERT INTO hourly_score "
        "(hour, computed_at, good, dry_rate_mm_h, vpd_kpa, precip_prob_pct, features) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (hour) DO UPDATE SET computed_at = excluded.computed_at, "
        "good = excluded.good, dry_rate_mm_h = excluded.dry_rate_mm_h, "
        "vpd_kpa = excluded.vpd_kpa, precip_prob_pct = excluded.precip_prob_pct, "
        "features = excluded.features"
    )
    conn.executemany(sql, payload)
    conn.commit()
    return len(payload)


def upsert_verdict(
    conn: sqlite3.Connection,
    *,
    day: date,
    score: int,
    label: str,
    windows: Any,
    cptec_lock: bool,
    computed_at: str | None = None,
) -> None:
    sql = (
        "INSERT INTO day_verdict (day, computed_at, score, label, windows, cptec_lock) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (day) DO UPDATE SET computed_at = excluded.computed_at, "
        "score = excluded.score, label = excluded.label, "
        "windows = excluded.windows, cptec_lock = excluded.cptec_lock"
    )
    conn.execute(
        sql,
        (
            day.isoformat(),
            computed_at or format_ts(now_utc()),
            score,
            label,
            json.dumps(windows, default=_json_default),
            bool(cptec_lock),
        ),
    )
    conn.commit()


def notification_sent(conn: sqlite3.Connection, key: str) -> bool:
    row = conn.execute("SELECT 1 FROM notifications WHERE key = ?", (key,)).fetchone()
    return row is not None


def keys_with_prefix(conn: sqlite3.Connection, prefix: str) -> list[str]:
    rows = conn.execute(
        "SELECT key FROM notifications WHERE key LIKE ?", (prefix + "%",)
    ).fetchall()
    return [row[0] for row in rows]


def claim_notification(
    conn: sqlite3.Connection,
    key: str,
    kind: str,
    payload: dict[str, Any],
    *,
    sent_at: str | None = None,
) -> bool:
    """Claim atômico antes do envio; True se esta execução ganhou o evento."""
    cur = conn.execute(
        "INSERT INTO notifications (key, sent_at, kind, payload) VALUES (?, ?, ?, ?) "
        "ON CONFLICT DO NOTHING",
        (
            key,
            sent_at or format_ts(now_utc()),
            kind,
            json.dumps(payload, default=_json_default),
        ),
    )
    conn.commit()
    return cur.rowcount == 1


def record_notification(
    conn: sqlite3.Connection,
    key: str,
    kind: str,
    payload: dict[str, Any],
    *,
    sent_at: str | None = None,
) -> None:
    claim_notification(conn, key, kind, payload, sent_at=sent_at)


def purge_hourly(
    conn: sqlite3.Connection, days: int, *, now: datetime | None = None
) -> int:
    cutoff = format_ts((now or now_utc()) - timedelta(days=days))
    cur = conn.execute("DELETE FROM forecast_hourly WHERE fetched_at < ?", (cutoff,))
    deleted = cur.rowcount
    conn.commit()
    return deleted


def record_heartbeat(
    conn: sqlite3.Connection,
    status: str,
    detail: str | None = None,
    *,
    now: datetime | None = None,
) -> None:
    if status not in ("ok", "error"):
        raise ValueError(f"status inválido: {status!r}")
    conn.execute(
        "INSERT INTO heartbeat (id, ts_utc, status, detail) VALUES (1, ?, ?, ?) "
        "ON CONFLICT (id) DO UPDATE SET ts_utc = excluded.ts_utc, "
        "status = excluded.status, detail = excluded.detail",
        (format_ts(now or now_utc()), status, detail),
    )
    conn.commit()


def heartbeat_ts(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT ts_utc FROM heartbeat WHERE id = 1").fetchone()
    return row[0] if row else None


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return asdict(value) if hasattr(value, "__dataclass_fields__") else str(value)


def main(argv: list[str] | None = None) -> int:
    import sys

    args = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args[:1] != ["migrate"]:
        print("uso: python -m clothesline.db migrate", file=sys.stderr)
        return 2
    try:
        with connect() as conn:
            applied = apply_migrations(conn)
    except RuntimeError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    print(f"ok: {len(applied)} migration(s) aplicada(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
