# AGENTS.md

## O projeto

3 APIs abertas → regras físicas (VPD/ET0) → relatório de varal no Telegram.
Runtime na VPS Locaweb: systemd timer `:00/:30` (`Persistent=true`,
`AccuracySec=1s`) e SQLite
local (`CLOTHESLINE_DB`). Sem Neon e sem Actions no runtime.

## Comandos

    uv sync
    uv run pytest
    uv run watch --once --dry-run    # imprime; não toca DB nem Telegram
    uv run watch --once --no-send    # grava tudo no DB; só não envia
    uv run watch --once              # produção
    uv run python -m clothesline.db migrate
    uv run python scripts/watchdog.py
    uv run python scripts/import_neon.py <dir-csvs>   # one-off, transação única

Gate final:

    uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest -q

## Runtime

- `CLOTHESLINE_DB` é obrigatório e é a única fonte de persistência. Sem
  fallback; ausência é erro claro.
- Env em `~/.config/clothesline/env` (`0600`) via `EnvironmentFile`:
  `CLOTHESLINE_DB`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
- Timer user `clothesline-watch.timer`: `OnCalendar=*:00,30`, `AccuracySec=1s`,
  `Persistent=true`.
- Watchdog diário às **19:10 local**; backup diário com `VACUUM INTO` e
  retenção de 14 dias.
- Banco: WAL, `foreign_keys=ON`, `busy_timeout=5000`, `synchronous=FULL` por
  conexão. Migrations em `migrations/*.sql` com `schema_migrations`.

## Contrato de dados

- Timestamps são TEXT ISO-8601 UTC no formato fixo
  `YYYY-MM-DDTHH:MM:SS+00:00`, gerados em Python. **Nunca** use `now()` ou
  `make_interval` no SQL; cutoff de retenção é parâmetro.
- Colunas JSON são TEXT com `CHECK(json_valid(col))`.
- Datas de relatório usam `America/Sao_Paulo` via `zoneinfo` explícito, nunca
  o fuso do servidor.
- Dedup é claim atômico **antes** do envio:
  `INSERT ... ON CONFLICT DO NOTHING` e decisão por `rowcount`. Chaves:
  `report:{dia}` e `report-evening:{dia}`.
- Parâmetros SQL sempre `?`.

## Pegadinhas

- `--dry-run` usa `MemoryStore` e não toca o banco; `--no-send` grava ticks,
  claims, heartbeat e retenção e só pula o Telegram. Não confunda os dois.
- Heartbeat é gravado ao **final** do tick ok e com `status='error'` na falha.
- A mensagem não cita fontes; status de fonte é assunto de log.
- MET Norway responde 403 sem `User-Agent` identificando o projeto.
- CPTEC/BrasilAPI devolve `clima[]` começando em D+1; o dia atual fica sem
  trava CPTEC por desenho.
- httpx em INFO loga a URL do `sendMessage` com o token; `configure_logging`
  rebaixa httpx/httpcore para WARNING.
- Import do Neon: um CSV por tabela, header UTF-8, linha malformada aborta com
  rollback e exit != 0. Não dispara notificações.

## Antes de dizer "pronto"

1. Gate final acima retorna 0.
2. `uv run watch --once --dry-run` imprime mensagem PT-BR com score, janelas
   com range completo e previsão sem nome de fonte.

## Ações que exigem confirmação do dono

- Merge na `main`, migration/restore no banco de produção, `--force-report` no
  chat de produção, remoção de backup ou de banco.

## Git

- Branch derivada da `main` com o prefixo do harness ativo no PC (ou `dev/<tipo>/<resumo>` quando executado via `dev-task` na VPS); commits pequenos no imperativo.
- PR para a `main` sem merge.
- Nunca commitar `.env`, token ou `CLOTHESLINE_DB` com dado real.
- Agente nunca faz force-push nem push em `main`.