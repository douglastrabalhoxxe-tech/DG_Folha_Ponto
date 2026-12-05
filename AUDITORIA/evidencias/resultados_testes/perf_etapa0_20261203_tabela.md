# Etapa 0 — medição da suíte (rodada determinística)

- JUnit: `C:\Users\DOUGLA~1\AppData\Local\Temp\perf_suite_20261203_clean\junit_after.xml`
- Testes: **3523**
- Status: failed=23, passed=3499, skipped=1
- Soma das fases por teste (JUnit): **8768,533 s**
- média 2,489 s · mediana 0,547 s · p90 8,874 · p95 9,143 · p99 9,858 · máx 50,825

## 1. Distribuição por duração

| Faixa (s) | Testes | Soma (s) | % do total |
|---|---:|---:|---:|
| 0-0.1 | 1267 | 32,030 | 0.4% |
| 0.1-0.5 | 429 | 149,945 | 1.7% |
| 0.5-1 | 478 | 340,248 | 3.9% |
| 1-2 | 464 | 696,890 | 7.9% |
| 2-5 | 73 | 184,088 | 2.1% |
| >5 | 812 | 7365,332 | 84.0% |

## 2. Fases (setup / call / teardown)

| Fase | Soma (s) | % do total |
|---|---:|---:|
| setup | 458,814 | 5.2% |
| call | 8302,067 | 94.7% |
| teardown | 7,643 | 0.1% |
| **total** | **8768,525** | 100% |

## 3. Contadores de funções (por sessão)

| Função | Chamadas |
|---|---:|
| `check_password` | 893 |
| `create_app` | 604 |
| `create_session` | 1762 |
| `hash_password` | 2654 |
| `init_db` | 3588 |
| `run_migrations` | 3613 |

## 4. Top 20 por fase `call`

| # | Teste | setup | call | teardown |
|---:|---|---:|---:|---:|
| 1 | `tests/test_cob_todas_views.py::test_todas_views_registradas` | 0,019 | 50,804 | 0,002 |
| 2 | `tests/test_cob_todas_views.py::test_views_por_rota_do_mapa` | 0,013 | 40,840 | 0,002 |
| 3 | `tests/test_cob_views_publicas_sessao.py::test_todas_rotas_publicas_com_sessao_real` | 0,013 | 19,419 | 0,001 |
| 4 | `tests/test_cob_banco_horas_dashboard.py::test_expiracao_banco_horas` | 0,014 | 17,931 | 0,002 |
| 5 | `tests/test_config_rotas_cobertura.py::test_configuracoes_admin_200_e_padrao_403` | 0,015 | 17,633 | 0,001 |
| 6 | `tests/test_cob_cadastros_v1.py::test_banco_horas_ajustes` | 0,013 | 16,108 | 0,001 |
| 7 | `tests/test_cob_analytics_rotas.py::test_todas_apis_analytics_get_sem_500` | 0,015 | 14,275 | 0,001 |
| 8 | `tests/test_tablet_rotas_cobertura.py::test_eventos_sse_stream_com_evento` | 0,013 | 13,893 | 0,002 |
| 9 | `tests/test_api_v1_payloads.py::test_todas_rotas_api_v1_post_sem_500` | 0,016 | 13,842 | 0,001 |
| 10 | `tests/test_cov_a_demo_service.py::test_demo_legacy_meta_clear_cleanup_e_calendario` | 0,015 | 13,673 | 0,002 |
| 11 | `tests/test_cov_a_demo_service.py::test_demo_seed_expiry_force_and_invalid_path` | 0,013 | 13,658 | 0,002 |
| 12 | `tests/test_analytics_config_http.py::test_analytics_html_e_api` | 0,019 | 13,483 | 0,001 |
| 13 | `tests/test_cov_a_analytics_rotas_errors.py::test_get_safe_analytics_routes_sem_500` | 0,011 | 13,189 | 0,001 |
| 14 | `tests/test_cov_a_funcionarios_portal_completo.py::test_paginas_do_portal_autenticado` | 0,016 | 13,128 | 0,001 |
| 15 | `tests/test_cob_rotas_mega.py::test_todas_rotas_admin_sem_500` | 0,020 | 13,062 | 0,001 |
| 16 | `tests/test_sistema_completo.py::test_todas_rotas_get_sem_500` | 0,014 | 12,859 | 0,001 |
| 17 | `tests/test_tablet_rotas_cobertura.py::test_sync_ok_400_403` | 0,020 | 11,044 | 0,002 |
| 18 | `tests/test_analytics_rotas_lote5.py::test_analytics_html_sem_permissao` | 0,019 | 10,999 | 0,002 |
| 19 | `tests/test_cob_funcionarios_rotas.py::test_espelho_e_contexto_portal` | 0,016 | 10,482 | 0,002 |
| 20 | `tests/test_tablet_rotas_cobertura.py::test_rotas_admin_negam_acesso_nao_admin[POST-/api/tablet-piloto/biometrias]` | 0,065 | 10,442 | 0,002 |

## 5. Fases por arquivo (top 20 por total)

| Arquivo | n | setup | call | teardown | total |
|---|---:|---:|---:|---:|---:|
| `tests/test_tablet_rotas_cobertura.py` | 88 | 1,492 | 803,254 | 0,158 | 804,904 |
| `tests/test_api_v1_cadastros_cobertura.py` | 63 | 1,445 | 550,481 | 0,086 | 552,013 |
| `tests/test_auth_rotas_cobertura.py` | 60 | 0,905 | 509,144 | 0,084 | 510,132 |
| `tests/test_funcionarios_rotas_cobertura.py` | 61 | 0,806 | 427,689 | 0,078 | 428,572 |
| `tests/test_config_rotas_cobertura.py` | 62 | 1,284 | 424,569 | 0,081 | 425,934 |
| `tests/test_lote10_admin_portal.py` | 45 | 0,586 | 361,854 | 0,055 | 362,495 |
| `tests/test_dashboard_rotas_cobertura.py` | 42 | 1,149 | 361,125 | 0,054 | 362,328 |
| `tests/test_lote14_residuais.py` | 115 | 1,479 | 360,632 | 0,144 | 362,255 |
| `tests/test_vales_rotas_cobertura.py` | 34 | 0,514 | 304,233 | 0,048 | 304,795 |
| `tests/test_relatorios_cobertura_lote2.py` | 32 | 0,435 | 272,876 | 0,041 | 273,353 |
| `tests/test_relatorios_rotas_cobertura.py` | 29 | 0,373 | 229,856 | 0,037 | 230,265 |
| `tests/test_analytics_rotas_lote5.py` | 22 | 0,580 | 202,846 | 0,036 | 203,462 |
| `tests/test_backup_retencao_e_upload.py` | 33 | 129,770 | 25,178 | 0,047 | 154,994 |
| `tests/test_lote20_v29_100.py` | 66 | 0,893 | 152,713 | 0,088 | 153,693 |
| `tests/test_relatorios_erros_cobertura.py` | 16 | 0,210 | 138,555 | 0,019 | 138,784 |
| `tests/test_rotas_negocio_http.py` | 11 | 0,140 | 96,258 | 0,014 | 96,412 |
| `tests/test_cov_a_funcionarios_portal_completo.py` | 10 | 0,142 | 91,566 | 0,013 | 91,722 |
| `tests/test_cob_todas_views.py` | 2 | 0,033 | 91,644 | 0,004 | 91,681 |
| `tests/test_tenant_provisioning_lote8.py` | 18 | 0,273 | 85,084 | 0,025 | 85,382 |
| `tests/test_dashboard_rotas_extra_cobertura.py` | 9 | 0,138 | 77,891 | 0,012 | 78,041 |

## 6. Top 30 testes mais lentos (JUnit, setup+call+teardown)

| # | Teste | s | status |
|---:|---|---:|---|
| 1 | `tests.test_cob_todas_views::test_todas_views_registradas` | 50,825 | passed |
| 2 | `tests.test_cob_todas_views::test_views_por_rota_do_mapa` | 40,855 | passed |
| 3 | `tests.test_cob_views_publicas_sessao::test_todas_rotas_publicas_com_sessao_real` | 19,433 | passed |
| 4 | `tests.test_cob_banco_horas_dashboard::test_expiracao_banco_horas` | 17,947 | passed |
| 5 | `tests.test_config_rotas_cobertura::test_configuracoes_admin_200_e_padrao_403` | 17,649 | passed |
| 6 | `tests.test_cob_cadastros_v1::test_banco_horas_ajustes` | 16,122 | passed |
| 7 | `tests.test_cob_analytics_rotas::test_todas_apis_analytics_get_sem_500` | 14,292 | passed |
| 8 | `tests.test_tablet_rotas_cobertura::test_eventos_sse_stream_com_evento` | 13,908 | passed |
| 9 | `tests.test_api_v1_payloads::test_todas_rotas_api_v1_post_sem_500` | 13,859 | passed |
| 10 | `tests.test_cov_a_demo_service::test_demo_legacy_meta_clear_cleanup_e_calendario` | 13,689 | passed |
| 11 | `tests.test_cov_a_demo_service::test_demo_seed_expiry_force_and_invalid_path` | 13,673 | passed |
| 12 | `tests.test_analytics_config_http::test_analytics_html_e_api` | 13,503 | passed |
| 13 | `tests.test_cov_a_analytics_rotas_errors::test_get_safe_analytics_routes_sem_500` | 13,201 | passed |
| 14 | `tests.test_cov_a_funcionarios_portal_completo::test_paginas_do_portal_autenticado` | 13,145 | passed |
| 15 | `tests.test_cob_rotas_mega::test_todas_rotas_admin_sem_500` | 13,083 | passed |
| 16 | `tests.test_sistema_completo::test_todas_rotas_get_sem_500` | 12,874 | passed |
| 17 | `tests.test_tablet_rotas_cobertura::test_sync_ok_400_403` | 11,066 | passed |
| 18 | `tests.test_analytics_rotas_lote5::test_analytics_html_sem_permissao` | 11,020 | passed |
| 19 | `tests.test_tablet_rotas_cobertura::test_rotas_admin_negam_acesso_nao_admin[POST-/api/tablet-piloto/biometrias]` | 10,509 | passed |
| 20 | `tests.test_cob_funcionarios_rotas::test_espelho_e_contexto_portal` | 10,499 | passed |
| 21 | `tests.test_portal_privacidade_documentos::test_desbloqueio_exige_senha_real_expira_e_pode_ser_revogado` | 10,485 | passed |
| 22 | `tests.test_tablet_rotas_cobertura::test_biometria_quiosque_ok_e_400` | 10,348 | passed |
| 23 | `tests.test_cov_a_funcionarios_portal_completo::test_admin_put_post_erros_login_foto_e_avisos` | 10,294 | passed |
| 24 | `tests.test_cov_a_tablet_rotas_errors::test_admin_simple_read_endpoints` | 10,183 | passed |
| 25 | `tests.test_cob_exports_analytics::test_exports_e_paineis` | 10,102 | passed |
| 26 | `tests.test_cob_relatorios::test_relatorios_portal_periodo_invalido_e_relatorio_self` | 10,075 | passed |
| 27 | `tests.test_funcionarios_rotas_cobertura::test_avisos_push_broadcast_falha_individual_ok` | 10,059 | passed |
| 28 | `tests.test_analytics_config_http::test_analytics_alertas` | 10,041 | passed |
| 29 | `tests.test_cov_a_funcionarios_portal_completo::test_admin_crud_completo_com_logins_fotos_e_avisos` | 10,034 | passed |
| 30 | `tests.test_cob_portal_funcionario2::test_portal_login_pages_e_erros_cobertura` | 9,993 | passed |

## 7. Top 20 arquivos por tempo

| Arquivo | n | soma (s) | média (s) |
|---|---:|---:|---:|
| `tests.test_tablet_rotas_cobertura` | 88 | 804,905 | 9,147 |
| `tests.test_api_v1_cadastros_cobertura` | 63 | 552,009 | 8,762 |
| `tests.test_auth_rotas_cobertura` | 60 | 510,134 | 8,502 |
| `tests.test_funcionarios_rotas_cobertura` | 61 | 428,571 | 7,026 |
| `tests.test_config_rotas_cobertura` | 62 | 425,935 | 6,870 |
| `tests.test_lote10_admin_portal` | 45 | 362,494 | 8,055 |
| `tests.test_dashboard_rotas_cobertura` | 42 | 362,328 | 8,627 |
| `tests.test_lote14_residuais` | 115 | 362,253 | 3,150 |
| `tests.test_vales_rotas_cobertura` | 34 | 304,793 | 8,965 |
| `tests.test_relatorios_cobertura_lote2` | 32 | 273,352 | 8,542 |
| `tests.test_relatorios_rotas_cobertura` | 29 | 230,266 | 7,940 |
| `tests.test_analytics_rotas_lote5` | 22 | 203,464 | 9,248 |
| `tests.test_backup_retencao_e_upload` | 33 | 154,994 | 4,697 |
| `tests.test_lote20_v29_100` | 66 | 153,694 | 2,329 |
| `tests.test_relatorios_erros_cobertura` | 16 | 138,784 | 8,674 |
| `tests.test_rotas_negocio_http` | 11 | 96,412 | 8,765 |
| `tests.test_cov_a_funcionarios_portal_completo` | 10 | 91,723 | 9,172 |
| `tests.test_cob_todas_views` | 2 | 91,680 | 45,840 |
| `tests.test_tenant_provisioning_lote8` | 18 | 85,383 | 4,744 |
| `tests.test_dashboard_rotas_extra_cobertura` | 9 | 78,041 | 8,671 |

## 8. Falhas/erros desta rodada

| Teste | status | mensagem |
|---|---|---|
| `tests.test_gap_auth_20261202::test_expired_cookie_session_response_ramos` | failed | AssertionError: assert False |
| `tests.test_gap_auth_20261202::test_enforce_password_change_ramos` | failed | assert False |
| `tests.test_gap_auth_20261202::test_portal_home_url_e_redirect` | failed | werkzeug.routing.exceptions.BuildError: Could not build url for endpoint 'funcionario_app_login'. Did you mean 'static' instead? |
| `tests.test_gap_auth_20261202::test_revoke_cookie_session_sem_sid_ou_username` | failed | werkzeug.routing.exceptions.BuildError: Could not build url for endpoint 'login'. Did you mean 'static' instead? |
| `tests.test_gap_auth_20261202::test_revoke_cookie_session_revogada` | failed | jinja2.exceptions.UndefinedError: 'csrf_token' is undefined |
| `tests.test_gap_auth_20261202::test_revoke_cookie_session_usuario_sem_integridade` | failed | jinja2.exceptions.UndefinedError: 'csrf_token' is undefined |
| `tests.test_gap_auth_20261202::test_revoke_cookie_session_touch_false` | failed | jinja2.exceptions.UndefinedError: 'csrf_token' is undefined |
| `tests.test_gap_auth_20261202::test_revoke_cookie_session_excecao_503` | failed | jinja2.exceptions.UndefinedError: 'csrf_token' is undefined |
| `tests.test_gap_auth_20261202::test_session_unavailable_response` | failed | jinja2.exceptions.UndefinedError: 'csrf_token' is undefined |
| `tests.test_gap_auth_20261202::test_permission_required_sem_permissao` | failed | assert 401 == 403 |
| `tests.test_gap_auth_20261202::test_admin_required_portal_employee_redirect` | failed | assert 401 == 302 |
| `tests.test_gap_auth_20261202::test_admin_required_admin_acesso` | failed | AssertionError: assert (<Response 100 bytes [200 OK]>, 401) == 'OK' |
| `tests.test_gap_auth_20261202::test_api_unauthorized_e_access_denied` | failed | AssertionError: assert False |
| `tests.test_gap_auth_final2_20261202::test_revoke_cookie_session_hydrate_falha` | failed | TypeError: 'Response' object is not subscriptable |
| `tests.test_gap_auth_final2_20261202::test_get_validated_portal_funcionario_id_timeout` | failed | sqlite3.OperationalError: table usuarios has no column named password_hash |
| `tests.test_gap_auth_final2_20261202::test_get_validated_portal_funcionario_id_touch_false` | failed | sqlite3.OperationalError: table usuarios has no column named password_hash |
| `tests.test_gap_auth_final2_20261202::test_get_validated_portal_funcionario_id_branches` | failed | sqlite3.OperationalError: table usuarios has no column named password_hash |
| `tests.test_gap_jobs_service_20261202::test_execute_with_heartbeat_heartbeat_falha_loga` | failed | assert False |
| `tests.test_gap_jobs_service_20261202::test_process_next_job_drain_outbox_erro_nao_quebra` | failed | RuntimeError: drain boom |
| `tests.test_gap_jobs_service_20261202::test_claim_next_job_update_falha` | failed | AssertionError: assert {'id': 1, 'job_type': 'test_type', 'payload_json': '{}', 'status': 'pending', ...} is None |
| `tests.test_gap_jobs_service_20261202::test_enqueue_backup_job_excecao_nao_quebra` | failed | AttributeError: 'C' object has no attribute 'fetchone' |
| `tests.test_gap_jobs_service_20261202::test_enqueue_backup_job_with_status_excecao` | failed | assert True is False |
| `tests.test_gap_jobs_service_20261202::test_worker_stop_timeout` | failed | assert True is False |

## 9. Comparação com o baseline de 2026-11-28

| Métrica | Baseline | Atual | Δ |
|---|---:|---:|---:|
| testes | 3120 | 3523 | 403 |
| tempo total (s) | 3361.646 | 8768.533 | 5406.886999999999 |
| média (s) | 1.0775 | 2.48893925631564 | 1.4114392563156402 |
| mediana (s) | 0.628 | 0.547 | -0.08099999999999996 |
| p90 (s) | 2.486 | 8.874 | 6.388 |
| p95 (s) | 2.925 | 9.143 | 6.218000000000001 |
| p99 (s) | 4.105 | 9.858 | 5.753 |
| máx (s) | 42.657 | 50.825 | 8.168000000000006 |
| falhas | 13 | 23 | 10 |
| erros | 0 | 0 | 0 |

## 10. Reconciliação de falhas (baseline 2026-11-28 × atual)

- Falhas no baseline: 13
- Falhas agora: 23

### Novas (não estavam no baseline)

- `tests.test_gap_auth_20261202::test_admin_required_admin_acesso`
- `tests.test_gap_auth_20261202::test_admin_required_portal_employee_redirect`
- `tests.test_gap_auth_20261202::test_api_unauthorized_e_access_denied`
- `tests.test_gap_auth_20261202::test_enforce_password_change_ramos`
- `tests.test_gap_auth_20261202::test_expired_cookie_session_response_ramos`
- `tests.test_gap_auth_20261202::test_permission_required_sem_permissao`
- `tests.test_gap_auth_20261202::test_portal_home_url_e_redirect`
- `tests.test_gap_auth_20261202::test_revoke_cookie_session_excecao_503`
- `tests.test_gap_auth_20261202::test_revoke_cookie_session_revogada`
- `tests.test_gap_auth_20261202::test_revoke_cookie_session_sem_sid_ou_username`
- `tests.test_gap_auth_20261202::test_revoke_cookie_session_touch_false`
- `tests.test_gap_auth_20261202::test_revoke_cookie_session_usuario_sem_integridade`
- `tests.test_gap_auth_20261202::test_session_unavailable_response`
- `tests.test_gap_auth_final2_20261202::test_get_validated_portal_funcionario_id_branches`
- `tests.test_gap_auth_final2_20261202::test_get_validated_portal_funcionario_id_timeout`
- `tests.test_gap_auth_final2_20261202::test_get_validated_portal_funcionario_id_touch_false`
- `tests.test_gap_auth_final2_20261202::test_revoke_cookie_session_hydrate_falha`
- `tests.test_gap_jobs_service_20261202::test_claim_next_job_update_falha`
- `tests.test_gap_jobs_service_20261202::test_enqueue_backup_job_excecao_nao_quebra`
- `tests.test_gap_jobs_service_20261202::test_enqueue_backup_job_with_status_excecao`
- `tests.test_gap_jobs_service_20261202::test_execute_with_heartbeat_heartbeat_falha_loga`
- `tests.test_gap_jobs_service_20261202::test_process_next_job_drain_outbox_erro_nao_quebra`
- `tests.test_gap_jobs_service_20261202::test_worker_stop_timeout`

### Corrigidas/ausentes (estavam no baseline, passam agora)

- `tests.test_cob_ponto_notif_jobs::test_view_ponto_post_direta`
- `tests.test_cov_a_ponto_rotas_completo::test_views_diretas_do_funcionario_e_negacoes`
- `tests.test_cov_a_tablet_data_migration::test_schema15_existing_protected_tokens_no_rewrite`
- `tests.test_cov_a_tablet_data_migration::test_schema15_migrates_and_readback_synthetic_data`
- `tests.test_cov_a_tablet_data_migration::test_schema15_refuses_active_and_blank_approval`
- `tests.test_cov_a_tablet_data_migration::test_schema15_target_missing_readback_invalid_and_rollback`
- `tests.test_cov_a_tablet_rotas_errors::test_unique_exception_idempotente_and_portal_sessions`
- `tests.test_lote15_lacunas_v24::test_api_notificacoes_escopo_funcionario_e_dispensas`
- `tests.test_lote16_v25_residual::test_notificacoes_escopo_nao_admin_falta_e_turno_direto`
- `tests.test_lote9_residuais::test_apply_import_items_acumula_erros_sem_500`
- `tests.test_opencode_audit_config::test_reservas_iniciais_nao_liberam_edicao_concorrente`
- `tests.test_signature_migration_contracts::test_origem_orfa_redirecionada_por_symlink_e_recusada[before_activate]`
- `tests.test_signature_migration_contracts::test_resolucao_de_path_e_guardas_de_confirmacao`

