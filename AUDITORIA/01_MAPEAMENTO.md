# 01 — Mapeamento Completo do Projeto

> **Status:** concluído (Fase 1) — **versão independente substituiu a original**.
> **Modelo principal (matriz):** `nvidia/poolside/laguna-xs-2.1`.
> **Verificação de métricas e consolidação:** `nvidia/stepfun-ai/step-5-preview` (coordenador).
> **Secundário (validação):** `nvidia/nvidia/nemotron-3.5-lightning-30b-a3b` — pendente.
> **Skills:** `audit-architecture`, `code-review`.

## 0. Controle de qualidade desta reexecução

A Fase 1 foi **refeita** por `nvidia/poolside/laguna-xs-2.1` (a versão original era de
`step-5-preview`, fora da matriz). O coordenador reverificou todas as métricas por
script e **corrigiu divergências**:

| Métrica | Afirmação do especialista | Verificado (script) | Decisão |
|---|---|---|---|
| `app.py` | 1434 linhas | **1474** | corrigido |
| `nucleo/*.py` | 31 arquivos | **30** | corrigido |
| `modelos/*.py` | 18 arquivos | **17** | corrigido |
| `servicos/*.py` | 63 arquivos | **57** | corrigido |
| `rotas/*.py` | 23 arquivos | **23** | confirmado (**a versão anterior do coordenador dizia 22 — erro corrigido**) |
| `templates/**/*.html` | 65 | **61** (48 no nível raiz) | corrigido |
| `static/**/*.js` | — | **65** | acrescentado |
| `static/**/*.css` | — | **30** | acrescentado |
| `scripts/**/*.ps1` | 25 | **14** (40 arquivos no total, incl. `.bat`/`.sh`) | corrigido |
| `.github/` | "não existe" | **existe**: `workflows/ci.yml` + `pull_request_template.md` | **REFUTADO** — CI existe |
| `deploy/**/*` | 18 | **16** | corrigido |
| `android/**/*` | 44 | **175** | corrigido |
| migrações | "22 (001-023)" | **23** | corrigido (inconsistente no próprio texto) |

**Tamanhos reais descobertos nesta verificação** (as leituras anteriores do coordenador
foram parciais): `nucleo/database.py` **1886 L** (lia 1255),
`servicos/tablet_piloto_service.py` **5691 L** (lia 1639),
`nucleo/migrations.py` **1246 L**, `modelos/sessoes_model.py` **592 L**.

---

## 1. Tecnologias identificadas

| Tecnologia | Versão | Onde |
|---|---|---|
| Python | 3.12 (alvo `pyproject.toml`) | todo o projeto |
| Flask | 3.1.3 | `requirements.txt:3`, `app.py` |
| Werkzeug | 3.1.9 | `requirements.txt:6`, `app.py:32` |
| SQLite | WAL | `nucleo/database.py:577-578` |
| Jinja2 | integrado ao Flask | `templates/` (61 HTML) |
| JavaScript | vanilla + Playwright 1.65.2 | `static/js/` (65 JS) |
| CSS | vanilla + Bootstrap 5 | `static/css/` (30 CSS) |
| Java | 5 arquivos | `android/*/app/src/main/java/` |
| PowerShell | 14 `.ps1` | `scripts/windows/` |
| Android SDK/Gradle | wrapper | `android/*/gradle/wrapper/` |

## 2. Estrutura de diretórios

```
DG_Folha_Ponto/
├── app.py                    (1474 L — factory, middlewares, workers, CLI)
├── VERSION, requirements.txt, requirements-dev.txt, pyproject.toml
├── config.ini                (NÃO lido — proibido)
├── nucleo/                   (30 .py — infra)
├── modelos/                  (17 .py — persistência)
├── servicos/                 (57 .py — domínio)
├── rotas/                    (23 .py — HTTP/blueprints)
├── templates/                (61 .html)
├── static/                   js 65 / css 30 / vendor / img
├── tests/                    (233 .py)
├── scripts/                  windows 14 .ps1 / linux / android (40 arquivos)
├── android/                  175 arquivos — 2 projetos (TWA portal + kiosque)
├── tools/                    (excluído do build)
├── deploy/                   (16 arquivos)
├── .github/                  workflows/ci.yml + pull_request_template.md
├── docs/ e AUDITORIA/
```

Excluídos da contagem: `.git`, `.venv`, `dados`, `build`, `dist`, `__pycache__`,
caches, `node_modules`.

## 3. Módulos e responsabilidades

### 3.1 `nucleo/` (infraestrutura)
`auth.py` (1021 L) autenticação/autorização/isolamento do portal;
`database.py` (**1886 L**) conexão, PRAGMAs, DDL bootstrap, migração, validação de
caminho/identificador; `migrations.py` (1246 L) 23 migrações + retry;
`security_headers.py` CSP/headers; `security_integrity.py` assinaturas e política de
senha; `field_crypto.py`, `signature_photo_crypto.py`, `tablet_data_crypto.py`
criptografia; `access_scope.py` escopo; `ponto_integrity.py` integridade do ponto;
`api_response.py`, `api_contract.py`, `api_retirement.py`, `openapi_schemas.py`,
`openapi_inventory.py`; `maintenance.py`, `time_utils.py`, `jornada.py`,
`jornada_legal.py`, `limite_pareamento.py`, `money.py`, `structured_logger.py`,
`documentos_vinculo.py`, `domain_outbox.py`, `anexos_seguranca.py`, `path_utils.py`,
`application_handlers.py`.

### 3.2 `servicos/` (domínio)
`ponto_service.py` (536 L) espelho; `tablet_piloto_service.py` (**5691 L**) offline,
ECDSA, nonce, GPS, cripto, idempotência; `tablet_piloto_db.py` schema do tablet;
`kiosk_offline_facial_service.py`, `ponto_import_service.py`, `backup_service.py`,
`jobs_service.py`, `monitoring_service.py`, `security_monitor.py`,
`reconhecimento_facial_service.py`, família `analytics_*`, `cache_service.py` (578 L),
`push_notification_service.py`, `android_apk_service.py`, `apk_release_service.py`,
`demo_service.py`, `tenant_provisioning_service.py`, `system_events_service.py`,
`contingencia_service.py`, `fechamento_guiado_service.py`, etc.

### 3.3 `rotas/` — 23 arquivos, 22+ blueprints
`auth`, `tablet`, `ponto`, `portal_ponto`, `api_v1_cadastros`, `api_v1_ponto`,
`api_v1_relatorios`, `api_v1_portal`, `api_v1_dispositivos`, `api_v1_ui`, `dashboard`,
`funcionarios`, `vales`, `relatorios`, `config`, `branding`, `tenant_provisioning`,
`auditoria`, `logs`, `analytics`, `system`, `trabalho` — registrados em
`rotas/__init__.py`.

## 4. Pontos de entrada
1. `app.py:380` `create_app()` — factory (config, secret, cookies, CSRF, blueprints,
   error handlers, OpenAPI, métricas, contexto, workers).
2. `app.py:1332` `_start_background_services()` — jobs, telemetry, scheduler de backup
   e limpeza de sessões.
3. `app.py:1228-1240` `get_app()` — singleton.
4. `static/tablet_piloto_sw.js` — service worker do quiosque.
5. `android/folha-ponto-apk/` (TWA do portal) e
   `android/folha-ponto-terminal-apk/` (kiosque WebView nativo).
6. `scripts/windows/*.ps1` — serviço Windows, configuração de servidor, backup,
   dependências, Cloudflare.

## 5. Dependências
**Runtime** (17 pinadas): Flask 3.1.3, Flask-WTF 1.2.2, ReportLab 4.4.10,
Werkzeug 3.1.9, waitress 3.0.2, Flask-Limiter 4.1.1, cryptography 50.0.0,
pywebpush 2.0.1, numpy 2.5.0, Pillow 13.0.0,
opencv-contrib-python-headless 4.13.0.92, flasgger 0.9.7.1, redis 5.0.1,
pywin32 311, python-json-logger 2.0.7, tzdata 2026.3, prometheus-client 0.21.1.
**Dev**: pytest 9.2.0, pytest-cov 7.1.0, coverage 7.17.2, ruff 0.17.4.
`pip check` → sem dependências quebradas.

## 6. APIs e integrações
- `/health`, `/live`, `/ready` (probes), `/metrics` (Prometheus, requer permissão),
  `/api/docs` + `/apispec.json` (Swagger).
- **SSE confirmado:** `rotas/tablet_rotas.py:1042` (`mimetype="text/event-stream"`) e
  `rotas/system_rotas.py:232-233` (`/api/system/events`, `/api/v1/system/events`).
- Web Push (VAPID); Google Maps (`frame-src` na CSP); Cloudflare (túnel via PS1);
  APK para o kiosque; ECDSA P-256 + nonce para provas offline.

## 7. Bancos SQLite
| Banco | Papel | Módulo |
|---|---|---|
| `dados/folha_ponto.db` | principal | `nucleo/database.py:22` |
| `dados/ponto_tablet_piloto.db` | tablet | `servicos/tablet_piloto_db.py` |
| `runtime/demo/*.db` | demo | `nucleo/database.py` |
| `:memory:` | testes | `set_db_path_for_testing` |
| base anexada `tablet_store` | biometria separada | `tablet_piloto_service.py:5471-5475` |

**Nenhum banco foi aberto.** 23 migrações versionadas.

## 8. Variáveis de ambiente (apenas nomes)
`FOLHA_PONTO_SECRET`, `FOLHA_PONTO_AUDIT_KEY`, `FOLHA_PONTO_PORT`, `FOLHA_PONTO_HOST`,
`FOLHA_PONTO_COOKIE_SECURE`, `FOLHA_PONTO_TRUST_PROXY`,
`FOLHA_PONTO_ENABLE_ONLINE_FEATURES`, `FOLHA_PONTO_DISABLE_REDIS`,
`FOLHA_PONTO_VAPID_PATH`, `FOLHA_PONTO_USE_SSL`, `FOLHA_PONTO_USE_WAITRESS`,
`FOLHA_PONTO_ENABLE_SCHEDULER`, `FOLHA_PONTO_DEMO_MODE`, `FOLHA_PONTO_DB`,
`FOLHA_PONTO_DEMO_DB`, `FOLHA_PONTO_BACKUP_DIR`, `FOLHA_PONTO_ALLOWED_PATH_ROOTS`,
`FOLHA_PONTO_FORCE_HSTS`, `FOLHA_PONTO_SLOW_QUERY_MS`,
`FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD`, `FOLHA_PONTO_API_ACCESS_TTL`,
`FOLHA_PONTO_API_REFRESH_TTL`, `FOLHA_PONTO_LOGIN_RATE`, `REDIS_URL`,
`RATELIMIT_STORAGE_URI`, `FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT`, `NOTIFY_SOCKET`,
`WERKZEUG_RUN_MAIN`, `WAITRESS_THREADS`.

## 9. Comunicação frontend ↔ backend ↔ banco
Jinja2 com `TEMPLATES_AUTO_RELOAD` e CSP nonce (`app.py:864-876`); JS vanilla com
`fetch` (wrapper `app-core.js` injeta CSRF); `Cache-Control: no-store` em HTML/JS
(`app.py:832-839`); SSE; fotos em base64/JSON; service worker do quiosque;
`config/android_assetlinks.json` confirma package `com.example.folhaponto` e
fingerprint SHA-256 (metadado lido, sem execução).

## 10. Arquivos críticos ("god modules")
| Arquivo | Linhas reais | Motivo |
|---|---:|---|
| `servicos/tablet_piloto_service.py` | **5691** | offline, ECDSA, nonce, GPS, cripto, APK, sync |
| `nucleo/database.py` | **1886** | conexão, DDL, migração, validação, logging |
| `app.py` | 1474 | factory + middlewares + workers + CLI |
| `nucleo/migrations.py` | 1246 | 23 migrações + retry |
| `nucleo/auth.py` | 1021 | sessão, autorização, isolamento |
| `servicos/analytics_service.py` | ~7000 | múltiplos dashboards e cache |
| `android/.../LauncherActivity.java` | 107 KB | kiosque completo em uma Activity |

## 11. Diagrama
```
[Web] --HTTPS--> [Flask/Waitress] --SQLite WAL--> [folha_ponto.db]
   |--fetch+CSRF--|        |--SSE (/api/*/events)--> [Web]
   |--Web Push--> [VAPID]
[Kiosque Android] --WebView--> [Flask]
   |--offline ECDSA/GPS/nonce--> [tablet_piloto.db]
   |--sync--> [folha_ponto.db]
[Prometheus] <--/metrics--> [Flask]
[Flasgger] <--/api/docs--> [Flask]
[Workers jobs/telemetry/backup/limpeza]
```

## 12. Limitações
- **Leituras parciais:** o coordenador leu `database.py` até 1255 (arquivo tem 1886) e
  `tablet_piloto_service.py` até 1639 (arquivo tem 5691). Achados desses arquivos nas
  Fases 2, 3, 7, 8 e 10 baseiam-se em **leitura parcial** — limitação real, registrada.
- Sem execução; sem Pyright/Bandit/pip-audit/Node/Java/pwsh/sqlite3 CLI.
- `dados/`, `backups/`, `.env`, `config.ini`, chaves e fotos nunca acessados.
- TWA/kiosque não testados em dispositivo.

## 13. Evidências
- Script de contagem (arquivos/linhas por diretório e por arquivo).
- grep `events|EventSource|text/event-stream` → SSE confirmado em 2 módulos.
- Leitura de `config/android_assetlinks.json` (metadados: package + fingerprint).
- Listagem de `.github/` → `workflows/ci.yml`, `pull_request_template.md`.
- Retorno independente do especialista `laguna-xs-2.1` (com correções do coordenador).