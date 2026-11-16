# Lote 12 pós-v21 — infra/segurança — 2026-11-14

Coordenador sequencial, sem agentes; dados sintéticos; **nenhuma regra de
negócio alterada e nenhum arquivo de aplicação editado**. Working tree local;
sem commit/push (Git/GitHub fora do escopo desta auditoria).

## Escopo

`nucleo/limite_pareamento.py`, `nucleo/security_headers.py`,
`nucleo/access_scope.py`, `nucleo/swagger_specs.py`, `nucleo/maintenance.py`,
`nucleo/structured_logger.py`, `servicos/security_monitor.py`,
`servicos/analytics_forecast_freshness.py`, `servicos/branding_service.py`,
`rotas/branding_rotas.py`.

V21 registrava **174 linhas + 66 branches** faltantes nestes 10 arquivos.

## Resultado — recorte combinado do lote

(`--cov=nucleo --cov=servicos --cov=rotas --cov-branch`; diretório exclusivo
`/tmp/opencode/audit-lote12-20261114-006/`.)

| Resultado | Valor |
|---|---|
| Passed | **54 / 0 failed/errors/skipped** |
| Duração | ~60s (informa, não certifica global) |

| Módulo | Restante v21 no recorte |
|---|---|
| `nucleo/limite_pareamento.py` | **0 / 0** |
| `nucleo/security_headers.py` | **0 / 0** |
| `nucleo/access_scope.py` | **0 / 0** |
| `nucleo/swagger_specs.py` | **0 / 0** |
| `nucleo/maintenance.py` | **0 / 0** |
| `nucleo/structured_logger.py` | **0 / 0** |
| `servicos/analytics_forecast_freshness.py` | **0 / 0** |
| `servicos/branding_service.py` | **0 / 0** |
| `rotas/branding_rotas.py` | **0 / 0** |
| `servicos/security_monitor.py` | 66; arco (65,66) — **inalcançável** |

**Todos os residuais do lote 12 foram fechados no recorte — resta apenas o
inalcançável comprovado.** Métricas de recorte **não** são globais; a canônica
segue **v21** (93,23% linhas; 25.470/26.906; 88,29% branches; 6.894/7.808).

## Testes (`tests/test_lote12_infra.py`, 54)

- **limite_pareamento:** `_env_bool` presente/default/verbal; cache de checagem
  duplo-checado via `_FakeLock`; URL do Redis presente/ausente/desabilitado via
  cliente fake (ping ✓); `registrar_sucesso` com e sem cliente Redis;
  `_shared_clear` exercitado via fake client com `deleted` registrado.
- **security_headers:** `request_is_secure` com Trust-Proxy + https forçado +
  HSTS + CSP off; `.wasm`/`.mjs` Content-Type; `g.proxy_origin_trusted` +
  CF-Visitor inválido; `register_security_headers` registra hook.
- **access_scope:** `EmployeeScope.empty`; `_normalize_scope` (setor vazio,
  funcionario "abc"/"-5"); `replace_user_scopes` usuário inexistente/tipo
  inválido/Funcionario inexistente/Setor inexistente; dedup de escopo e
  colapso global `[("global", "*")]`; `resolve_employee_scope` para
  `gestor_setor` sem escopos → mapa vazio + falha fechada.
- **swagger_specs:** módulo nunca importado anteriormente — importação direta
  executa todos os statements; asserções de contrato nas SPECS declarativas.
- **maintenance:** sobreposição entre duas `maintenance_window` → RuntimeError;
  esvaziamento de requisições ativas com `timeout=0.05` → `TimeoutError`.
- **structured_logger:** `status` desconhecido → convertido para `warning`;
  `get_conn` levantando → `log_event` False; `get_logs_recent`/`get_logs_count`
  filtrados por username/event_type/resource; `get_logs_recent`/`get_logs_count`
  com `get_conn` levantando → `[]`/`0`.
- **security_monitor:** `_create_alert` com alerta pré-existente → reuso do
  id; ponto com `integridade_hash` adulterado → alerta; `usuario_permissoes`
  com hash adulterado → alerta; `execute` do `with` com falha controlada via
  double de fronteira (`FROM registros_ponto`) → `[]`.
- **analytics_forecast_freshness:** `ensure_schema` com schema ausente →
  RuntimeError; `_safe_json` tipos; `salvar_premissas_cenarios` tipos inválidos
  + chave desconhecida + premissa `{"chave": "provavel"}` default; `_forecast_one_step`
  com base vazia; `_metric_validation` com actual zerado e com mape; `_actual_error`
  com actual 0/10; `registrar_snapshot` com alvo passado
  (`dados_suficientes=False` → None) e target futuro → id>0; `avaliar_snapshots_pendentes`
  com snapshot injetado via SQL + loader sintético → 1 avaliado; e com loader vazio → 0; `enriquecer_forecast(persist=False)` → sem snapshot_id; estado "erro" e "sincronizando"/"atrasado" de `obter_frescor_dados`.
- **branding_service + branding_rotas:** `_source_path` tenante e static,
  traversal de path, arquivo inexistente, env `FOLHA_PONTO_BRANDING_DIR` setado
  vs unset; `_version(None)` fallback e OSError; `ensure_branding_icons` com
  tenant/versions/manifest corrompido/transparente/sem bbox; `_fallback_image`
  e `_logo_image` com crop real (PIL); `/branding/icon-180.png` HTTP 200 e
  404 para nome inválido; `/tenant-logo/../x`/`nao-existe` → 404; tenant-logo
  sem env → 404; `get_empresa` levantando → 200.

## Inalcançável comprovado (sem exclusões/pragmas)

| Linha(s) | Motivo |
|---|---|
| `security_monitor.py:66` e arco (65,66) | `alertas_analytics.id` AUTOINCREMENT; INSERT válido sempre fornece `lastrowid`. |

## Comandos

```text
AUD=/tmp/opencode/audit-lote12-20261114-006
TMPDIR="$AUD/tmp" COVERAGE_FILE="$AUD/tmp/coverage.data" \
  .venv/bin/python -m pytest -q \
  --basetemp="$AUD/pytest-basetemp" -o cache_dir="$AUD/pytest-cache" \
  --cov=nucleo --cov=servicos --cov=rotas --cov-branch \
  --cov-report=json:"$AUD/coverage.json" \
  tests/test_lote12_infra.py
# 54 passed / 0 failed/errors/skipped, ~60s

.venv/bin/ruff check tests/test_lote12_infra.py    # OK
.venv/bin/python -m compileall -q tests/test_lote12_infra.py  # OK
```

## Separação implementado ≠ inspecionado ≠ testado

- **Implementado:** 54 testes novos; nenhuma alteração de aplicação/configuração;
  banco/chaves/fotos só sintéticos.
- **Inspecionado:** todos os 10 arquivos lidos nos trechos relevantes (ver
  listas numeradas no histórico dos lotes anteriores e nesta evidência).
- **Testado:** recorte acima (54/54 verde); residuais v21 intersectados por
  script — só resta o inalcançável documentado (`security_monitor.py:66`).

## Riscos / ressalvas

- Métricas de recorte **não** somam à global; canônica segue **v21**.
- A especificação Swagger nunca executava — importar o módulo cobre os statements,
  mas o contrato documental (não a regra de negócio) é o que é testado.
- `get_conn` substituído por double de fronteira apenas no caminho defensivo
  do `security_monitor` (falha de SELECT), asserts de retorno `[]`.
- `maintenance_window` preserva estado global por escopo do módulo — `unregister_request`
  garante limpeza ao fim de cada cenário.

## Pendente

Global v22 — **não iniciar sem autorização**. Lote 13 (cauda residual) ainda
não iniciado.
