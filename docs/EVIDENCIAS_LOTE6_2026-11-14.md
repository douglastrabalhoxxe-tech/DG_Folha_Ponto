# Lote 6 pós-v21 — cobertura 100% (analytics) — 2026-11-14

Branch `feature/cobertura-lote6` (PR #14), coordenador sequencial, sem agentes;
materiais sintéticos; nenhuma regra de negócio alterada **exceto a correção mínima
de aplicação abaixo**.

## Resultado — recorte combinado com os testes do lote

V21 registrava **241 linhas faltantes** nos 12 módulos do lote. Com este lote,
**toda linha alcançável foi coberta** (recorte `--cov=servicos --cov=modelos --cov-branch`,
192 passed/0 failed); sobram apenas linhas documentadas como inalcançáveis.

| Módulo | v21 faltante | Recorte lote 6 |
|---|---:|---|
| `servicos/analytics_service.py` | 78 | **75 cobertas; 3 restantes (abaixo)** |
| `modelos/analytics_model.py` | 65 | **65 (64 fecha, 1 linha analisada)** |
| `servicos/analytics_anomalias.py` | 18 | **18** |
| `servicos/analytics_cockpit.py` | 17 | **17** |
| `servicos/analytics_comercial.py` | 15 | **15** |
| `servicos/analytics_workflow_service.py` | 13 | **13** |
| `servicos/analytics_anomalias_service.py` | 10 | **10** |
| `servicos/analytics_risco_trabalhista.py` | 11 | **10; 1 inalcançável (linha 224)** |
| `servicos/analytics_projecao_pagamento.py` | 6 | **6** |
| `servicos/analytics_regras_service.py` | 5 | **5** |
| `servicos/analytics_dashboard_financeiro.py` | 2 | **2** |
| `servicos/analytics_common.py` | 1 | **1** |

Testes novos: `tests/test_analytics_pequenos_lote6.py`, `tests/test_analytics_pequenos_pg2_lote6.py`,
`tests/test_analytics_small_modules_lote6.py`, `tests/test_analytics_model_lote6.py`,
`tests/test_analytics_service_lote6.py`, `tests/test_analytics_dense_lote6.py`,
`tests/test_analytics_restante_lote6.py`.

## Correção mínima de aplicação

`servicos/analytics_service.py:5556`, seção **Justificativas** de `_linhas_pacote_mensal_auditoria`
usava `item["funcionario"]`/`item["motivo"]`, mas `listar_justificativas` retorna os campos reais
`funcionario_nome`/`descricao` — **KeyError garantido** em `exportar_pacote_mensal_auditoria_xlsx`
sempre que havia justificativa no período. Forma comprovada em teste real
(`tests/test_analytics_restante_lote6.py::test_exports_com_dados_densos`).
Fix mínimo, apenas tolerância/fallback como já fazia a seção Auditoria no mesmo laço:

```python
item.get("funcionario") or item.get("funcionario_nome") or ""
item.get("motivo") or item.get("descricao", "")
```

Backup integral pré-fix: `.opencode/safety/pacote-auditoria-20261114/analytics_service.py.before`
(SHA-256 `793c867bb59bdc7887ae9b5708d9edaf66756c8eb3961c7b05782a6ed9605b53`).
Pós-fix: `e9cb208fa0ed41ca43f7a1257080a190afc3bd02fe7317685f3a2530be9fd028`.
Nenhum diagnóstico novo do Ruff (diff antes/depois vazio). Nenhuma regra trabalhista,
cálculo, autorização ou limite alterado.

## Linhas comprovadamente inalcançáveis (sem exclusões/pragmas)

| Linha | Motivo |
|---|---|
| `servicos/analytics_service.py:752` | `else: "1 = 0"` só é atingível no dia 1º do mês corrente (data_limite=None **e** período não futuro **e** não mês passado). Comprovado por inspeção de `KPIService.data_limite_referencia`. |
| `servicos/analytics_service.py:5403` | `dados.get("erro")` dentro de `obter_pacote_mensal_auditoria` pressupõe remoção concorrente do funcionário entre a consulta e a leitura — não reprodutível sem operação concorrente real; dossiê sempre é válido para funcionários existentes. |
| `servicos/analytics_service.py:6278` | `dias_uteis <= 0` é mutuamente exclusivo com a linha ser selecionada: a cláusula `apenas_mensal` exige `data_registro >= data_admissao`, enquanto `calcular_dias_uteis_referencia` retorna 0 somente quando `data_admissao > fim`. Comprovado por inspeção de `_build_fato_filter_sql` e da função KPI. |
| `servicos/analytics_risco_trabalhista.py:224` | `add_event` com `valor <= 0 and horas <= 0` não é atingível: todos os chamadores passam `horas > 0` (verificado nos 8 pontos de chamada — jornada >10h, extras >2h, intrajornada, interjornada, DSR passam horas estritamente positivas). |

## Validações

- Recorte combinado dos 27 arquivos analíticos: **192 passed, 0 failed/errors/skipped**.
- Ruff: nenhum diagnóstico novo; `compileall` OK.
- Canônica segue **v21** até a global v22 (que confirma todos os lotes 6–13 juntos).

## Pendente

Global v22 após o merge de todos os lotes 6–13.
