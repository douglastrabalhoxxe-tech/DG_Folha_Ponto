# Evidências — lote funcionarios_rotas (2026-11-12)

Módulo: `rotas/funcionarios_rotas.py` (~3700 linhas). Coordenado, sequencial, sem agentes.

## Implementado

`tests/test_funcionarios_rotas_cobertura.py` (**13 casos**): helpers puros
(`_to_int`/`_to_float`/`_record`/`_record_list`/`_decorated_days`), APIs do portal
(home/mes/espelho/banco-horas/perfil/onboarding via `_portal_api_fid_and_period`):
período inválido → 400, admin → 403, contexto nulo → 404 monkeypatchado,
portal 200, espelho com permissão `portal.month_value.hide` e sem valor; páginas
`/app` sem sessão → 302; 404 de funcionário não encontrado; avisos do portal
(padrao 403, portal 302/403, admin 200); listagem admin.

## Testado

- Standalone: **13/13 passed**.
- Combinado com `test_cob_funcionarios_rotas.py`, `test_cov_a_funcionarios_portal_completo.py`,
  `test_cob_portal_funcionario.py`, `test_cob_portal_funcionario2.py`: **36 passed** →
  **1440/1626 linhas (86,08%)**, **385/494 branches (77,94%)** (v17: 92,0%/85,8%,
  que contempla TODA a suíte; este recorte não inclui os demais arquivos).
- Ruff aprovado. Canônica segue **v17**.
