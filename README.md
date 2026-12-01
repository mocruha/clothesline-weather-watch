# clothesline-weather-watch

Relatório diário no Telegram dizendo se vale pendurar roupa no varal em
Osasco/SP, com janelas horárias e alerta de chuva. Runtime na VPS Locaweb:
systemd timer, SQLite local; dados de Open-Meteo, MET Norway e CPTEC/INPE (via
BrasilAPI).

Fronteiras do projeto (escopo, não-escopo, contrato de dados e decisões):
[`SPEC.md`](SPEC.md). Regras de trabalho para agentes: [`AGENTS.md`](AGENTS.md).

## Uso local

```sh
uv sync
uv run pytest
export CLOTHESLINE_DB="$PWD/var/clothesline.db"
uv run watch --once --dry-run    # ingestão real, imprime, sem DB nem Telegram
uv run watch --once --no-send    # grava tudo no DB, só não envia Telegram
uv run watch --once              # grava e envia (exige CLOTHESLINE_DB + Telegram)
uv run watch --once --force-report   # ignora janelas e força os 2 relatórios (teste manual)
uv run python -m clothesline.db migrate
uv run python scripts/watchdog.py
```

O horário dos relatórios segue o relógio de São Paulo (zoneinfo explícito): o da
manhã fica devido a partir das 09h e o da tarde a partir das 18h, com catch-up no
mesmo dia (manhã até 17:59, tarde até 23:59) e um de cada por dia. Os dois trazem
o bloco "Amanhã" com o veredito de D+1.

`--dry-run` usa store em memória e não toca o banco. `--no-send` é o modo mudo:
grava ticks, claims, heartbeat e retenção no SQLite e só omite o `sendMessage`.
Ele existe para coexistência temporária com o Actions durante a migração.

`config.toml` guarda local, cityCode do CPTEC e todos os limiares (VPD, chuva,
rajada, água retida). Mudar de cidade é editar esse arquivo; o cityCode sai de
`https://brasilapi.com.br/api/cptec/v1/cidade/{nome}`.

## Runtime na VPS

Persistência é um único arquivo SQLite apontado por `CLOTHESLINE_DB`
(`~/.local/share/clothesline/clothesline.db` no exemplo). Não há Neon nem
Postgres no runtime. O arquivo usa WAL, `foreign_keys=ON`, `busy_timeout=5000`
e `synchronous=FULL` por conexão; timestamps são TEXT ISO-8601 UTC gerados em
Python (`YYYY-MM-DDTHH:MM:SS+00:00`).

Segredos e caminho ficam em `~/.config/clothesline/env` (`0600`):

```sh
CLOTHESLINE_DB=/home/moc/.local/share/clothesline/clothesline.db
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

### Timer do watch

`~/.config/systemd/user/clothesline-watch.service`:

```ini
[Unit]
Description=clothesline watch (um tick)

[Service]
Type=oneshot
TimeoutStartSec=300
WorkingDirectory=%h/src/clothesline-weather-watch
EnvironmentFile=%h/.config/clothesline/env
ExecStart=%h/src/clothesline-weather-watch/.venv/bin/watch --once
```

`~/.config/systemd/user/clothesline-watch.timer`:

```ini
[Unit]
Description=Tick do clothesline a cada 30 min

[Timer]
OnCalendar=*:00,30
Persistent=true
AccuracySec=1s

[Install]
WantedBy=timers.target
```

Ative com `systemctl --user daemon-reload && systemctl --user enable --now
clothesline-watch.timer`. `Persistent=true` recupera o tick perdido depois de
um reboot; o dedup por chave cobre re-execuções e atrasos.

`Type=oneshot` sem `TimeoutStartSec` prende a unit num hang de HTTP (decisão
§1.1/§1.3), por isso o start tem teto de 300 s. Deploy na VPS — nunca resolve
dependências em runtime:

```sh
git fetch && git checkout <ref> && uv sync --frozen
```

### Watchdog

`~/.config/systemd/user/clothesline-watchdog.service` roda
`python scripts/watchdog.py` com o mesmo `EnvironmentFile`, agendado para
**19:10 local** (`.timer` com `OnCalendar=*-*-* 19:10:00` e `AccuracySec=1s`).
Ele falha (exit != 0)
se o heartbeat tiver mais de 90 min ou se faltar o `report:{hoje}` após 17:59 ou
o `report-evening:{ontem}` após 23:59. Cada checagem imprime ✅/❌.

### Backup diário

Um timer diário (ex.: 03:20) roda o backup consistente e poda cópias com mais
de 14 dias:

```sh
mkdir -p ~/.local/share/clothesline/backups
sqlite3 "$CLOTHESLINE_DB" "VACUUM INTO '$HOME/.local/share/clothesline/backups/clothesline-$(date +%F).db'"
find ~/.local/share/clothesline/backups -name 'clothesline-*.db' -mtime +13 -delete
```

## Migração única do Neon

Exporte um CSV por tabela (`forecast_hourly`, `forecast_daily_cptec`,
`hourly_score`, `day_verdict`, `notifications`), com header UTF-8, timestamps no
formato acima e JSON como texto. O import roda numa transação única, respeita
`ON CONFLICT DO NOTHING` e aborta tudo em linha malformada:

```sh
CLOTHESLINE_DB=... uv run python scripts/import_neon.py /caminho/dos/csvs
```

O import valida strict `YYYY-MM-DDTHH:MM:SS+00:00`, mas o schema Neon antigo é
`timestamptz` + `boolean`: o dump cru sai como `2026-11-25 12:05:00+00` e
`t`/`f`, e aborta tudo. Exporte na fonte já no formato de destino — colunas de
timestamp via `to_char(col AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS') ||
'+00:00'`, booleanas (`good`, `cptec_lock`) via `(col)::int`, e `day` cru (já é
`YYYY-MM-DD`):

```sql
\copy (SELECT source, to_char(target_hour AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS') || '+00:00' AS target_hour, to_char(fetched_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS') || '+00:00' AS fetched_at, temperature_c, humidity_pct, precip_mm, precip_prob_pct, wind_kmh, gust_kmh, uv_index, cloud_pct, vpd_kpa, et0_mm, radiation_wm2 FROM forecast_hourly) TO 'forecast_hourly.csv' WITH (FORMAT csv, HEADER true)
```

A mesma regra vale para as demais tabelas: `hourly_score.hour`/`computed_at`,
`day_verdict.computed_at` e `notifications.sent_at` pelo `to_char` acima;
`hourly_score.good` e `day_verdict.cptec_lock` como `::int`; `day` sem
conversão; JSON (`features`, `windows`, `payload`) já sai como texto.

## Dados

`forecast_hourly` (fonte × hora × fetch, 90 dias de retenção),
`forecast_daily_cptec`, `hourly_score` (features em JSON), `day_verdict`
(inclui `owner_feedback`, ainda não usado), `notifications` (dedup de envio) e
`heartbeat` (último tick ok/error). Feedback do dono — `sequei` / `molhou` /
`nao_lavei` — é o insumo para recalibrar os limiares ou treinar um modelo
depois; o v1 é só regra física.