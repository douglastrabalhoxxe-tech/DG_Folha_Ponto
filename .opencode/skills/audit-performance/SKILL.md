---
name: audit-performance
description: Audita inicialização, latência, CPU/memória, consultas SQL, N+1, caches e carregamento frontend do DG Folha Ponto; use na fase de desempenho e escalabilidade.
---

# Auditoria de Desempenho — DG Folha Ponto

## Objetivo
Medir gargalos reais com instrumentação reproduzível, sem otimizar por intuição
e sem executar carga contra serviços operacionais.

## Escopo
- Inicialização: `create_app`, registro de rotas, migrações, workers.
- Requisições: rotas admin/portal/API, templates, relatórios, exports.
- SQLite: consultas lentas, índices, N+1, transações e locks.
- Frontend: tamanho de assets, requisições, renderização e SSE.
- Memória/CPU: caches, conexões, threads e objetos grandes.

## Procedimento
1. Defina baseline: versão, commit, hardware, comando, ambiente e duração.
2. Meça inicialização com `time.perf_counter` e `cProfile` em app TESTING e em
   cópia sintética; registre top funções cumulativas.
3. Meça rotas críticas com `test_client` e sessão real sintética; use
   `--durations=30` e JUnit para testes.
4. Investigue SQL: `EXPLAIN QUERY PLAN`, consultas repetidas, N+1, full scans,
   índices ausentes e ordenações.
5. Meça frontend: número/tamanho de requisições, cache, render-blocking, imagens
   e comportamento em viewport móvel (Playwright).
6. Compare antes/depois com a mesma instrumentação; não misture recortes.
7. Priorize por impacto × esforço × risco; não recomende micro-otimização sem
   evidência.

## Ferramentas
`.venv` com pytest, coverage, cProfile e Playwright. Sem Node/Lighthouse.
Registrar limitações. Não usar Redis operacional.

## Entregáveis
`AUDITORIA/08_AUDITORIA_DESEMPENHO.md` com métricas, gargalos, prioridades e
plano de otimização. Métricas em `AUDITORIA/evidencias/metricas/`.

## Restrições
- Não executar benchmark de carga contra o serviço em produção.
- Não alterar dados, regras ou configuração operacional para medir.
- Não declarar ganho global a partir de recorte.
