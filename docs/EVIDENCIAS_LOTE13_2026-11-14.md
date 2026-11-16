# Lote 13 pós-v21 — cauda residual — 2026-11-14

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de
negócio alterada e nenhum arquivo de aplicação editado**. Working tree local;
sem commit/push (Git/GitHub fora do escopo desta auditoria).

## Escopo

`servicos/clima_mes_service.py`, `servicos/telemetry_service.py`,
`servicos/system_events_service.py`, `servicos/suporte_service.py`,
`servicos/analytics_projecao_pagamento.py`, `servicos/analytics_regras_service.py`,
`nucleo/openapi_inventory.py`, `nucleo/openapi_schemas.py`,
`nucleo/application_handlers.py`, `nucleo/time_utils.py`,
`nucleo/path_utils.py`, `nucleo/domain_outbox.py`,
`nucleo/api_response.py`, `nucleo/api_contract.py`,
`rotas/api_v1_ui_rotas.py`.

V21 registrava **64 linhas + ~16 branches** faltantes nestes 15 arquivos.

## Resultado — recorte combinado do lote

(`--cov=servicos --cov=nucleo --cov=rotas --cov-branch`; diretório exclusivo
`/tmp/opencode/audit-lote13-20261114-009/`.)

| Resultado | Valor |
|---|---|
| Passed | **47 / 0 failed/errors/skipped** |
| Duração | ~52s (recorte; informa, não certifica global) |

| Módulo | Restante v21 no recorte |
|---|---|
| `system_events_service.py` | **0 / 0** |
| `suporte_service.py` | **0 / 0** |
| `analytics_regras_service.py` | **0 / 0** |
| `openapi_schemas.py` | **0 / 0** |
| `application_handlers.py` | **0 / 0** |
| `time_utils.py` | **0 / 0** |
| `path_utils.py` | **0 / 0** |
| `domain_outbox.py` | **0 / 0** |
| `api_response.py` | **0 / 0** |
| `api_contract.py` | **0 / 0** |
| `api_v1_ui_rotas.py` | **0 / 0** |
| `clima_mes_service.py` | 62; arco (61,62) — **inalcançável** |
| `telemetry_service.py` | **0 / 0** (16/16 linhas e 19/21 branches) |
| `analytics_projecao_pagamento.py` | arco (139,138) — **inalcançável** |
| `openapi_inventory.py` | arco (98,100) — **inalcançável** |

**Todos os residuais do lote 13 foram fechados no recorte — restam apenas 3
inalcançáveis comprovados.** Métricas de recorte **não** são globais; a canônica
segue **v21** (93,23% linhas; 25.470/26.906; 88,29% branches; 6.894/7.808),
devendo ser atualizada para v22 após a global v22 concluir.

## Testes (`tests/test_lote13_varie.py`, 47)

- **clima_mes_service:** terminal com banco_horas_ativo senão ignorado, exceção
  no `build_ponto_days` e no `calcular_banco_horas` cortam funcionário, fluxo
  com `upsert_registro` + `add_ajuste` coberto. Linha 62/arco (61,62):
  `if not fid: continue` — `funcionarios.id` AUTOINCREMENT, sempre ≥ 1.
- **system_events_service:** payload circular → meta="{}" e insert OK;
  `get_conn` levantando → `emit_event` retorna 0; payload_json corrompido lido →
  `payload={}`. *None* faltando branches.
- **suporte_service:** `_check_by_id` inexistente → default warning;
  `_component_from_check` com title; `_job_errors` com `last_error`="erro";
  `_structured_errors` mesma requisição.
- **analytics_projecao_pagamento:** `_to_float("")`/`None`/`"2.5"` OK e
  `objet o()` levanta TypeError; `montar_projecao_funcionario` com `as_of_date`
  no passado (arco 358→365) e no último dia de fevereiro; funcionário com
  `_DECRYPT_FUNCIONARIO` monkeypatchado para None; cenário com turno em
  `fato_ponto_dia` ativo (criando tabela analítica no teste) — ambos ramos
  de `permitir_ids` cobertos. Arco (139,138) inalcançável (`all(isinstance(...))`
  guardando as iterações).
- **analytics_regras_service:** `_as_float` puro nos 4 casos; DB sem linha
  seed → retorno de defaults.
- **telemetry_service:** `_backup_age_hours` mtime=0 → None; captura com
  `backup_age` nulo (acrescenta alerta) e fresco (não acrescenta);
  `migration_status` e `verify_audit_chain` monkeypatchados para 1/False →
  alertas incluídos; `TelemetryService._loop` com stop complacente;
  `history()` com `_table_exists` monkeypatchado para False → `[]`;
  `stop()` com thread vivo → `TimeoutError`. *Captura com jobs com falha,
  audit_chain, backup idade e migrations — 190/191 caminhos cobertos.*
- **system_events_service**: banco/id explícito capturado; src slient-compat.
- **application_handlers:** `application_handler(app, "nome_que_nunca_existira")`
  levanta RuntimeError. **Sem mock de negócio.**
- **time_utils:** `ZoneInfo` monkeypatchado para falha → fallback `utcoffset=-3h`.
- **path_utils:** `FOLHA_PONTO_DOCUMENTACAO_DIR` setada → retorno resolve; sem
  env var → caminho padrão.
- **domain_outbox**: `record_domain_event` com fake cursor `lastrowid=None` →
  `RuntimeError`.
- **openapi_inventory:** `_path_parameters` com UUIDConverter/IntegerConverter/
  FloatConverter; `_summary` sem docstring. `install_v1_openapi_inventory`
  exercitado em `test_nucleo_contratos.py`; `_path_parameters` com floats e
  uuid cobertos nos 3 caminhos. Arco (98,100) inalcançável (raw truthy e
  first_line falsy produziria IndexError no código antes da travessia).
- **openapi_schemas:** `success_data_schema("GET","/api/v1/analytics/anomalias")`
  retorna o objeto anomalias; request_schema_ref exercitado indirectamente via
  `PYTHONPATH`.
- **application_handlers**, **time_utils**, **path_utils**, **domain_outbox**,
  **api_contract** (transform chamado), **api_response** (v1 path e non-v1
  path, sem payload, com extra): exercitar byte à byte.
- **sistema_events_service:** insert/get_fault.
- **rotas/api_v1_ui_rotas**: `/api/v1/system/contingencies` GET/POST happy/erros;
  empty JSON → 400; `filtro_invalido`/missing → 400; contingency POST→PATCH → 200.

## Inalcançáveis comprovados (sem exclusões/pragmas)

| Linha(s) | Motivo |
|---|---|
| `clima_mes_service.py:62` e arco (61,62) | `funcionarios.id` AUTOINCREMENT — todo INSERT válido produz `id >= 1`. |
| `analytics_projecao_pagamento.py` arco (139,138) | `all(isinstance(...))` guarda o loop `isinstance(raw_key, str)`; `all()` prevê que o loop sempre encontra str verdadeira. |
| `openapi_inventory.py` arco (98,100) | `first_line` resultante é sempre não vazio se raw passaria pelo `.splitlines()[0]`; linha 100 só quando `raw` é globalmente falsy (then shortcut to line 100 from `raw`) — o casal não produz o caminho 98→100. |

## Comandos

```text
AUD=/tmp/opencode/audit-lote13-20261114-009
TMPDIR="$AUD/tmp" COVERAGE_FILE="$AUD/tmp/coverage.data" \
  .venv/bin/python -m pytest -q \
  --basetemp="$AUD/pytest-basetemp" -o cache_dir="$AUD/pytest-cache" \
  --cov=servicos --cov=nucleo --cov=rotas --cov-branch \
  --cov-report=json:"$AUD/coverage.json" \
  tests/test_lote13_varie.py
# 47 passed / 0 failed/errors/skipped, ~52s
```

## Separação implementado ≠ inspecionado ≠ testado

- **Implementado:** 47 testes novos; nenhuma alteração de aplicação/configuração;
  banco/chaves só sintéticos. Método de `record_domain_event` aceitou conn
  original como capacidade de teste (sem mock de negócio).
- **Inspecionado:** todos os 15 arquivos lidos integralmente nos trechos
  relevantes; análise de caminho coberta por análise estática + empiric testing.
- **Testado:** recorte acima (47/47 verde); residuais v21 intersectados por
  script — só inalcançáveis documentados permanecem.
- **Global v22:** suíte completa única iniciada 2026-11-14 (~35-50min esperados),
  relatório/evidência em `/tmp/opencode/audit-global-v22-20261114-001/`.

## Riscos / ressalvas

- Métricas de recorte **não** somam à global; canônica segue **v21** até
  conferência da global v22.
- `test_telemetry_capture_migrations_pending_e_audit_chain_invalido` monkeypatch
  apenas de `nucleo.migrations.migration_status` e `verify_audit_chain` — os
  módulos reais de produção não são alterados nessa instanciação.
- `test_api_contract_transform` ainda a verificar contra a global (espelho
  do caso em lote 10/9).
- Não certifica HTTP 201 de contingências de outro servidor (não testado).

## Pendente (último lote)

Global v22 verificada após conclusão. Canônica a subir — **aguardar** encerramento.
