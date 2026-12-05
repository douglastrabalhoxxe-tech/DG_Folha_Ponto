# Relatório único de auditoria/entrega — 2026-12-04 (concluído)

Este é o único relatório narrativo vigente. Relatórios antigos foram removidos; evidências técnicas (JSON/JUnit/XML/cProfile) permanecem em `AUDITORIA/evidencias/` e `docs/` quando são artefatos de máquina. Handoffs de sessão e rastreamento continuam existindo apenas como ponteiros operacionais (não são relatórios de achados).

## Estado final

- **Cobertura canônica (v30, 2026-11-17):** 26.798/26.798 linhas (100,00%) e 7.690/7.690 branches (100,00%); 2985 passed / 0 failed / 0 errors / 0 skipped; CI verde em `main` (run 44312040869).
- **Segurança (PR #113, mergeada):** S-01 CSP sem `unsafe-inline` fora de nonce (Flasgger em `/api/docs`), S-02 job CI `pip-audit`+`bandit` (ALTA reprova), S-03 bind padrão `127.0.0.1` com override explícito em Docker/k8s.
- **Multiempresa (PRs #114/#115/#117):** Etapa 0 documentada; A-01 isolou caminhos por tenant via `FOLHA_PONTO_HOME` (`nucleo/paths.py`, 17 módulos), com testes de isolamento.
- **Performance de testes (PR #116 + etapas 1/2):** Etapa 0 mediu 3523 testes (23 falhas de testes novos corrigidas depois); Etapa 1 aplicou banco-modelo/`-n auto` com A/B de cobertura equivalente nos alvos; Etapa 2/4 concluídas (xdist + tmpfs). Top lentos medidos: `test_todas_views_registradas` 67s, `test_views_por_rota_do_mapa` 43s, `test_expiracao_banco_horas` 24s.
- **Fase 12 — correções da auditoria (PR #118, 100%):** 35 achados fechados. Destaques: B5/DB-06 backup fail-closed sem sha256 sem salt (`d732a86`); G1 `create_app` extraído em 14 funções de registro, pure move com snapshot conferido (`1103a36`); port da correção dos 3 arquivos de teste (`5fd13f8`).
- **Integração final (2026-12-04):** branches `docs/multiempresa-etapa0`, `audit/2026-12-03`, `perf/etapa0`, `feat/multiempresa-etapa1`, `fase12/correcoes-auditoria` mergeadas em `main` preservando entradas de CHANGELOG e resolvendo conflitos (CSP S-01 + fase12; `requirements-dev` com pip-audit/bandit/pytest-xdist; `_model_db` unificado com `copy_model_to`).

## Validação desta integração

- Ruff global: **0 diagnósticos** (`ruff check app.py nucleo modelos servicos rotas tests`).
- `compileall -q app.py nucleo modelos servicos rotas tests`: exit 0.
- Recorte de integração (conflitos/segurança/multiempresa/backup/model-db): **92 passed** em 25,89s.
- **Suíte global pós-integração (2026-12-05, branch `fix/global-suite-deterministica-20261204`): 3553 passed / 0 failed / 0 errors / 1 skipped, exit=0, 3994,20s (1:06:34); JUnit 3554/0/0/1.** Reparos aplicados para determinismo: `FOLHA_PONTO_HOME` sintético no conftest (isola caminhos por tenant nos testes), guard SQLite aceitando apenas artefatos `coverage-*-gwN.data*` do xdist dentro do TMPDIR da suíte, testes de notificações com dias úteis dinâmicos (fim de semana → último dia útil), teste `assinatura_pendente` com cenário mínimo por causa do limite `notifs[:10]`, expectativas de redaction alinhadas ao fail-closed e full-backup por tenant home. Artefatos: `global-fix2-20261204/` (pytest.log, junit.xml, coverage combinada). Falhas ambientais anteriores (ONNX ausente em worktree) corrigidas apontando `FOLHA_PONTO_FACE_MODELS_DIR` para os modelos locais com SHA-256 conferido.

## Regras preservadas

Nenhum dado operacional (`dados/folha_ponto.db`, backups, serviços, firewall, Cloudflare, Oracle) foi tocado. Todos os testes usam banco/tempdirs sintéticos. Nenhum teste foi removido, pulado ou afrouxado. Aceite de espelho permanece self-service do funcionário. Rotas legadas `/api/*` continuam 404 no mapa público.
