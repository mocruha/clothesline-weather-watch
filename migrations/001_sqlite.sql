-- Schema SQLite do clothesline. Timestamps são TEXT ISO-8601 UTC fixos
-- (YYYY-MM-DDTHH:MM:SS+00:00), sempre gerados em Python; JSON é TEXT validado.

CREATE TABLE IF NOT EXISTS forecast_hourly (
  source TEXT NOT NULL,              -- 'open_meteo' | 'met_no'
  target_hour TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  temperature_c REAL, humidity_pct REAL, precip_mm REAL, precip_prob_pct REAL,
  wind_kmh REAL, gust_kmh REAL, uv_index REAL, cloud_pct REAL,
  vpd_kpa REAL, et0_mm REAL, radiation_wm2 REAL,
  PRIMARY KEY (source, target_hour, fetched_at)
);

CREATE TABLE IF NOT EXISTS forecast_daily_cptec (
  city_code INTEGER NOT NULL,
  day TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  condicao TEXT, condicao_desc TEXT,
  tmin_c REAL, tmax_c REAL, indice_uv REAL,
  PRIMARY KEY (city_code, day, fetched_at)
);

CREATE TABLE IF NOT EXISTS hourly_score (
  hour TEXT PRIMARY KEY,
  computed_at TEXT NOT NULL,
  good INTEGER NOT NULL CHECK (good IN (0, 1)),
  dry_rate_mm_h REAL,
  vpd_kpa REAL,
  precip_prob_pct REAL,
  features TEXT NOT NULL CHECK (json_valid(features))
);

CREATE TABLE IF NOT EXISTS day_verdict (
  day TEXT PRIMARY KEY,
  computed_at TEXT NOT NULL,
  score INTEGER NOT NULL,
  label TEXT NOT NULL,
  windows TEXT NOT NULL CHECK (json_valid(windows)),
  cptec_lock INTEGER NOT NULL CHECK (cptec_lock IN (0, 1)),
  owner_feedback TEXT               -- 'sequei' | 'molhou' | 'nao_lavei', futuro
);

CREATE TABLE IF NOT EXISTS notifications (
  key TEXT PRIMARY KEY,             -- 'report:2026-11-25' | 'rain:2026-11-25T14'
  sent_at TEXT NOT NULL,
  kind TEXT NOT NULL,
  payload TEXT NOT NULL CHECK (json_valid(payload))
);

CREATE TABLE IF NOT EXISTS heartbeat (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  ts_utc TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('ok', 'error')),
  detail TEXT
);

CREATE INDEX IF NOT EXISTS idx_fh_target ON forecast_hourly (target_hour);
