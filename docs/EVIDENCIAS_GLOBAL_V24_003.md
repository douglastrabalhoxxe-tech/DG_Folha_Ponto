# GLOBAL v24 — terceira tentativa (003) — NÃO APROVADA

**Não é verde, não é canônica, não subiu `docs/coverage.json`.**

- **2806 passed / 2 failed / 0 errors / 0 skipped**, duração **~1:13:41**;
  fontes CONGELADAS (`changed_sources=[]`; ver `sources_before/after.json`
  em `/tmp/opencode/audit-global-v24-20261115-003/`).
- Artefatos preservados (não canônicos):
  `/tmp/opencode/audit-global-v24-20261115-003/pytest.log` e cópias
  `coverage_full_2026-11-15_v24.json.attempt3` /
  `pytest_full_2026-11-15_v24.xml.attempt3` no mesmo diretório; os caminhos
  finais em `docs/coverage_full_2026-11-15_v24.json` /
  `docs/pytest_full_2026-11-15_v24.xml` estão sendo reutilizados pela
  tentativa 4.

## Falhas

1. `tests/test_jobs_service_cobertura.py::test_process_next_job_sem_jobs`
   — `assert svc.process_next_job() is None` recebeu `1`. Na medição
   global, a medição encontrou a fila `job_queue` não vazia no banco
   fresco do teste; a fila é processo-global (`set_db_path_for_testing`),
   então resíduos de outro teste na mesma sessão podem aparecer nele.
2. `tests/test_lote14_residuais.py::test_jobs_lease_perdido_na_conclusao`
   — `assert int(reclaimed["id"]) == job_id` recebeu `reclaimed["id"] == 2`.
   O job sintético do teste (`job_id=1`) teve o lease roubado por
   `claimed_by='outro-worker'` (cenário intencional); durante a janela de
   ~16s de `_execute_job`, a fila do banco fresco acumulou uma linha
   `id=2` (prioridade 50), reivindicada antes do fixture do próprio
   teste. Ambos os casos são **poluição entre testes no processo**, não
   defeito da aplicação; nenhuma regra de ponto, autorização ou cripto
   foi alterada; `servicos/jobs_service.py` não foi tocado.

## Correção (somente cenários, sem relaxar assertions)

- `tests/test_jobs_service_cobertura.py`: esvaziar `job_queue` logo após a
  montagem do `_db`, estabelecendo a pré-condição "fila vazia" do cenário.
- `tests/test_lote14_residuais.py` (`test_jobs_lease_perdido_na_conclusao`):
  esvaziar `job_queue` antes do arranjo **e**, antes do reclaim, remover
  linhas `id <> job_id` e zerar `retry_after`/`scheduled_for` do job do
  próprio teste (atraso de retry considerado decorrido), de modo que a
  reivindicação seja determinística mesmo com injeção de linhas durante a
  janela de execução.
- Asserções do contrato (`resultado == job_id`, `status != 'completed'`,
  `attempts >= 2`, `reclaimed["id"] == job_id`) permanecem intactas.

## Verificação pós-correção

- Recorte combinado (`test_jobs_service_cobertura.py`,
  `test_jobs_service_lote7.py`, `test_lote13_varie.py`,
  `test_lote14_residuais.py`): **192 passed / 0 failed** (~4:25), artefatos
  em `/tmp/opencode/audit-lote14-jobs-check-20261115-004/`.
- Três execuções standalone repetidas dos dois testes afetados: verdes.
- Ruff e compileall dos dois arquivos alterados: OK.
- Nenhuma fonte de aplicação alterada; canônica permanece **v23**.
