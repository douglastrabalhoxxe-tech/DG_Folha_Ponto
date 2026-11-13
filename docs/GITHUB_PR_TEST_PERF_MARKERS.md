# [PR] Marcador `slow` + separação de varreduras lentas (A)

> Branch: `feature/test-perf-markers` → `main`
> Depende: v19 aprovada (fontes congeladas durante medição)

## O quê

- `pyproject.toml`: registrar marcador `slow` com `markers =`
- mover opção `addopts` (manter `-v --tb=short`)
- marcar os testes lentes:
  - `tests/test_cob_todas_views.py::test_todas_views_registradas` (210s)
  - `tests/test_cob_todas_views.py::test_views_por_rota_do_mapa` (117s)
  - `tests/test_cob_views_publicas_sessao.py::test_todas_rotas_publicas_com_sessao_real` (43s)
  - `tests/test_cob_banco_horas_dashboard.py::test_expiracao_banco_horas` (35s)
- documentar em docs/QoL: `.venv/bin/python -m pytest -m "not slow"` ~60% menos tempo

## Por quê

- reduzir tempo de verificação local sem enfraquecer testes
- nenhuma assert é enfraquecida; testes continuam rodando na global

## Validação

- `-m "not slow"` deve seguir verde
- global completa continua verde
- ruff/compileall verdes

## Riscos

- se a global futura ignorar slow por engano, perde cobertura real;
  mitigar mantendo `-m ""` como default e `-m "not slow"` só como atalho local.
