# Catalogo atual das APIs

> Gerado automaticamente em 2027-01-01 por `scripts/auditar_apis.py`.
> Nao edite a tabela manualmente.

## Resumo

- regras sob `/api/`: 265;
- operacoes HTTP: 310;
- regras versionadas: 264;
- regras de documentacao: 1;
- regras sem versao: 0;
- caminhos documentados no Swagger: 251;
- operacoes documentadas no Swagger: 309;
- caminhos v1 reais: 251;
- operacoes v1 reais: 309;
- cobertura OpenAPI v1 por caminho: 251/251; faltantes: 0;
- cobertura OpenAPI v1 por operacao: 309/309; faltantes: 0.

Este inventario foi gerado pela aplicacao em modo de teste, sem validar
autenticacao, respostas HTTP ou fluxos funcionais em producao.
Autenticacao e respostas abaixo sao declaracoes do OpenAPI, nao resultados de teste.

## Contratos declarados do ponto do Portal

| Metodo | Caminho | Seguranca OpenAPI | Respostas HTTP declaradas |
|---|---|---|---|
| `GET` | `/api/v1/portal/ponto/aceites` | CookieSession | 200, 403 |
| `POST` | `/api/v1/portal/ponto/aceites/{aceite_id}` | CookieSession | 200, 400, 403 |
| `GET` | `/api/v1/portal/ponto/avisos` | CookieSession | 200, 403 |
| `POST` | `/api/v1/portal/ponto/avisos` | CookieSession | 200, 403 |
| `POST` | `/api/v1/portal/ponto/batidas` | BearerAuth, CookieSession | 200, 400, 401, 403, 404, 409, 503 |
| `POST` | `/api/v1/portal/ponto/batidas/lote` | BearerAuth, CookieSession | 200, 400, 401, 403, 404, 409, 413, 503 |
| `POST` | `/api/v1/portal/ponto/batidas/recibos` | BearerAuth, CookieSession | 200, 400, 401, 403, 404, 409, 503 |
| `POST` | `/api/v1/portal/ponto/contexto` | BearerAuth, CookieSession | 200, 400, 401, 403, 404, 409, 503 |
| `POST` | `/api/v1/portal/ponto/diagnosticos` | BearerAuth, CookieSession | 200, 400, 401, 403, 404, 409, 503 |
| `GET` | `/api/v1/portal/ponto/foto/{funcionario_id}` | BearerAuth, CookieSession | 200, 400, 401, 403, 404, 409, 503 |
| `POST` | `/api/v1/portal/ponto/offline/modelos/{model_id}` | BearerAuth, CookieSession | 200, 400, 401, 403, 404, 409, 503 |
| `POST` | `/api/v1/portal/ponto/offline/provisionar` | BearerAuth, CookieSession | 200, 400, 401, 403, 404, 409, 503 |
| `POST` | `/api/v1/portal/ponto/reconhecimento` | BearerAuth, CookieSession | 200, 400, 401, 403, 404, 409, 503 |

## Modulos

| Modulo | Regras |
|---|---:|
| `admin` | 1 |
| `analytics` | 47 |
| `auditoria` | 1 |
| `auth` | 4 |
| `configuracao` | 28 |
| `conta` | 1 |
| `dashboard` | 2 |
| `dispositivos` | 48 |
| `docs` | 1 |
| `folha` | 9 |
| `funcionarios` | 10 |
| `logs` | 3 |
| `notifications` | 2 |
| `perfis-permissao` | 1 |
| `permissoes` | 1 |
| `ponto` | 8 |
| `portal` | 44 |
| `relatorios` | 20 |
| `rh` | 8 |
| `sessoes` | 3 |
| `system` | 11 |
| `trabalho` | 3 |
| `usuarios` | 4 |
| `vales` | 5 |

## Rotas

| Modulo | Metodos | Caminho | Endpoint Flask | Versao |
|---|---|---|---|---|
| `admin` | `GET` | `/api/v1/admin/security/alerts` | `api_security_alerts` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/alert-decisions` | `api_v1_analytics_alert_decisions` | v1+ |
| `analytics` | `PUT` | `/api/v1/analytics/alert-decisions/<path:alert_key>` | `api_v1_analytics_alert_decision_put` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/alerts` | `api_v1_analytics_alerts` | v1+ |
| `analytics` | `PATCH` | `/api/v1/analytics/alerts/<int:alerta_id>` | `api_v1_analytics_alert_patch` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/audit-package` | `api_analytics_pacote_auditoria` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/commercial-executive-report` | `api_analytics_relatorio_executivo_comercial` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/commercial-pricing` | `api_analytics_precificacao_comercial` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/dashboards/<string:nome>` | `api_v1_analytics_dashboards` | v1+ |
| `analytics` | `POST` | `/api/v1/analytics/document-confirmations` | `api_analytics_documentos_conferencias` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/employees/<int:funcionario_id>/dossier` | `api_analytics_dossie_funcionario` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/employees/<int:funcionario_id>/timeline` | `api_analytics_linha_tempo_funcionario` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/executive` | `api_analytics_executivo` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/audit-package.xlsx` | `api_analytics_export_pacote_auditoria_xlsx` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/commercial-executive.pdf` | `api_analytics_export_comercial_executivo_pdf` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/commercial-executive.xlsx` | `api_analytics_export_comercial_executivo_xlsx` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/commercial-pricing.pdf` | `api_analytics_export_precificacao_comercial_pdf` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/commercial-pricing.xlsx` | `api_analytics_export_precificacao_comercial_xlsx` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/employee-dossier.xls` | `api_analytics_export_dossie_funcionario` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/employee-dossier.xlsx` | `api_analytics_export_dossie_funcionario` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/management-report.xlsx` | `api_analytics_export_relatorio_gerencial` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/operational-intelligence.xlsx` | `api_v1_analytics_export_inteligencia_xlsx` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/strategic.pdf` | `api_v1_analytics_export_estrategico_pdf` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/exports/strategic.xlsx` | `api_v1_analytics_export_estrategico_xlsx` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/forecast` | `api_v1_analytics_forecast` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/forecast/evaluation` | `api_v1_analytics_forecast_evaluation` | v1+ |
| `analytics` | `GET, PUT` | `/api/v1/analytics/forecast/scenario-assumptions` | `api_v1_analytics_forecast_scenario_assumptions` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/freshness` | `api_v1_analytics_freshness` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/goals` | `api_v1_analytics_goals_get` | v1+ |
| `analytics` | `PUT` | `/api/v1/analytics/goals/<string:indicador>` | `api_v1_analytics_goal_put` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/insights/<string:nome>` | `api_v1_analytics_insights` | v1+ |
| `analytics` | `GET, POST` | `/api/v1/analytics/justifications` | `api_analytics_justificativas` | v1+ |
| `analytics` | `PATCH` | `/api/v1/analytics/justifications/<int:justificativa_id>` | `api_analytics_atualizar_justificativa` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/justifications/<int:justificativa_id>/attachment` | `api_analytics_download_justificativa_anexo` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/kpis` | `api_v1_analytics_kpis` | v1+ |
| `analytics` | `GET, PUT` | `/api/v1/analytics/labor-rules` | `api_analytics_regras_trabalhistas` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/monthly-consolidated` | `api_v1_analytics_monthly_consolidated` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/onboarding` | `api_v1_analytics_onboarding_get` | v1+ |
| `analytics` | `PUT` | `/api/v1/analytics/onboarding/<path:chave>` | `api_v1_analytics_onboarding_put` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/pending-documents` | `api_analytics_documentos_pendentes` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/profitability` | `api_analytics_lucratividade` | v1+ |
| `analytics` | `GET, POST` | `/api/v1/analytics/revenue/clients` | `api_v1_analytics_revenue_clients` | v1+ |
| `analytics` | `DELETE, GET, PATCH, PUT` | `/api/v1/analytics/revenue/clients/<int:cliente_id>` | `api_v1_analytics_revenue_client_item` | v1+ |
| `analytics` | `GET, POST` | `/api/v1/analytics/revenue/contracts` | `api_v1_analytics_revenue_contracts` | v1+ |
| `analytics` | `DELETE, GET, PATCH, PUT` | `/api/v1/analytics/revenue/contracts/<int:contrato_id>` | `api_v1_analytics_revenue_contract_item` | v1+ |
| `analytics` | `GET, POST` | `/api/v1/analytics/scales` | `api_analytics_escalas` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/strategic` | `api_analytics_estrategico` | v1+ |
| `analytics` | `GET` | `/api/v1/analytics/system-summary` | `api_analytics_resumo_sistema` | v1+ |
| `auditoria` | `GET` | `/api/v1/auditoria` | `api_auditoria` | v1+ |
| `auth` | `POST` | `/api/v1/auth/login` | `api_auth_login` | v1+ |
| `auth` | `POST` | `/api/v1/auth/logout` | `api_auth_logout` | v1+ |
| `auth` | `GET` | `/api/v1/auth/me` | `api_auth_me` | v1+ |
| `auth` | `POST` | `/api/v1/auth/refresh` | `api_auth_refresh` | v1+ |
| `configuracao` | `GET` | `/api/v1/configuracao` | `api_config_get` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/atalhos` | `api_config_shortcuts_post` | v1+ |
| `configuracao` | `GET` | `/api/v1/configuracao/backup-events` | `api_backup_events` | v1+ |
| `configuracao` | `GET` | `/api/v1/configuracao/backup-policy` | `api_config_backup_get` | v1+ |
| `configuracao` | `PUT` | `/api/v1/configuracao/backup-policy` | `api_config_backup` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/backup/upload` | `api_backup_upload` | v1+ |
| `configuracao` | `GET` | `/api/v1/configuracao/backups` | `api_backups_list` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/backups` | `api_backup` | v1+ |
| `configuracao` | `GET` | `/api/v1/configuracao/backups/<path:filename>/download` | `api_backup_download` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/backups/<path:filename>/restore` | `api_v1_backup_restore` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/busca-cep` | `api_v1_busca_cep` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/busca-cnpj` | `api_v1_busca_cnpj` | v1+ |
| `configuracao` | `PATCH` | `/api/v1/configuracao/caminhos` | `api_config_paths_post` | v1+ |
| `configuracao` | `GET, POST, PUT` | `/api/v1/configuracao/empresa` | `api_empresa` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/feriados` | `api_v1_feriados_post` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/feriados-importar` | `api_v1_feriados_importar` | v1+ |
| `configuracao` | `GET` | `/api/v1/configuracao/feriados/<int:ano>` | `api_v1_feriados_get` | v1+ |
| `configuracao` | `DELETE` | `/api/v1/configuracao/feriados/<string:data>` | `api_v1_feriados_delete` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/full-backup/create` | `api_full_backup_create` | v1+ |
| `configuracao` | `GET` | `/api/v1/configuracao/full-backup/download/<path:filename>` | `api_full_backup_download` | v1+ |
| `configuracao` | `GET` | `/api/v1/configuracao/full-backup/list` | `api_full_backup_list` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/full-backup/restore` | `api_full_backup_restore` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/full-backup/restore/cancel` | `api_full_backup_restore_cancel` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/full-backup/upload` | `api_full_backup_upload` | v1+ |
| `configuracao` | `GET, POST` | `/api/v1/configuracao/jobs` | `api_jobs` | v1+ |
| `configuracao` | `GET, PUT` | `/api/v1/configuracao/jornada` | `api_config_jornada` | v1+ |
| `configuracao` | `POST` | `/api/v1/configuracao/servico/reiniciar` | `api_servico_reiniciar` | v1+ |
| `configuracao` | `GET, PUT` | `/api/v1/configuracao/time-bank-policy` | `api_banco_horas_politica` | v1+ |
| `conta` | `PUT` | `/api/v1/conta/senha` | `api_v1_conta_senha` | v1+ |
| `dashboard` | `GET` | `/api/v1/dashboard` | `api_v1_dashboard` | v1+ |
| `dashboard` | `GET` | `/api/v1/dashboard/month-climate` | `api_v1_dashboard_month_climate` | v1+ |
| `dispositivos` | `GET, POST` | `/api/v1/dispositivos` | `api_v1_dispositivos_0` | v1+ |
| `dispositivos` | `DELETE` | `/api/v1/dispositivos/<int:dispositivo_id>` | `api_v1_dispositivos_2` | v1+ |
| `dispositivos` | `PATCH` | `/api/v1/dispositivos/<int:dispositivo_id>` | `api_v1_dispositivos_1` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/<int:dispositivo_id>/comandos/sincronizacao` | `api_v1_dispositivos_7` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/<int:dispositivo_id>/credenciais` | `api_v1_dispositivos_6` | v1+ |
| `dispositivos` | `PATCH` | `/api/v1/dispositivos/<int:dispositivo_id>/gps` | `api_v1_dispositivos_4` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/<int:dispositivo_id>/revogacao` | `api_v1_dispositivos_3` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/<int:dispositivo_id>/sincronizacoes/solicitacoes` | `api_v1_dispositivos_10` | v1+ |
| `dispositivos` | `PATCH` | `/api/v1/dispositivos/<int:dispositivo_id>/terminal` | `api_v1_dispositivos_5` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/apks/atualizacoes` | `api_v1_dispositivos_43` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/apks/atualizacoes/download` | `api_v1_dispositivos_44` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/apks/download` | `api_v1_dispositivos_42` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/apks/historico` | `api_v1_dispositivos_38` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/apks/release` | `api_v1_dispositivos_39` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/apks/release/aceites` | `api_v1_dispositivos_41` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/apks/release/simulacoes` | `api_v1_dispositivos_40` | v1+ |
| `dispositivos` | `GET, POST` | `/api/v1/dispositivos/batidas` | `api_v1_dispositivos_24` | v1+ |
| `dispositivos` | `DELETE` | `/api/v1/dispositivos/batidas/<int:batida_id>` | `api_v1_dispositivos_30` | v1+ |
| `dispositivos` | `PATCH` | `/api/v1/dispositivos/batidas/<int:batida_id>/revisao` | `api_v1_dispositivos_29` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/batidas/hoje` | `api_v1_dispositivos_27` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/batidas/lote` | `api_v1_dispositivos_25` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/batidas/recibos` | `api_v1_dispositivos_26` | v1+ |
| `dispositivos` | `GET, POST` | `/api/v1/dispositivos/biometrias` | `api_v1_dispositivos_20` | v1+ |
| `dispositivos` | `DELETE` | `/api/v1/dispositivos/biometrias/<int:funcionario_id>` | `api_v1_dispositivos_23` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/biometrias/<int:funcionario_id>/foto` | `api_v1_dispositivos_22` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/biometrias/cadastro-quiosque` | `api_v1_dispositivos_21` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/comandos/sincronizacao/<token>/resultado` | `api_v1_dispositivos_9` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/comandos/sincronizacao/proximo` | `api_v1_dispositivos_8` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/comparacao` | `api_v1_dispositivos_45` | v1+ |
| `dispositivos` | `GET, POST` | `/api/v1/dispositivos/diagnosticos` | `api_v1_dispositivos_28` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/divergencias-mapeamento` | `api_v1_dispositivos_31` | v1+ |
| `dispositivos` | `PATCH` | `/api/v1/dispositivos/divergencias-mapeamento/<int:batida_id>` | `api_v1_dispositivos_32` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/eventos` | `api_v1_dispositivos_35` | v1+ |
| `dispositivos` | `GET, POST` | `/api/v1/dispositivos/funcionarios` | `api_v1_dispositivos_13` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/funcionarios/<int:funcionario_id>/foto` | `api_v1_dispositivos_16` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/funcionarios/<int:funcionario_id>/revogacao` | `api_v1_dispositivos_15` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/funcionarios/terminal` | `api_v1_dispositivos_14` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/mesclas` | `api_v1_dispositivos_47` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/mesclas/simulacao` | `api_v1_dispositivos_46` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/offline/modelos/<model_id>` | `api_v1_dispositivos_19` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/offline/provisionamentos` | `api_v1_dispositivos_18` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/pareamentos` | `api_v1_dispositivos_17` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/reconhecimento` | `api_v1_dispositivos_33` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/resumo` | `api_v1_dispositivos_34` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/sincronizacoes` | `api_v1_dispositivos_36` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/sincronizacoes/comandos` | `api_v1_dispositivos_11` | v1+ |
| `dispositivos` | `POST` | `/api/v1/dispositivos/sincronizacoes/comandos/<int:comando_id>/resultado` | `api_v1_dispositivos_12` | v1+ |
| `dispositivos` | `GET` | `/api/v1/dispositivos/sincronizacoes/logs` | `api_v1_dispositivos_37` | v1+ |
| `docs` | `GET` | `/api/docs` | `flasgger.apidocs` | documentacao |
| `folha` | `POST` | `/api/v1/folha/calculos` | `api_v1_folha_gravar` | v1+ |
| `folha` | `POST` | `/api/v1/folha/calculos/<int:calculo_id>/<acao>` | `api_v1_folha_avancar` | v1+ |
| `folha` | `POST` | `/api/v1/folha/configuracao/<acao>` | `api_v1_folha_configuracao` | v1+ |
| `folha` | `POST` | `/api/v1/folha/dependentes/<int:dependente_id>/encerrar` | `api_v1_folha_dependente` | v1+ |
| `folha` | `POST` | `/api/v1/folha/funcionarios/<int:funcionario_id>/<acao>` | `api_v1_folha_funcionario` | v1+ |
| `folha` | `POST` | `/api/v1/folha/lancamentos/<int:lancamento_id>/<acao>` | `api_v1_folha_lancamento` | v1+ |
| `folha` | `POST` | `/api/v1/folha/mes` | `api_v1_folha_mes` | v1+ |
| `folha` | `POST` | `/api/v1/folha/tabelas` | `api_v1_folha_tabelas` | v1+ |
| `folha` | `POST` | `/api/v1/folha/tabelas/<int:tabela_id>/conferir` | `api_v1_folha_tabela_conferir` | v1+ |
| `funcionarios` | `GET, POST` | `/api/v1/funcionarios` | `api_v1_employees_collection` | v1+ |
| `funcionarios` | `DELETE, GET, PATCH, PUT` | `/api/v1/funcionarios/<int:fid>` | `api_v1_employee_resource` | v1+ |
| `funcionarios` | `DELETE, GET, PUT` | `/api/v1/funcionarios/<int:fid>/foto` | `api_v1_employee_photo` | v1+ |
| `funcionarios` | `GET` | `/api/v1/funcionarios/<int:fid>/login` | `api_v1_employee_login` | v1+ |
| `funcionarios` | `GET` | `/api/v1/funcionarios/<int:fid>/time-bank` | `api_v1_employee_time_bank` | v1+ |
| `funcionarios` | `POST` | `/api/v1/funcionarios/<int:fid>/time-bank-adjustments` | `api_v1_employee_time_bank_adjustments` | v1+ |
| `funcionarios` | `GET` | `/api/v1/funcionarios/<int:fid>/timeline` | `api_v1_employee_timeline` | v1+ |
| `funcionarios` | `GET, PUT` | `/api/v1/funcionarios/<int:fid>/turnos` | `api_v1_funcionario_turnos` | v1+ |
| `funcionarios` | `POST, PUT` | `/api/v1/funcionarios/form` | `api_v1_employee_form_create` | v1+ |
| `funcionarios` | `GET` | `/api/v1/funcionarios/turnos/pendentes` | `api_v1_turnos_pendentes` | v1+ |
| `logs` | `GET` | `/api/v1/logs` | `api_logs_get` | v1+ |
| `logs` | `GET` | `/api/v1/logs/estatisticas` | `logs_stats` | v1+ |
| `logs` | `GET` | `/api/v1/logs/exportacao.csv` | `export_logs` | v1+ |
| `notifications` | `GET` | `/api/v1/notifications` | `api_v1_notifications` | v1+ |
| `notifications` | `POST` | `/api/v1/notifications/dismiss` | `api_v1_notifications_dismiss` | v1+ |
| `perfis-permissao` | `GET` | `/api/v1/perfis-permissao` | `api_v1_permission_profiles` | v1+ |
| `permissoes` | `GET` | `/api/v1/permissoes` | `api_v1_permissions_catalog` | v1+ |
| `ponto` | `GET` | `/api/v1/ponto` | `api_v1_ponto_get` | v1+ |
| `ponto` | `POST` | `/api/v1/ponto` | `api_v1_ponto_post` | v1+ |
| `ponto` | `POST` | `/api/v1/ponto/avisos/confirmar` | `api_ponto_avisos_confirmar` | v1+ |
| `ponto` | `POST` | `/api/v1/ponto/importacoes` | `api_v1_ponto_import_apply` | v1+ |
| `ponto` | `POST` | `/api/v1/ponto/importacoes/preview` | `api_v1_ponto_import_preview` | v1+ |
| `ponto` | `GET` | `/api/v1/ponto/inconsistencias` | `api_v1_ponto_inconsistencies` | v1+ |
| `ponto` | `GET` | `/api/v1/ponto/marcacoes/historico` | `api_v1_ponto_history` | v1+ |
| `ponto` | `GET` | `/api/v1/ponto/pendencias` | `api_v1_ponto_pending` | v1+ |
| `portal` | `GET, POST` | `/api/v1/portal/admin/notices` | `api_v1_portal_admin_notices` | v1+ |
| `portal` | `DELETE, PATCH` | `/api/v1/portal/admin/notices/<int:notice_id>` | `api_v1_portal_admin_notice_item` | v1+ |
| `portal` | `GET` | `/api/v1/portal/avisos` | `api_v1_portal_avisos` | v1+ |
| `portal` | `GET` | `/api/v1/portal/banco-horas` | `api_v1_portal_banco_horas` | v1+ |
| `portal` | `GET` | `/api/v1/portal/central` | `api_v1_portal_central` | v1+ |
| `portal` | `GET` | `/api/v1/portal/contestacoes` | `api_v1_portal_contestacoes_historico` | v1+ |
| `portal` | `POST` | `/api/v1/portal/contestacoes` | `api_v1_portal_espelho_contestar` | v1+ |
| `portal` | `GET` | `/api/v1/portal/contestacoes/periodo` | `api_v1_portal_espelho_contestacoes` | v1+ |
| `portal` | `GET` | `/api/v1/portal/documentos/justificativas/<int:justificativa_id>` | `api_v1_portal_justification_document` | v1+ |
| `portal` | `GET` | `/api/v1/portal/espelho` | `api_v1_portal_espelho` | v1+ |
| `portal` | `GET` | `/api/v1/portal/home` | `api_v1_portal_home` | v1+ |
| `portal` | `GET` | `/api/v1/portal/justificativas` | `api_v1_portal_justificativas_get` | v1+ |
| `portal` | `POST` | `/api/v1/portal/justificativas` | `api_v1_portal_justificativas_post` | v1+ |
| `portal` | `GET` | `/api/v1/portal/mes` | `api_v1_portal_mes` | v1+ |
| `portal` | `GET` | `/api/v1/portal/meus-dados` | `api_v1_portal_meus_dados` | v1+ |
| `portal` | `GET` | `/api/v1/portal/notificacoes` | `api_v1_portal_notificacoes` | v1+ |
| `portal` | `PATCH` | `/api/v1/portal/notificacoes/<int:nid>` | `api_v1_portal_notificacao_lida` | v1+ |
| `portal` | `GET` | `/api/v1/portal/onboarding` | `api_v1_portal_onboarding_get` | v1+ |
| `portal` | `PATCH` | `/api/v1/portal/onboarding` | `api_v1_portal_onboarding_patch` | v1+ |
| `portal` | `GET` | `/api/v1/portal/perfil` | `api_v1_portal_perfil` | v1+ |
| `portal` | `GET` | `/api/v1/portal/ponto/aceites` | `api_v1_portal_ponto_aceites` | v1+ |
| `portal` | `POST` | `/api/v1/portal/ponto/aceites/<int:aceite_id>` | `api_v1_portal_ponto_aceite` | v1+ |
| `portal` | `GET, POST` | `/api/v1/portal/ponto/avisos` | `api_v1_portal_ponto_avisos` | v1+ |
| `portal` | `POST` | `/api/v1/portal/ponto/batidas` | `api_portal_ponto_batidas` | v1+ |
| `portal` | `POST` | `/api/v1/portal/ponto/batidas/lote` | `api_portal_ponto_lote` | v1+ |
| `portal` | `POST` | `/api/v1/portal/ponto/batidas/recibos` | `api_portal_ponto_recibo` | v1+ |
| `portal` | `POST` | `/api/v1/portal/ponto/contexto` | `api_portal_ponto_contexto` | v1+ |
| `portal` | `POST` | `/api/v1/portal/ponto/diagnosticos` | `api_portal_ponto_diagnosticos` | v1+ |
| `portal` | `GET` | `/api/v1/portal/ponto/foto/<int:funcionario_id>` | `api_portal_ponto_foto` | v1+ |
| `portal` | `POST` | `/api/v1/portal/ponto/offline/modelos/<model_id>` | `api_portal_ponto_offline_modelo` | v1+ |
| `portal` | `POST` | `/api/v1/portal/ponto/offline/provisionar` | `api_portal_ponto_offline_provisionar` | v1+ |
| `portal` | `POST` | `/api/v1/portal/ponto/reconhecimento` | `api_portal_ponto_reconhecimento` | v1+ |
| `portal` | `DELETE, GET, POST` | `/api/v1/portal/privacidade` | `api_v1_portal_privacy` | v1+ |
| `portal` | `POST` | `/api/v1/portal/privacidade/ciencia` | `api_v1_portal_privacidade_ciencia` | v1+ |
| `portal` | `GET` | `/api/v1/portal/push/chave-publica` | `api_v1_portal_push_vapid_public` | v1+ |
| `portal` | `POST` | `/api/v1/portal/push/diagnostico` | `api_v1_portal_push_diagnostico` | v1+ |
| `portal` | `DELETE` | `/api/v1/portal/push/inscricoes` | `api_v1_portal_push_unsubscribe` | v1+ |
| `portal` | `POST` | `/api/v1/portal/push/inscricoes` | `api_v1_portal_push_subscribe` | v1+ |
| `portal` | `POST` | `/api/v1/portal/rh/documentos/<int:documento_id>` | `api_v1_portal_rh_documento` | v1+ |
| `portal` | `POST` | `/api/v1/portal/rh/equipamentos/<int:entrega_id>/ciencia` | `api_v1_portal_rh_ciencia` | v1+ |
| `portal` | `POST` | `/api/v1/portal/rh/ferias` | `api_v1_portal_rh_ferias` | v1+ |
| `portal` | `GET, POST` | `/api/v1/portal/solicitacoes-cadastrais` | `api_v1_portal_profile_requests` | v1+ |
| `portal` | `GET` | `/api/v1/portal/vales/ciencia` | `api_v1_portal_vales_ciencia_get` | v1+ |
| `portal` | `POST` | `/api/v1/portal/vales/ciencia` | `api_v1_portal_vales_ciencia_post` | v1+ |
| `relatorios` | `POST` | `/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/assinatura` | `api_v1_relatorio_assinar` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/assinatura/challenge` | `api_v1_relatorio_assinatura_challenge` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/assinatura/foto` | `api_v1_relatorio_assinatura_foto` | v1+ |
| `relatorios` | `POST` | `/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/fechamento/liberacao-aceite` | `api_v1_relatorio_liberar_aceite` | v1+ |
| `relatorios` | `POST` | `/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/fechamento/pago` | `api_v1_relatorio_marcar_pago` | v1+ |
| `relatorios` | `POST` | `/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/fechamento/revogacao-aceite` | `api_v1_relatorio_revogar_aceite` | v1+ |
| `relatorios` | `POST` | `/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/fechamento/transferencia` | `api_v1_relatorio_transferir` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/jornada` | `api_v1_jornada_resumo` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/aceites-eletronicos` | `api_v1_relatorio_aceites_eletronicos` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/ciencia/falhas` | `api_v1_relatorio_ciencia_falhas` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/contestacoes` | `api_v1_relatorio_contestacoes` | v1+ |
| `relatorios` | `PATCH` | `/api/v1/relatorios/contestacoes/<int:cid>` | `api_v1_relatorio_contestacoes_tratar` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/fechamentos/exportacao-contabil` | `api_v1_relatorio_export_contabil` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/fechamentos/guiado` | `api_v1_relatorio_fechamento_guiado` | v1+ |
| `relatorios` | `PUT` | `/api/v1/relatorios/fechamentos/guiado/etapas` | `api_v1_relatorio_fechamento_guiado_etapa` | v1+ |
| `relatorios` | `POST` | `/api/v1/relatorios/fechamentos/guiado/finalizacao` | `api_v1_relatorio_fechamento_guiado_finalizar` | v1+ |
| `relatorios` | `POST` | `/api/v1/relatorios/fechamentos/guiado/reabertura` | `api_v1_relatorio_fechamento_guiado_reabrir` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/fechamentos/pacote` | `api_v1_relatorio_pacote_fechamento` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/fechamentos/pacote-rh` | `api_v1_relatorio_pacote_rh` | v1+ |
| `relatorios` | `GET` | `/api/v1/relatorios/termo-ciencia` | `api_v1_relatorio_termo_ciencia` | v1+ |
| `rh` | `POST` | `/api/v1/rh/documentos` | `api_v1_rh_documentos` | v1+ |
| `rh` | `POST` | `/api/v1/rh/documentos/<int:documento_id>/<acao>` | `api_v1_rh_documento_decidir` | v1+ |
| `rh` | `POST` | `/api/v1/rh/equipamentos` | `api_v1_rh_equipamentos` | v1+ |
| `rh` | `POST` | `/api/v1/rh/equipamentos/entregas` | `api_v1_rh_entregas` | v1+ |
| `rh` | `POST` | `/api/v1/rh/equipamentos/entregas/<int:entrega_id>/<acao>` | `api_v1_rh_entrega_baixar` | v1+ |
| `rh` | `POST` | `/api/v1/rh/ferias` | `api_v1_rh_ferias` | v1+ |
| `rh` | `POST` | `/api/v1/rh/ferias/<int:ferias_id>/<acao>` | `api_v1_rh_ferias_decidir` | v1+ |
| `rh` | `POST` | `/api/v1/rh/locais` | `api_v1_rh_locais` | v1+ |
| `sessoes` | `DELETE` | `/api/v1/sessoes` | `api_v1_sessoes_delete_collection` | v1+ |
| `sessoes` | `GET` | `/api/v1/sessoes` | `api_v1_sessoes_list` | v1+ |
| `sessoes` | `DELETE` | `/api/v1/sessoes/<int:sid>` | `api_v1_sessoes_delete` | v1+ |
| `system` | `GET, POST` | `/api/v1/system/contingencies` | `api_v1_contingencies` | v1+ |
| `system` | `PATCH` | `/api/v1/system/contingencies/<int:item_id>` | `api_v1_contingency_item` | v1+ |
| `system` | `GET` | `/api/v1/system/events` | `api_system_events` | v1+ |
| `system` | `GET` | `/api/v1/system/health` | `system_health_alias` | v1+ |
| `system` | `GET` | `/api/v1/system/health/export` | `system_health_export` | v1+ |
| `system` | `GET` | `/api/v1/system/live` | `live` | v1+ |
| `system` | `GET` | `/api/v1/system/metrics` | `system_metrics` | v1+ |
| `system` | `GET` | `/api/v1/system/operations-summary` | `api_system_ops_summary` | v1+ |
| `system` | `GET` | `/api/v1/system/ready` | `ready` | v1+ |
| `system` | `GET` | `/api/v1/system/support-diagnostic` | `api_suporte_diagnostico` | v1+ |
| `system` | `GET, POST` | `/api/v1/system/telemetry` | `api_v1_system_telemetry` | v1+ |
| `trabalho` | `GET` | `/api/v1/trabalho` | `api_v1_work_center` | v1+ |
| `trabalho` | `PATCH` | `/api/v1/trabalho/<int:item_id>` | `api_v1_work_item` | v1+ |
| `trabalho` | `GET, PATCH` | `/api/v1/trabalho/solicitacoes-cadastrais/<int:request_id>` | `api_v1_work_profile_request` | v1+ |
| `usuarios` | `GET, POST` | `/api/v1/usuarios` | `api_v1_users_collection` | v1+ |
| `usuarios` | `DELETE, GET, PATCH, PUT` | `/api/v1/usuarios/<int:uid>` | `api_v1_user_resource` | v1+ |
| `usuarios` | `PUT` | `/api/v1/usuarios/<int:uid>/perfil-permissao` | `api_v1_user_permission_profile` | v1+ |
| `usuarios` | `GET, PUT` | `/api/v1/usuarios/<int:uid>/permissoes` | `api_v1_user_permissions` | v1+ |
| `vales` | `GET` | `/api/v1/vales` | `api_v1_vales_list` | v1+ |
| `vales` | `POST` | `/api/v1/vales` | `api_v1_vales_create` | v1+ |
| `vales` | `DELETE` | `/api/v1/vales/<int:vid>` | `api_v1_vales_delete` | v1+ |
| `vales` | `GET` | `/api/v1/vales/<int:vid>` | `api_v1_vales_get` | v1+ |
| `vales` | `PATCH, PUT` | `/api/v1/vales/<int:vid>` | `api_v1_vales_update` | v1+ |
