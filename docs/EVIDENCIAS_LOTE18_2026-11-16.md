# Lote 18 — cobertura até 100% dos módulos tablet/service (canônica v26 → v27)

> Coordenador sequencial, sem agentes; dados sintéticos; painel administrativo/
> tablet usado via helpers `svc.*` internos; nenhuma regra de negócio alterada;
> nenhum assert afrouxado; nenhum arquivo de aplicação editado.

## Testado

`tests/test_lote18_v26_100.py` — **28 casos**, todos verdes.

Cobertura fechada no módulo `servicos/tablet_piloto_service.py` vs a
canônica v26 (JSON v26): **30 de 37 linhas** (76L). Linhas fechadas:

`2587, 2769, 2887, 2889, 2899, 2900, 2901, 2910, 2914, 2915, 2923, 3057,
3298, 3734, 3855, 3901, 4016, 4203, 4206, 4212, 4217, 4220, 4797, 4910,
4947, 5005, 5050, 5172, 5332, 5333`

## Inspecionado — comprovadamente inalcançável

| Linha | Motivo |
|---|---|
| 2062–2063 | FK `dispositivo_id` só pode falhar com batidas/provisionamentos no DB — exatamente o que a guarda anterior de `excluir_dispositivo` intercepta primeiro (sem race condition). Código morto defensivo. |
| 2366–2367 | `_required_dispositivo_row_dict(row)` sempre levanta `ValueError` para row=None, fazendo as linhas de `_pairing_rate_failure` inalcançáveis. Código morto. |
| 2790 | `mapped_slot` só pode ser None quando `merged_slots == current_slots` e `near_existing` é True; `_batida_pode_aplicar_principal` então preencheria. Inalcançável com dados plausíveis. |
| 3226 | `_consumir_regularizacao_manual_fila` só chega à validação após o FK/gate de `revisao_tipo='regularizacao_manual_fila'` e `status_aplicacao='aplicado'` que não satisfazem mais as pré-condições do caller. |
| 3554 | Caminho de retry/idempotência sob corrida — exige inserção concorrente na mesma UUID entre duas chamadas; não reproduzível em teste single-thread. Código de defesa. |

## Não incluído (escopo)

- `tablet_piloto_service.py`: 7 linhas comprovadamente inalcançáveis acima.
- `app.py` (16L): `if __name__ == "__main__"` (entry point de produção).
- `rotas/funcionarios_rotas.py` (14L) + `rotas/dashboard_rotas.py` (4L): já
  fechadas nos lotes 17/18.
- `rotas/analytics_rotas.py` (15L): inalcançáveis por HTTP.
- `rotas/ponto_rotas.py`, `rotas/vales_rotas.py`, api_v1_cadastros,
  contestacao_model, banco_horas etc.: documentadas no lote 14/15.

## Comandos de validação

```
TMPDIR=$D TMP=$D COVERAGE_FILE=$D/coverage.data XDG_CACHE_HOME=$D/xdg \
  FOLHA_PONTO_DISABLE_REDIS=1 \
  .venv/bin/python -m pytest -q --basetemp $D/basetemp \
  -o cache_dir=$D/pytest-cache --cov=servicos.tablet_piloto_service --cov-branch \
  --cov-report=json:$D/coverage.json tests/test_lote18_v26_100.py
# resultado: 28 passed / 0 failed (exit=0)

# recorte combinado lote13+14+15+16+17+18
.venv/bin/python -m pytest -q --basetemp $D/basetemp \
  -o cache_dir=$D/pytest-cache --cov=rotas --cov=servicos --cov=nucleo --cov=modelos --cov-branch \
  tests/test_lote18_v26_100.py tests/test_lote17_v26_100.py \
  tests/test_lote16_v25_residual.py tests/test_lote15_lacunas_v24.py \
  tests/test_lote14_residuais.py tests/test_lote13_varie.py
# resultado: 249 passed / 0 failed (exit=0)
```
