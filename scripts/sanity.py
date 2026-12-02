from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from clothesline import db

TZ = ZoneInfo("America/Sao_Paulo")


def main() -> int:
    now = datetime.now(TZ)
    today = now.date()
    tomorrow = today + timedelta(days=1)
    failures = 0

    def check(ok: bool, msg: str) -> None:
        nonlocal failures
        print(("✅ " if ok else "❌ ") + msg)
        if not ok:
            failures += 1

    try:
        conn = db.connect()
    except RuntimeError as exc:
        print(f"❌ banco: {exc}")
        return 1

    try:
        row = conn.execute(
            "SELECT score, label FROM day_verdict WHERE day = ?", (today.isoformat(),)
        ).fetchone()
        check(
            row is not None and 0 <= row[0] <= 100 and bool((row[1] or "").strip()),
            f"day_verdict de {today}: "
            + (f"score={row[0]} label={row[1]!r}" if row else "ausente"),
        )

        fresh = {
            source: ts
            for source, ts in conn.execute(
                "SELECT source, max(fetched_at) FROM forecast_hourly "
                "WHERE source IN ('open_meteo','met_no') GROUP BY source"
            )
        }
        for source in ("open_meteo", "met_no"):
            ts = fresh.get(source)
            fetched = datetime.fromisoformat(ts) if ts else None
            ok = fetched is not None and (
                now.astimezone(timezone.utc) - fetched
            ) <= timedelta(hours=3)
            check(ok, f"{source}: último fetched_at={ts or 'ausente'}")

        # CPTEC clima[] começa em D+1 — hoje ausente é esperado
        row = conn.execute(
            "SELECT day FROM forecast_daily_cptec WHERE day IN (?,?) "
            "ORDER BY day DESC LIMIT 1",
            (today.isoformat(), tomorrow.isoformat()),
        ).fetchone()
        check(
            row is not None, f"forecast_daily_cptec: dia {row[0] if row else 'ausente'}"
        )

        # manhã: falha após 16h (fim do catch-up); a tarde é só aviso
        sent = db.notification_sent(conn, f"report:{today}")
        if now.hour >= 16:
            check(
                sent,
                f"notifications report:{today}: "
                + ("enviado" if sent else "AUSENTE após 16h (fim do catch-up)"),
            )
        else:
            print(
                f"⚠️ report:{today}: "
                + ("enviado" if sent else "ainda não (catch-up até 15:59)")
            )

        sent_evening = db.notification_sent(conn, f"report-evening:{today}")
        print(
            ("✅ " if sent_evening else "⚠️ ")
            + f"notifications report-evening:{today}: "
            + ("enviado" if sent_evening else "ainda não (catch-up até 23:59)")
        )

        start = datetime.combine(today, datetime.min.time(), tzinfo=TZ)
        end = start + timedelta(days=1)
        n = conn.execute(
            "SELECT count(*) FROM hourly_score WHERE hour >= ? AND hour < ?",
            (db.format_ts(start), db.format_ts(end)),
        ).fetchone()[0]
        check(n > 0, f"hourly_score de {today}: {n} linhas")
    except sqlite3.Error as exc:
        print(f"❌ banco: {exc}")
        return 1
    finally:
        conn.close()

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
