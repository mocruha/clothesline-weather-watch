# Convenções globais dos agentes — VPS

> Regras que valem para **todo** projeto aberto com qualquer agente desta VPS
> (Hermes sysadmin, Hermes dev, pi no sandbox), lidas antes de qualquer
> `AGENTS.md` de projeto.
> **Fonte única:** `~/research/agents/AGENTS-vps.md` no PC. Cópias: 
> `~/.hermes/profiles/{sysadmin,dev}/AGENTS.md` na VPS e `/home/moc/AGENTS.md`
> (montado/copiado no sandbox). Edite a fonte, não as cópias. Convenções de
> projeto vão no `AGENTS.md` da raiz dele e **vencem este arquivo em conflito**.
>
> **Máquina:** VPS Locaweb, Ubuntu 26.04, 2 vCPU / 3,3 GB RAM / 77 GB, Podman
> rootless. Runbook de rebuild: `/home/moc/REBUILD-VPS.md`.

## Stack e contexto pessoal

- **Base de trabalho:** Python, SQL, Go e Elixir — as quatro em pé de igualdade.
- **Elixir:** webapps, APIs, workers 24/7 e concorrência na BEAM.
- **Python:** dados, DuckDB, scraping e automação. **Go:** CLIs locais e
  utilitários de sistema. **SQL:** modelagem, constraints e análise.
- **Escopo típico:** backend leve, consumo de APIs, análise e engenharia de
  dados, pequenos projetos e portfólio.
- **Frontend:** experimento ocasional (Elm, frameworks JS, LiveView). Trate como
  qualquer outra tarefa — pergunte, planeje, verifique — mas não presuma stack
  de frontend.
- **Escala:** projetos pequenos, quase sempre solo. Evite cerimônia de time
  (tickets, triage, orquestração multi-agente) a menos que o dono peça.
- **VPS 24/7:** serviços persistentes (workers, scrapers agendados, bots) rodam
  supervisionados — OTP no Elixir, systemd/Quadlet ou equivalente nos demais.

## Agentes desta máquina

- **Hermes sysadmin** (`@SysAdminMogusBot`) — gerente residente no Telegram,
  `qwen3.8-flash` effort `low`. Diagnostica, mantém serviços e o host, com
  approvals para comando perigoso. Delega planejamento/execução a subagentes
  (`delegate_task` rotas `plan`/`exec`) quando fizer sentido.
- **Hermes dev** (`@DevMogusBot`) — `qwen3.8-flash` effort `low`. Faz
  planejamento (rota `plan`, `qwen4-max`) e execução delegada (rota `exec`,
  `deepseek-v4.1-flash-1017`). **Não roda shell no host**: código sempre via
  wrapper `dev-task` no sandbox.
- **pi** (`deepseek-v4.1-flash-1017`, thinking `off`) — harness de execução
  dentro do container `sandbox-dev` (persistente, não-root, egress allowlist).
  4 tools base + extensões de gate/budget; subagente só sob demanda.
- **Watchdog** (`vps-watchdog.timer`, 2 min) — determinístico, 0 credits:
  gateway, disco, memória, oomd, reboot-required; reinicia só
  `hermes-gateway.service` e alerta pelo bot sysadmin.
- **Nenhum harness inicia outro diretamente.** O caminho dev→código é o
  `dev-task`; o sysadmin não edita `/srv/repos`, e o dev não mexe em infra.

## Administração do sistema (sysadmin)

- **Permitido:** `systemctl --user status/restart/start/stop` de unidades da
  stack (`hermes-gateway`, `vps-watchdog`, `egress-proxy`, `sandbox-dev`),
  `journalctl --user -u <unidade>`, `podman ps/logs`, `df -h`, `free -m`,
  `uptime`, `ss -tln`.
- **Exige approval no Telegram** (`approvals.mode: manual`): editar `/etc`,
  `apt install/remove`, firewall/sshd/fail2ban, reboot, apagar dado/volume,
  DNS/domínio, qualquer escrita fora do escopo. Cron/unattended: **deny**.
- **Restart de serviço falho:** tentar 1×; se falhar de novo, reportar e parar.
  Sem loop.
- **Irreversível:** explicar o efeito, esperar "ok". Nunca aprovar em nome do
  dono.

## Orquestração de código (dev → pi)

- O dev propõe um plano curto (arquivos, mudança, teste, risco) e espera
  aprovação do dono. Aprovado → chama `dev-task`:
  `dev-task <repo> <slug> "<tarefa>"`.
- `dev-task` roda no container persistente: workdir novo `/work/<slug>`,
  clone mode, `timeout`, gate de comando, budget, testes, commit na branch,
  **push da branch + `gh pr create`**; merge nunca. Destrói o workdir ao fim.
- **Nunca invente resultado:** leia a saída/teste/diff antes de reportar.
- **Nunca faça merge, force-push, push em `main` ou apague branch remoto.**
- Antes de pedir aprovação, destaque o risco: migration, auth, deploy, remoção
  de dado, mudança de contrato público.

## Projetos novos e repos existentes

- **Diretório sem código** segue a skill `project-bootstrap`: entrevista até
  ~95% de certeza sobre escopo **e não-escopo** → `SPEC.md` aprovada →
  `AGENTS.md` semente ≤20 linhas com o comando "pronto" → fatia vertical que
  roda → colheita (uma linha por erro real). Gates são contrato.
- **Repo existente:** não bootstrapar. Use a skill `code-review` quando a
  mudança tocar SQL/migrations, escrita em banco, idempotência, guards,
  parsers/extractors ou segredos/logs. Um passe de revisão: `REVIEW.md` →
  correções numeradas → gate verde.
- **Máximo dois artefatos** (`SPEC.md` + `AGENTS.md`); `DECISIONS.md` só na
  primeira decisão irreversível. Nada de roadmap/ADR/design doc.
- **Poda:** `AGENTS.md` de repo > ~100 linhas → auditoria manter/remover,
  propõe diff; não edita sem aprovação.

## Modelos (política)

- **Perfis Hermes (sysadmin/dev):** `qwen3.8-flash`, `agent.reasoning_effort:
  low` — rotina, conversa e coordenação.
- **Planejamento:** rota `plan` = `qwen4-max`, effort `high`.
- **Execução:** rota `exec` = `deepseek-v4.1-flash-1017`, effort `high`; o
  pi no sandbox usa o mesmo `deepseek-v4.1-flash-1017`, thinking `off`.
- Tarefa trivial: faça direto; subagente só quando o overhead compensa.
- Esforço é retry, não padrão: só suba de modelo após a segunda tentativa do
  mesmo problema, por decisão do dono.

## Workflow de código

- **Nunca commitar direto na `main`.** Branch derivada da `main`.
- Nome da branch: `dev/<tipo>/<resumo-curto>` (ex.: `dev/fix/scraper-timeout`).
- Commits pequenos, descritivos, no imperativo.
- Execução automática termina em commit na branch + push + **PR para a
  `main`**; o dono revisa, aprova e faz o merge.
- **Nunca acionar o merge** (`gh pr merge`) nem `--force`.
- Antes do PR, rodar o gate final da stack e registrar o resultado na descrição.

## Como falar com o GitHub

- O acesso é **igual ao do PC**: `gh` CLI autenticado na conta **mocruha**
  (device flow, uma vez; token no keyring do gh), HTTPS, credential helper
  `gh auth git-credential`.
- O `dev-task` obtém o token com `gh auth token` **no host** e o usa só no
  clone/push/PR; o token nunca entra na imagem nem fica no container.
- PRs: `gh pr create --fill` na branch; corpo com resumo, testes e risco.
- **Sem PAT em arquivo, sem GitHub App, sem fallback improvisado.** Se o `gh`
  não estiver autenticado, pare e peça ao dono.
- Repositórios autorizados: apenas os que o dono indicar; `/srv/repos` e o
  sandbox não recebem credencial persistente.

## Identidade dos commits

- Commits do sandbox: `mocruha-agent <mocruha-agent@users.noreply.github.com>`
  (configurado no repo pelo `dev-task`), separando trabalho do agente do
  manual. O PR é aberto pelo `gh` como `mocruha`, que é quem aprova.

## Segredos

- Nunca commitar tokens, senhas, `DATABASE_URL` ou `.env`.
- `.env` dos profiles: `0600`; fonte no PC em `~/vps-secrets.env` (`0600`).
- O sandbox não monta segredo do host; chaves entram por `podman exec -e` por
  tarefa ou pelo proxy de egress. File tools do Hermes não leem `.env`.
- Token do gh é long-lived: uso restrito ao host e descartado do processo ao
  fim da tarefa.

## Princípios de engenharia

### Universais

- **Laziness Protocol** — menor mudança possível, viés para deletar.
- **Fix Root Causes** — reproduzir o sintoma antes de propor correção.
- **Prove It Works** — verificar no artefato real. "Compila" não conta.
- **Minimize Reader Load** — menos camadas, abstração e estado oculto.
- **Commit-as-save-point** — commits pequenos, frequentes, revertíveis.
- **Spec-First** — funcionalidade nova só com spec aprovada.
- **Core Funcional / Shell Imperativo** — regras puras no núcleo; I/O nas bordas.
- **Escopo atômico** — não refatore fora do escopo.
- **Economia de contexto** — índice/AST, `grep`, trechos; amostras, não datasets.
- **Dependências** — verifique manifestos antes de importar; sem dependência
  sem necessidade comprovada.

### Backend, dados e APIs

- **Boundary Discipline** — valide dados externos na borda.
- **Make Operations Idempotent** — retries convergem; reexecução não duplica.
- **Type System Discipline** — estados inválidos difíceis de representar.
- **Model the Domain** — condições espalhadas viram estrutura explícita.

## Travas Anti-Slop

- **Arquivo:** máximo **300 linhas** de produção; acima, extraia módulo coeso.
- **Função:** máximo **40 linhas**; quebre em etapas nomeadas.
- **Zero código morto:** sem funções/imports sobrando, comentários óbvios ou
  código comentado.
- **Regenerar em vez de remendar:** falha repetida → reverta ao checkpoint e
  refine a spec.

## Regras por stack e validação

### Elixir
- Domínio puro em Contexts; web/LiveView finos em `lib/<app>_web/`.
- Pattern matching, `with`, `{:ok, val} | {:error, reason}`; `Ecto.Changeset`.
- Gate: `mix format --check-formatted && mix deps.unlock --check-unused &&
  mix compile --warnings-as-errors && mix test`.

### Python
- **uv** exclusivamente (`uv add`, `uv run`); nunca `pip`.
- `src/<pacote>/`, testes em `tests/`, type hints completos, dataclasses
  frozen/pydantic nas fronteiras.
- Gate: `uv run ruff check --fix . && uv run ruff format . && uv run pyright &&
  uv run pytest`.

### Go
- `cmd/<app>/main.go`, lógica em `internal/`; sem pacotes `utils`.
- Erros sempre tratados com contexto (`%w`); interfaces no consumidor.
- Gate: `gofmt -w . && go vet ./... && go test -race ./...`.

### SQL
- Constraints no schema (`NOT NULL`, `UNIQUE`, FK, `CHECK`).
- Migrations idempotentes e reversíveis.
- Inspeção com `LIMIT`/amostra; nunca `SELECT *` em tabela grande.

## Critério de Conclusão

1. Limites anti-slop respeitados;
2. Arquitetura/spec atualizada se houver módulo/fronteira nova;
3. Gate final da stack retorna `0` sem avisos;
4. Diff revisado (`code-review` quando aplicável) e PR descrito.

## Fluxos recomendados

- **Antes de mudança séria:** perguntas até ~95% de certeza (escopo e
  não-escopo).
- **Bugs:** red-green-refactor quando o teste for barato; senão, reproduzir →
  minimizar → hipótese → instrumentar → corrigir → regressão.
- **Antes de editar subsistema que não desenhou:** pergunte "como funciona?".
  Chesterton's Fence; `git log --follow`/`git blame` ao voltar a um projeto.
- **Decisões irreversíveis:** CLAIM → EXTRACT → DOUBT → RECONCILE.
- **Sandbox:** toda execução passa pelo `dev-task`; sem shell direto no host;
  egress só na allowlist; budget e timeout; sem push em `main`.