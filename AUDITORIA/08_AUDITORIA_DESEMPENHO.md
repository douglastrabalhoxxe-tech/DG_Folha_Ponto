# 08 — Auditoria de Desempenho e Escalabilidade

> **Status:** concluída (Fase 8).
> **Skills:** `audit-performance`, `audit-python`, `audit-sqlite`, `test-performance`.
> **Modelo principal (matriz):** `nvidia/stepfun-ai/step-5-preview`.
> **Secundário (validação):** `nvidia/nvidia/nemotron-3.5-lightning-30b-a3b` — pendente.
> **Método:** análise estática de inicialização, rotas, SQL, cache, threads, workers e frontend.
> **Sem execução de medição controlada nesta fase** (nenhum pytest/profile rodado). Números
> citados são de medições **históricas** registradas no AGENTS.md, não desta auditoria.

## 1. Escopo e metodologia
`app.py` (boot, workers, run), `nucleo/database.py` (conexão/PRAGMAs),
`servicos/cache_service.py`, `servicos/analytics_service.py` (cache de dashboards),
`servicos/telemetry_service.py`, `servicos/jobs_service.py`, `servicos/monitoring_service.py`,
Frontend (`static/js/**`), PowerShell de serviço. Verificado: custo de boot, jobs,
SQL, cache, concorrência, memória, gargalos conhecidos.

## 2. Inicialização e boot

### Positivos
- **PF-01:** `app.py:1332-1361` `_start_background_services` tem **três travas**: sai se
  `TESTING`, sai se não for waitress/`WERKZEUG_RUN_MAIN`, e usa `_BACKGROUND_LOCK` +
  flag `_background_started`. Evita workers duplicados no reloader.
- **PF-02:** `app.py:1364` `app = get_app() if _should_eager_load_app() else None` —
  carregamento eager condicional, não força o boot em import de módulo.
- **PF-03:** rotinas de background têm **atraso inicial** para não competir com o boot:
  `_rotina_limpeza_sessoes` dorme 45 s antes da primeira passagem (`:1312`),
  `_rotina_backup_automatico` reavalia a cada 30 s (`:1290`) e a limpeza a cada 6 h (`:1329`).
- **PF-04:** `app.py:49-57` watchdog `sd_notify` em thread `daemon`, intervalo 10 s.
- **PF-05:** threads de serviço são todas `daemon=True` (`:1352`, `:1357`) — encerramento limpo.

### ACHADO PE-01 — `create_app` concentra boot amplo (MÉDIA, escalabilidade)
- **Arquivo:** `app.py:380` (`create_app`, ~700 linhas até `:1075`)
- **Descrição:** uma única função registra blueprints, CSRF, error handlers, segurança,
  OpenAPI/Flasgger, métricas Prometheus, contexto e inicia workers. Medições históricas
  (AGENTS.md, auditoria anterior) registram `create_app` em ~1–2 s com ~2.878 chamadas de
  `Map.add` do Werkzeug.
- **Impacto:** tempo de boot e superfície de manutenção. Em múltiplos workers
  (`WAITRESS_THREADS`, `app.py:1270` default 4), o custo é pago uma vez por processo,
  mas limita escalabilidade horizontal por memória.
- **Recomendação:** extrair `_register_blueprints`, `_register_error_handlers`,
  `_configure_security`, `_configure_docs`, `_configure_metrics` — sem mudar comportamento.
  Opcionalmente construir o `Map` de rotas uma vez e reutilizar entre workers.
- **Status:** inspecionado. **Confiança:** alta (código lido).

## 3. Cache — `servicos/cache_service.py`

### Positivos (PF-06…PF-11)
- **PF-06:** Redis é **opcional e desabilitado por default**
  (`FOLHA_PONTO_DISABLE_REDIS` default `True`, `:48`) — runtime local-first sem
  dependência externa.
- **PF-07:** fallback gracioso para cache em memória (`_activate_fallback`, `:192-203`)
  sem derrubar a requisição; recuperação automática com intervalor configurável
  (`REDIS_RECONNECT_INTERVAL_SECONDS`, `:50`).
- **PF-08:** cache local é **LRU** (`OrderedDict` + `move_to_end` + `popitem(last=False)`,
  `:104`, `:121-125`) com limite configurável (`FOLHA_PONTO_LOCAL_CACHE_MAX_ENTRIES`, 256)
  e expiração por TTL.
- **PF-09:** **thread-safe** (`RLock`, `:60`) e **clone profundo** na leitura e escrita
  (`_clone`, `:79-84`) — evita mutação acidental do objeto cacheado. Correção de difícil
  detecção, já tratada.
- **PF-10:** instrumentação completa (`cache_hits`, `cache_misses`, `local_cache_evictions`,
  `fallback_activations`, `read_errors`, `write_errors`, `backend_mode`) em `get_stats`
  (`:416-496`) — permite diagnóstico sem profiling.
- **PF-11:** URL do Redis **mascarada em log** (`_safe_url`, `:178-190`) — não vaza credencial.

### ACHADO PE-02 — `KEYS` do Redis bloqueia o servidor (ALTA, produção)
- **Arquivo:** `servicos/cache_service.py:373` (`invalidate_pattern`)
- **Descrição:** `client.keys(pattern)` é **O(N) sobre o keyspace inteiro** e bloqueia o
  servidor Redis enquanto executa. Com milhões de chaves (produção com muitos tenants e
  TTLs longos), cada invalidação de padrão trava o Redis por segundos/minutos.
- **Impacto:** latência de todas as rotas que usam cache durante a invalidação; em pior
  caso, timeout do cliente.
- **Recomendação:** substituir por `SCAN` iterativo com `COUNT` (ex.: 100) e `UNLINK`
  em lote; manter `KEYS` apenas para debug atrás de flag.
- **Status:** inspecionado. **Confiança:** alta. **Esforço:** baixo.

### ACHADO PE-03 — `_local_delete_pattern` é O(n) por invalidação (BAIXA)
- **Arquivo:** `servicos/cache_service.py:129-147`
- **Descrição:** varre o dicionário local inteiro com `fnmatch` a cada invalidação.
  Com o limite de 256 entradas o custo é irrelevante; com limite alto
  (`FOLHA_PONTO_LOCAL_CACHE_MAX_ENTRIES`) pode custar.
- **Recomendação:** manter; documentar que o limite default é o que torna o custo aceitável.

## 4. SQL e N+1

### Positivos
- **PF-12:** `_LoggingConnection` mede cada `execute`/`executemany`/`executescript` e loga
  acima do threshold (`FOLHA_PONTO_SLOW_QUERY_MS`, default 500 ms) com stack —
  instrumentação já embutida (`nucleo/database.py:434-539`).
- **PF-13:** índice compostos cobrem os acessos por `(funcionario_id, mes/ano/data)` e fila
  de jobs (`nucleo/migrations.py:936-994`, `:1021-1030`) — ver Fase 3.
- **PF-14:** WAL + `busy_timeout=5000` + `synchronous=NORMAL` (`nucleo/database.py:573-578`)
  — bom compromisso concorrência/durabilidade para escrita local.

### ACHADO PE-04 — Loops com consulta por iteração (N+1) em analytics (MÉDIA)
- **Arquivos:** `servicos/analytics_anomalias.py:164-171, 197-202, 318-321, 343-348`,
  `servicos/analytics_anomalias_service.py:139, 211, 249, 277`
- **Descrição:** laços que agrupam e reprocessam `registros`/`por_funcionario` em Python.
  A leitura é em lote (positivo), mas o processamento por funcionário é O(n²) quando há
  muitos funcionários no mesmo mês.
- **Impacto:** dashboards lentos com volume alto; sem medição, não posso quantificar.
- **Recomendação:** medir com dados sintéticos densos; mover agrupamentos para SQL
  (`GROUP BY`) onde o volume justificar.
- **Status:** inspecionado, **não medido**. **Confiança:** média.

## 5. Frontend

### ACHADO PE-05 — Arquivos JS grandes e duplicados por versão (MÉDIA)
- **Arquivos:** `static/js/pages/tablet_ponto__context1_v26.js` (162 KB, 3711 L),
  `static/js/pages/tablet_ponto__context1.js` (152 KB, 3509 L),
  `static/js/pages/tablet_piloto_admin__context1.js` (83 KB, 1560 L)
- **Descrição:** duas variantes do mesmo contexto de página coexistem no diretório
  (`tablet_ponto__context1.js` e `tablet_ponto__context1_v26.js`), 10 KB de divergência.
  Sem `Cache-Control` efetivo ou versionamento por hash, o navegador rebaixa ambos.
- **Impacto:** tempo de carregamento do quiosque e risco de divergência de comportamento
  entre as duas cópias.
- **Recomendação:** unificar em um único arquivo versionado; servir com hash no nome
  (`app.<hash>.js`) e cache imutável. **Verificar qual template referencia qual arquivo**
  antes de remover (Fase 5/UX).
- **Status:** inspecionado, **não confirmado** qual template usa qual.

### Positivos
- **PF-15:** `app-core.js` carrega Chart.js **sob demanda** (`loadChartJs`, promessa
  única `chartJsPromise`) — não bloqueia o boot.
- **PF-16:** overlays/modais são construídos uma vez e removidos após uso
  (`app-core.js:48-58, 100-105`).

## 6. Concorrência, memória e threads
- **PF-17:** `jobs_service` usa thread única com lease/heartbeat (`:379-386`, `:678-686`) —
  evita processamento concorrente do mesmo job.
- **PF-18:** `telemetry_service` thread dedicada (`:164`).
- **PF-19:** `tablet_piloto_service.py:1694` e `rotas/tablet_rotas.py:1037` usam
  `time.sleep(min(intervalo, restante))` em laço de espera — **curto e limitado**
  (long-poll não ocupa CPU). Positivo.
- **PF-20:** `WAITRESS_THREADS` default 4 (`app.py:1270`) — servidor threaded para I/O.

### ACHADO PE-06 — Conexões SQLite por thread sem limite nem pool (MÉDIA)
- **Arquivo:** `nucleo/database.py:43-44, 584-603`
- **Descrição:** `_thread_local_connections` guarda **uma conexão por thread**, sem limite
  de threads e sem reconexão após falha. Com `WAITRESS_THREADS=4` e threads de serviço
  (jobs, telemetry, scheduler, watchdog, limpeza), há ~8–10 conexões vivas — aceitável.
  Mas se o número de threads crescer (ex.: threads por requisição), o número de conexões
  cresce 1:1 e o SQLite em WAL degrade.
- **Recomendação:** documentar o limite operacional de threads; monitorar o tamanho de
  `_thread_local_connections` (hoje não exposto).
- **Status:** inspecionado. **Confiança:** alta.

## 7. Gargalos e prioridades
| Prioridade | Achado | Ação |
|---|---|---|
| 1 | PE-02 `KEYS` do Redis | `SCAN` + `UNLINK` |
| 2 | PE-05 JS duplicado/quiosque | unificar + versionar por hash |
| 3 | PE-01 `create_app` monolítico | extrair funções de registro |
| 4 | PE-06 conexões por thread | documentar limite e expor métrica |
| 5 | PE-04 N+1 em analytics | medir, então mover para SQL |

## 8. Limitações (explícitas)
- **Nenhuma medição foi executada nesta fase**: sem cProfile, sem `--durations`,
  sem `EXPLAIN QUERY PLAN`, sem teste de carga. Todos os números citados são de
  registros históricos de auditoria anterior (AGENTS.md / handoff), **não desta rodada**.
- Sem acesso a métricas de produção; sem serviço operacional tocado.
- Redis não está em uso (default desabilitado) — PE-02 é risco **latente** de produção.
- Contraste/percepção de velocidade do usuário não medidos (Fase 5 cobre marcação).

## 9. Evidências
- Leitura de `servicos/cache_service.py` integral (578 L).
- Leitura de `app.py:1270-1361` (workers, schedulers, waitress).
- grep de `time.sleep|Thread(|start_worker` em `app.py`, `servicos/`, `scripts/`.
- Inventário dos 15 maiores arquivos JS (Fase 4).
- Leitura de `nucleo/database.py:1-1255` (Fase 2/3).