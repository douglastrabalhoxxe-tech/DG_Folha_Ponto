# Plano de cobertura 100% — lotes 6 a 13 (pós-v20)

Fonte: `docs/coverage_full_2026-11-12_v20.json` (falhas por arquivo) e recortes
pós-merges dos lotes 1–5 (linhas fechadas comprovadamente):
`rotas/relatorios_rotas.py` 67→0, `rotas/config_rotas.py` 88→2,
`rotas/funcionarios_rotas.py` 85→16, `rotas/vales_rotas.py` 74→3,
`rotas/dashboard_rotas.py` 67→57, `rotas/analytics_rotas.py` 65→48,
`rotas/api_v1_cadastros_rotas.py` 73→6,
`servicos/backup_service.py` 68→0, `servicos/contingencia_service.py` 71→0,
`servicos/fechamento_guiado_service.py` 70→0,
`servicos/monitoring_service.py` 43→0,
`servicos/kpi_service.py` 40→0, `servicos/jobs_service.py` 41→30,
`servicos/cache_service.py` 56→0,
`nucleo/signature_photo_crypto.py` 75→8,
`nucleo/anexos_seguranca.py` 24→0,
`nucleo/field_crypto.py` 19→0, `nucleo/security_integrity.py` 18→0,
`nucleo/migrations.py` 29→0, `nucleo/database.py` 43→5,
`modelos/usuarios_model.py` 31→0, `modelos/auditoria_model.py` 27→0,
`modelos/sessoes_model.py` 23→0, `modelos/vales_model.py` 21→0.

Restante estimado (v20 + recortes): **~1.400 linhas** em ~73 arquivos.

## Estratégia

- cada lote vira um PR aberto no GitHub, em sequência especialista
  (coordenador sequencial, sem agentes, dados sintéticos);
- nenhuma regra de negócio ou aplicação é alterada;
- canônica continua **v20** até a **global v21** medir o estado final;
- ramos comprovadamente inalcançáveis documentados (sem exclusões/pragmas).

## Distribuição por lote (contando lacunas v20 abertas)

| Lote | Arquivos | Meta (~linhas) | Tema |
|---|---|---|---|
| **6** | analytics_service, analytics_model, analytics_anomalias, analytics_cockpit, analytics_comercial, analytics_workflow_service, analytics_anomalias_service, analytics_risco_trabalhista, analytics_projecao_pagamento, analytics_regras_service, analytics_dashboard_financeiro, analytics_common | ~240 | Analytics |
| **7** | app.py (67) + servicos/jobs_service.py (30) | ~97 | Boot/jobs |
| **8** | tablet_piloto_service, tablet_piloto_db, tenant_provisioning_rotas, tenant_provisioning_service, tablet_rotas (3) | ~172 | Tablets & provisionamento |
| **9** | central_trabalho_service, funcionario_timeline_service, ponto_import_service, ponto_origem_service, banco_horas_service, ponto_integrity, facial_cleanup_service, backup_model (4) | ~258 | Ponto/central |
| **10** | portal_ponto_rotas, trabalho_rotas, api_v1_relatorios_rotas, ponto_rotas (4), auth_rotas (3), auditoria_rotas, logs_rotas | ~118 | Rotas admin/portal |
| **11** | funcionarios_model, financeiro_model, contestacao_model, portal_onboarding_model, avisos_rh_model, ciencia_vales_model, ponto_model, backup_model | ~76 | Modelos |
| **12** | limite_pareamento, security_monitor, security_headers, access_scope, swagger_specs, maintenance, structured_logger, analytics_forecast_freshness, branding_service, branding_rotas | ~182 | Infra/segurança |
| **13** | clima_mes_service, telemetry_service, system_events_service, suporte_service (4), analytics_projecao_pagamento (6), analytics_regras_service (5), api_v1_ui_rotas, api_response, api_contract, path_utils, openapi_inventory, openapi_schemas, application_handlers, time_utils, domain_outbox, analytics_engine / demais pequenos | ~80 | Cauda residual |

## Regras de execução por lote

1. branch `feature/cobertura-loteN` a partir de `main`;
2. teste novo por linha/ramo alvo, com dados sintéticos e sessão real;
3. nenhum arquivo de aplicação alterado;
4. recorte por módulo + combinado do lote imediatamente verde;
5. PR aberto para revisão; nada é mesclado sem aprovação/usuário;
6. `AGENTS.md`/`CHANGELOG.md` atualizados no próprio PR;
7. linhas com cobertura impossível comprovada documentadas; sem exclusões novas;
8. canônica só sobe para a v21 após global 100% verde com fontes congeladas.
