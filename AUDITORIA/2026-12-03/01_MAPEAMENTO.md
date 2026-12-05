# 01 — MAPEAMENTO E ARQUITETURA (Fase 1, auditoria 100% independente)

> **Data:** 2026-12-03 · **Modelo:** `nvidia/stepfun-ai/step-5-preview#max`
> (substituto do principal por sobrecarga — ver `00_MODELO_ESCOLHIDO.md`).
> **Branch:** `security/ajustes-s01-ci-bind-20261203` (HEAD `490a3d0c09330f2dfb652b459c8533cf398cb1d7`).
> **Skill:** `audit-architecture`. **Fase 1: somente leitura.**

## Resumo executivo

1. Inventário: **1.155 arquivos versionados**; núcleo de aplicação = `app.py` (1.193 L) + `nucleo/` (36 arq./8.883 L) + `modelos/` (17/6.043) + `servicos/` (63/35.730) + `rotas/` (23/15.676) + `templates/` (63/11.732) + `static/` (100 arq. de texto/28.333 L) + `tests/` (282/64.699).
2. **Não existe um único Blueprint** no sistema: os 23 módulos de `rotas/` registram ~443 rotas por *closures* `init_*_routes(app)` com `@app.route` (432) e `app.add_url_rule` (~11), chamadas em `rotas/__init__.py:27-52`.
3. **32 ciclos de importação** detectados por AST; `nucleo/database.py` é o hub com **fan-in 72**. 57 arquivos usam import dentro de função (128 só em `rotas/funcionarios_rotas.py`) — indício de que os ciclos são contornados, não resolvidos.
4. **Inversões de camada confirmadas:** `modelos → servicos` (14 importações em 6 arquivos) e `nucleo → servicos` (4 em 2 arquivos) — a infraestrutura depende do domínio.
5. **God-objects:** `servicos/analytics_service.py` (7.067 L, classe com 149 métodos), `rotas/funcionarios_rotas.py` (3.480 L, função de 2.217 L), `servicos/tablet_piloto_service.py` (5.106 L), `nucleo/database.py` (1.690 L), `app.py::create_app` (666 L).
6. **Multi-tenant é por processo/banco, não por linha:** `empresa` é single-row (`id=1`) e não há coluna de tenant nas tabelas de negócio; `tenant_provisioning_*` é uma **fila** consumida por `deploy/oracle/provision-agent.py`.
7. Autorização em **três camadas independentes** (permissão na rota, escopo no modelo/serviço, isolamento do portal no `before_request`); 2 arquivos de rota não têm nenhuma checagem de permissão.
8. Total de achados arquiteturais: **17** (1 CRÍTICO, 4 ALTOS, 7 MÉDIOS, 3 BAIXOS, 2 INFO) — matriz na seção 6.
9. Vs. auditoria anterior: **A-02arq (modelos→servicos) CONFIRMADO**; **A-07 (DDL bootstrap duplicado) CONFIRMADO**; **A-08 (`create_app`) PARCIAL/REDUZIDO** (700→666 L); **migração 012 RESOLVIDA**; 4 dos 6 "god modules" encolheram, `analytics_service.py` **cresceu**.

---

## 1. Inventário quantitativo

Fonte: `git ls-files` + contagem de linhas (`Get-Content | Measure-Object -Line`). Excluídos
`.git`, `.venv`, `dados`, `backups`, `runtime`, caches e `__pycache__`. Binários
(`.png`, `.onnx`, `.wasm`, `.jar`, `.woff2`) inflam a contagem de `android/` e `static/`.

| Diretório | Arquivos | Linhas | Composição |
|---|---:|---:|---|
| `app.py` | 1 | 1.193 | 1 `.py` |
| `nucleo/` | 36 | 8.883 | infra: auth, DB, migrações, cripto, API |
| `modelos/` | 17 | 6.043 | persistência |
| `servicos/` | 63 | 35.730 | 62 `.py` + **1 artefato** `ponto_import_service.py,cover` |
| `rotas/` | 23 | 15.676 | HTTP |
| `templates/` | 63 | 11.732 | HTML/Jinja |
| `static/` | 116 | 318.671 | **texto: 100 arq./28.333 L** (js 64, css 31) + 16 binários |
| `tests/` | 283 | 64.699 | 281 `.py` + 2 `.json` |
| `tools/` | 4 | 273 | utilitários versionados (há toolchain **não versionado** em `tools/python/`) |
| `scripts/` | 38 | 5.132 | 18 `.ps1`, 11 `.py`, bat/sh/template/desktop |
| `android/` | 107 | 570.918 | 2 projetos TWA/WebView; 7 `.java`, 43 `.png`, 2 `.onnx` |
| `docs/` | 295 | 86.381 | evidências e relatórios |
| `deploy/` | 14 | 1.188 | systemd/nginx/provision-agent |
| `config/` | 1 | 26 | `android_assetlinks.json` |
| `.github/` | 2 | 226 | `workflows/ci.yml`, template de PR |
| **Total versionado** | **1.155** | — | — |

### 1.1 Pontos de entrada

| # | Ponto de entrada | Evidência | Observação |
|---|---|---|---|
| 1 | `create_app` | `app.py:359-1024` (666 L) | configuração, ProxyFix, cookie, CSRF, hooks, docs, OpenAPI, guards, CLI |
| 2 | `get_app` (singleton) | `app.py:1170` | aplicação efêmera reaproveitada |
| 3 | `main` | `app.py:1326` | waitress/SSL/threads |
| 4 | Threads de background | `app.py:47-57` (sd-watchdog), `app.py:1290` (telemetry), `app.py:1292-1303` (backup + limpeza de sessões), `servicos/jobs_service.py:382-387` (worker) | 4 famílias de thread; `_BACKGROUND_LOCK`/`_background_started` em `app.py:220-221` |
| 5 | CLI Flask | `app.py:999` (`db-migrate`), `app.py:1014` (`db-migration-status`) | + `scripts/linux/folha_ponto_ctl.py`, `scripts/windows/windows_service.py` |
| 6 | Rotas HTTP | **443 registros** (432 `@app.route` + ~11 `add_url_rule`) | sem Blueprint |
| 7 | Migrações | `nucleo/migrations.py:1078-1167` — **24 migrações** (versão 12 reservada, ver comentário `nucleo/migrations.py:1110`) | `run_migrations` em `:1170` |
| 8 | Android | 2 projetos WebView/TWA | ponte nativa + ECDSA offline |
| 9 | Multi-tenant | `rotas/tenant_provisioning_rotas.py:107` + `servicos/tenant_provisioning_service.py:45-153` + `deploy/oracle/provision-agent.py` | fila de provisionamento → processo/DB separados |

Distribuição de rotas (@app.route por arquivo): `analytics_rotas` 112, `funcionarios_rotas` 51,
`config_rotas` 45, `tablet_rotas` 52, `auth_rotas` 29, `relatorios_rotas` 24,
`api_v1_portal_rotas` 24, `api_v1_relatorios_rotas` 20, `system_rotas` 16, `ponto_rotas` 11,
`api_v1_cadastros_rotas` 9, `vales_rotas` 9, `dashboard_rotas` 7, `logs_rotas` 7,
`portal_ponto_rotas` 6, `trabalho_rotas` 4, `auditoria_rotas` 3, `branding_rotas` 2,
`tenant_provisioning_rotas` 1, mais `add_url_rule` em `api_v1_ui/dispositivos/ponto`.

## 2. Mapa de camadas e dependências

### 2.1 Matriz de importações (quantidade de importações arquivo→camada)

| importa ↓ / importado → | app | nucleo | modelos | servicos | rotas |
|---|---:|---:|---:|---:|---:|
| `app.py` | – | **30** | 3 | 8 | 1 |
| `nucleo/` | – | **41** | 9 | **4** | 0 |
| `modelos/` | – | **60** | 22 | **14** | 0 |
| `servicos/` | – | **115** | 43 | 89 | 0 |
| `rotas/` | – | **102** | **80** | **81** | **23** |

Leitura: `rotas → modelos` (80) e `rotas → servicos` (81) diretos **na rota** — regra de negócio
acessada do controller sem fachada; `rotas → rotas` (23) é acoplamento horizontal.

### 2.2 Inversões de camada (evidência)

| Inversão | Qtd | Arquivos | Evidência |
|---|---:|---|---|
| `modelos → servicos` | 14 | `modelos/assinatura_model.py` (facial, tablet_piloto, termo_ciencia, system_events), `modelos/avisos_rh_model.py` (push_notification), `modelos/contestacao_model.py` (portal_solicitacoes), `modelos/funcionarios_model.py` (facial_cleanup, jobs), `modelos/ponto_model.py` (fechamento_guiado), `modelos/vales_model.py` (fechamento_guiado, push) | script AST, apêndice C |
| `nucleo → servicos` | 4 | `nucleo/database.py` (`servicos.jobs_service`, `servicos.telemetry_service`), `nucleo/migrations.py` (`analytics_forecast_freshness`, `analytics_workflow_service`) | idem |

### 2.3 Ciclos de importação (32 detectados)

Exemplos (grafo completo no apêndice C):

- `nucleo.database → nucleo.ponto_integrity → nucleo.field_crypto → nucleo.database`
- `nucleo.database → servicos.telemetry_service → nucleo.database`
- `nucleo.migrations → servicos.analytics_workflow_service → nucleo.database → nucleo.migrations`
- `nucleo.database → servicos.monitoring_service → servicos.jobs_service → servicos.analytics_service → nucleo.database`

**Fan-in (mais citados):** `nucleo.database` **72**, `nucleo.field_crypto` 35,
`modelos.auditoria_model` 26, `nucleo.auth` 19, `nucleo.utils` 18, `servicos.jobs_service` 15.

### 2.4 Imports tardios e ciclo "contornado"

57 arquivos importam dentro de função; topo: `rotas/funcionarios_rotas.py` **128**,
`app.py` 47, `rotas/auth_rotas.py` 31, `servicos/analytics_service.py` 31,
`rotas/analytics_rotas.py` 30, `rotas/api_v1_portal_rotas.py` 20, `nucleo/auth.py` 19.
Há casos legítimos (lazy-load de `reportlab`), mas o volume indica que o mecanismo é usado
para **escapar de ciclos** em vez de resolvê-los.

### 2.5 Acoplamento a Flask fora da camada web

| Camada | Arquivos com `flask` em tempo de execução | Evidência |
|---|---|---|
| `nucleo/` | `database.py:15` (`Flask, g, has_app_context`), `auth.py:7`, `security_headers.py:11`, `api_response.py:8`, `application_handlers.py:13`, `api_retirement.py:12`, `openapi_inventory.py:13`, `app_responses.py:7` | grep |
| `servicos/` | `tablet_piloto_service.py:21` (`current_app`), `kiosk_offline_facial_service.py:32`, `portal_ponto_service.py:16`, `alerts_service:11`, `security_monitor.py:15` (TYPE_CHECKING) | grep |
| `modelos/` | nenhum | grep |

Mitigação parcial já existente: `nucleo/app_docs.py:11` e `servicos/security_monitor.py:14`
usam `TYPE_CHECKING` (evidência da melhoria vs. auditoria anterior).

### 2.6 Estado global e singletons

- `nucleo/database.py:41-44` — caminhos **operacionais padrão** definidos em tempo de importação
  (`dados/folha_ponto.db`, `runtime/demo`, `dados/backup`); `:45` `threading.local()`;
  `:51-53` `_active_db_path/_db_path/_backup_dir`; `:62-63` registro `thread → conexão` + lock.
- `nucleo/limite_pareamento.py:30,38` (locks local/redis), `nucleo/maintenance.py:10`
  (`Condition` global), `nucleo/structured_logger.py:339` (singleton).
- Instâncias de serviço importadas em `app.py:177` (`jobs_service`) e `:1288`
  (`telemetry_service`) — singletons de longa duração.
- `app.py:220-221` `_BACKGROUND_LOCK`/`_background_started` e `:147-149`
  (`APP_VERSION`, `APP_COMMIT_SHORT`, `APP_WORKTREE_STATE` lidos do `.git` no import).

## 3. Hotspots de manutenibilidade

### 3.1 Maiores arquivos `.py` da aplicação

| Arquivo | Linhas | Papel |
|---|---:|---|
| `servicos/analytics_service.py` | **7.067** | 149 métodos em `AnalyticsService` (`:225`, span 7.196) |
| `servicos/tablet_piloto_service.py` | **5.106** | offline, ECDSA, nonce, GPS, cripto, sync |
| `rotas/funcionarios_rotas.py` | **3.480** | CRUD + contexto do portal |
| `rotas/analytics_rotas.py` | 1.796 | 112 rotas em uma closure |
| `rotas/config_rotas.py` | 1.315 | configuração/backup/restore |
| `rotas/tablet_rotas.py` | 1.249 | kiosque + SSE |
| `nucleo/database.py` | 1.690 | conexão + DDL + migração inline |
| `nucleo/migrations.py` | 1.144 | 24 migrações |
| `rotas/relatorios_rotas.py` | 969 | relatórios |
| `servicos/kpi_service.py` | 989 | KPIs |
| `app.py` | 1.193 | factory + CLI + workers |

### 3.2 Funções mais longas (AST)

| Linhas | Local | Função |
|---:|---|---|
| 2.217 | `rotas/funcionarios_rotas.py:1543` | `init_funcionarios_routes` |
| 1.922 | `rotas/analytics_rotas.py:34` | `init_analytics_routes` |
| 1.225 | `rotas/tablet_rotas.py:108` | `init_tablet_routes` |
| 1.035 | `rotas/config_rotas.py:384` | `init_config_routes` |
| 930 | `rotas/relatorios_rotas.py:108` | `init_relatorios_routes` |
| 928 | `rotas/auth_rotas.py:88` | `init_auth_routes` |
| 879 | `rotas/ponto_rotas.py:90` | `init_ponto_routes` |
| 853 | `rotas/dashboard_rotas.py:61` | `init_dashboard_routes` |
| 754 | `nucleo/database.py:1088` | `_migrate` |
| 711 | `rotas/api_v1_cadastros_rotas.py:97` | `init_api_v1_cadastros_routes` |
| 676 | `servicos/tablet_piloto_db.py:75` | `_init_tablet_piloto_db_uncached` |
| 666 | `app.py:359` | `create_app` |
| 579 | `rotas/funcionarios_rotas.py:787` | `_build_funcionario_app_context` |
| 405 | `nucleo/database.py:656` | `init_db` |
| 389 | `servicos/tablet_piloto_service.py:3253` | `registrar_batida` |
| 378 | `servicos/kiosk_offline_facial_service.py:859` | `validar_batida_kiosk_offline` |

### 3.3 God-objects por classe

| Métodos | Span | Local | Classe |
|---:|---:|---|---|
| 149 | 7.196 | `servicos/analytics_service.py:225` | `AnalyticsService` |
| 35 | 961 | `servicos/funcionario_timeline_service.py:74` | `FuncionarioTimelineService` |
| 33 | 1.142 | `modelos/analytics_model.py:16` | `AnalyticsModel` |
| 26 | 1.076 | `servicos/kpi_service.py:20` | `KPIService` |
| 24 | 923 | `servicos/jobs_service.py:38` | `JobsService` |

### 3.4 Duplicação estrutural aparente

- **DDL em dois lugares**: `nucleo/database.py:656-1087` (`init_db`, ~35 `CREATE TABLE`) e
  `nucleo/database.py:1088-1841` (`_migrate`, 740 L de `ALTER TABLE ... ADD COLUMN`) versus
  `nucleo/migrations.py:75-1166` (24 migrações versionadas). Exemplo concreto de divergência
  de fonte: `empresa` é criada em `nucleo/database.py:727` e **alterada depois pela migração 016**
  (`nucleo/migrations.py:880`).
- **Aliasagem de métodos privados por `cast` em nível de módulo** (acoplamento oculto a
  implementação): `servicos/analytics_service.py:127-194` (18 ligações a `KPIService`,
  `AnalyticsModel`, `forecast_freshness`, `profitability`), e o mesmo padrão em
  `servicos/analytics_dashboard_financeiro.py:46-54`,
  `servicos/analytics_projecao_pagamento.py:66-78`,
  `servicos/analytics_risco_trabalhista.py:66-68`. Renomear um privado quebra em silêncio.
- **Escape HTML duplicado** no frontend: `static/js/core/dom-safe.js:71` (global),
  `static/js/pages/funcionario_app_facial_admin.js:31` e
  `static/js/pages/tablet_ponto__context1_v26.js:1776` (locais),
  `static/js/pages/trabalho.js:7` (fallback). `auditoria.js:33` documenta a colisão evitada.
- **Frontend gigante**: `static/js/pages/tablet_ponto__context1_v26.js` (3.711 L),
  referenciado apenas por `templates/tablet_ponto.html:252`.

### 3.5 `create_app` (666 L) — o que ele concentra

ProxyFix (`app.py:367`), `CSRFProtect` (`:492`), interface de cookie adaptativa (`:463`),
6 hooks de request/response (`:487`, `:507`, `:515`, `:723`, `:771`, `:773`), 6 context
processors (`:562`, `:786`, `:799`, `:804`, `:814`, `:836`), docs (`:564`), inventário
OpenAPI (`:978`), guard de portal (`:982`), 2 comandos CLI (`:999`, `:1014`) e o registro de
todas as rotas (`:965`). Comparado à auditoria anterior (≈700 L em `app.py` de 1.474 L), houve
extração de helpers (`_start_background_services:1274`, `get_app:1170`, `_trusted_hosts`
etc.), mas a função continua sinsítia.

## 4. Fronteiras multi-tenant e de autorização

### 4.1 Multi-tenant

| Aspecto | Estado | Evidência |
|---|---|---|
| Tabela `empresa` | **single-row** `id=1` criada no bootstrap | `nucleo/database.py:1056-1057`; `modelos/empresa_model.py:10` (`SELECT * FROM empresa WHERE id=1`) |
| Coluna de tenant em tabelas de negócio | **ausente** | `git grep tenant` em `modelos/`/`servicos/` só encontra `branding_service.py` e `tenant_provisioning_service.py` |
| Provisionamento | **fila** `tenant_provisioning_requests` (migrações 015-018: `nucleo/migrations.py:854,880,886,900`), preenchida em `servicos/tenant_provisioning_service.py:45-153`, com `created_by`, `admin_password_enc`, `logo_filename` |
| Execução | agente externo `deploy/oracle/provision-agent.py`; porta livre escolhida em `rotas/tenant_provisioning_rotas.py:42` (`_find_free_port`) |
| Validação de tenant | `_slugify` (`:31`), `_validar_tenant` (`:56`), unicidade de domínio em `tenant_provisioning_service.py:64-76` |

**Leitura arquitetural:** o isolamento entre tenants é **físico** (processo + banco + porta por
tenant), não lógico. Enquanto o modelo de deployment for 1 tenant por processo, isso é defensável;
o risco é alguém apontar dois tenants ao mesmo banco sem coluna discriminadora — a arquitetura não
oferece nenhuma defesa nesse caso, e o campo `empresa.nome`/`cnpj` (único registro) é tratado como
global pelo contexto (`app.py:799` `inject_empresa_global`).

### 4.2 Autorização — três camadas independentes

| Camada | Onde | Mecanismo |
|---|---|---|
| Permissão (o que pode) | `nucleo/auth.py:785` `has_permission` (cache em `session`), `:795` `has_current_permission` (consulta o banco), `:807` `require_validated_session_permission`, `:972` `permission_required`, `:994` `admin_required` | decorators + checagem explícita |
| Escopo (sobre quem) | `nucleo/access_scope.py:22` (tipos `global/setor/funcionario`), `:77` `get_user_scopes`, `:100` `replace_user_scopes`; consumido por 7 `modelos/`, 9 `servicos/`, 2 `rotas/` | filtro na consulta SQL |
| Isolamento do portal | `nucleo/auth.py:677-717` `_path_allowed_for_portal_employee` (allowlist de 8 caminhos + 23 prefixos), `:720` `enforce_portal_employee_isolation`, `:756` `register_access_guards` → `before_request` | bloqueio global |

Consequência arquitetural: **a mesma decisão de autorização é expressa em até três lugares**
(rota, modelo/serviço e allowlist de caminho). Divergência entre eles não é detectável por
compilador nem por teste unitário de uma camada só.

### 4.3 Onde a checagem pode faltar (a verificar nas Fases 3 e 5)

Arquivos de `rotas/` com rotas registradas e **zero** ocorrências de
`permission_required|has_permission|has_current_permission|require_validated_session|
login_required|admin_required`:

| Arquivo | Rotas | Verificação |
|---|---:|---|
| `rotas/api_v1_dispositivos_rotas.py` | 1 (`add_url_rule` em `:328`) | pode ser intencional (registro de dispositivo por credencial própria) |
| `rotas/branding_rotas.py` | 2 | provavelmente público (logo/tema) |

Nenhum outro arquivo de rota está sem checagem. Isso é um **recorte de leitura**, não prova de
autorização correta — a Fase 3 (segurança) deve validar rota por rota.

### 4.4 Acoplamento temporal de bootstrap

`rotas/__init__.py:43-45` congela os handlers de aplicação
(`nucleo/application_handlers.py:19-36`) e só depois registra as rotas `api_v1_*`
(`:46-52`); `app.py:967` retira rotas legadas do mapa público e `:978` instala o inventário
OpenAPI. Um handler ausente quebra com `RuntimeError` em tempo de requisição
(`application_handlers.py:34-36`). A ordem de `init_app_routes` é, portanto, contrato implícito.

## 5. Comparativo com a auditoria anterior

Fontes: `AUDITORIA/01_MAPEAMENTO.md` e `AUDITORIA/RELATORIO_CONSOLIDADO_AUDITORIA.md`
(apêndice A, 72 achados).

| Achado anterior | Afirmação | Situação no código atual (HEAD) | Síntese |
|---|---|---|---|
| A-02arq | inversão `modelos → servicos` | 14 importações, 6 arquivos (`assinatura_model`, `avisos_rh_model`, `contestacao_model`, `funcionarios_model`, `ponto_model`, `vales_model`) | **CONFIRMADO** |
| A-03 | `Flask` só como tipo | melhoria parcial: `app_docs.py:11`, `security_monitor.py:14` com `TYPE_CHECKING`; ainda há Flask em runtime em `database.py:15`, `auth.py:7`, `security_headers.py:11`, `api_response.py:8`, `application_handlers.py:13`, `api_retirement.py:12`, `openapi_inventory.py:13` e `current_app` em 4 serviços | **AMPLIADO (parcial)** |
| A-04 | uma API de conexão com ciclo de vida | `get_conn`/`get_db`/`close_db` (`database.py:1844-1874`) + registro thread→conexão (`:62-73`) existem, mas 72 módulos importam `nucleo.database` diretamente e há ciclos por `telemetry_service`/`jobs_service` | **PARCIAL** |
| A-07 | DDL de bootstrap duplicado com migrações | `init_db` (`database.py:656-1087`) + `_migrate` (`:1088-1841`) + 24 migrações (`migrations.py:1078-1167`); `empresa` criada em `database.py:727` e alterada pela migração 016 | **CONFIRMADO** |
| A-08 / PE-01 | quebrar `create_app` (700 L) | 666 L (`app.py:359-1024`); helpers extraídos; `app.py` 1.474 → 1.193 L | **PARCIAL (reduzido)** |
| P-11 / migração 012 | migração ausente | comentário explícito em `nucleo/migrations.py:1110`: versão 12 já usada em instalações antigas; tupla salta 11 → 13 | **RESOLVIDO** |
| N-03 (consolidado) | sumiço da migração 012 | idem | **RESOLVIDO** |
| God modules | tamanhos | `tablet_piloto_service` 5.691→5.106; `database.py` 1.886→1.690; `migrations.py` 1.246→1.144; `auth.py` 1.021→872; `app.py` 1.474→1.193; **`analytics_service` ~7.000→7.067 (cresceu)** | **AMPLIADO (analytics)** |
| A-05 / JS-01 | um único `escHtml` | `dom-safe.js:71` global + 2 implementações locais (`:31` facial, `:1776` tablet_ponto) + fallback em `trabalho.js:7` | **PARCIAL** |
| A-06 | um só `tablet_ponto__context1.js` | versão única `_v26.js`, mas **3.711 linhas**; única referência `templates/tablet_ponto.html:252` | **PARCIAL** |
| Rotas/blueprints | "22+ blueprints" (texto anterior) | **não há Blueprint nenhum**: 443 registros por closures (seção 1.1) | **REFUTADO (texto anterior incorreto)** |
| Métricas do mapeamento anterior | arquivos/linhas | ver tabela da seção 1; `servicos/` 63 (não 57), `nucleo/` 36 (não 30/31), `templates/` 63 | **CORRIGIDO aqui** |

## 6. Matriz de risco arquitetural

| ID | Sev. | Categoria | Evidência (arquivo:linha) | Impacto | Correção proposta | Esforço | Risco de regressão |
|---|---|---|---|---|---|---|---|
| ARQ-01 | CRÍTICO | arquitetura | 32 ciclos AST (apêndice C); `nucleo/database.py:15`, fan-in 72 | Ordem de importação frágil; late imports escondem o problema; boot e testes acoplam tudo | Extrair portas/interfaces (conexão, cripto, auditoria) e quebrar ciclos a partir de `database.py`/`telemetry_service` | G | ALTO |
| ARQ-02 | ALTO | arquitetura | `modelos/assinatura_model.py`, `modelos/vales_model.py`, `modelos/ponto_model.py` etc. importam `servicos/*` (matriz 2.1) | Persistência depende de notificação/facial/jobs; modelo não testável isolado; ciclo `modelos↔servicos` | Inverter com eventos/outbox (`nucleo/domain_outbox.py` já existe) ou injeção | G | ALTO |
| ARQ-03 | ALTO | arquitetura | `nucleo/database.py` → `servicos.jobs_service`/`telemetry_service`; `nucleo/migrations.py` → `analytics_workflow_service` (matriz 2.1) | Infra depende de domínio; falha de import de serviço derruba migração/boot | Registry de hooks preenchido pela aplicação, não pelo `nucleo` | M | MÉDIO |
| ARQ-04 | ALTO | manutenibilidade | `servicos/analytics_service.py:127-194` (`cast` de privados de `KPIService`/`AnalyticsModel`), classe 149 métodos (`:225`), 7.067 L | Refatorar um privado quebra em runtime sem aviso; maior Arquivo do sistema e crescendo | Fachada/protocolo explícito + divisão em submódulos por domínio | G | ALTO |
| ARQ-05 | ALTO | manutenibilidade | `app.py:359-1024` (`create_app`, 666 L) | Custos de mudança concentrados: CSRF, cookies, 6 hooks, 6 context processors, docs, CLI e roteamento | Compor por funções pequenas (`_register_middlewares`, `_register_context`, `_register_cli`) mantendo comportamento | M/G | MÉDIO |
| ARQ-06 | MÉDIO | arquitetura | `rotas/__init__.py:27-52`; 432 `@app.route`; 128 imports tardios em `rotas/funcionarios_rotas.py` | Impossível registrar/testar um submódulo de rotas isoladamente; closures dificultam introspecção | Migrar progressivamente para `Blueprint` por domínio | G | MÉDIO |
| ARQ-07 | MÉDIO | arquitetura | `nucleo/database.py:656-1087`, `:1088-1841` vs `nucleo/migrations.py:75-1166`; `empresa` em `database.py:727` + migração `migrations.py:880` | Duas fontes de verdade do schema; instalação nova vs. upgrade podem divergir | Migrações como fonte única; `init_db` apenas garantia mínima idempotente | G | ALTO |
| ARQ-08 | MÉDIO | seguranca | `nucleo/database.py:1056-1057`, `modelos/empresa_model.py:10`, `servicos/tenant_provisioning_service.py:45-153`, `deploy/oracle/provision-agent.py` | Sem `tenant_id` nas tabelas de negócio: dois tenants no mesmo banco não teriam isolamento por linha | Documentar a invariante "1 tenant por processo/DB" e (se multi-tenant real) introduzir coluna + filtro obrigatório | G | MÉDIO |
| ARQ-09 | MÉDIO | arquitetura | `servicos/tablet_piloto_service.py:21`, `kiosk_offline_facial_service.py:32`, `portal_ponto_service.py:16`, `alerts_service.py:11` | Serviços só executam dentro de request/app context; difícil reaproveitar e testar | Passar configuração/logger por parâmetro; `current_app` só na borda | M | BAIXO/MÉDIO |
| ARQ-10 | MÉDIO | arquitetura | `nucleo/database.py:41-44,51-53,62-63`; `nucleo/limite_pareamento.py:30,38`; singletons `app.py:177,1288` | Caminhos e conexões globais mutáveis: ponto único de falha e de contaminação entre contextos | Objeto de configuração/ciclo de vida injetado; proibir mutação global em runtime | G | ALTO |
| ARQ-11 | MÉDIO | seguranca | `nucleo/auth.py:785/795/972`, `nucleo/access_scope.py:77/100`, `nucleo/auth.py:677-753` | Autorização decidida em 3 camadas independentes; divergência pode liberar acesso sem falhar teste unitário | Uma única função de decisão por Tipo de recurso, chamada pelas 3 camadas | M | BAIXO |
| ARQ-12 | BAIXO | arquitetura | `rotas/__init__.py:43-52`, `nucleo/application_handlers.py:19-36`, `app.py:967,978` | Ordem de bootstrap é contrato implícito; handler ausente → `RuntimeError` em requisição | Registrar dependências explicitamente e falhar no boot (não na requisição) | M | MÉDIO |
| ARQ-13 | BAIXO | arquitetura | `rotas → rotas` = 23 importações (matriz 2.1) | Módulos de rota se conhecem; mudança em um quebra outro | Fachada de rotas ou moveção para Blueprint (ARQ-06) | M | BAIXO |
| ARQ-14 | BAIXO | higiene | arquivo versionado `servicos/ponto_import_service.py,cover` (27.885 bytes) | Artefato de ferramenta dentro do código-fonte | Remover do índice + regra no `.gitignore` | P | BAIXO |
| ARQ-15 | MÉDIO | seguranca | `static/js/core/dom-safe.js:71`; `static/js/pages/funcionario_app_facial_admin.js:31`; `static/js/pages/tablet_ponto__context1_v26.js:1776`; `static/js/pages/trabalho.js:7` | Escapes concorrentes podem divergir (XSS por omissão de aspas) | Um único escape que cubra atributos; proibir redefinição local (lint) | M | BAIXO |
| ARQ-16 | INFO | manutenibilidade | `static/js/pages/tablet_ponto__context1_v26.js` (3.711 L), `templates/tablet_ponto.html:252` | Arquivo único e enorme no caminho crítico do kiosque | Fatiar por responsabilidade com versionamento por hash | G | MÉDIO |
| ARQ-17 | INFO | manutenibilidade | `tools/` versiona 4 utilitários (273 L); o working dir contém toolchain não rastreado (`tools/python/`) | Ambiguidade sobre o que é ferramenta do projeto | Documentar/limpar escopo de `tools/` | P | BAIXO |

**Totais:** CRÍTICO 1 · ALTO 4 · MÉDIO 7 · BAIXO 3 · INFO 2 = **17 achados**.

## 7. Ordem proposta às Fases 2-12

Justificativa: os achados acima indicam que **o custo de qualquer correção futura está em
`analytics_service` + `database` + `rotas` monolíticas**, e que **a autorização é decidida em três
lugares**. Portanto a ordem prioriza (a) o que é invariante de sessão/tenant, (b) o que muda com
mais frequência, (c) o que é só leitura de evidência.

| Ordem | Fase | Arquivos-alvo prioritários (encontrados nesta fase) | Motivo |
|---|---|---|---|
| 1 | **Fase 3 — Segurança** | `nucleo/auth.py` (872 L; 3 camadas de decisão), `nucleo/access_scope.py`, `rotas/api_v1_dispositivos_rotas.py:328`, `rotas/branding_rotas.py`, `nucleo/database.py:1056-1057` (tenant), `static/js/core/dom-safe.js:71` + 3 escapes locais | ARQ-08/11/15: fronteiras de tenant e autorização são o maior risco antes de tocar em código |
| 2 | **Fase 3 — SQLite/DB** | `nucleo/database.py:656-1841`, `nucleo/migrations.py:1078-1167`, `modelos/empresa_model.py` | ARQ-07/10: duas fontes de schema + estado global de caminho |
| 3 | **Fase 2 — Python (bug-hunting)** | `servicos/tablet_piloto_service.py` (5.106 L; `registrar_batida:3253`, `_total_comando`), `servicos/kiosk_offline_facial_service.py:859`, `servicos/ponto_service.py`, `servicos/banco_horas_service.py:317` | Caminhos críticos de ponto/biometria com funções longas |
| 4 | **Fase 5 — Rotas/Controller** | `rotas/funcionarios_rotas.py` (3.480 L, 128 late imports), `rotas/analytics_rotas.py:34`, `rotas/config_rotas.py:384`, `rotas/tablet_rotas.py:108` | ARQ-06/13: closures gigantes e acoplamento horizontal |
| 5 | **Fase 4/Fase 6 — Analytics** | `servicos/analytics_service.py:127-194,225`, `servicos/kpi_service.py:20`, `servicos/analytics_dashboard_financeiro.py:46-54`, `servicos/analytics_projecao_pagamento.py:66-78` | ARQ-04: maior arquivo do sistema, aliasagem de privados |
| 6 | **Fase 7 — Frontend/JS** | `static/js/pages/tablet_ponto__context1_v26.js`, `static/js/core/dom-safe.js`, `static/js/app-core.js` | ARQ-16/15: escape duplicado e arquivo de 3.711 L |
| 7 | **Fase 8 — HTML/CSS/UX** | `templates/tablet_ponto.html:252`, `templates/` (63) | Depende do contrato de assets da Fase 7 |
| 8 | **Fase 9 — Java/PowerShell** | `scripts/windows/windows_service.py:497`, `scripts/linux/folha_ponto_ctl.py`, `android/*/LauncherActivity.java` | Independente do núcleo Python; menor acoplamento |
| 9 | **Fase 10 — Performance** | `nucleo/database.py:62-73` (pool por thread), `app.py:1290-1303` (threads), `servicos/analytics_service.py` (N+1 de dashboards) | Só depois de conhecer o schema (Fase DB) |
| 10 | **Fases 11-12 — Consolidação/plano** | — | Fechamento com segunda validação por modelo |

---

## Apêndice A — Comandos executados e saídas relevantes

```text
git rev-parse --abbrev-ref HEAD  -> security/ajustes-s01-ci-bind-20261203
git rev-parse HEAD               -> 490a3d0c09330f2dfb652b459c8533cf398cb1d7
git ls-files | Measure-Object    -> 1155 arquivos versionados
```

- Contagem arquivos/linhas por diretório: `git ls-files` + `Get-Content | Measure-Object -Line`
  (tabela da seção 1). Binários inflam `static/` e `android/`; os números de texto estão destacados.
- Rotas: `git grep -c "@app.route" -- 'rotas/*.py'` → 432 somados; `git grep -n "add_url_rule"` em
  `api_v1_ui/dispositivos/ponto` → ~11 registros adicionais.
- Blueprints: `git grep -n "Blueprint" -- '*.py'` → **0 ocorrências**.
- Migrações: `Select-String nucleo/migrations.py -Pattern 'def _migration_|MIGRATIONS'` → 24 entradas
  em `MIGRATIONS` (`:1078-1167`); comentário de v12 reservada em `:1110`.
- Grafo de imports/ciclos: scripts AST em
  `%TEMP%\opencode\dep_graph.py`, `cycles.py`, `longfuncs.py`, `lazy_imports.py`
  (saídas transcritas nas seções 2 e 3; **nenhum arquivo do projeto foi criado ou alterado**).
- Permissões por arquivo de rota: `Select-String -Pattern 'permission_required|has_permission|
  has_current_permission|require_validated_session|login_required|admin_required'`.
- `git ls-files | Select-String '__pycache__|\.pyc$'` → 0 (nenum artefato de cache versionado).

**Não acessados:** `dados/**`, `backups/**`, `runtime/**`, `.env*`, `config.ini`, `auth.json`,
fotos/biometria, chaves, bancos. O caminho `dados/folha_ponto.db` é citado apenas como *string*
em `nucleo/database.py:41`.

## Apêndice B — Limitações desta fase

- Sem execução da aplicação, sem pytest, sem migração aplicada: tudo é **estático**.
- Ciclos detectados incluem imports tardios; um ciclo pode não falhar no runtime por causa do
  import dentro de função. A detecção é por grafo de módulos, não por ordem real de carga.
- Duas fusões/aliases de caso (`servicos/ponto_import_service.py,cover`) foram conferidos apenas
  por metadado (`Get-Item Length`).
- A contagem de "rotas" soma decorators e `add_url_rule`; não é o `url_map` real da aplicação.
- Comparativo depende de `AUDITORIA/01_MAPEAMENTO.md` e do consolidado; onde os documentos
  anteriores divergem entre si, prevaleceu a medição desta fase.

## Declaração final

Nenhum arquivo fora deste relatório foi alterado; nenhum dado operacional foi lido.