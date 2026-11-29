"""Import one-off dos CSVs exportados do Neon para o SQLite local.

Uso: CLOTHESLINE_DB=... uv run python scripts/import_neon.py <dir-dos-csvs>

Um CSV por tabela (forecast_hourly, forecast_daily_cptec, hourly_score,
day_verdict, notifications), com header, UTF-8. Timestamps no formato
YYYY-MM-DDTHH:MM:SS+00:00 e colunas JSON como texto JSON. Tudo numa transação:
linha malformada aborta com rollback e exit != 0. Não envia notificações.
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import date, datetime
from pathlib import Path

from clothesline import db

TABLES: dict[str, tuple[str, ...]] = {
    "forecast_hourly": (
        "source",
        "target_hour",
        "fetched_at",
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
    ),
    "forecast_daily_cptec": (
        "city_code",
        "day",
        "fetched_at",
        "condicao",
        "condicao_desc",
        "tmin_c",
        "tmax_c",
        "indice_uv",
    ),
    "hourly_score": (
        "hour",
        "computed_at",
        "good",
        "dry_rate_mm_h",
        "vpd_kpa",
        "precip_prob_pct",
        "features",
    ),
    "day_verdict": (
        "day",
        "computed_at",
        "score",
        "label",
        "windows",
        "cptec_lock",
        "owner_feedback",
    ),
    "notifications": ("key", "sent_at", "kind", "payload"),
}
TS_COLUMNS = {"target_hour", "fetched_at", "computed_at", "sent_at", "hour"}
JSON_COLUMNS = {"features", "windows", "payload"}


class ImportError_(Exception):
    """CSV fora do contrato: aborta a transação inteira."""


def _clean(column: str, value: str) -> object:
    if value == "":
        return None
    if column in JSON_COLUMNS:
        try:
            json.loads(value)
        except json.JSONDecodeError as exc:
            raise ImportError_(f"JSON inválido em {column}: {value!r} ({exc})") from exc
        return value
    if column in TS_COLUMNS:
        try:
            parsed = datetime.strptime(value, db.TS_FORMAT)
        except ValueError as exc:
            raise ImportError_(f"timestamp inválido em {column}: {value!r}") from exc
        return parsed.strftime(db.TS_FORMAT)
    if column == "day":
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError as exc:
            raise ImportError_(f"data inválida em day: {value!r}") from exc
    return value


def _read_rows(path: Path, columns: tuple[str, ...]) -> list[dict[str, object]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None or set(reader.fieldnames) != set(columns):
            raise ImportError_(
                f"{path.name}: header {reader.fieldnames} != {list(columns)}"
            )
        rows: list[dict[str, object]] = []
        for lineno, raw in enumerate(reader, start=2):
            if None in raw or any(raw[col] is None for col in columns):
                raise ImportError_(f"{path.name}:{lineno}: linha malformada")
            try:
                rows.append({col: _clean(col, raw[col]) for col in columns})
            except ImportError_ as exc:
                raise ImportError_(f"{path.name}:{lineno}: {exc}") from exc
    return rows


def _insert(
    conn, table: str, columns: tuple[str, ...], rows: list[dict]
) -> tuple[int, int]:
    sql = (
        f"INSERT INTO {table} ({', '.join(columns)}) "
        f"VALUES ({', '.join(['?'] * len(columns))}) ON CONFLICT DO NOTHING"
    )
    inserted = 0
    for row in rows:
        cur = conn.execute(sql, tuple(row[col] for col in columns))
        inserted += cur.rowcount
    return inserted, len(rows) - inserted


def run(directory: Path) -> int:
    payload = {
        table: _read_rows(directory / f"{table}.csv", columns)
        for table, columns in TABLES.items()
    }
    with db.connect() as conn:
        db.apply_migrations(conn)
        conn.execute("PRAGMA defer_foreign_keys = ON")
        conn.execute("BEGIN")
        try:
            counts: list[str] = []
            for table, columns in TABLES.items():
                inserted, ignored = _insert(conn, table, columns, payload[table])
                counts.append(f"{table}: inseridos={inserted} ignorados={ignored}")
            conn.commit()
        except Exception as exc:
            conn.rollback()
            print(f"erro: import abortado ({exc})", file=sys.stderr)
            return 1
        for line in counts:
            print(line)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("uso: python scripts/import_neon.py <dir-dos-csvs>", file=sys.stderr)
        return 2
    try:
        return run(Path(args[0]))
    except (ImportError_, FileNotFoundError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
