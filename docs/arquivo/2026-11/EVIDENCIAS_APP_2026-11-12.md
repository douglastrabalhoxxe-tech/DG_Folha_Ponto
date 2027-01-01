# Evidências — lote app.py (2026-11-12)

Módulo: `app.py`. Coordenado, sequencial, sem agentes.

## Implementado

`tests/test_app_cobertura.py` (**23 casos**): helpers puros (`_load_local_env`
com/sem `.env`, `_read_app_version`, `_read_git_commit_short` com `.git` sintético
(ref direta, HEAD direto, packed-refs) e `_read_git_worktree_state`
(packaged/clean/dirty/unknown/OSError), `_env_bool`, `_cfg_bool`,
`_discover_local_network_hosts` (falha e endereços), `_is_production_mode`,
`_should_use_waitress`, `_waitress_thread_count`, `_agendar_backup_automatico`
(inválida/cedo demais/enfileirada), `_running_under_pytest`,
`_start_background_services` em TESTING), `/health` (200), `/api/health` (404 —
aposentada), proxy não confiável → 400 com app dedicado testing=False.

## Testado

- Standalone: **23/23 passed**, ~9s.
- Combinado com `test_cob_app_py.py`, `test_cob_app_auth.py`: **37 passed, 32,73s** →
  **446/564 linhas (75,97%)**, **104/160 branches (65,00%)** (v17: 468/564, via suíte completa).
- Ruff aprovado. Canônica segue **v17**.
