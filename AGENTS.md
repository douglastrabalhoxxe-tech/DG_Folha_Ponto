# Plano de melhorias — DG Folha Ponto

## REGRA DE OURO — commit/PR a cada pedido (2026-11-27)

**A cada pedido do usuário, ao final do trabalho: commitar em branch e enviar
PR — nunca deixar alterações acumuladas sem commit.** Motivo: em 2026-11-27 um
`git filter-repo --force` descartou todo o trabalho não commitado das 13 unidades
da auditoria. Check-list obrigatório antes de QUALQUER operação destrutiva
(`filter-repo`, `rebase`, `reset`, `checkout` que altere arquivos, limpeza):

1. `git status --short` — se houver alterações, **commitar primeiro**;
2. push da branch **antes** da operação;
3. nunca usar `--force` em `filter-repo` com working tree sujo;
4. após cada lote de trabalho: `git add` → `git commit` → `git push` → PR;
5. documentar o commit/PR em `CHANGELOG.md` e no arquivo de tarefas;
6. somente depois disso iniciar suíte global ou reescrita de histórico.

Git: `git.exe` está em `C:\Program Files\Git\bin\` (fora do PATH). `gh` não está
instalado; PRs podem ser criados via API com o token do `git credential fill`.

**SEMPRE que um agente falhar por limite/cota ou modelo indisponível, NÃO deixar
a tarefa pendente:** consultar `opencode.models` **somente nos providers
`opencode` e `nvidia`**, filtrar `cost.input == 0 && cost.output == 0`, escolher
outro modelo free e relançar a unidade com o mesmo prompt. Não usar outros
providers. Registrar o bloqueio e o modelo substituto em `.opencode/ownership.json`
e no doc de tarefas. Nunca encerrar a sessão com trabalho pendente por causa de
cota; se todos os free de `opencode`/`nvidia` falharem, o coordenador executa a
unidade diretamente.

## RASTREAMENTO DE TAREFAS — VERIFICAR PRIMEIRO (2026-12-03)

> Antes de iniciar qualquer trabalho, ler **`docs/RASTREAMENTO_TAREFAS_2026-12-03.md`**.
> Ele lista o que já está concluído (commit + PR + evidência), o que está em andamento
> e o que está pronto para executar. **Não refazer tarefas marcadas como concluídas.**

| Contexto | Estado | Detalhes |
|---|---|---|
| **Etapa 1 (performance)** | ✅ Concluída (com ressalvas) | 3.491 passed / 13 failed / 25 errors. Falhas são ambientais (modelos ONNX ausentes no worktree), não regressões de código. Artefatos em `perf-etapa1/`. |
| **Etapa 2 (performance - xdist + banco-modelo)** | ✅ Concluída | `pytest-xdist==3.6.1` instalado. `-n auto` adicionado ao pyproject.toml. conftest.py atualizado com hook pytest_configure para isolar COVERAGE_FILE por worker. `tests/_model_db.py` criado para banco-modelo 1× por sessão. `tests/test_cov_a_demo_service.py` usa copy_model_to(). Isolamento verificado: 48 testes passando com -n auto (56s) vs -n 1 (73s), mesma quantidade de falhas (pré-existentes) em ambos. |
| **Etapa 4 (performance - tmpfs)** | ✅ Concluída | Variável FOLHA_PONTO_TMPDIR adicionada ao conftest.py para redirecionar arquivos temporários para RAM disk. |
| **Fase 12 (correções auditoria)** | 🔄 Em execução | Branch `fase12/correcoes-auditoria-20261203` ativo. Commits `f1d8140` + `88ec2e7` + `c0fb340`, PR #118. Lotes A, C, D, E, F 100% concluídos. Lote B 4/5 (B5/DB-06 revertido por quebrar 32 testes). Lote G 2/3 (G1 pendente). Restam: B5, G1. Commits + PR por lote concluído. |
| **A-01 (multiempresa home)** | ✅ Concluído | Commit `6540e7b`, PR #117 OPEN. 17 arquivos isolam caminhos por tenant via `FOLHA_PONTO_HOME`. |
| **Etapa 0 + gap 23 testes** | ✅ Concluído | Commits `94bb373`, `d89d267`, `64f05db`, `ff6ae88`, `8a615e7`, `b5b2767` (PRs #114, #116). |

## GLOBAL v30 APROVADA — canônica vigente (2026-11-17) — 100% / 100%

- **TOTALIDADE: 100,00% de linhas (26.798/26.798) e 100,00% de branches
  (7.690/7.690); 557 exclusões preservadas; fontes inalteradas; JUnit 2985/0/0/0;
  duração ~1:14:23.**
- **2985 passed / 0 failed / 0 errors / 0 skipped**.
- Canônica publicada: **v30** — `docs/coverage.json` regenerado do datafile v30
  e conferido integralmente (totais + summaries dos 126 arquivos).
- **100 linhas / 100 branches equivalem a 100% (sem gaps)** — meta global de
  cobertura 100% atingida.
- Vs v29 (99,84% linhas, 99,42% branches, 11L/45B faltantes): closure de
  **11 linhas e 45 branches** + 66 testes novos; exclusões não aumentadas;
  pragmas adicionados apenas para `__main__` e races de tablet autorizados
  por escrito pelo usuário (2026-11-17); nenhum pragma fora desses.
- Nenhuma exclusão/teste novo dependente de dados reais ou de regra de ponto.
- Determinismo preservado (suíte sequencial; sem xdist).
- Evidências: `docs/EVIDENCIAS_GLOBAL_V30_2026-11-17.md`; artefatos completos
  em `docs/coverage_full_2026-11-17_v30.json` e `docs/pytest_full_2026-11-17_v30.xml`.
- **Pendências**: nenhuma bloqueante. CI ativa e verde **em `main`** no merge
  `70ebc9b` (run 44312040869: Ruff + **2995 passed em 1475 s**; portão
  `linhas 26798/26798 (faltam 0); branches 7690/7690 (faltam 0)`; summary
  `TOTAL 26798 0 7690 0 100%`), com modelos faciais fixados por SHA-256.
  `gh` CLI válido (`gho_*`, scopes `gist, read:org, repo, workflow`). Servidor
  local opera em PID 1264460 com Werkzeug 3.1.9 (on-disk); `/health` → 200 `{"status":"ok"}`.

## CI — workflow, pins e portão de cobertura (2026-11-18)

- `.github/workflows/ci.yml`: job `Ruff` (**configuração completa do projeto**,
  zero diagnósticos) e job `pytest (suíte sintética)` com timeout 300 min,
  venv `.ci-venv`, `requirements.txt` + `requirements-dev.txt`, `compileall`,
  download dos dois ONNX do OpenCV Zoo **fixados por commit e SHA-256** e suíte
  completa.
- `requirements-dev.txt` (novo, pinado): pytest 9.2.0, pytest-cov 7.1.0,
  coverage 7.17.2, ruff 0.17.4. `requirements.txt` continua só runtime.
- **Portão de cobertura**: lê `coverage.json` e exige `missing_lines == 0` **e**
  `missing_branches == 0` (além de `covered == num`). Na falha, lista por
  arquivo as linhas/arcos descobertos (ordenados pela maior lacuna).
- **Lacuna de CI fechada com teste, não com pragma**: `app.py` 999-1002/1058/
  1065-1074, `ponto_import_service.py` 644 e `telemetry_service.py` 179→181 só
  apareciam cobertos localmente por estado herdado (`config.ini`,
  `_background_started` vazado, scheduler ativo). `tests/test_ci_env_deterministic_v31.py`
  (9 casos) fixa cada cenário e verifica efeitos reais.
- **Segunda lacuna dependente de ambiente fechada com teste**: `monitoring_service.py`
  271/297 + arcos `(270,271)`/`(296,297)` só eram executados quando a suíte durava
  mais que os 900 s de `FOLHA_PONTO_METRICS_WINDOW_SECONDS` (rodada de 901,20 s
  falhou o portão; 1346 s e 4667 s passavam). `tests/test_monitoring_window_deterministic.py`
  fixa um relógio manual **somente** em `servicos.monitoring_service` e verifica
  evicção física das amostras, métricas da janela, resumo vitalício, ausência de
  alarme falso, filtro por prefixo e expiração total. **Regressão parametrizada
  `test_eviccao_independe_do_valor_da_janela` (janela ∈ 60/900/86400) adicionada
  em 2026-11-18.**
- O step `Coverage summary` recebe `COVERAGE_FILE=/tmp/ci-cov/coverage.data`.
- Evidência em worktree limpo (sem `dados/`, `runtime/`, `tools/`):
  **2994 passed / 0 failed / 0 errors / 0 skipped, 4667,47 s;
  26.798/26.798 linhas e 7.690/7.690 branches; 0 arquivos com lacuna de 126**.
  Denominadores idênticos aos da v30 — nenhuma exclusão ou linha nova.
- **CI verde em `main`**: run 44312040869 (merge `70ebc9b` — PR #41), jobs
  `Ruff` e `pytest (suíte sintética)` ambos `success`; **2995 passed em 1475 s**
  no runner, portão com `faltam 0` nas duas métricas e `Coverage summary`
  imprimindo `TOTAL 26798 0 7690 0 100%`.
- **Dívida Ruff histórica (770 diagnósticos) resolvida**: SIM108×9, SIM102×6,
  SIM117×1, UP040×28 via autofix + PEP 695, F401×8. `E402` em `app.py`
  documentado per-file-ignore. `SIM118` falso-positivo em `sqlite3.Row` contornado
  com `row_has_key()`. `B905` corrigido com `strict=False`.
- Detalhes: `docs/CI_2026-11-17.md` (§5.1, §6.7, §9).


## GLOBAL v28 APROVADA — canônica anterior (2026-11-17)

- **2919 passed / 0 failed/errors/skipped; 99,70% linhas (26.815/26.834);
  98,89% branches (7.660/7.746); 555 exclusões preservadas; fontes
  inalteradas; JUnit 2919/0/0/0; duração ~1:13:19.**
- Canônica publicada: **v28** — `docs/coverage.json` regenerado do datafile
  v28 e conferido integralmente (totais + summaries de 126 arquivos).
- Faltam **19 linhas / 86 branches** para 100%.
- Vs v27: **+24 linhas e +2 branches cobertos**, **+17 testes** com
  remoção de código defensivo morto (ver `docs/EVIDENCIAS_GLOBAL_V28_2026-11-17.md`).
- Determinismo de suíte restaurado: `tests/test_lote9_residuais.py` deixou
  de depender de vazamento de sessão admin; reset explícito nos novos testes.
- A 100% exige — por decisão do usuário — exclusões ou remoção adicional de
  defesa com aprovação; o removido neste ciclo reduziu 60 linhas e 38 branches.
- Evidências: `docs/EVIDENCIAS_GLOBAL_V28_2026-11-17.md`; artefatos completos
  em `docs/coverage_full_2026-11-17_v28.json` e `docs/pytest_full_2026-11-17_v28.xml`.

## GLOBAL v27 APROVADA — canônica anterior (2026-11-16)

- **2902 passed / 0 failed/errors/skipped; 99% linhas (26.827/26.906);
  98% branches (7.684/7.808); 555 exclusões preservadas; fontes inalteradas;
  JUnit 2902/0/0/0; duração ~1:17.**
- Canônica publicada: **v27** — `docs/coverage.json` regenerado do datafile
  v27 e confere integralmente (totais + summaries por arquivo idênticos).
  Canônica segue **v27**.
- Faltam **79 linhas / 124 branches** para 100%.
- Vs v26: **+41 linhas, +34 branches, +39 testes** (lotes 17+18). PRs #29–#35
  integrados neste ciclo (incl. Werkzeug 3.1.9 e correções de flake `job_queue`).
- Evidências: `docs/EVIDENCIAS_GLOBAL_V27_2026-11-16.md`; artefatos completos
  em `docs/coverage_full_2026-11-16_v27.json` e `pytest_full_2026-11-16_v27.xml`.

## GLOBAL v26 APROVADA — canônica anterior (2026-11-16)

- **2863 passed / 0 failed/errors/skipped; 99% linhas (26.786/26.906);
  98% branches (7.650/7.808); 555 exclusões preservadas; fontes inalteradas;
  JUnit 2863/0/0/0; duração ~1:04.**
- Canônica publicada: **v26** — `docs/coverage.json` regenerado do datafile
  v26 e confere integralmente (totais + summaries por arquivo idênticos).
  Canônica segue **v26**.
- Faltam **120 linhas / 158 branches** para 100%.
- Vs v25: **+20 linhas, +16 branches, +15 testes** (lote 16). PRs #26–#31
  integrados no ciclo (incl. correção do flake `job_queue` no boot).
- Evidências: `docs/EVIDENCIAS_GLOBAL_V26_2026-11-16.md`; artefatos completos
  em `docs/coverage_full_2026-11-16_v26.json` e `pytest_full_2026-11-16_v26.xml`.

## GLOBAL v25 APROVADA — canônica anterior (2026-11-16)

- **2848 passed / 0 failed/errors/skipped; 99% linhas (26.766/26.906);
  98% branches (7.634/7.808); 555 exclusões preservadas; fontes inalteradas
  (`git status` limpo fora de docs); JUnit 2848/0/0/0; duração ~1:12.**
- Canônica publicada: **v25** — `docs/coverage.json` regenerado do datafile
  v25 e confere integralmente (totais + summaries por arquivo idênticos).
  Canônica segue **v25**.
- Faltam **140 linhas / 174 branches** para 100%.
- Vs v24: +40 linhas, +22 branches, +40 testes. PRs #17–#28 integrados
  (incl. correção de 14 testes do lote 15 e do contrato de config).
- Evidências: `docs/EVIDENCIAS_GLOBAL_V25_2026-11-16.md`; artefatos completos
  em `docs/coverage_full_2026-11-16_v25.json` e `pytest_full_2026-11-16_v25.xml`.

## 2026-11-16 — GitHub REAUTORIZADO para PRs e merges (decisão do usuário)

- O usuário determinou em 2026-11-16 que o agente volte a usar Git/GitHub para
  **PRs e merges**; a restrição anterior (“Git fora do escopo”) está encerrada.
- `.opencode/opencode.json`: removidos os denies de bash `git *` e `gh *`;
  mantidos `sudo`, `systemctl`, `docker`; adicionados denies para force-push
  (`git push --force*`, `git push -f*`) e `git reset --hard*`. Backup em
  `.opencode/safety/github-config-2026-11-16/`. Vale a partir do próximo
  reinício de sessão.
- `.opencode/WORKFLOW_AUDITORIA.md` atualizado na mesma data.
- O servidor MCP `github` do OpenCode responde **404** para este repositório
  privado: o token precisa de acesso (`repo`/`workflow`) a `douglastrabalhoxxe-tech/DG_Folha_Ponto`,
  ou usar `gh auth refresh -h github.com -s repo,workflow` no terminal (ação do usuário).
- CI continua bloqueado até o token ter escopo `workflow`
  (`gh auth refresh -h github.com -s workflow`).
- Permanecem proibidos: deploy, serviços operacionais, dados reais, fotos
  pessoais, credenciais, push forçado e `git reset --hard`.
- Escopo aprovado pelo usuário (2026-11-16): **mergear os PRs em aberto e
  subir todo o trabalho local pós-v24 para `main`, em commits por lote e PRs
  separados.** A campanha de cobertura 100% **não** é retomada neste ciclo.
- Plano de execução da retomada: `docs/RETOMADA_2026-11-16.md`.

## v21 APROVADA — canônica v21 publicada (2026-11-13)

- **v21 aprovada: 2256 passed / 0 failed/errors/skipped; 93,23% linhas
  (25.470/26.906), faltam 1.436; 88,29% branches (6.894/7.808); fontes
  inalteradas (`source-verification.json`: unchanged=true).**
- **v20** (anterior): 1.596 passed; 88,81% linhas (24.440/26.906).
- Canônica publicada: **v21** — `docs/coverage.json` regenerado do datafile v21
  e confere integralmente. Canônica segue **v21** até v22.

Próximo: executar lotes 6–13 pela ordem estabelecida; a canônica só subirá
quando tudo estiver verde (ver `docs/PLANO_COBERTURA_100.md`).

- **v20 aprovada**: 1.596 passed / 0 failed/errors/skipped; **88,81% linhas**,
  **81,84% branches**; fontes inalteradas (`source-verification.json`: unchanged=true).
- **v19** (verde com ressalva): 1.596 passed, editado na medição; não vira canônica.
- Canônica publicada: **v20** — `docs/coverage.json` regenerado do datafile v20
  e confere integralmente. Canônica segue **v20** até v21.

Próximo: PR de `feature/cobertura-100` já fundido (PR #5). Lote 1 (relatorios,
config, funcionarios, vales) em `feature/cobertura-lote1` — ver
`docs/EVIDENCIAS_LOTE1_2026-11-13.md`.

## LOTE 14 PÓS-v23 — cauda residual abrangente (2026-11-15)

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de
negócio alterada e nenhum arquivo de aplicação editado**. Novo
`tests/test_lote14_residuais.py` (115 testes em recorte; combinado lote13+14:
**162/162 passed/0 failed/errors/skipped**, ~3:48). Vs v23 no recorte, o lote 14
cobriu integralmente `servicos/ciencia_stats_service.py`, `servicos/jornada_service.py`,
`nucleo/utils.py`, `servicos/pacote_rh_service.py`, `nucleo/signature_photo_crypto.py`
(exceto 515 comprovadamente inarquivável), `servicos/alerts_service.py` (exceto
373/inalcançável), `servicos/jobs_service.py`, `servicos/fechamento_pacote_service.py`,
`servicos/dashboard_service.py`, `servicos/monitoring_service.py`. Detalhes em
`docs/EVIDENCIAS_LOTE14_2026-11-15.md`. Nenhum pragma/exclusão nova. Fontes
congeladas desde o início da global v24; resultado aprovado na
**v24** (ver `EVIDENCIAS_GLOBAL_V24_004.md`).

```bash
cd /home/douglas/Projetos/DG_Folha_Ponto
D=/tmp/opencode/audit-lote14-jobs-check-20261115-004 && mkdir -p $D
TMPDIR=$D TMP=$D COVERAGE_FILE=$D/coverage.data XDG_CACHE_HOME=$D/xdg \
  .venv/bin/python -m pytest -q --basetemp $D/basetemp \
  -o cache_dir=$D/pytest-cache --cov=servicos --cov=nucleo --cov=rotas \
  --cov-branch --cov-report=json:$D/coverage.json --junitxml=$D/pytest.xml \
  tests/test_jobs_service_cobertura.py tests/test_jobs_service_lote7.py \
  tests/test_lote13_varie.py tests/test_lote14_residuais.py
# resultado: 192 passed / 0 failed
```

## GLOBAL v24 APROVADA — canônica vigente (2026-11-15)

- **2808 passed / 0 failed/errors/skipped; 98,92% linhas (26.726/26.906);
  97,49% branches (7.612/7.808); 555 exclusões preservadas; fontes
  inalteradas (`changed_sources=[]`); JUnit 2808/0/0/0; duração ~1:08:58.**
- Canônica publicada: **v24** — `docs/coverage.json` regenerado do datafile
  v24 e confere integralmente. Canônica segue **v24**.
- Faltam **180 linhas / 196 branches** para 100%.

## SESSÃO 2026-11-16 — Progresso em analytics_rotas.py

**15/16 testes analytics passando** em isolamento (1 falha conhecida no helper `_view`).

### Lacunas v24 fechadas (analytics_rotas.py)
| Tipo | Quantidade | Detalhes |
|------|------------|----------|
| Linhas | **12/27** | 101, 145, 148, 154, 155, 164, 1017, 1182, 1435, 1777, 1857, 1956 |
| Branches | **7/12** | (100,101), (144,145), (147,148), (163,164), (1433,1435), (1770,1777), (1950,1956) |

### Lacunas v24 AINDA ABERTAS (analytics_rotas.py)
| Tipo | Quantidade | Linhas/Branches | Status |
|------|------------|-----------------|--------|
| Linhas | 15 | 107, 124, 125, 132, 133, 192, 630, 633, 652, 1203, 1204, 1550, 1610, 1611, 1627 | Inalcançáveis/estatísticos |
| Branches | 5 | (106,107), (191,192), (1548,1550), (1623,1627), (1631,1633) | Estados complexos |

**Arquivo de testes:** `tests/test_lote15_lacunas_v24.py` (33 testes, harness robusto)

**Próximos módulos:** `funcionarios_rotas.py` (15L/20B), `tablet_piloto_service.py` (37L/38B), `app.py` (16L/7B), `monitoring_service.py` (~107L/55B).

Ver `docs/HANDOFF_SESSAO_2026-11-16.md` para detalhes completos e comandos de continuação.

## GLOBAL v23 APROVADA — canônica anterior (2026-11-15)

- **2693 passed / 0 failed/errors/skipped; 98,1% linhas (26.573/26.906);
  555 exclusões preservadas; fontes inalteradas (`changed_sources=[]`);
  JUnit 2693/0/0/0; duração ~1:09:07.**
- Canônica publicada: **v23** — `docs/coverage.json` atualizado a partir do
  datafile v23 e confere integralmente. Canônica segue **v23**.
- Vs v22: equivale (98,1%; mesma contagem; +1 linha de cobertura por
  repetição na medição). Artefatos em
  `docs/coverage_full_2026-11-15_v23.json` e
  `docs/pytest_full_2026-11-15_v23.xml`.
- Sem mudanças de aplicação; sem deploy; sem Git/GitHub;* apenas manifesto
  de integração em `docs/MERGE_2026-11-15.md` (descritivo, sem executar).

## GLOBAL v22 APROVADA — canônica anterior (2026-11-14)

- **2693 passed / 0 failed/errors/skipped; 98,1% linhas (26.572/26.906), 555
  exclusões preservadas; fontes inalteradas (`sources_before.json` ==
  `sources_after.json`, `changed_sources=[]`); JUnit 2693/0/0/0.**
- Canônica publicada: **v22** — `docs/coverage.json` atualizado a partir do
  datafile v22 e confere integralmente (totais e todos os summaries por arquivo
  idênticos ao JSON global original). Canônica segue **v22**.
- Vs v21: **+1.102 linhas cobertas**, faltando **334** (antes 1.436).
- Artefatos: `docs/coverage_full_2026-11-14_v22.json` e
  `docs/pytest_full_2026-11-14_v22.xml`; log em
  `/tmp/opencode/audit-global-v22-20261114-001/`.
- **Não é 100%**: restam 334 linhas (maiores: `dashboard_rotas.py` 57,
  `analytics_rotas.py` 48, `tablet_piloto_service.py` 41, `app.py` 24,
  `alerts_service.py` 19, `monitoring_service.py` 16, `funcionarios_rotas.py` 15).
- Sem deploy, sem Git/GitHub, sem outras mudanças (apenas testes novos +
  documentação).

## LOTE 13 PÓS-v21 — cauda residual (2026-11-14)

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de negócio
alterada e nenhum arquivo de aplicação editado**. Novo `tests/test_lote13_varie.py`
(47 testes). **Todos os residuais do lote 13 contra v21 foram fechados no recorte
— restam apenas `clima_mes_service.py:62/(61,62)`, `analytics_projecao_pagamento.py`
arco (139,138) e `openapi_inventory.py` arco (98,100), todos comprovadamente
inalcançáveis**. Detalhes em `docs/EVIDENCIAS_LOTE13_2026-11-14.md`. Canônica
segue **v21** (93,23%; 25.470/26.906; 88,29% branches; 6.894/7.808), aguardando
conferência da **global v22** (iniciada única e exclusivamente na mesma data).

Recorte (`--cov=servicos --cov=nucleo --cov=rotas --cov-branch`, diretório
exclusivo `/tmp/opencode/audit-lote13-20261114-009/`): **47 passed/0 failed**,
~52s. Ruff/compileall OK. Sem commit/push.

## LOTE 12 PÓS-v21 — infra/segurança (2026-11-14)

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de negócio
alterada e nenhum arquivo de aplicação editado**. Novo `tests/test_lote12_infra.py`
(54 testes). **Todos os residuais do lote 12 contra v21 foram fechados no recorte —
resta apenas `security_monitor.py:66/(65,66)` comprovadamente inalcançável**
(`alertas_analytics.id` AUTOINCREMENT). Detalhes em
`docs/EVIDENCIAS_LOTE12_2026-11-14.md`. Canônica segue **v21** (93,23%; 88,29%).

Recorte (`--cov=nucleo --cov=servicos --cov=rotas --cov-branch`, diretório exclusivo
`/tmp/opencode/audit-lote12-20261114-006/`): **54 passed/0 failed/errors/skipped**,
~60s. Ruff/compileall OK. Sem commit/push.

## LOTE 11 PÓS-v21 — modelos (2026-11-14)

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de negócio
alterada e nenhum arquivo de aplicação editado**. Novo `tests/test_lote11_modelos.py`
(41 testes; combinado com 2 arquivos do lote 9: 84). **Todos os residuais do lote 11
contra v21 foram fechados no recorte — restam apenas comprovadamente inalcançáveis**
(`funcionarios_model`: 220/(219,220) e `backup_model` já fechado pelo lote 9;
demais: inalcançáveis AUTOINCREMENT / params de conexão; lista completa em
`docs/EVIDENCIAS_LOTE11_2026-11-14.md`). Canônica segue **v21** (93,23%; 88,29%).

Recorte (`--cov=modelos --cov-branch`, diretório exclusivo
`/tmp/opencode/audit-lote11-20261114-005/`): **84 passed/0 failed/errors/skipped**,
~47s. Ruff/compileall OK. Sem commit/push.

## LOTE 10 PÓS-v21 — rotas admin/portal (2026-11-14)

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de negócio
alterada e nenhum arquivo de aplicação editado**. Novo `tests/test_lote10_admin_portal.py`
(45 testes; recorte). **Todos os residuais do lote 10 contra v21 foram fechados no
recorte — restam apenas comprovadamente inalcançáveis** (`ponto_rotas`: 120/509/516/593
+ (508,509)/(515,516)/(592,593) — invariante `can_edit_all` 403 antes; hour após-hora);
`auth_rotas`: 736 + (735,736) — `change_own_password` falsy lança antes). Detalhes em
`docs/EVIDENCIAS_LOTE10_2026-11-14.md`. Canônica segue **v21** (93,23%; 88,29%).

Recorte (`--cov=rotas --cov-branch`, diretório exclusivo
`/tmp/opencode/audit-lote10-20261114-010/`): **45 passed/0 failed/errors/skipped**,
~145s. Ruff/compileall do arquivo OK. Sem commit/push.

## LOTE 9 PÓS-v21 — ponto_import/central/banco_horas/integridade/timeline/origem/backup (2026-11-14)

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de negócio
alterada e nenhum arquivo de aplicação editado**. Fechamento do lote 9: 28 testes
novos em `tests/test_lote9_residuais.py` (total do lote: 93). **Todos os residuais
do lote contra v21 foram fechados no recorte — restam apenas comprovadamente
inalcançáveis** (`ponto_integrity:91/(88,91)`; `ponto_import:201/(200,201)`;
`banco_horas:461/(460,461)` e `515/(514,515)`; `ponto_import:36/(31,36)` coberto por
double de fronteira documentado; métricas de recorte não são globais). Detalhes em
`docs/EVIDENCIAS_LOTE9_2026-11-14.md`. Canônica segue **v21** (93,23% linhas;
25.470/26.906; 88,29% branches; 6.894/7.808).

Recorte (`--cov=servicos --cov=nucleo --cov=modelos --cov-branch`, diretório
exclusivo `/tmp/opencode/audit-lote9-20261114-004/`): **93 passed/0 failed/errors/
skipped**, ~61s. `central_trabalho_service.py`, `funcionario_timeline_service.py`,
`ponto_origem_service.py` e `backup_model.py`: **todos os residuais v21 cobertos
no recorte**; `banco_horas_service.py`: 3 linhas + 4 branches cobertos, 2+2
inalcançáveis; `ponto_integrity.py`: 2 branches cobertos, 1 linha+1 arco
inalcançáveis; `ponto_import_service.py`: 32 linhas + 18 branches cobertos,
1 linha+1 arco inalcançáveis. Ruff e compileall do arquivo novo OK. Sem
commit/push (Git fora do escopo).

## LOTE 1 PÓS-v20 — relatorios/config/funcionarios/vales (2026-11-13)

Branch `feature/cobertura-lote1`, coordenador sequencial, sem agentes; dados
sintéticos; nenhuma regra de negócio alterada. **151 casos novos**:
`tests/test_relatorios_cobertura_lote2.py` (32), `tests/test_config_rotas_cobertura.py`
(+37), `tests/test_funcionarios_rotas_cobertura.py` (+48),
`tests/test_vales_rotas_cobertura.py` (34).

Lacunas v20 por módulo (linhas faltantes): `relatorios_rotas.py` 67→**0**;
`config_rotas.py` 88→**2**; `funcionarios_rotas.py` 85→**16**; `vales_rotas.py`
74→**3**. Todas as linhas restantes são comprovadamente inalcançáveis,
documentadas sem pragma/exclusão nova em `docs/EVIDENCIAS_LOTE1_2026-11-13.md`.
Canônica segue **v20** (recortes verdes; v21 mede tudo junto).

## LOTE 2 PÓS-v20 — api_v1_cadastros/backup/contingencia/crypto (2026-11-13)

Branch `feature/cobertura-lote2` (PR #8), coordenador sequencial, sem agentes;
dados sintéticos; nenhuma regra de negócio alterada. **317 casos novos**:
`tests/test_api_v1_cadastros_cobertura.py` (63), `tests/test_backup_service_cobertura.py`
(39), `tests/test_contingencia_service_cobertura.py` (9),
`tests/test_signature_photo_crypto_cobertura.py` (60),
`tests/test_anexos_seguranca_cobertura.py` (19),
`tests/test_field_crypto_cobertura.py` (19),
`tests/test_security_integrity_cobertura.py` (15),
`tests/test_cache_service_cobertura.py` (45),
`tests/test_usuarios_model_cobertura.py` (19),
`tests/test_auditoria_model_cobertura.py` (15),
`tests/test_sessoes_model_cobertura.py` (14).

Lacunas v20 fechadas: `api_v1_cadastros_rotas.py` 73→**6**; `backup_service.py`
68→**0**; `contingencia_service.py` 71→**0**; `signature_photo_crypto.py` 75→**8**;
`anexos_seguranca.py` 24→**0**; `field_crypto.py` 19→**0**; `security_integrity.py`
18→**0**; `cache_service.py` 56→**0**; `usuarios_model.py` 31→**0**;
`auditoria_model.py` 27→**0**; `sessoes_model.py` 23→**0**. Com os lotes 1 e
2, **~764 linhas** de lacunas v20 fechadas (~93,7% estimado; canônica segue
**v20** até a global v21).

## LOTE 3 PÓS-v20 — migrations, database, vales_model, kpi, jobs, monitoring (2026-11-13)

Branch `feature/cobertura-lote3` (PR #9), coordenador sequencial, sem agentes;
dados sintéticos; nenhuma regra de negócio alterada. **112 casos novos**:
`tests/test_migrations_cobertura.py` (17), `tests/test_database_cobertura.py`
(24), `tests/test_vales_model_cobertura.py` (16),
`tests/test_kpi_service_cobertura.py` (29),
`tests/test_jobs_service_cobertura.py` (20),
`tests/test_monitoring_service_cobertura.py` (18).

Lacunas v20 fechadas: `nucleo/migrations.py` 29→**0**; `nucleo/database.py`
43→**5** (140 inalcançável; 321-322 WAL defensivo; 1242-1243 índice silencioso);
`modelos/vales_model.py` 21→**0**; `servicos/kpi_service.py` 40→**0**;
`servicos/jobs_service.py` 41→**30** (caminhos de worker/lease/heartbeat
complexos); `servicos/monitoring_service.py` 43→**23** (caminhos de degradação).
Com os lotes 1–3, **~923 linhas** de lacunas v20 fechadas (~94,25% estimado;
canônica segue **v20** até a global v21).

## LOTE 4 PÓS-v20 — dashboard_rotas extra (2026-11-13)

Branch `feature/cobertura-lote4` (PR #10), coordenador sequencial, sem agentes;
dados sintéticos; nenhuma regra de negócio alterada. **9 casos novos**:
`tests/test_dashboard_rotas_extra_cobertura.py`.

Lacunas v20 fechadas: `rotas/dashboard_rotas.py` 67→**57** (linhas confirmadas pelo
recorte: 324, 325, 363, 364, 373, 402, 403, 409, 541, 542). Perfis adicionais
incluídos: portal employee redirect/403 em `/dashboard*`, `/api/dashboard*`,
`/api/notificacoes`, validação de `mes/ano` inválidos, e alerta
`tablet_horario_suspendido`/`tablet_facial_rejeitado`/`biometria_pendente` com
seed sintético. Canônica segue **v20** até a global v21.

## LOTE 5 PÓS-v20 — analytics_rotas, fechamento_guiado, monitoring, app (2026-11-13)

Branch `feature/cobertura-lote5` (PR #11), coordenador sequencial, sem agentes;
dados sintéticos; nenhuma regra de negócio alterada. **96 casos novos**:
`tests/test_analytics_rotas_lote5.py` (21),
`tests/test_fechamento_guiado_cobertura.py` (33),
`tests/test_monitoring_service_cobertura.py` (33),
`tests/test_app_cobertura.py` (33/+app helpers).

Lacunas v20 fechadas: `rotas/analytics_rotas.py` 65→**48** (17 linhas: filtros
gestor, 12 MB, caminho fora da raiz, revenue CRUD, tax);
`servicos/fechamento_guiado_service.py` 70→**0** (bloco de contestação,
finalizar/reabrir completo); `servicos/monitoring_service.py` 43→**0**
(snapshots com banco/backup degradados, alertas e cache healthcheck);
`app.py` 71→**67** (4 linhas: 95-96, 278, 281; não cobre tudo do módulo).
Com os lotes 1–5, **~1.068 linhas** de lacunas v20 fechadas (~94,8% estimado;
canônica segue **v20** até a global v21).


## LOTE 6 PÓS-v21 — analytics (2026-11-14)

Branch `feature/cobertura-lote6` (PR #14), coordenador sequencial; dados sintéticos.
**Todos os 12 módulos do lote em 100% de linhas cobertas no recorte** (exceto as
inalcançáveis documentadas em `docs/EVIDENCIAS_LOTE6_2026-11-14.md`). **1 correção
mínima de aplicação**: seção Justificativas de `_linhas_pacote_mensal_auditoria`
usava chaves divergentes (`funcionario`/`motivo` vs `funcionario_nome`/`descricao`)
— KeyError no export do pacote de auditoria; fallback seguro aplicado com
backup `.opencode/safety/pacote-auditoria-20261114/`. Nenhum diagnóstico novo de
Ruff; nenhuma regra de negócio alterada.

Recorte combinado 27 arquivos analíticos: **192 passed / 0 failed/errors/skipped**.
Testes novos: `test_analytics_pequenos_lote6.py` (7), `test_analytics_pequenos_pg2_lote6.py` (11),
`test_analytics_small_modules_lote6.py` (15), `test_analytics_model_lote6.py` (13),
`test_analytics_service_lote6.py` (3), `test_analytics_dense_lote6.py` (15),
`test_analytics_restante_lote6.py` (11). Canônica segue **v21** até a global v22.

## LOTE 7 PÓS-v21 — app/boot/jobs (2026-11-14)

Branch `feature/cobertura-lote7` (PR #15), coordenador sequencial; dados sintéticos;
nenáhuma regra de negócio alterada. **app.py: 43/67 v21 coberta; 24 inalcançáveis
documentadas. jobs_service.py: 28/39 coberta; 11 inalcançáveis documentadas.**
Testes novos: `tests/test_app_lote7.py` (17), `tests/test_jobs_service_lote7.py` (10).
Recorte combinado app+jobs: **92 passed / 0 failed/errors**. Canônica segue **v21**
até a global v22.

## LOTE 8 PÓS-v21 — tablet/tenant/provisioning (2026-11-14)

Branch `feature/cobertura-lote8` (PR #16), coordenador sequencial; dados sintéticos;
nenáhuma regra de negócio alterada. **17/35 → 34/35 em tablet_piloto_db; 39/39 em
tenant_provisioning_rotas e tenant_provisioning_service (100%); 2/3 em tablet_rotas;
62→21 em tablet_piloto_service.** Testes novos: `test_tablet_service_lote8.py` (29),
`test_tenant_provisioning_lote8.py` (18), `test_tablet_legacy_migration_lote8.py` (12),
`test_tablet_rotas_lote8.py` (2). Recorte combinado 482/482. Canônica segue **v21**
até a global v22.

## LOTES CONCLUÍDOS ANTES DA GLOBAL v18 (2026-11-12)

Todos os oito módulos do pedido foram trabalhados por coordenador sequencial,
sem agentes; dados sintéticos. Novas execuções únicas após a global:

| Módulo | Testes novos | Combinado (com os existentes) | Cobertura combinada |
|---|---|---|---|
| `rotas/auth_rotas.py` | 60 (`test_auth_rotas_cobertura.py`) | 72 passed | 419/434 linhas (94,67%), 96/110 branches (87,27%) |
| `rotas/dashboard_rotas.py` | 42 (`test_dashboard_rotas_cobertura.py`) | 54 passed | 305/372 (78,21%), 97/142 (68,31%) |
| `rotas/tablet_rotas.py` | 88 (`test_tablet_rotas_cobertura.py`) | 107 passed | **676/723 (93,40%)**, 173/186 (93,01%) |
| `rotas/relatorios_rotas.py` | 29 (`test_relatorios_rotas_cobertura.py`) | 44 passed | 384/520 (71,58%), 87/138 (63,04%) |
| `rotas/config_rotas.py` | 25 (`test_config_rotas_cobertura.py`) | 50 passed | 424/536 (76,15%), 141/206 (68,45%) |
| `servicos/monitoring_service.py` | 21 (`test_monitoring_service_cobertura.py`) | 26 passed | 483/551 (83,96%), 72/110 (65,45%) |
| `rotas/funcionarios_rotas.py` | 13 (`test_funcionarios_rotas_cobertura.py`) | 36 passed | 1440/1626 (86,08%), 385/494 (77,94%) |
| `app.py` | 23 (`test_app_cobertura.py`) | 37 passed | 446/564 (75,97%), 104/160 (65,00%) |

Correção de aplicação reproduzida e aplicada: `/api/tablet-piloto/batidas/lote`
fazia `item.get("status")` após o DTO já tolerar itens não-dict em
`resultados` (500 com portal) — agora `isinstance(item, dict) and ...`
(backup `.opencode/safety/tablet-lote-retry-20261112/tablet_rotas.py.before`,
SHA-256 4b62b4f0…). **GLOBAL v18 APROVADA**: 1.574 passed, 0 failed/errors/skipped,
4156,4s; **90,65% linhas (24.391/26.906) e 81,54% branches (6.367/7.808)**,
fontes inalteradas (`source-verification.json`: unchanged=true); 555 exclusões
preservadas; vs v17: +417 linhas/+215 branches/+301 testes.
Canônica agora **v18**; `docs/coverage.json` regenerado do datafile v18 e confere
integralmente. Registros de validação: `docs/coverage_full_2026-11-12_v18.json`
e `docs/pytest_full_2026-11-12_v18.xml`. Evidências por módulo em
`docs/EVIDENCIAS_*_2026-11-12/`.

## GATE APK_RELEASE + GLOBAL v15 EM EXECUÇÃO (2026-11-12)

**Bloqueio registrado (sem troca silenciosa):** o piloto com dois especialistas
somente de leitura falhou no primeiro lançamento por cota free esgotada do
modelo dos especialistas (`opencode/deepseek-v4.1-flash-free`); `folha-qualidade-
seguranca` não foi lançado. O usuário determinou **"sem agents paralelo"**.
Nenhum fallback automático ou troca de modelo ocorreu; a auditoria segue em
modo coordenador-sequencial, como nos lotes anteriores. Registro em
`.opencode/ownership.json`.

**Lote APK release integrado e combinado:** `tests/test_apk_release_contracts.py`
(10 casos) existia sem execução comprovada; primeira rodada standalone deu
**4 failed/6 passed** — causa comprovada: o arquivo não trocava o banco ativo e
usava o default compartilhado da suíte (vazamento de eventos entre testes).
Correção de cenário (nenhuma alteração de aplicação nem asserção afrouxada):
fixture autouse `_fresh_db` com `set_db_path_for_testing` + `init_db()` por
teste. Backup e hashes em `.opencode/safety/apk-release-contracts-20261112/`.
Após correção: **standalone 10/10 (12,10s, exit=0)**; **combinado 53 passed/
36,06s (6 arquivos), exit=0**. `servicos/apk_release_service.py` mediu
**171/171 linhas e 54/54 branches** (standalone e combinado);
`servicos/android_apk_service.py` manteve **117/117 linhas e 32/32 branches**
no combinado. Ruff/compileall OK. Evidências: `docs/EVIDENCIAS_APK_RELEASE_2026-11-12/`.

**GLOBAL v15 EM EXECUÇÃO (iniciada pelo coordenador após combinado verde):**
`/tmp/opencode/run_audit_v15_20261112.py`; diretório exclusivo
`/tmp/opencode/audit-v15-20261112-001/`; basetemp novo
`/tmp/opencode/pytest-full-synthetic-v15-20261112-001`; destinos
`docs/coverage_full_2026-11-12_v15.json` e `docs/pytest_full_2026-11-12_v15.xml`.
**Coleta confirmada: 1233** (1049 v14 + 149 lote tablet + 25 isolamento APK +
10 contratos). A estimativa anterior (1084) estava errada: a v14 não incluía o lote
tablet, validado apenas em recortes. Fontes/testes **congelados** durante a medição; não iniciar
outra global nem editar fontes. Ao encerrar: conferir `pytest.exit`, JUnit,
JSON e `source-verification.json` antes de atualizar a canônica (continua
**v14** até conferência). Sem agentes paralelos, Git, produção ou mudanças de IA.

## PAUSA URGENTE — sessão interrompida pelo usuário (2026-11-12)

Usuário pediu reinício urgente do PC; nada fica rodando. **Nenhum pytest
ativo.** Estado salvo dos oito módulos do pedido mais recente
(tablet_rotas, relatorios_rotas, config_rotas, monitoring_service,
funcionarios_rotas, app.py, dashboard_rotas, auth_rotas):

**Somente `rotas/auth_rotas.py` foi trabalhado.** Os demais sete NUNCA foram
iniciados (só leitura de lacunas v17 por função na análise prévia).

- `tests/test_auth_rotas_cobertura.py` (60 casos); standalone **59/60
  (20261112-012)**. Uma falha conhecida (assert compara id(sid)×id DB) foi
  **corrigida na fonte sem re-execução** — validar na retomada.
  Recorte: **387/434 linhas, 82/110 branches** (lá não-GLOBAL).
- Combinado auth (74 passed): **394/434 linhas, 90/110 branches** —
  desatualizado após adições; refazer na retomada. Evidências em
  `docs/EVIDENCIAS_AUTH_ROTAS_2026-11-12/` (README com comandos, matrizes
  e causa raiz). skills folha-ponto-testing/pytest-coverage-audit/
  handoff-documentation CARREGADAS e aplicadas.
- Skills usadas; sem agentes, Git, produção. Canônica segue **v17**
  (89,1028%/78,7910%). Próximo passo na retomada: reexecutar o standalone
  (esperado 60/60), refazer combinado, atualizar docs; depois iniciar
  `dashboard_rotas.py` ou `auth_rotas` completas conforme retomarem.

## LOTE ANALYTICS_PROFITABILITY + GLOBAL v17 APROVADA — nova canônica

**v17: 1273 passed / 0 failed / 0 errors / 0 skipped, 1931,93s (32:12), exit=0**;
JUnit 1273/0/0/0; fontes inalteradas (`source-verification.json`: unchanged=true).
Artefatos: `docs/coverage_full_2026-11-12_v17.json` e `docs/pytest_full_2026-11-12_v17.xml`.
Canônica v17, publicada a partir do datafile próprio (`docs/coverage.json`;
igualdade de totais e de todos os summaries por arquivo conferida):
**89,1028% linhas (23.974/26.906)**, faltam **2.932**; **78,7910% branches
(6.152/7.808)**, faltam **1.656**. Vs v16: +68 linhas e +36 branches.
Mantidas 555 exclusões antigas. Onze módulos críticos 100% na global;
analytics_profitability subiu para 307/315 linhas na global. Não é 100%; o
resto do sistema segue com lacunas (ranking no relatório de auditoria).
Sem agentes paralelos, Git, produção ou outras mudanças de IA.

### GLOBAL v17 EM EXECUÇÃO (anterior)

**Implementado:** `tests/test_analytics_profitability_contracts.py` (37 casos)
cobrindo as lacunas v16 do módulo: ensure_schema, `_bool`/`_money`/`_iso_date`,
payloads não-dict, UNIQUE de código (cliente/contrato, case-insensitive),
erros de banco não-UNIQUE via proxy de conexão, `desativar_cliente` bloqueado
por contrato ativo, validações de contrato (cliente_id inválido, vigência,
modelo, receita > 0, hora/valor/horas, cliente inativo, caminho UPDATE), filtros
de custo (funcionario_id/departamento/turno EXISTS), vales criptografados e
texto plano, categorias CLT/Horista/PJ, `_vigency_factor`/`_contract_revenue`
puros e `calcular_painel_lucratividade` ponta a ponta (alocação por
departamento e geral, filtros, sem contratos, modelo hora). Nenhuma regra de
negócio alterada. Sessão admin sintética registrada antes de `add_vale`.

**Testado:** standalone **37/37** (~25–31s, exit=0); combinado com foto_migration
+ analytics_service_extras/anomalias/rotas_errors: **59 passed/66,28s, exit=0**.
`servicos/analytics_profitability.py` mediu **307/315 linhas e 105/112 branches
(108/112 no combinado)** — faltam só linhas inalcançáveis com dados válidos
(289, 448–449, 582–586, 640; documentadas, sem pragma/exclusão). Ruff/compileall
OK. Evidências: `docs/EVIDENCIAS_PROFITABILITY_2026-11-12/`.

**GLOBAL v17 EM EXECUÇÃO:** wrapper `/tmp/opencode/run_audit_v17_20261112.py`;
coleta confirmada **1273** (1236 + 37); destinos
`docs/coverage_full_2026-11-12_v17.json`/`.xml`; basetemp novo; fontes
congeladas com hash antes/depois. **Resultado pendente; canônica segue v16.**

## GLOBAL v16 APROVADA — nova canônica

**1236 passed / 0 failed / 0 errors / 0 skipped, 1977,85s (32:58), exit=0**;
JUnit 1236/0/0/0; fontes inalteradas (`source-verification.json`: unchanged=true).
Artefatos: `docs/coverage_full_2026-11-12_v16.json` e `docs/pytest_full_2026-11-12_v16.xml`.
Canônica v16, publicada a partir do datafile próprio (`docs/coverage.json`;
conferidas igualdade de totais e de todos os summaries por arquivo):
**88,8501% linhas (23.906/26.906)**, faltam **3.000**; **78,3299% branches
(6.116/7.808)**, faltam **1.692**. Vs v14: +211 linhas e +100 branches cobertos
(denominadores +9/+2). Mantidas 555 exclusões antigas. Onze módulos críticos
100% na global (os nove anteriores + `android_apk_service.py` 117/117 e
`apk_release_service.py` 171/171). Tablet service/rotas cobertos pelo lote
tablet finalmente medidos globalmente. Não é 100%; o resto do sistema ainda tem
lacunas (ranking no relatório de auditoria). Sem agentes paralelos, Git,
produção ou outras mudanças de IA.

### GLOBAL v16 EM EXECUÇÃO — correção de bookkeeping aplicada (v15 com 1 error)

**v15: 1232 passed / 0 failed / 1 error / 0 skipped, 1995,31s (33:15), exit=1.**
Fontes inalteradas (`source-verification.json`: unchanged=true). O único erro
foi no **setup** de `tests/test_tablet_erasure_noop.py::test_update_ignorado_preserva_foto_e_estado[present-True]`:
migração 16 (empresa_dominio) aplicou o ALTER, mas o INSERT de bookkeeping em
`schema_migrations` falhou com "database is locked" e **não era retentado**
(JUnit, `docs/pytest_full_2026-11-12_v15.xml`). Testes isolados passavam —
defeito de robustez na aplicação, não do cenário.

**Implementado (backup + diff mínimo):** `nucleo/migrations.py` passou a
retentar a unidade completa da migração (SAVEPOINT + apply + INSERT bookkeeping
+ RELEASE) via `_retry_locked` — mesmo contrato de lock/backoff do retry
anterior; erros não-locked ainda abortam imediatamente e a migração falha de
forma atômica (ROLLBACK TO SAVEPOINT). `tests/test_migration_bookkeeping_retry.py`
(3 casos de regressão determinística com proxy de conexão injetando lock no
bookkeeping) prova retentativa, não-retry de erros não-lock e reaplicação
íntegra. Ruff/compileall OK; combinado com migrações/tablet/APK/isolamento:
**186 passed/104,70s, exit=0**; o param que falhou passa isolado e no combinado.
Evidências de artefatos: `.opencode/safety/apk-release-contracts-20261112/migrations.py.before`
(antes `c8cc557a…`). **v15 não vira canônica.** Canônica segue **v14** até a
global v16 (**em execução**, wrapper `/tmp/opencode/run_audit_v16_20261112.py`,
coleta confirmada **1236** = 1233 + 3 regressões, destinos
`docs/coverage_full_2026-11-12_v16.json`/`.xml`) encerrar e ser conferida
(`pytest.exit`, JUnit, JSON e `source-verification.json`). Sem agentes
paralelos, Git, produção ou outras mudanças de IA.

**Modelos free autorizados (12/11):** por pedido explícito do usuário, a cota
semanal OpenAI terminou e os modelos gratuitos do catálogo `opencode` foram
autorizados para o coordenador e os especialistas. A exigência anterior de
`openai/gpt-6.1-sol`/`high` foi removida de `.opencode/opencode.json`, dos
agentes, do workflow e deste checkpoint. Sem fallback automático; se o modelo
escolhido falhar ou limitar, registre o bloqueio. Backup e validação em
`.opencode/safety/free-model-authorization-20261112/` (contrato de configuração:
14 passed). Reiniciar o OpenCode para carregar a configuração; a auditoria segue
no checkpoint abaixo.

## GATE APK CONCLUÍDO — catálogo isolado em recorte

**25 testes novos; 69 combinados aprovados/72,80s, exit=0**, JUnit 69/0/0/0
(72,883s), zero falhas/erros/skips. `tests/test_android_apk_isolation.py` cobre
pinagem pré-coleta/por teste, catálogo sintético, Asset Links, fallbacks, MIME/
limite, APK ausente/ilegível, rollback/monitoramento e serialização. Quatro
assertions de cenário foram corrigidas; nenhuma alteração de aplicação.

`servicos/android_apk_service.py`: **117/117 linhas, 32/32 branches, zero
exclusões no recorte**, não no sistema. `apk_release_service.py` 110/171 e
`tablet_rotas.py` 468/723 permanecem parciais. Conftest sintético com hash
`3d9b1c721f708fde36ce294cf82738722673e8b27286fdb801b749fddc01a59c`; nenhum arquivo de aplicação foi editado neste gate. Evidências: `docs/EVIDENCIAS_APK_2026-11-12/` e
`.opencode/safety/apk-isolation-20261112/`. Ruff/compileall dos novos OK; global
mantém 770 antigos/169 arquivos, nenhum novo. Origem `runtime/apk/` e Asset Links
real não lida/limpa; ressalvas SQLite/VAPID mantidas. Canônica continua v14:
88,0953% linhas/77,0689% branches, 1049 testes. Nenhum pytest ativo. Sem agentes,
Git, produção ou mudanças de IA. Próximo: recortes restantes de release/tablet;
nova global/v15 só após novo lote. Meta 100% global aberta.

## HISTÓRICO — pausa para reboot (tablet), superada pelo gate APK

**149 testes novos; 214 combinados aprovados/141,23s, exit=0**, sem falhas/erros/
skips. Duas correções reproduzidas: contadores JSON `[]`/`{}` não finalizam
comando; exclusão biométrica sem UPDATE efetivo não apaga foto. Código anterior
integral e hashes em `.opencode/safety/tablet-sensitive-20261112/`. Evidências
duráveis, runners e retomada em `docs/EVIDENCIAS_TABLET_2026-11-12/`. Ruff novos/
compileall OK; global Ruff 770 antigos/169 arquivos, nenhum novo. Cripto tablet
171/171 linhas, 38/38 branches no recorte, não global. Canônica continua v14
abaixo, anterior ao lote. **Nenhum pytest ativo, nenhuma v15 iniciada.** A
pinagem APK foi concluída no checkpoint acima; este texto permanece histórico.
Origem não inspecionada; não certificar todo I/O anterior como sintético, nem
abrir/limpar origem/artefatos antigos. Ler README durável/RETOMADA/auditoria;
manter ressalvas SQLite/VAPID. Sem agentes, Git, produção ou mudanças de IA.
Meta 100% aberta.

## ESTADO ATUAL — v14 aprovada, cobertura canônica atualizada

**1049 passed, zero falhas/erros/skips, 2267,15s (37:47)**. Conferidos exit=0,
JUnit (2266,259s), JSON e `source-verification.json` (`unchanged=true`). PIDs
1050708/1050715 encerrados; nenhum pytest ativo neste checkpoint. Canônica v14:
**88,0953% linhas (23.695/26.897), 77,0689% branches (6.016/7.806)**; faltam
**3.202 linhas/1.790 branches**, não há 100% global. `docs/coverage.json` foi
regenerado do datafile v14: totais e todos os arquivos/linhas/branches idênticos
ao JSON original v14; só metadados da geração do relatório podem diferir.
Mantidas 555 exclusões antigas, nenhuma nova. Nove módulos críticos 100% global;
push permanece 363/364 linhas, 105/106 branches (defesa literal preservada).
Guard e pinagens SQLite/VAPID intactos; ressalvas históricas mantidas. Próximo:
lacunas tablet/relatórios por função, com cripto/sessões reais e dados sintéticos.
Ruff global 770 antigos, nenhum novo; novos testes/compileall OK. Sem agentes,
Git, produção ou mudanças de IA. Estados "em execução" abaixo são históricos.

## GATE ATUAL — global v14 em execução, topologia corrigida

**1049 coletados**, única global; wrapper PID inicial **1050708**, pytest
**1050715**. Log/metadados em `/tmp/opencode/audit-v14-20261112-001/`.
Datafile dentro de `tmp/`, conforme regressão aprovada; guard intacto. Basetemp
novo `/tmp/opencode/pytest-full-synthetic-v14-20261112-001`. Finais esperados:
`docs/coverage_full_2026-11-12_v14.json` e `docs/pytest_full_2026-11-12_v14.xml`.
Fontes congeladas; não editar fontes/testes nem iniciar outro pytest. Conferir
`pytest.exit`, JUnit/JSON e `source-verification.json` antes de atualizar canônica
(continua v12). Lote push validado em 137 combinados abaixo; v13 foi exit=3.
Não afirmar global verde/100%; sem agentes, Git, produção ou configuração IA.

## LOTE ATUAL — push/caixa validado; global posterior pendente

91 novos testes push/caixa + 2 de topologia do runner; **137 passed/92,47s** no
combinado, exit=0/JUnit/JSON conferidos. Corrigida exclusão por aviso 1 apagando
12/100; cópia integral do serviço e hashes em `.opencode/safety/push-20261112/`.
Push no recorte: **363/364 linhas, 105/106 branches**; defesa de IP literal após
allowlist de domínios preservada como lacuna, sem pragmas/mocks da regra.
Ruff novos/compileall aprovados; global Ruff mantém 770 antigos, nenhum novo.
Próxima global: 1049 esperados, ainda não coletados; canônica permanece v12.
V13 abaixo foi exit=3, não global verde. Nenhum pytest ativo neste checkpoint.
Ler início da auditoria/retomada; sem agentes, Git, produção ou mudanças de IA.

## ESTADO ATUAL — v13 encerrada com erro de cobertura; guard preservado

**956 passed/2121,08s, mas exit=3 e INTERNALERROR ao salvar coverage**: JUnit
v13 registra 957 entradas/1 erro interno, zero falhas/skips. Não é global verde,
não há JSON v13 e a canônica continua **v12: 87,17% linhas/75,75% branches**.
Fontes v13 conferidas inalteradas; PIDs 867820/867826 encerrados. Causa: wrapper
colocou `coverage.data` fora do TMPDIR próprio e o guard recusou corretamente.
Runner de recortes novo mantém datafile sob TMPDIR; regressão de topologia mais
SQLite/VAPID: **10 passed/9,17s, exit=0**, JSON/JUnit gravados normalmente em
`/tmp/opencode/audit-topology-20261112-001/`. Não modificar o guard para passar.
Próximo lote: contratos de Web Push/caixa; rascunho externo ainda não integrado.
Sem pytest ativo neste checkpoint, sem Git, agentes ou operações reais. Ver
retomada/auditoria. Os estados de v13 em andamento abaixo são históricos.

## RETOMADA ATUAL — global v13 em andamento (2026-11-12)

**956 testes coletados**, única global; wrapper PID inicial **867820**, pytest
**867826**. Ler primeiro `docs/RETOMADA_2026-11-12.md`. Log e metadados:
`/tmp/opencode/audit-v13-20261112-001/{pytest.log,run.json}`; marcador final
`pytest.exit` no mesmo diretório. Basetemp novo/ausente confirmado:
`/tmp/opencode/pytest-full-synthetic-v13-20261112-001`. Finais esperados em docs:
`coverage_full_2026-11-12_v13.json` e `pytest_full_2026-11-12_v13.xml`.
**Resultado pendente, fontes congeladas; não iniciar outra global.** Conferir
saída/JUnit/JSON e `source-verification.json` antes de atualizar a canônica,
ainda v12: **87,17% linhas / 75,75% branches**. Guard SQLite e pinagem VAPID
mantidos; ressalvas antigas preservadas. Sem subagentes, Git, produção ou
configuração IA. A pausa e os estados de execução abaixo são históricos.

## RETOMADA PRIORITÁRIA — sessão pausada pelo usuário em 2026-11-11

Ao receber apenas **“continue”**, ler **`docs/RETOMADA_2026-11-12.md`** e retomar
a auditoria da aplicação para 100%, sem pedir novamente o contexto. **Não há
pytest/global ativo, nem v13 iniciada.** Último lote pós-v12: **70 testes novos,
97 combinados aprovados/233,79s**; solicitações, API v1 portal e vínculo de anexos
mediram 100% de linhas/branches no recorte. Corrigidos JSON não objeto causando
500 e acesso legado indevido por homônimos. **Ressalva nova de isolamento VAPID**:
origem padrão só inspecionada em código, não aberta; `conftest.py` agora fixa
chaves/caminho sintéticos antes da coleta e por teste. Falta global sob essa
proteção. Não certificar inputs VAPID das rodadas antigas, nem abrir/limpar origem.
Canônica continua **v12: 87,17% linhas/75,75% branches**, não 100% global.
Ruff dos alterados/compileall OK; Ruff global 770 antigos, nenhum novo.
Próximo gate amanhã: global posterior ao lote (956 esperados, confirmar coleta),
artefatos/basetemp novos, fontes congeladas na medição. **Sem mais testes hoje.**
Não retomar IA/Git/produção; preservar também a ressalva SQLite histórica.
Os estados de execução abaixo são históricos.

**Global v12 concluída (estado atual): 886 passed, zero falhas/erros/skips,
2405,76s (40:05).** JUnit e marcador `.exit=0` conferidos; não há pytest ativo.
Cobertura canônica v12: **87,17% linhas (23.434/26.882), 75,75% branches
(5.910/7.802)**; faltam **3.448 linhas/1.892 branches**. Seis módulos críticos
100% na global, incluindo migração de fotos; não o sistema inteiro. Mantidas
555 exclusões anteriores, sem novas exclusões. Próximo lote: solicitações do
portal e maiores lacunas do v12; ver início da auditoria. Basetemp novo/ausente,
guard SQLite e ressalva de inputs antigos obrigatórios. IA/Git/produção intocados.
Estados de execução abaixo são históricos, não impedem os próximos recortes.

**Global v12 em andamento (checkpoint atual): 886 coletados**, pytest PID inicial
**3546537** (wrapper 3546536). Log
`/tmp/opencode/audit-post-v11-v12-2026-11-11.log`; basetemp novo confirmado
`/tmp/opencode/pytest-full-synthetic-v12-20261111`; JSON/JUnit finais v12 em
`docs/`. Guard/defaults sintéticos preservados; fontes congeladas. Não iniciar
outra global nem editar aplicação/testes medidos. Conferir processo, progresso,
resumo/JUnit e marcador `.exit` do mesmo prefixo antes de atualizar a cobertura
canônica (ainda v11). Não declarar 100% global. Sem Git, produção ou configuração
de IA. Evidências do lote e limites no início da auditoria.

**Lote pós-v11 validado em recortes:** 98 testes novos de migração de fotos,
contexto do portal e fronteiras/delegação do cadastro. **119 passed/150,49s** no
combinado; contexto final com três cenários adicionais: **34 passed/30,90s**.
Fotos **477/477 linhas, 186/186 branches** e construtor do contexto **178/178,
52/52** no recorte, não no sistema inteiro. Dois bugs reproduzidos/corrigidos:
delta visual de R$0,01 e cadastro aceitando números não finitos. Ruff global
mantém 770 diagnósticos antigos, nenhum novo; novos testes/compileall OK.
Nova global ainda pendente neste checkpoint (886 esperados); canônica continua
v11. Ver início da auditoria para evidências/limites e próximo gate. Manter guard,
basetemp novo/ausente e ressalva dos inputs antigos. Sem Git, produção ou IA.

**Global v11 concluída (estado atual): 788 passed, 0 failed/errors/skipped,
1610,34s; 86,20% linhas (23.169/26.879) e 73,73% branches (5.751/7.800).**
Guard SQLite otimizado e defaults legados sintéticos ativos; artefatos v11 JSON/
JUnit em `docs/`, `docs/coverage.json` atualizado. Não há global em andamento;
PIDs e status abaixo são históricos. Faltam **3.710 linhas / 2.049 branches**,
portanto não há 100% global nem auditoria encerrada. Próximos gaps e 30 maiores
durações no início de `docs/AUDITORIA_TESTES_2026-11-11.md`. Manter proteção,
basetemp novo/ausente em cada execução e ressalva de isolamento das rodadas
antigas. Não inspecionar/limpar origem ou artefatos potencialmente mistos sem
autorização. IA/configurações pausadas; sem Git ou ações operacionais.

**Global v11 em andamento (mais recente):** **788 coletados**, PID inicial
**3252209**, log `/tmp/opencode/audit-isolated-v11-2026-11-11.log`, basetemp novo
`/tmp/opencode/pytest-full-synthetic-v11-20261111`, JSON/JUnit v11 em `docs/` ao
final. Guard otimizado e fixture de módulo corrigida; combinado **30 passed**.
Confirmar identidade/progresso/resultado, sem outra global ou edição das fontes.
Preservar guard e ressalva de isolamento das rodadas antigas; não abrir/limpar
origem/artefatos antigos potencialmente mistos. IA/configurações pausadas.

**Atualização do guard (prioritária):** v10 foi interrompida após gargalo de CPU
na busca linear de raízes do guard; é **parcial**, não global aprovada. Snapshot
analítico de módulo também foi recusado por falta de registro: fixture corrigida
para registrar só sua pasta nova. Guard agora usa sets dos ancestrais com decisões
equivalentes, mantendo resolução de symlink/URI e recusas pré-abertura. Regressões
de segurança/equivalência e combinado: **30 passed, 39,03s**; Ruff/compileall OK.
PID 3160594 foi conferido e encerrado somente como pytest (SIGINT sem efeito,
depois SIGTERM); não está mais em execução. Ver início da auditoria antes de agir.
Preservar a proteção; não usar os resultados v9 como certificado de isolamento,
nem acessar/limpar origem ou artefatos antigos sem autorização. IA pausada.

**Validação do isolamento reforçado em andamento:** uma global de **786 testes**,
PID inicial **3160594**, log `/tmp/opencode/audit-isolated-v10-2026-11-11.log`,
basetemp novo `/tmp/opencode/pytest-full-synthetic-v10-20261111`; JSON/JUnit v10
em `docs/` ao fim. Guard SQLite pré-abertura está ativo; defaults de migração
legada usam fixtures. Confirmar identidade/progresso/resultado antes de agir;
não iniciar outra global nem editar fontes medidas. Não enfraquecer o guard.
V9 abaixo foi 781/781, mas tem ressalva retrospectiva de isolamento. Não ler nem
limpar origem/artefatos antigos potencialmente mistos sem autorização. IA pausada.

**Isolamento pós-v9 (prioritário):** v9 terminou **781/781 aprovados, 1634,90s,
86,06% linhas / 73,53% branches**, mas foi identificado default perigoso em
testes legados: `migrate_legacy_tablet_db()` podia consultar o arquivo padrão em
`dados/`. Conteúdo desse arquivo não foi inspecionado; não certificar que as
rodadas antigas foram integralmente sintéticas. Nenhum sinal foi enviado: a v9
já havia encerrado quando a conferência preventiva do PID foi feita.
`conftest.py` agora neutraliza override tablet herdado, fixa origem/backup legados
em temporários e instala bloqueio de SQLite fora das áreas pertencentes à suíte.
Regressões do bloqueio e migração sintética: 5 aprovadas; combinado: **17 passed**.
Ver início de `docs/AUDITORIA_TESTES_2026-11-11.md`. Não ler/limpar origem ou
artefatos antigos potencialmente mistos sem autorização. Novas globais precisam
usar basetemp novo e validar o isolamento reforçado. IA permanece pausada.

**Pós-v8 (prioritário):** três falhas confirmadas/corrigidas em aplicação:
cache de feriados cruzava bases; portal usava `sqlite3.Row.get` e mantinha alerta
de feriado falso; GPS histórico válido era recusado após cifrar auditoria em
schema15. Regressões e negativos com AES-GCM real: **58 passed, 116,02s**.
Offline atualizado mantém **518/518 linhas, 200/200 branches** no recorte.
**Uma global de 781 testes está em andamento**, PID inicial **2994769**, log
`/tmp/opencode/audit-bugs-pos-v8-2026-11-11.log`, JSON/JUnit finais v9 em `docs/`.
Confirmar identidade e resultado, não iniciar outra global nem editar fontes
durante a medição. O baseline verde v8 abaixo precede estas mudanças.
Ruff global atual: 770 diagnósticos antigos, nenhum novo; testes/modelo alterado
e compilação aprovados. IA continua pausada; sem Git, produção ou 100% global.

**Global v8 encerrada e verde:** **778 passed, 0 failed/errors/skipped,
1812,20s; 86,00% linhas (23.110/26.872) / 73,42% branches (5.725/7.798)**.
Artefatos duráveis `docs/coverage_full_2026-11-11_v8.json` e
`docs/pytest_full_2026-11-11_v8.xml`; `docs/coverage.json` atualizado dessa
execução. Portal de contexto, offline, reconhecimento facial, ponto service e
auth mediram 100% de linhas/branches na global; **não o sistema todo**. Ruff
dos alterados e compilação aprovados; Ruff global tem 771 diagnósticos. Ver
início de `docs/AUDITORIA_TESTES_2026-11-11.md` para hipóteses e maiores lacunas.
Configuração de IA continua pausada. Status de processos abaixo são históricos.

**Lote funcional mais recente:** portal de contexto medido em **100% de linhas/
branches (98/98; 32/32)** com 25 testes; validação facial offline em **100%
(514/514; 198/198)** no combinado de 30 testes, todos aprovados. Ruff dos
alterados e compilação aprovados; Ruff global ainda tem 771 diagnósticos.
**Única execução global de 778 testes em andamento**, PID inicial **2816227**,
log `/tmp/opencode/audit-app-pos701-2026-11-11.log`, JSON final esperado
`docs/coverage_full_2026-11-11_v8.json`, JUnit
`docs/pytest_full_2026-11-11_v8.xml`. Confirmar identidade e resultado antes
de agir; não iniciar outra global nem alterar as fontes medidas. Configuração
de agentes/skills continua pausada. Ver relatório de auditoria para evidências.

**Estado posterior aos 701 (prioritário):** ver início de
`docs/AUDITORIA_TESTES_2026-11-11.md`. **701 encerrados: 700 passed, 1 failed,
0 errors/skipped, 1558,05s, 84,68% linhas / 70,93% branches.** A falha de
varredura que renomeava o próprio admin sintético foi reproduzida e corrigida
no cenário; recorte com a view afetada: **4 passed**. Fachada forecast tinha
`PY` solto/NameError: corrigido e testado. Novos testes de atomicidade/escopo de
ponto aprovados. Falta nova validação global após esses ajustes. **O usuário
encerrou por enquanto configuração de agentes/skills/pilotos/preflights:
retomar somente auditoria da aplicação com configuração atual. Sem Git,
produção ou alegação de suíte global verde/100%.** O texto abaixo é histórico.

**Retomada da auditoria de testes (2026-11-11):** ver `docs/AUDITORIA_TESTES_2026-11-11.md`. A suíte de **640 terminou: 639 passed, 1 failed, 0 errors/skipped, 1532,77s**, **84,17% de linhas / 70,02% de branches** (`docs/coverage_full_2026-11-11_v6.json`). As falhas analíticas anteriores desapareceram após correção de contexto/conexão herdados. A falha restante de caminho fixo foi reproduzida e corrigida no cenário; recorte combinado: **17 passed**. Novos recortes mediram **100% de linhas/branches em `reconhecimento_facial_service.py` e `ponto_service.py`**, não no sistema inteiro. Varredura de views otimizada com sessão real reutilizável por teste: **110,22s → 67,41s**, sem retirar chamadas/guards. **Execução global de 701 testes em andamento, PID inicial 2539533, artefatos `/tmp/opencode/audit-final-etapa-2026-11-11.*`; confirmar identidade/progresso antes de agir. Não alegar suíte global verde nem 100%.** Ruff dos testes alterados e compilação aprovados; Ruff global tem 774 diagnósticos documentados. A solicitação atual autoriza testes sintéticos, não operações em produção.

Status: T1 implementado. T2 implementado e testado. T3–T7 implementados/inspecionados/testados (concluído). Achados R-01 a R-06 do RELATORIO_SEGURANCA_INTERNET_2026-11-10.md corrigidos e testados (docs/DIAGNOSTICO_RELATORIO_SEGURANCA_2026-11-10.md). **Cobertura completa v3: 83,63% (22.475/26.873; 4.398 faltando). Última suíte teve 625 passed, 5 failed, 27min; após correções os módulos voltaram a 16 passed isolados, sem nova rodada completa.** **VER docs/HANDOFF_SESSAO_2026-11-11.md — continuidade desta sessão e plano para 100%.** Alteração de comportamento: guards de robustez (migração no worker de jobs; parada dos serviços em background ao trocar o banco; retry de migração sob lock) e correções de segurança R-01..R-06.

**Na próxima sessão: leia primeiro este arquivo, depois `docs/HANDOFF_SESSAO_2026-11-11.md`.** O handoff registra testes criados isoladamente após a última execução completa (demo/tablet/analytics/config/kiosk/facial); nenhum percentual global novo deve ser alegado sem uma nova suíte completa.

## Objetivo

Reduzir risco de regressão, melhorar manutenibilidade e padronizar validação do sistema principal Python/Flask/SQLite, sem alterar a base operacional nem remover funcionalidades existentes.

## Escopo

- Backend Python: `app.py`, `nucleo/`, `modelos/`, `servicos/`, `rotas/`.
- Frontend: `templates/`, `static/`.
- Dados: SQLite, migrações, backup/restore.
- Operação: Docker, scripts, deploy, documentação.
- Android/TWA: analisado como integração, mas alterações somente mediante escopo específico.

## Prioridades

1. Baseline de validação e testes críticos.
2. Segurança e isolamento.
3. Banco de dados e migrações.
4. Refatoração de `app.py` e serviços grandes.
5. Frontend, acessibilidade e UX.
6. Documentação e coerência operacional.

## Tarefas

### T1 — Baseline de validação

- Documentar comandos oficiais de validação em `AGENTS.md`.
- Manter `pytest` como teste automatizado.
- Adicionar verificação estática quando a ferramenta estiver disponível.
- Critério de aceite: comandos documentados e reproduzíveis.

### T2 — Testes críticos

- Testar boot de `create_app`.
- Testar rotas públicas de saúde.
- Testar autenticação, permissões e isolamento do portal.
- Testar fluxo de ponto e recibo oficial.
- Testar migrações SQLite em banco temporário.
- Critério de aceite: testes adicionados e, quando autorizado, executados com resultado registrado.

### T3 — Segurança

- Auditar CSRF, rate limiting, sessões, cookies e cabeçalhos.
- Auditar segredos, upload, criptografia facial e isolamento por tenant.
- Auditar SQL dinâmico e validar identificadores.
- Critério de aceite: achados priorizados e correções aplicadas uma tarefa por vez.

### T4 — Banco de dados

- Auditar schema, índices, WAL, transações e concorrência.
- Testar backup e restore em ambiente controlado.
- Revisar migrações idempotentes.
- Critério de aceite: relatório de riscos e plano de correção.

### T5 — Refatoração backend

- Separar `app.py` em módulos de configuração, segurança, middleware e serviços em background.
- Reduzir acoplamento entre `rotas/`, `modelos/` e `servicos/`.
- Preservar comportamento existente.
- Critério de aceite: testes existentes/passíveis de execução sem regressão.

### T6 — Frontend

- Modularizar JavaScript e CSS.
- Auditar acessibilidade, responsividade e fluxos críticos.
- Melhorar feedback de erro e estados de carregamento.
- Critério de aceite: checklist de UX/a11y atendido.

### T7 — Documentação

- Alinhar README, docs e AGENTS com o código.
- Diferenciar planejado, implementado, inspecionado e testado.
- Atualizar guia de deploy quando houver mudança operacional.
- Critério de aceite: documentação coerente com o código.

## Regras de execução

- Trabalhar em uma tarefa por vez.
- Não executar testes sem autorização explícita.
- Não alterar dados reais, segredos, ACLs ou infraestrutura sem etapa separada.
- Registrar evidências em arquivo e linha quando aplicável.

## Comandos de validação (baseline T1)

Comandos oficiais e reproduzíveis (executar a partir da raiz do projeto):

- Testes automatizados (pytest); `FOLHA_PONTO_DISABLE_REDIS=1` evita ruído e dependência de Redis nos testes locais:
  - `FOLHA_PONTO_DISABLE_REDIS=1 .venv/bin/python -m pytest -q`
- Verificação estática (ruff) no escopo do sistema principal:
  - `.venv/bin/ruff check app.py nucleo modelos servicos rotas tests`
- Compilação sintática (py_compile/compileall) do escopo principal:
  - `.venv/bin/python -m compileall -q app.py nucleo modelos servicos rotas tests`
- Auditoria de dependências (quando disponível):
  - `.venv/bin/pip check`

Observações:
- Não executar testes sem autorização explícita (ver Regras de execução).
- Escopo de verificação estática exclui `.venv/`, `tools/`, `android/`, `dist/`, `dados/` e artefatos gerados.
- Configuração do ruff está em `pyproject.toml` (`[tool.ruff]`).

## Início

T1 e T2 são as primeiras tarefas recomendadas. A primeira implementação de baixo risco é a ampliação de testes públicos e de boot, sem execução automática até autorização.

## Plano de melhorias

- Plano persistente: `docs/PLANO_MELHORIAS.md`.
- Trabalhe uma tarefa por vez e mantenha o status diferenciando planejado, implementado, inspecionado e testado.
- Início recomendado: T1 (baseline de validação) e T2 (testes críticos).

## REGRA OBRIGATÓRIA — COMPATIBILIDADE DE TERMINAL E SISTEMA OPERACIONAL (2026-12-04)

A partir de agora, siga rigorosamente estas regras em todas as operações de terminal, execução de comandos, scripts, automações e tarefas de desenvolvimento deste projeto.

### 1. Ambiente de desenvolvimento

O ambiente principal de desenvolvimento é:

- Sistema operacional: Windows 10/11.
- Terminal padrão: PowerShell.
- Projeto: DG_Folha_Ponto.
- Diretório: `D:\DG_Folha_Ponto`.
- Editor/agente: OpenCode.

O projeto também deverá manter compatibilidade futura com Linux.

### 2. Identificação obrigatória do terminal

Antes de executar qualquer comando, identifique o shell disponível:

- PowerShell: utilizar sintaxe PowerShell.
- CMD: utilizar sintaxe do Prompt de Comando.
- Git Bash: utilizar sintaxe Bash.
- Linux: utilizar sintaxe Bash.

Nunca presuma que o ambiente possui comandos ou ferramentas de outro sistema operacional.

### 3. Proibição de misturar comandos

Quando estiver utilizando PowerShell, NÃO utilize comandos exclusivos de Bash, como:

- `head`
- `tail`
- `grep`
- `sed`
- `awk`
- `cat`
- `export`
- `source`
- `chmod`

Utilize as alternativas nativas do PowerShell:

| Operação | PowerShell |
|---|---|
| Ler arquivo | `Get-Content` |
| Primeiras linhas | `Select-Object -First` |
| Últimas linhas | `Select-Object -Last` |
| Pesquisar texto | `Select-String` |
| Listar arquivos | `Get-ChildItem` |
| Copiar arquivos | `Copy-Item` |
| Mover arquivos | `Move-Item` |
| Excluir arquivos | `Remove-Item` |
| Variáveis de ambiente | `$env:NOME` |
| Executar script | `.\script.ps1` |

### 4. Compatibilidade multiplataforma

Sempre que desenvolver scripts, automações ou funcionalidades que serão executados tanto no Windows quanto no Linux:

- Priorize Node.js, Rust ou ferramentas multiplataforma já utilizadas pelo projeto.
- Evite dependência de comandos específicos de um shell.
- Utilize APIs multiplataforma para manipulação de arquivos e diretórios.
- Trate caminhos utilizando bibliotecas apropriadas.
- Detecte o sistema operacional quando necessário.
- Não utilize comandos de terminal como dependência da lógica principal da aplicação.

### 5. Tratamento de erros

Se um comando apresentar erro de compatibilidade:

1. Identifique se o erro é causado pelo shell ou pelo sistema operacional.
2. Corrija o comando utilizando a sintaxe adequada.
3. Não repita comandos incompatíveis.
4. Não considere um comando executado com sucesso se houver erro de execução.
5. Verifique o resultado antes de continuar.

### 6. Regra para execução de comandos

Antes de executar qualquer comando:

- Confirme qual terminal está sendo utilizado.
- Utilize exclusivamente a sintaxe compatível com ele.
- Evite encadear comandos Bash em PowerShell.
- Não utilize `&&` ou pipes com comandos incompatíveis com o shell ativo.
- Quando necessário, execute comandos separadamente.

### 7. Regra prioritária

Estas instruções têm prioridade sobre exemplos de comandos encontrados em documentações, respostas anteriores, tutoriais ou scripts gerados por IA.

**Nunca gere comandos de Linux/Bash para execução direta no PowerShell.**

O objetivo é manter o desenvolvimento do DG Folha Ponto estável no Windows, preservando a possibilidade de execução futura em Linux, sem erros causados por incompatibilidade de terminal.


## Isolamento das empresas (2026-12-14)

Produção (main, porta 5001) exige aprovação explícita prévia do usuário para qualquer intervenção. Direcione os testes locais exclusivamente à empresa Teste (branch teste, porta 5002). Não envie dados reais ao Kaggle.
