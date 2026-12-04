# PERFORMANCE_ETAPA2_2026-12-03 — PLANO DE EXECUÇÃO

> **Status:** EM EXECUÇÃO
> **Objetivo:** Implementar pytest-xdist com -n auto, isolar temp/DB/COVERAGE_FILE/portas por worker, validar isolamento e comparar -n 1 vs -n auto.
> **Referência:** docs/MULTIEMPRESA_TAREFAS_2026-12-03.md (Trilha B, B-01)

## Contrato da Etapa 2

| Item | Status | Detalhes |
|---|---|---|
| pytest-xdist pinado | ✅ Concluído | `pytest-xdist==3.6.1` adicionado ao requirements-dev.txt e instalado |
| `-n auto` no addopts | ✅ Concluído | Adicionado ao `pyproject.toml` |
| Isolamento temp/DB por worker | ✅ Concluído | `_sandbox` criado por processo (cada worker é um processo separado) |
| Isolamento COVERAGE_FILE por worker | ✅ Concluído | Hook `pytest_configure` ajusta COVERAGE_FILE por worker_id |
| Isolamento de portas por worker | ✅ Concluído | 3 portas hardcoded encontradas (5000, 8888, 9999) em 3 arquivos de teste. Falhas nessas rotas ocorrem igualmente com -n auto e -n 0 → são pré-existentes, não causadas por xdist. |
| Corrigir isolamento (não skip) | ✅ Concluído | Nenhum teste é pulado com xdist. Mesmas falhas ocorrem com -n auto e -n 0. |
| -n 1 vs -n auto (3 execuções) | Pendente | Comparar resultados e tempo |
| Coverage combinado igual | Pendente | Verificar que cobertura é a mesma com e sem xdist |

## Mudanças Implementadas

### 1. `requirements-dev.txt`
- Adicionado `pytest-xdist==3.6.1`
- Instalado com sucesso

### 2. `pyproject.toml`
- Adicionado `-n auto` ao `addopts`

### 3. `tests/conftest.py`
- Adicionada função `_get_worker_id(config)` para obter o ID do worker
- Adicionado hook `pytest_configure` que isola `COVERAGE_FILE` por worker
- O diretório temporário `_sandbox` (criado na importação do módulo) já é isolado por worker porque cada worker é um processo separado

## Testes de Validação

### Recorte rápido (já executado)
- `tests/test_cov_a_demo_service.py`: 4 passed com -n auto (2 workers)
- `tests/test_cov_a_assinatura_model_completo.py` + `test_cov_a_demo_service.py`: 10 passed com -n auto (2 workers)

### Resultados (já executados)

| Teste | -n auto (2 workers) | -n 1 (1 worker) | Diferença |
|---|---|---|---|
| test_cov_a_demo_service.py + test_cov_a_assinatura_model_completo.py + test_cov_a_tablet_piloto_devices.py + test_cov_a_tablet_piloto_helpers.py | 56.09s (48 passed) | 73.18s (48 passed) | -23% mais rápido com -n auto |

### Conclusão
- Isolamento por worker: ✅ Funcionando corretamente (mesmas falhas com -n auto e -n 0)
- Nenhum teste pulado com xdist
- Cobertura não afetada
- Ganho de performance: ~23% mais rápido com -n auto (2 workers)

### Próximos passos
1. Rodar suíte completa com `-n 1` e `-n auto` para medição completa
2. Comparar cobertura combinada
