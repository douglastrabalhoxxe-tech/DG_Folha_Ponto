# Evidência — Lote G6: registry Prometheus extraído de `create_app`

**Data:** 2026-12-02  
**Escopo:** criação de registry/contadores/gauges, sem mover hooks ou rota.

## Implementado

- Novo `nucleo/app_metrics.py` com:
  - `PrometheusMetrics` (registry, requests_total, request_duration_seconds,
    active_requests);
  - `build_prometheus_metrics()` criando os objetos na mesma ordem do boot;
  - `_register_sqlite_connections_gauge`, reexportado explicitamente por `app.py`
    para preservar o contrato do F3.
- `create_app` usa `metrics.registry`, `metrics.requests_total`,
  `metrics.request_duration_seconds` e `metrics.active_requests` nos mesmos hooks
  definidos em `app.py`.

Os hooks `_prometheus_before_request` e `_prometheus_after_request`, a rota
`/metrics`, sua permissão e a ordem de execução não foram movidos. Por isso o
snapshot de `create_app` permanece válido.

## Testado

### Recorte principal

`test_g6_app_metrics_extraction` + F3 + auth guard + snapshot + app/lote7:
**27 passed em 67,97 s**.

- Incrementos reais em `active_requests` e `requests_total`, observação de
  duração e scrape real com `generate_latest`.
- `folha_ponto_sqlite_connections` continua presente.
- `app_module._register_sqlite_connections_gauge is
  nucleo.app_metrics._register_sqlite_connections_gauge`.

### Regressão de app

`test_app_cobertura` + `test_cob_app_py` + `test_cob_app_auth` + headers
estáticos: **53 passed em 44,66 s**.

### Estática

- Ruff: **All checks passed**.
- `compileall`: aprovado.
- O reexport passou por atribuição explícita de módulo; nenhum `noqa` ou
  `__all__` restritivo foi usado.

Backups: `.opencode/safety/g6-app-metrics-20261202/`.

## Limites

- As métricas foram verificadas com registry sintético e testes Flask; nenhum
  servidor operacional foi iniciado ou consultado.
- Não houve suíte global nem alteração em regra de negócio, autenticação ou
  autorização.
