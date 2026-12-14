# Lote 9 pós-v21 — cobertura 100% (ponto_import, central_trabalho, banco_horas, integridade, timeline, origem, backup) — 2026-11-14

Coordenador sequencial, sem agentes; dados sintéticos; nenhuma regra de
negócio alterada; nenhum arquivo de aplicação editado neste lote de fechamento.
Working tree local; sem commit/push (Git/GitHub fora do escopo desta auditoria).

## Contexto

Recorte inicial do lote 9 (`audit-lote9-20261114-002`): 65 passed; 194 de 257
linhas v21 faltantes cobertas no recorte. Faltavam 63 linhas + 29 branches
mapeados por função nos 8 módulos (ver `docs/coverage_full_2026-11-13_v21.json`
cruzado com o recorte). Este fechamento adiciona `tests/test_lote9_residuais.py`
(28 cenários) cobrindo todos os residuais alcançáveis.

## Resultado — recorte combinado com os testes do lote

(`--cov=servicos --cov=nucleo --cov=modelos --cov-branch`; 5 arquivos; diretório
exclusivo `/tmp/opencode/audit-lote9-20261114-004`.)

| Resultado | Valor |
|---|---|
| Passed | **93 / 0 failed/errors/skipped** (65 + 28 novos) |
| Duração total | ~61s |

| Módulo | v21 faltante (linhas) | Recorte 004 | v21 faltante (branches) | Recorte 004 |
|---|---:|---|---:|---|
| `servicos/ponto_import_service.py` | 33 | **32 cobertas; 1 inalcançável** | 19 | **18 cobertas; 1 inalcançável** |
| `servicos/central_trabalho_service.py` | 5 | **5 cobertas (100%)** | 7 | **7 cobertas (100%)** |
| `servicos/banco_horas_service.py` | 5 | **3 cobertas; 2 inalcançáveis** | 6 | **4 cobertas; 2 inalcançáveis** |
| `nucleo/ponto_integrity.py` | 1 | inalcançável | 3 | **2 cobertas; 1 inalcançável** |
| `servicos/funcionario_timeline_service.py` | 0 | — | 2 | **2 cobertas** |
| `servicos/ponto_origem_service.py` | 0 | — | 1 | **1 coberta** |
| `modelos/backup_model.py` | 0 | — | 1 | **1 coberta** |
| `servicos/facial_cleanup_service.py` | 0 | 0 (87,5% branches no recorte) | 1 | **1 coberta** |

**Todos os residuais do lote 9 são agora ou cobertos no recorte ou comprovadamente
inalcançáveis abaixo.** Métricas de recorte **não** são globais; a canônica segue
**v21** (93,23% linhas; 25.470/26.906; 88,29% branches; 6.894/7.808).

Cobertura por módulo no recorte (apenas informativo; não é baseline global):

| Módulo | Linhas (recorte) | Branches (recorte) |
|---|---:|---:|
| `backup_model.py` | 48/48 | 8/10 |
| `ponto_integrity.py` | 120/123 | 31/34 |
| `banco_horas_service.py` | 202/246 | 73/94 |
| `central_trabalho_service.py` | 229/247 | 68/78 |
| `funcionario_timeline_service.py` | 352/366 | 93/104 |
| `ponto_import_service.py` | 225/327 | 60/110 |
| `ponto_origem_service.py` | 90/95 | 19/22 |
| `facial_cleanup_service.py` | 44/57 | 7/8 |

## Testes novos (`tests/test_lote9_residuais.py`, 28)

`ponto_import`: decode_import_bytes com objeto duck-typed sem encoding (double de
fronteira documentado) e `b"\x81"` real; preview com funcionário inativo
(`match_status=inactive`); `_match_funcionario` (relógio ambíguo, nome ausente,
exato único, primeiro nome/token, exato duplicado ambíguo, token ambíguo);
`_parse_import_text` (data sem segundos via tokens, tokens insuficientes, formato
ISO inválido); `save_expected_schedule_config` sem `[jornada]` (monkeypatch
`CONFIG_PATH`); `apply_import_items` acumula erros sem 500 (fid inválido; horário
inválido); `_time_to_seconds("07:XX")`; `_turnos_incompletos_from_slots` com FALTA;
`_merge_import_slots` com 6 slots cheios (loop completo → None → break);
`_calculate_import_extras` com data inválida; `_merge_observacao` concatenando base.

`central_trabalho`: `_collect_tablet` com batida sem fid (nullable, sem checagem
de escopo), fid ativo acessível e fid ativo fora do setor (gestor Operacao ×
Financeiro) → escopo real via `resolve_employee_scope`; `_collect_operational`
com `backup_encryption_configured=True` monkeypatchado e `backup_eventos` real
(fresco) → sem item `backup:stale`; `update_work_item` com
`AFTER UPDATE ... DELETE` (trigger sintética) → linha some após commit →
releitura → `RuntimeError("Item atualizado nao foi reencontrado.")`.

`banco_horas`: validade negativa em `banco_horas_config` (−3 → 6/12); crédito
abate devedor com `restante_mov == 0` (arco 422→374); débito com quebra no laço
FIFO (`restante <= 0`, arco 456→457); movimento zero com ajuste com `pass`
(caminho `elif aj != 0`).

`ponto_integrity`: `decrypt_ponto_row` sem chave `observacao` (arco 122→124);
`migrate_ponto_integrity` com observacao vazia e hash íntegro — nada muda
(arco 190→199) com leitura real de volta do banco.

`funcionario_timeline`: `registros_ponto` com 6 slots vazios inserido por SQL
bruto (upsert apagaria a linha) → detalhe "Dia registrado sem observação.";
`_formatar_auditoria` com `alteracoes` = [não-Mapping, Mapping] → item não-Mapping
ignorado (arco 799→798).

`ponto_origem`: `descricao_origem` com `obra_local` sem `dispositivo_nome`
(arco 262→264).

`backup_model`: `ultimo_backup_evento(tipo="geracao", status=None)` sem filtro de
status (arco 93→96) — mais recente por data, independentemente do status.

## Linhas comprovadamente inalcançáveis (sem exclusões/pragmas)

| Linha(s) | Motivo |
|---|---|
| `nucleo/ponto_integrity.py:91` e arco (88,91) | `PONTO_SIGNED_FIELDS` cobre todo campo em `_NUMERIC_FIELDS`, `_INTEGER_FIELDS`, `_TEXT_FIELDS` ou `observacao`. Nenhum campo cai no `else`. |
| `servicos/ponto_import_service.py:201` e arco (200,201) | Iterado de `SELECT *` (sqlite3.Row) em `build_ponto_pendencias`; `decrypt_ponto_row` para Row nunca retorna None. |
| `servicos/ponto_import_service.py:36` / arco (31,36) | `latin-1` nunca falha para `bytes`. O fechamento exercita o caminho por objeto duck-typed com `decode()` que levanta nos 4 encodings e devolve `errors="replace"` (double de fronteira documentado); a lacuna residual no rastreio de `bytes` reais permanece impossível. |
| `servicos/banco_horas_service.py:461` / arco (460,461) | `_expire_before(month_end)` zera `restante` de todo crédito com `expira_em < month_end` antes do laço de débito; créditos zerados são interceptados por `if c["restante"] <= 0: continue` (linha 458). "expira_em < month_end com restante > 0" não existe. |
| `servicos/banco_horas_service.py:515` / arco (514,515) | Mesmo argumento com `as_of`: `_expire_before(as_of)` antecede o laço de validade final. |

## Comandos

```text
# recorte combinado (5 arquivos) — diretório exclusivo
AUD=/tmp/opencode/audit-lote9-20261114-004
TMPDIR="$AUD/tmp" COVERAGE_FILE="$AUD/tmp/coverage.data" \
  .venv/bin/python -m pytest -q \
  --basetemp="$AUD/pytest-basetemp" -o cache_dir="$AUD/pytest-cache" \
  --cov=servicos --cov=nucleo --cov=modelos --cov-branch \
  --cov-report=json:"$AUD/coverage.json" \
  tests/test_banco_horas_origem_lote9.py tests/test_central_trabalho_lote9.py \
  tests/test_funcionario_timeline_lote9.py tests/test_backup_facial_integrity_lote9.py \
  tests/test_lote9_residuais.py
# 93 passed / 0 failed/errors/skipped, ~61s

.venv/bin/ruff check tests/test_lote9_residuais.py      # OK
.venv/bin/python -m compileall -q tests/test_lote9_residuais.py  # OK
```

## Separação implementado ≠ inspecionado ≠ testado

- **Implementado:** 28 testes novos; nenhuma alteração em aplicação/configuração;
  banco/chaveiros só sintéticos; `set_db_path_for_testing` + `init_db()` por teste.
- **Inspecionado:** módulos lidos linha a linha nos trechos relevantes
  (ponto_import 30–109, 231–319, 420–455, 458–503, 532–684;
  central_trabalho 374–489, 694–763;
  banco_horas 82–138, 345–529;
  ponto_integrity 1–92, 115–212;
  timeline 383–410, 786–813; origem 252–271; backup_model 80–99).
- **Testado:** recorte acima (93/93 verde); residuais v21 intersectados e
  recalculados por script (só restam os 4 itens inalcançáveis documentados:
  `ponto_integrity:91/(88,91)`, `ponto_import:201/(200,201)`,
  `banco_horas:461/(460,461)` e `banco_horas:515/(514,515)`).

## Riscos / ressalvas

- Métricas de recorte **não** somam à cobertura global; canônica segue **v21**.
- A global v22 ainda não foi medida (não autorizada nesta etapa).
- Ruff do escopo alterado está limpo; a digestão global de diagnósticos
  preexistentes não foi refeita nesta etapa.
- Assertions de efeitos/ausência preservadas (leitura de volta do banco,
  trigger sintética validada com rowcount/COUNT, escopo por sessão real).

## Pendente

Global v22 após os lotes 10–13 — **não iniciar sem autorização**.
