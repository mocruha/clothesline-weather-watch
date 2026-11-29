import csv
from pathlib import Path

from clothesline import db
from scripts import import_neon

TABLES = import_neon.TABLES


def write_csvs(directory: Path, row_overrides=None):
    directory.mkdir(parents=True, exist_ok=True)
    row_overrides = row_overrides or {}
    for table, columns in TABLES.items():
        path = directory / f"{table}.csv"
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            row = {
                "source": "open_meteo",
                "target_hour": "2026-11-25T12:00:00+00:00",
                "fetched_at": "2026-11-25T12:05:00+00:00",
                "city_code": "3656",
                "day": "2026-11-25",
                "condicao": "",
                "condicao_desc": "",
                "tmin_c": "",
                "tmax_c": "",
                "indice_uv": "",
                "temperature_c": "",
                "humidity_pct": "",
                "precip_mm": "",
                "precip_prob_pct": "",
                "wind_kmh": "",
                "gust_kmh": "",
                "uv_index": "",
                "cloud_pct": "",
                "vpd_kpa": "",
                "et0_mm": "",
                "radiation_wm2": "",
                "hour": "2026-11-25T12:00:00+00:00",
                "computed_at": "2026-11-25T12:05:00+00:00",
                "good": "1",
                "dry_rate_mm_h": "",
                "features": "{}",
                "score": "70",
                "label": "bom",
                "windows": "[]",
                "cptec_lock": "0",
                "owner_feedback": "",
                "key": "report:2026-11-25",
                "sent_at": "2026-11-25T12:10:00+00:00",
                "kind": "report",
                "payload": "{}",
            }
            row.update(row_overrides.get(table, {}))
            writer.writerow(row)


def _db(monkeypatch, tmp_path):
    path = tmp_path / "clothesline.db"
    monkeypatch.setenv("CLOTHESLINE_DB", str(path))
    with db.connect() as conn:
        db.apply_migrations(conn)
    return path


def test_import_twice_has_same_counts(monkeypatch, tmp_path, capsys):
    _db(monkeypatch, tmp_path)
    csv_dir = tmp_path / "csv"
    write_csvs(csv_dir)
    assert import_neon.run(csv_dir) == 0
    first = capsys.readouterr().out
    assert "notifications: inseridos=1 ignorados=0" in first
    assert import_neon.run(csv_dir) == 0
    second = capsys.readouterr().out
    assert "notifications: inseridos=0 ignorados=1" in second
    assert "forecast_hourly: inseridos=0 ignorados=1" in second


def test_malformed_csv_exits_nonzero_and_rolls_back(monkeypatch, tmp_path, capsys):
    path = _db(monkeypatch, tmp_path)
    csv_dir = tmp_path / "csv"
    write_csvs(csv_dir, {"forecast_hourly": {"fetched_at": "2026-11-25 12:05"}})
    assert import_neon.main([str(csv_dir)]) != 0
    assert "erro" in capsys.readouterr().err
    with db.connect(path) as conn:
        counts = {
            table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in TABLES
        }
    assert set(counts.values()) == {0}


def test_db_error_rolls_back_without_printing_counts(monkeypatch, tmp_path, capsys):
    path = _db(monkeypatch, tmp_path)
    csv_dir = tmp_path / "csv"
    # CSV válido no parsing, mas score vazio vira NULL e viola NOT NULL no INSERT.
    write_csvs(csv_dir, {"day_verdict": {"score": ""}})
    assert import_neon.main([str(csv_dir)]) != 0
    captured = capsys.readouterr()
    assert "inseridos" not in captured.out
    assert "erro" in captured.err
    with db.connect(path) as conn:
        counts = {
            table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in TABLES
        }
    assert set(counts.values()) == {0}
