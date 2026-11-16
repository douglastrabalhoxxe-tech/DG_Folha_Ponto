# Global v26 — resultado e canônica publicada (2026-11-16)

## Resultado aprovado

**2863 passed / 0 failed / 0 errors / 0 skipped · 3870,61s (~1:04:30) · JUnit
2863/0/0/0 (3869,386s).**

- **Linhas: 26.786/26.906 = 99%; faltam 120.**
- **Branches: 7.650/7.808 = 98%; faltam 158.**
- 555 exclusões preservadas; fontes inalteradas (`git status` limpo fora de docs).

Vs **v25** (2848 passed; 26.766/26.906; 7.634/7.808): **+20 linhas, +16
branches, +15 testes** (lote 16).

## Medição

```
D=/tmp/opencode/audit-global-v26c-20261116-001
TMPDIR=$D TMP=$D COVERAGE_FILE=$D/coverage.data XDG_CACHE_HOME=$D/xdg \
  FOLHA_PONTO_DISABLE_REDIS=1 \
  .venv/bin/python -m pytest -q --durations=30 --basetemp $D/basetemp \
  -o cache_dir=$D/pytest-cache \
  --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas \
  --cov-branch --cov-report=json:docs/coverage_full_2026-11-16_v26.json \
  --junitxml=docs/pytest_full_2026-11-16_v26.xml
```

## Cadeia de integração deste ciclo (todas em `main`)

1. PR #29 — lote 16 (lacunas residuais v25 → +21 linhas no recorte; evidência em `docs/EVIDENCIAS_LOTE16_2026-11-16.md`);
2. PR #30 — fix de flake `test_claim_next_job_run_migrations_falha` (pré-condição de fila vazia);
3. PR #31 — fix de flake `test_claim_next_job_sem_fila` (mesma classe);
4. **PR #32 — esta publicação da canônica v26.**

## Rodadas anteriores v26 deste ciclo (mantidas como evidência)

- **v26 (FAILED): 2862 passed / 1 failed** — `test_jobs_service_cobertura.py::test_claim_next_job_run_migrations_falha`: o worker do boot enfileira `backup.generate` no banco fresco do teste e o claim o devolvia. Corrigido no PR #30.
- **v26b (FAILED): 2862 passed / 1 failed** — `test_claim_next_job_sem_fila` (mesmo flake em teste irmão). Corrigido no PR #31.
- Artefatos locais (não comitados): `docs/coverage_full_2026-11-16_v26_failed.json`,
  `docs/pytest_full_2026-11-16_v26_failed.xml`,
  `docs/coverage_full_2026-11-16_v26_failed2.json`,
  `docs/pytest_full_2026-11-16_v26_failed2.xml`.

## Conferência da canônica

`coverage.json` regenerado do datafile v26 (`coverage json -o`) e **conferido
integralmente**: totais (percent_covered, covered/num/missing lines+branches,
excluded) e **summaries de todos os 126 arquivos idênticos** ao
`docs/coverage_full_2026-11-16_v26.json` (0 divergências).

## Lacunas remanescentes (120 linhas / 158 branches)

Maiores módulos (por JSON v26): `servicos/tablet_piloto_service.py` (37L/38B —
blocos internos de sync/binding; v21–v25 comprovaram inalcançáveis com HTTP
real), `rotas/dashboard_rotas.py` (4L restantes, todas defensivas/guard),
`app.py` (16L/8B — bloco `__main__`), `rotas/funcionarios_rotas.py` (14/15 linhas
dead-defensive), `rotas/analytics_rotas.py` (15L/5B documentadas),
`rotas/api_v1_cadastros_rotas.py` (4L/2B documentadas), `rotas/ponto_rotas.py`
(4L), o restante em 1–2L/B por módulo. 100% requer refatoração com escopo
próprio (eliminar código morto defensivo com testes diretos ou remover com
revisão humana) — fora do ciclo de cobertura original.
