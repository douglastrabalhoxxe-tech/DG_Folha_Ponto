# GLOBAL v24 — quarta tentativa (004) — APROVADA — nova canônica

**Canônica publicada: v24** (`docs/coverage.json` regenerado do datafile v24
e conferido integralmente — totais e os 126 arquivos idênticos ao JSON
oficial em linhas/branches/funções).

- **2808 passed / 0 failed / 0 errors / 0 skipped**, duração
  **4138,55s (~1:08:58)**; `pytest.exit=0`; JUnit 2808/0/0/0
  (4137,260s).
- **Linhas: 26.726 / 26.906 = 98,92%**, faltam **180** (v23: 26.573;
  +153 linhas cobertas).
- **Branches: 7.612 / 7.808 = 97,49%**, faltam **196** (v23: 6.894;
  +718 branches cobertos), 180 parciais.
- 555 exclusões preservadas; **nenhuma exclusão nova**. Fontes
  congeladas: `changed_sources={}` (`sources_before.json` ==
  `sources_after.json`).
- Artefatos: `docs/coverage_full_2026-11-15_v24.json` e
  `docs/pytest_full_2026-11-15_v24.xml`; log/junit/json em
  `/tmp/opencode/audit-global-v24-20261115-004/`; datafile em
  `.../tmp/coverage.data`.
- Métricas combinadas coverage.py (não confundir com linhas).
- Comandos: runner `/tmp/opencode/run_audit_v24b_20261115.py`;
  conferência de fontes por SHA-256 antes/depois; um único processo
  pytest com `TMPDIR`/`COVERAGE_FILE`/cache/basetemp exclusivos.

## Vs v23

- Testes: 2693 → **2808** (+115, lote 14 integrado à canônica).
- Linhas cobertas: +153; faltantes: 333 → **180**.
- Branches cobertos: +718.
- Nenhuma fonte de aplicação alterada nesta sessão; nenhuma correção de
  regra de ponto.

## Lacunas restantes v24 (29 arquivos, 180 linhas / 196 branches)

| Arquivo | Linhas | Branches |
|---|---:|---:|
| `rotas/dashboard_rotas.py` | 45 | 37 |
| `servicos/tablet_piloto_service.py` | 37 | 38 |
| `rotas/analytics_rotas.py` | 27 | 12 |
| `app.py` | 16 | 7 |
| `rotas/funcionarios_rotas.py` | 15 | 20 |
| demais 24 arquivos | 40 | 82 |

Maiores alvos restantes para a meta de 100%: dashboard_rotas,
tablet_piloto_service, analytics_rotas, app.py, funcionarios_rotas.
Meta de 100% global **ainda não atingida**; nenhuma lacuna foi excluída
para fechar métrica.

## Contexto das tentativas (ver 001/002/003)

- v24 tentativa 1: INVÁLIDA (topologia do datafile).
- v24 tentativa 2: NÃO APROVADA (1 failed, `config.ini` do ambiente).
- v24 tentativa 3: NÃO APROVADA (2 failed, poluição `job_queue` entre
  testes). Correção somente em cenários de teste;
  `servicos/jobs_service.py` intacto.
- v24 tentativa 4: APROVADA (este documento).
