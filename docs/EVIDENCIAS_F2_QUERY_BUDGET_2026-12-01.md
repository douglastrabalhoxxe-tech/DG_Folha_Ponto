# Evidência — Lote F2: N+1 medido em anomalias (PE-04)

**Data:** 2026-12-01  
**Achado:** PE-04 (§10.2).  
**Escopo:** `AnalyticsService.obter_analise_anomalias` e infraestrutura de teste
para orçamento de SQL. **Nenhum arquivo de aplicação foi alterado.**

## 1. Medição antes de qualquer otimização

Foram criados dois bancos exclusivamente sintéticos, com 10 e 100 funcionários,
um registro de jornada anômala por funcionário. A conexão real recebeu
`set_trace_callback`, e o caminho foi perfilado com `cProfile`.

| N | Queries | Anomalias | Tempo | Chamadas Python |
|---:|---:|---:|---:|---:|
| 10 | **5** | 10 | 0,0336 s | 2.901 |
| 100 | **5** | 100 | 0,0835 s | 25.059 |

A quantidade de SQL **não cresce com N**. O tempo e as chamadas crescem de forma
aproximadamente linear; o perfil mostra trabalho por registro em
`detectar_anomalias_avancadas`, `_minutos` e `decrypt_text`, sem evidência de um
loop O(n²) que justifique reescrever o agrupamento.

Portanto **não houve alteração de regra de negócio nem migração para `GROUP BY`**:
a premissa de N+1 não se reproduziu nesse caminho.

## 2. Implementado apenas em testes

`tests/_query_budget.py` fornece:

- `contar_queries(conn)`: instala/remove o callback e conta
  SELECT/INSERT/UPDATE/DELETE;
- `assert_sem_n_mais_1(...)`: executa N pequeno/grande e permite apenas a
  tolerância explícita.

`tests/test_f2_anomalies_query_budget_20261201.py` cobre:

1. exemplo agrupado: **[1, 1] query**;
2. exemplo intencionalmente N+1: o detector levanta `AssertionError`;
3. fluxo real de anomalias: **[5, 5] queries**, com 10/100 anomalias.

O detector foi testado contra um cenário que falha de propósito; o orçamento
não é uma asserção decorativa.

## 3. Testes e validação

- `tests/test_f2_anomalies_query_budget_20261201.py`: **3 passed em 7,18 s**.
- Ruff e compileall de `_query_budget.py` e do teste: limpos.
- Artefato de medição completo, SQL e `cProfile`: sessão temporária
  `f2_anomalies_measure.json` / `f2_anomalies_run.log`.

## 4. Limites

- A medição cobre `obter_analise_anomalias`, não todos os dashboards de
  `analytics_service.py`; outros painéis precisam de seus próprios orçamentos.
- O ganho não foi estimado a partir de hardware de produção: os tempos são
  locais e servem para avaliar crescimento, não SLA.
- Não houve suíte global nem acesso a dados/serviços operacionais.
