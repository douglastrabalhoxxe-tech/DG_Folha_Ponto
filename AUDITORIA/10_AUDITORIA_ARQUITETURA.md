# 10 — Auditoria de Arquitetura e Manutenibilidade

> **Status:** concluída (Fase 10).
> **Modelo principal (matriz):** `nvidia/stepfun-ai/step-5-preview` (coordenador).
> **Secundário (validação):** `nvidia/poolside/laguna-xs-2.1` — pendente.
> **Skills:** `audit-architecture`, `code-review`.

## 1. Escopo e metodologia
Mapa de camadas, grafo de imports por grep direcionado, detecção de violações de camada
(modelo→serviço, serviço→web), inconsistência de APIs internas, estado global, duplicação
e pontos de falha. **Sem refatoração.** Análise estática; sem execução.

## 2. Camadas e responsabilidades

| Camada | Papel | Arquivos | Linhas | Estado |
|---|---|---|---:|---|
| `app.py` | factory, middlewares, workers, docs, métricas | 1 | 1474 | monolítico (A-01) |
| `nucleo/` | infra: auth, DB, migrações, cripto, integridade, headers, escopo | 30 | ~9.628 | coeso |
| `modelos/` | persistência e acesso a dados | 17 | ~6.605 | **1 violação** (A-02) |
| `servicos/` | domínio e orquestração | 57 | ~37.598 | **5 dependem de Flask** (A-03) |
| `rotas/` | HTTP: blueprints e validação de fronteira | 22 | ~16.508 | adequado |
| `templates/` | Jinja2 | 61 | ~12.021 | ver Fase 5 |
| `static/` | JS/CSS/vendor | 97 | ~33.798 | ver Fases 4/5 |
| `tests/` | suíte sintética | 233 | ~71.516 | ver Fase 9 |

**Fluxo geral (correto):** `rotas → servicos → modelos → nucleo`, com `nucleo` não
dependendo de nenhuma camada superior.

## 3. Grafo de dependências e violações

### Verificado por grep
- **`modelos/` não importa Flask** — confirmado (grep `from flask` em `modelos/` = 0).
  Bom: persistência sem acoplamento web.
- **`modelos/` importa `nucleo`** amplamente (database, field_crypto, access_scope,
  time_utils, money, jornada, signature_photo_crypto) — **correto**.
- **`rotas/` importa `servicos` e `modelos`** — **correto**.
- **`servicos/` importa `modelos` e `nucleo`** — **correto** (a maioria).

### ACHADO A-02 — Inversão de camada: `modelos` importa `servicos` (MÉDIA)
- **Arquivo:** `modelos/assinatura_model.py:22` — `from servicos import ponto_service`
- **Descrição:** único caso encontrado (grep em `modelos/`), mas é uma inversão real:
  a camada de persistência passa a depender da camada de domínio.
- **Impacto:** risco de **ciclo de import** (`servicos.pacote_rh_service:11` importa
  `modelos.assinatura_model`; se `ponto_service` importar `pacote_rh_service` ou
  qualquer cadeia que volte a `assinatura_model`, o ciclo fecha). Dificulta testar
  `assinatura_model` isoladamente.
- **Recomendação:** inverter a dependência — extrair a função pura necessária de
  `ponto_service` para `nucleo/` ou `modelos/`, ou usar injeção.
- **Status:** inspecionado. **Confiança:** alta. **Esforço:** médio.

### ACHADO A-03 — Serviços dependentes de Flask (BAIXA)
- **Arquivos:** `servicos/security_monitor.py:12` (`from flask import Flask`),
  `servicos/kiosk_offline_facial_service.py:30`, `servicos/portal_ponto_service.py:14`,
  `servicos/tablet_piloto_service.py:17` (`current_app`), `servicos/alerts_service.py:9`
  (`has_request_context`)
- **Descrição:** cinco serviços acoplados ao contexto web. `current_app` é aceitável
  para ler config/logger; **`security_monitor` importa a classe `Flask`** — acoplamento
  maior que o necessário (provável type hint).
- **Impacto:** impede reuso desses serviços em worker CLI/script sem app context;
  dificulta teste unitário puro.
- **Recomendação:** trocar `Flask` por `TYPE_CHECKING` + `flask.Flask` em anotação;
  documentar que `current_app` exige app context.

### ACHADO A-04 — Duas APIs de conexão SQLite no mesmo módulo (MÉDIA)
- **Arquivo:** `nucleo/database.py:632` (`get_conn`) e `nucleo/database.py:1850` (`get_db`)
- **Descrição:** duas funções com responsabilidade sobreposta. `get_db` documenta que o
  chamador deve usar `with get_db()` ou `close()` — contrato **diferente** de `get_conn`.
  Uso difundido: `modelos/analytics_model.py` (15+ chamadas), `servicos/kpi_service.py`
  (6+), e outros — total 20+ confirmados.
- **Impacto:** inconsistência de ciclo de vida de conexão; risco de vazamento de
  conexão em quem usa `get_db()` sem `with`/`close()`; dois caminhos para ajustar
  PRAGMAs/segurança.
- **Recomendação:** unificar em uma API (ex.: `get_conn` como canônica, `get_db` como
  alias deprecated) ou documentar a diferença de contrato explícita e testar ambos.

## 4. Acoplamento e duplicação

### ACHADO A-05 — `escHtml` duplicado em 8 implementações JS (MÉDIA)
 herdado da Fase 4 (JS-01). Resposta: `static/js/escape.js` único com
`window.escHtml` idempotente; remover declarações locais.

### ACHADO A-06 — Cópia divergente de página do quiosque (MÉDIA)
- **Arquivos:** `static/js/pages/tablet_ponto__context1.js` (152 KB/3509 L) e
  `static/js/pages/tablet_ponto__context1_v26.js` (162 KB/3711 L)
- **Descrição:** duas variantes do mesmo contexto convivendo; 10 KB de divergência.
  Não foi confirmado qual template referencia qual (lacuna).
- **Recomendação:** inspecionar `templates/tablet_ponto.html`, unificar e versionar
  por hash no nome do arquivo.

### ACHADO A-07 — DDL de bootstrap duplicado com migrações (BAIXA)
- **Arquivos:** `nucleo/database.py:685-1024` (DDL de ~20 tabelas) e
  `nucleo/migrations.py:71-1030` (23 migrações)
- **Descrição:** o schema inicial existe em dois lugares. `database.py:667-684` já
  reconhece isso e restringe o bloco legado a "bootstrap de instalação vazia"
  (comentário explícito). Migrações 021/023 também recriam índices já criados em
  outras migrações (idempotentes via `IF NOT EXISTS`).
- **Impacto:** manter DDL em sincronia exige atenção em dois locais; risco de
  divergência de coluna/default.
- **Recomendação:** mover o bootstrap para a migração 001 (a `_migration_001_operational_core`
  já existe) e reduzir `database.py` à orquestração.

### ACHADO A-08 — `create_app` monolítico (MÉDIA)
- **Arquivo:** `app.py:380-1075` — herdado da Fase 8 (PE-01)
- **Recomendação:** extrair `_register_blueprints`, `_register_error_handlers`,
  `_configure_security`, `_configure_docs`, `_configure_metrics`.

### ACHADO A-09 — `LauncherActivity.java` com 107 KB (MÉDIA)
- **Arquivo:** `android/folha-ponto-terminal-apk/.../LauncherActivity.java` —
  herdado da Fase 6 (J-05)
- **Recomendação:** extrair `KioskNetworkClient`, `KioskUpdateManager`,
  `KioskPermissionController` e o bridge.

## 5. Estado global, caches e concorrência

### Positivos
- **AR-01:** conexões SQLite **thread-local por objeto Thread** com lock; fechamento
  seguro apenas da própria thread ou de threads mortas (`nucleo/database.py:43-44, 638-659`)
  — evita SIGSEGV documentado.
- **AR-02:** `set_db_path_for_testing` para workers/telemetry **antes** de trocar a base
  (`nucleo/database.py:226-240`) — evita "database is locked" em testes.
- **AR-03:** `_start_background_services` com três travas (`app.py:1332-1343`).
- **AR-04:** cache LRU thread-safe com clone profundo (`servicos/cache_service.py`) —
  ver Fase 8, PF-09.
- **AR-05:** `Validate_sql_identifier` como gargalo único para SQL dinâmico
  (`nucleo/database.py:100-108`, usado em migrations/field_crypto) — defesa centralizada.
- **AR-06:** `_retry_locked` com backoff em migrações (`nucleo/migrations.py:1130-1155`).

### Riscos
- **AR-07 (MÉDIA):** `_thread_local_connections` sem limite de threads nem métrica de
  tamanho exposta — ver Fase 8, PE-06.
- **AR-08 (BAIXA):** estado global de caminho (`_active_db_path`, `_db_path`,
  `_backup_dir`) é mutável por `set_db_path_for_testing` — esperado em teste, mas
  qualquer uso em runtime abre a validação de raiz (ver Fase 3, DB-03).

## 6. Pontos de falha e escalabilidade
- **Ponto de falha único:** `app.py` — factory + workers + docs + métricas. Falha de
  boot impede tudo; não há graceful degradation.
- **Escalabilidade horizontal:** limitada por (a) `create_app` custoso por processo,
  (b) uma conexão SQLite por thread sem pool, (c) rate limit exigindo Redis em
  produção (correto, mas dependência).
- **Escalabilidade de dados:** analytics com cache por `(mes, ano, sufixo de filtro)`;
  invalidação em mutações. Sem sharding; SQLite local é o limite natural.
- **Resiliência:** fail-closed em sessão/autorização/auditoria (Fases 2 e 7);
  fail-open apenas em cache (por design, `cache_service._activate_fallback`).

## 7. Propostas e plano de evolução (sem executar)

| Prioridade | Proposta | Esforço | Risco |
|---|---|---|---|
| 1 | Unificar API de conexão (`get_conn`/`get_db` → uma) | médio | baixo |
| 2 | Remover inversão `assinatura_model → ponto_service` | médio | baixo |
| 3 | Extrair `create_app` em funções de registro | médio | baixo |
| 4 | Unificar `escHtml` JS em um módulo | baixo | médio (regressão de render) |
| 5 | Mover DDL bootstrap para migração 001 | alto | médio |
| 6 | Unificar cópia do `tablet_ponto__context1` | médio | médio |
| 7 | Extrair classes do `LauncherActivity.java` | alto | médio |

## 8. Achados consolidados
| ID | Gravidade | Arquivo:linha | Descrição | Status |
|---|---|---|---|---|
| A-02 | MÉDIA | modelos/assinatura_model.py:22 | inversão de camada modelo→serviço | inspecionado |
| A-03 | BAIXA | security_monitor.py:12 + 4 serviços | dependência de Flask em serviços | inspecionado |
| A-04 | MÉDIA | nucleo/database.py:632 vs 1850 | duas APIs de conexão | inspecionado |
| A-05 | MÉDIA | 8 arquivos JS | `escHtml` duplicado (=JS-01) | inspecionado |
| A-06 | MÉDIA | static/js/pages/tablet_ponto* | cópia divergente de página | inspecionado |
| A-07 | BAIXA | nucleo/database.py:685-1024 | DDL bootstrap duplicado | inspecionado |
| A-08 | MÉDIA | app.py:380-1075 | `create_app` monolítico (=PE-01) | inspecionado |
| A-09 | MÉDIA | LauncherActivity.java (107 KB) | Activity monolítica (=J-05) | inspecionado |
| AR-07 | MÉDIA | nucleo/database.py:43 | conexões por thread sem limite (=PE-06) | inspecionado |

## 9. Limitações
- Grafo de imports construído por **grep de padrões de import**, não por análise AST
  completa; ciclos indiretos podem não ter sido detectados.
- Não foi medido acoplamento aferente/eferente (CC) por módulo.
- Não foi feita análise de cobertura por camada.
- `app.py` lido integralmente no checkpoint anterior; seções 640-1075 não relidas
  nesta fase.

## 10. Evidências
- grep `^from flask` em `modelos/` → 0 ocorrências (positivo).
- grep `^from servicos|^import servicos|^from rotas` em `modelos/` → 1 ocorrência
  (`assinatura_model.py:22`).
- grep `^from flask|^from rotas|^from modelos` em `servicos/` → 36 ocorrências
  (6 com Flask).
- grep `get_db\(\)` → 20+ ocorrências em `modelos/analytics_model.py`,
  `servicos/kpi_service.py` e outros.
- grep `^from servicos|^from servicos\.` em `rotas/` → 10+ ocorrências (correto).
- Leitura de `nucleo/database.py:632`, `:1850`; `servicos/security_monitor.py:1-30`.