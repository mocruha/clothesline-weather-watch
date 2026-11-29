"""Watchdog local: heartbeat parado ou relatório devido ausente → exit 1."""

from __future__ import annotations

import os
import sqlite3
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from clothesline import db

TZ = ZoneInfo("America/Sao_Paulo")
MAX_HEARTBEAT_AGE = timedelta(minutes=90)
MORNING_DEADLINE = time(15, 59)
EVENING_DEADLINE = time(23, 59)


def parse_ts(value: str) -> datetime:
    return datetime.strptime(value, db.TS_FORMAT).replace(tzinfo=timezone.utc)


def heartbeat_fresh(
    now_utc: datetime,
    last_ts: str | None,
    max_age: timedelta = MAX_HEARTBEAT_AGE,
) -> bool:
    if last_ts is None:
        return False
    age = now_utc - parse_ts(last_ts)
    return timedelta(0) <= age <= max_age


def due_report_keys(now_local: datetime) -> list[str]:
    """Relatórios cujo prazo (15:59 manhã, 23:59 tarde anterior) já passou."""
    today = now_local.date()
    keys = [f"report-evening:{today - timedelta(days=1)}"]
    if now_local.time() > MORNING_DEADLINE:
        keys.append(f"report:{today}")
    return keys


def run(now: datetime | None = None, db_path: str | None = None) -> int:
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_local = now_utc.astimezone(TZ)
    failures = 0

    def check(ok: bool, msg: str) -> None:
        nonlocal failures
        print(("✅ " if ok else "❌ ") + msg)
        if not ok:
            failures += 1

    path = db_path or os.environ.get("CLOTHESLINE_DB")
    if not path:
        check(False, "banco: CLOTHESLINE_DB ausente no ambiente")
        return 1
    if not Path(path).is_file():
        check(False, f"banco: arquivo ausente ({path})")
        return 1

    try:
        with db.connect(path) as conn:
            last_ts = db.heartbeat_ts(conn)
            keys = {row[0] for row in conn.execute("SELECT key FROM notifications")}
    except (RuntimeError, sqlite3.Error) as exc:
        check(False, f"banco: inacessível ({exc})")
        return 1

    check(
        heartbeat_fresh(now_utc, last_ts),
        f"heartbeat: {last_ts or 'ausente'} (máximo 90 min)",
    )
    for key in due_report_keys(now_local):
        sent = key in keys
        check(sent, f"notifications {key}: " + ("enviado" if sent else "AUSENTE"))
    return 1 if failures else 0


def main() -> int:
    return run()


if __name__ == "__main__":
    sys.exit(main())
