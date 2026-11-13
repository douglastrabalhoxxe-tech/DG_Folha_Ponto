# Lote 13 — escopo e lacunas v20

analytics_rotas + dashboard_rotas + cauda

## Arquivos alvo

- `rotas/analytics_rotas.py`
- `rotas/dashboard_rotas.py`
- `servicos/clima_mes_service.py`
- `servicos/telemetry_service.py`
- `servicos/system_events_service.py`
- `servicos/suporte_service.py`
- `nucleo/api_response.py`
- `nucleo/api_contract.py`
- `nucleo/application_handlers.py`
- `nucleo/time_utils.py`
- `nucleo/openapi_inventory.py`
- `nucleo/openapi_schemas.py`
- `nucleo/path_utils.py`
- `nucleo/domain_outbox.py`
- `servicos/analytics_projecao_pagamento.py`
- `servicos/analytics_regras_service.py`
- `rotas/api_v1_ui_rotas.py`

## Definição de pronto

- 100% dos ramos/fontes do lote cobertos com dados sintéticos;
- nenhuma regra de negócio ou aplicação alterada;
- canônica continua **v20** até a global v21;
- lacunas inalcançáveis comprovadas documentadas, sem exclusões novas;
- PR aberta para revisão; nada entra na `main` sem sua aprovação.
