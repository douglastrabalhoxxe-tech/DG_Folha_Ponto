# Evidências — lote config_rotas (2026-11-12)

Módulo: `rotas/config_rotas.py`. Coordenado, sequencial, sem agentes.

## Implementado

`tests/test_config_rotas_cobertura.py` (**25 casos**): helpers puros
(`_tray_startup_task_enabled`, `_allowed_logo`, diretórios Windows sem/com env,
`_config_value`/`_write_config_values` com `CONFIG_PATH` temp,
`_runtime_paths_payload`, `_sniff_logo_mimetype` PNG/JPEG real,
`_resolve_backup_restore_path` com `list_backups` monkeypatchado,
`_run_windows_script` não-Windows); admin 200 (`/configuracoes`, config get,
empresa GET/PUT, jornada GET/PUT, caminhos PATCH com `_write_config_values`
no-op e path em raiz aprovada do pytest, atalhos não-Windows 400, backup-policy
hora inválida/válida com `open` interceptado para config.ini temporário,
backups_list); negação 403 para padrão (configuracoes, empresa, caminhos,
atalhos, backup-policy, backup, jornada).

## Testado

- Standalone final: **25/25 passed**, ~44s.
- Combinado com `test_cov_a_config_rotas_api.py`, `test_cob_config_acoes.py`,
  `test_cob_config_corpo.py`, `test_cob_ponto_config_monitor.py`,
  `test_analytics_config_http.py`: **50 passed, 119,24s** →
  `rotas/config_rotas.py` **424/536 linhas (76,15%)**,
  **141/206 branches (68,45%)**.
- O `config.ini` operacional **não foi escrito** (CONFIG_PATH monkeypatchado
  ou `open` interceptado para temp). Ruff do teste aprovado. Canônica segue **v17**.
