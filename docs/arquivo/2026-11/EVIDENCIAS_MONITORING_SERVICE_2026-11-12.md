# Evidências — lote monitoring_service (2026-11-12)

Módulo: `servicos/monitoring_service.py`. Coordenado, sequencial, sem agentes.

## Implementado

`tests/test_monitoring_service_cobertura.py` (**21 casos**): helpers puros
(`_object_mapping`, `_positive_number`, `_percentile`, `_file_snapshot`,
`_sqlite_file_accessible`, backup helpers, `_safe_text`/`_safe_details_keys` com
markers sensíveis, `_overall_status`, secrets, ttl caches), `_parse_external_targets`
com e sem `EXTERNAL_HEALTHCHECK_URLS`, `get_external_dependencies_status` com
urlopen sintético (200/URLError), erros recentes com banco sintético,
`_security_secret_snapshot`, `build_system_health_snapshot` e
`build_operational_readiness_snapshot` reais.

## Testado

- Standalone: **21/21 passed** (75,34% linhas, 60,91% branches no recorte).
- Combinado com `test_cob_monitoring_auth.py`: **26 passed, 24,00s** →
  **483/551 linhas (83,96%)**, **72/110 branches (65,45%)** (v17: 441/551, 54/110).
- Sem tráfego externo real (urlopen sintético). Ruff aprovado. Canônica segue **v17**.
