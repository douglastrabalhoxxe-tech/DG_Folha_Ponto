# Global v25 — resultado e canônica publicada (2026-11-16)

## Resultado aprovado

**2848 passed / 0 failed / 0 errors / 0 skipped · 4355,24s (~1:12:35) · exit=0 (segunda execução, `.exit` não gravado — ver nota de comando abaixo). JUnit: 2848/0/0/0 (4354,138s).**

- **Linhas: 26.766/26.906 = 99%; faltam 140.**
- **Branches: 7.634/7.808 = 98%; faltam 174.**
- 555 exclusões preservadas; fontes inalteradas (`git status` limpo fora de docs).

Vs **v24** (2808 passed; 26.726/26.906; 7.612/7.808): **+40 linhas, +22 branches,
+40 testes**.

## Medição

```
D=/tmp/opencode/audit-global-v25b-20261116-001
TMPDIR=$D TMP=$D COVERAGE_FILE=$D/coverage.data XDG_CACHE_HOME=$D/xdg \
  FOLHA_PONTO_DISABLE_REDIS=1 \
  .venv/bin/python -m pytest -q --durations=30 --basetemp $D/basetemp \
  -o cache_dir=$D/pytest-cache \
  --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas \
  --cov-branch --cov-report=json:docs/coverage_full_2026-11-16_v25.json \
  --junitxml=docs/pytest_full_2026-11-16_v25.xml
```

## Consumo da v25 anterior (FAILED, mantida como evidência)

A primeira execução v25 mediu **2847 passed / 1 failed** (`tests/test_opencode_audit_config.py::test_execucao_free_catalogo_opencode_e_sem_snapshots_git`) — o teste afirmava o contrato antigo de `git`/`gh` deny, encerrado pela decisão do usuário (2026-11-16). Corrigido em PR #27 (`fix/opencode-audit-config-2026-11-16`). Artefatos da rodada falha, mantidos **locais e não comitados**:
`docs/coverage_full_2026-11-16_v25_failed.json`, `docs/pytest_full_2026-11-16_v25_failed.xml`.

## Cadeia de integração deste ciclo (todas integradas em `main`)

1. PR #17–#21 — lotes 9–13 (testes + evidências);
2. PR #22 — lote 14 (`test_lote14_residuais.py`, fix de cenário `job_queue`);
3. PR #23 — lote 15 (`test_lote15_lacunas_v24.py`; 33 casos);
4. PR #24 — docs: evidências globais v22/v24 + canônica v24;
5. PR #25 — chore: reautorização do GitHub (2026-11-16);
6. PR #26 — fix: 14 testes do lote 15 que ficaram vermelhos em `main` (reescritos contra os contratos reais; recorte 33/33 verde);
7. PR #27 — fix: contrato de config do OpenCode alinhado à reautorização;
8. **PR #28 — esta publicação da canônica v25.**

## Conferência da canônica

`coverage.json` regenerado do datafile v25 (`coverage json -o`) e **conferido integralmente**:
totais (percent_covered, covered/num/missing lines+branches, excluded) e **summaries de
todos os 126 arquivos idênticos** ao `docs/coverage_full_2026-11-16_v25.json` (0 divergências).

## Lacunas remanescentes (140 linhas / 174 branches)

Por v24+lotes, os maiores restantes (a confirmar por arquivo no JSON v25):
`servicos/monitoring_service.py`, `servicos/analytics_service.py`, `rotas/funcionarios_rotas.py`,
`servicos/tablet_piloto_service.py`, `app.py`, `rotas/analytics_rotas.py` (15L/5B, majoritariamente
inalcançáveis — documentadas), mais arestas parciais por módulo. A campanha de 100% segue aberta.

## Nota honesta sobre execução

O comando acima redireciona para `pytest.log` e grava `pytest.exit` ao final; a
implementação da v25b terminou o `tail` com o resumo — o JUnit e o JSON são a
fonte da verdade (2848/0/0/0). A coleta inicial desta sessão confirmou fontes
congeladas (`git status` limpo fora de `docs/`).
