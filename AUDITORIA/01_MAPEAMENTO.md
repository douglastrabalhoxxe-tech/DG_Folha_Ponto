# 01 — Mapeamento Completo do Projeto

> **Status:** em andamento (Fase 1).  
> **Skills:** `audit-architecture`, `code-review`.  
> **Modelo:** `opencode/deepseek-v4.1-flash-free#high`.  
> **Validação:** segunda leitura independente (especialista somente-leitura).  
> **Nota:** Dois especialistas atingiram limite de quota free em 2026-11-27 22:30; a continuação usa o modelo configurado do coordenador.

## 1. Tecnologias identificadas

| Tecnologia | Versão | Arquivos afetados |
|---|---|---|
| Python | 3.x (implícito) | todo o projeto |
| Flask | 3.1.3 | `app.py`, `flask` em imports |
| Werkzeug | 3.1.9 | `werkzeug.exceptions`, `werkzeug.middleware` |
| SQLite | WAL mode | `nucleo/database.py`, `modelos/*.py` |
| Jinja2 | integrado ao Flask | `templates/` (61 arquivos) |
| JavaScript | vanilla + Playwright | `static/js/` (65 arquivos) |
| CSS | vanilla | `static/css/` (30 arquivos) |
| HTML | Jinja2 | `templates/` (61 arquivos) |
| Java | 5 arquivos | `android/` (APK/TWA) |
| PowerShell | 25 arquivos | `scripts/windows/` |

## 2. Estrutura de diretórios (núcleo)

```
DG_Folha_Ponto/
├── app.py                    (ponto de entrada principal)
├── VERSION
├── requirements.txt
├── requirements-dev.txt
├── .env                      (proibido para leitura automática)
├── config.ini
├── config.yml.backup-*
│
├── nucleo/                   (30 files, ~9.6k linhas)
│   ├── auth.py               (autenticação, permissões)
│   ├── database.py           (conexão, init_db, WAL)
│   ├── migrations.py         (schema versions)
│   ├── security_headers.py   (CSP, headers)
│   └── ...
│
├── modelos/                    (17 files, ~6.6k linhas)
│   ├── sessoes_model.py        (sessions)
│   ├── auditoria_model.py      (audit keys)
│   ├── usuarios_model.py       (auth users)
│   └── ...
│
├── servicos/                   (57 files, ~37.6k linhas)
│   ├── ponto_service.py        (core ponto)
│   ├── tablet_piloto_service.py (batidas, offline)
│   ├── analytics_*.py          (analytics, forecast, profitabilidade)
│   ├── jobs_service.py         (celery-like jobs)
│   ├── monitoring_service.py   (metrics, health)
│   └── ...
│
├── rotas/                       (22 files, ~16.5k linhas)
│   ├── __init__.py            (registro de todos os blueprints)
│   ├── ponto_rotas.py
│   ├── auth_rotas.py
│   ├── tablet_rotas.py
│   ├── portal_ponto_rotas.py
│   ├── api_v1_*.py
│   └── ...
│
├── templates/                   (61 files, ~12k linhas)
├── static/                      (97 files, ~33.8k linhas)
├── tests/                       (233 files, ~71.5k linhas)
├── scripts/                     (25 files, ~4.9k linhas)
├── android/                     (22 files, ~17.1k linhas)
├── tools/                       (excluído do build)
├── deploy/                      (3 files, ~726 linhas)
├── .github/                     (CI/CD)
└── docs/                        (documentação)
```

Excluídos (pelo `shell-counts` anterior): `.git`, `.venv`, `dados/`, `build/`, `dist/`, `__pycache__/`, `node_modules/`, `.pytest_cache/`, `.ruff_cache/`, `runtime/`, `backups/`, `tools/`.

## 3. Módulos e responsabilidades

### 3.1 Camada de infraestrutura (`nucleo/`)

| Arquivo | Responsabilidade |
|---|---|
| `auth.py` | `has_permission()`, `permission_required()`, `create_session()`, login/logout |
| `database.py` | `get_conn()`, `init_db()`, `init_app_routes()`, WAL, transações |
| `migrations.py` | versões, `run_migrations()`, `migration_status()` |
| `security_headers.py` | CSP, segurança HTTP |
| `api_retirement.py` | allowlist de probes, rota deprecated |
| `openapi_schemas.py` | definições Swagger automáticas |
| `maintenance.py` | health check, manutenção |
| `time_utils.py` | fuso horário, UTC |
| `crypto.py` | AES-GCM, assinatura |
| `signature_photo_crypto.py` | foto facial |

### 3.2 Domínio (`servicos/`)

Principais:

| Arquivo | Linhas | Responsabilidade |
|---|---|---|
| `ponto_service.py` | ~850 | cálculo, marcações, batidas |
| `tablet_piloto_service.py` | ~1500 | offline facial, ECDSA P-256, nonce, GPS |
| `analytics_service.py` | ~180 | estatísticas, dashboards |
| `analytics_profitability.py` | ~315 | lucratividade |
| `jobs_service.py` | ~400 | workers, retry, backup jobs |
| `monitoring_service.py` | ~430 | métricas Prometheus, snapshots |
| `portal_ponto_service.py` | ~100 | API portal funcionário |
| `reconhecimento_facial_service.py` | ~390 | YuNet/SFace via OpenCV |
| `tablet_piloto_db.py` | ~550 | schema tablet, migração |
| `backup_service.py` | ~170 | backup/restore SQLite |
| `cache_service.py` | ~55 | Redis cache |
| `push_notification_service.py` | ~170 | Web Push VAPID |
| `android_apk_service.py` | ~120 | APK versionamento |
| `apk_release_service.py` | ~170 | tablet APK sync |

Total: 57 arquivos, ~37.6k linhas

### 3.3 Rotas/Endpoints

Blueprints identificados em `rotas/__init__.py::init_app_routes()`:

| Blueprint | Arquivo | Finalidade |
|---|---|---|
| auth | `auth_rotas.py` | login, logout, CSRF |
| tablet | `tablet_rotas.py` | API tablet (batidas, APK, reconhecimento) |
| ponto | `ponto_rotas.py` | registrar_batida, espelho, histórico |
| portal_ponto | `portal_ponto_rotas.py` | API funcionário |
| api_v1_cadastros | `api_v1_cadastros_rotas.py` | CRUD admin |
| api_v1_ponto | `api_v1_ponto_rotas.py` | ponto via Bearer |
| api_v1_relatorios | `api_v1_relatorios_rotas.py` | exports |
| api_v1_portal | `api_v1_portal_rotas.py` | portal funcionário |
| api_v1_dispositivos | `api_v1_dispositivos_rotas.py` | tablet dispositivos |
| api_v1_ui | `api_v1_ui_rotas.py` | UI endpoints |
| dashboard | `dashboard_rotas.py` | painel admin |
| funcionarios | `funcionarios_rotas.py` | cadastro, espelho, contexto |
| vales | `vales_rotas.py` | vales, aceites |
| relatorios | `relatorios_rotas.py` | relatórios |
| config | `config_rotas.py` | configuração admin |
| branding | `branding_rotas.py` | logo, versão |
| tenant_provisioning | `tenant_provisioning_rotas.py` | provisionamento |
| auditoria | `auditoria_rotas.py` | logs, auditoria |
| logs | `logs_rotas.py` | visualização logs |
| analytics | `analytics_rotas.py` | dados analytics |
| system | `system_rotas.py` | health, live, ready |
| trabalho | `trabalho_rotas.py` | feriados, calendário |

Total: 22 arquivos, ~16.5k linhas

## 4. Pontos de entrada

1. **`app.py:380` — `create_app()`** (1474 linhas)
   - Load config, secret, cookies, session
   - Register rotas, CSRF, errors
   - Init DB, tablet DB, demo data
   - Start workers, telemetry, backup scheduler
   - Return Flask app factory

2. **Workers em background** (`app.py:1332`+)
   - `_start_background_services()` → `jobs_service.start_worker()`, `telemetry`, backup/sessões

3. **Models de dados** (`modelos/`)
   - SQLite schemas via SQLAlchemy-like pattern

4. **Rotas principais** (`init_app_routes()`)
   - Auth, Tablet, Dashboard, Pontos, Vales, Relatórios, Config, Branding, Tenant

## 5. Dependências e bibliotecas

### 5.1 Runtime (requirements.txt)

Flask==3.1.3, Werkzeug==3.1.9, Flask-WTF==1.2.2, ReportLab==4.4.10,
waitress==3.0.2, Flask-Limiter==4.1.1, cryptography==50.0.0,
pywebpush==2.0.1, numpy==2.5.0, Pillow==13.0.0,
opencv-contrib-python-headless==4.13.0.92, flasgger==0.9.7.1,
redis==5.0.1, pywin32==311, python-json-logger==2.0.7,
tzdata==2026.3, prometheus-client==0.21.1

### 5.2 Dev (requirements-dev.txt)

pytest==9.2.0, pytest-cov==7.1.0, coverage==7.17.2, ruff==0.17.4

### 5.3 Import graph de app.py → outros módulos

```
app.py
├── nucleo/*
│   ├── api_response
│   ├── api_retirement
│   ├── auth
│   ├── database
│   ├── maintenance
│   ├── migrations
│   ├── openapi_inventory
│   ├── openapi_schemas
│   ├── security_headers
│   └── time_utils
├── modelos/*
│   ├── auditoria_model
│   ├── empresa_model
│   └── sessoes_model
├── rotas/*
│   ├── __init__ (init_app_routes)
│   ├── auth_rotas
│   ├── tablet_rotas
│   ├── ponto_rotas
│   └── ...
├── servicos/*
│   ├── branding_service
│   ├── demo_service
│   ├── jobs_service
│   ├── monitoring_service
│   ├── security_monitor
│   ├── tablet_piloto_db
│   └── telemetry_service
└── terceiros
    ├── flasgger
    ├── prometheus_client
    ├── psutil
    └── waitress
```

## 6. APIs e integrações

### 6.1 Internas
- `/health`, `/live`, `/ready` — liveness/readiness probes
- `/metrics` — Prometheus (requer `system.metrics` permission)
- `/api/docs`, `/apispec.json` — Swagger UI
- Workers jobs: analytics refresh, backup, session cleanup

### 6.2 Web Push
- VAPID: `servicos/push_notification_service.py`
- `FOLHA_PONTO_VAPID_PATH` default → `dados/vapid_keys.json` (não inspecionado)

### 6.3 Tablet/Kiosque
- ECDSA P-256, SHA-256, nonce anti-replay
- GPS fixo, YuNet/SFace via cv2
- SQLite local (`tablet_piloto_db.py`)

### 6.4 Android APK
- TWA + Play/App Management
- `runtime/apk/` → `app.pontoflota.com.br`
- Asset Links: `config/android_assetlinks.json`

## 7. Bancos SQLite

**NÃO ABEROS (proibido dados reais)**

| Local | Uso | Módulo |
|---|---|---|
| `dados/folha_ponto.db` | principal | `nucleo/database.py` |
| `dados/ponto_tablet_piloto.db` | tablet | `servicos/tablet_piloto_db.py` |
| `runtime/apk/` | APK metadata | `servicos/android_apk_service.py` |

## 8. Configuração e variáveis de ambiente

Referenciadas em `app.py`, `servicos/` e `rotas/`:

| Variável | Uso | Padrão |
|---|---|---|
| `FOLHA_PONTO_SECRET` | Flask secret | obrigatório |
| `FOLHA_PONTO_AUDIT_KEY` | integridade | obrigatório em prod |
| `FOLHA_PONTO_PORT` | porta server | 5000 |
| `FOLHA_PONTO_HOST` | bind address | 0.0.0.0 |
| `FOLHA_PONTO_COOKIE_SECURE` | cookie Secure | auto |
| `FOLHA_PONTO_TRUST_PROXY` | ProxyFix | False |
| `FOLHA_PONTO_ENABLE_ONLINE_FEATURES` | API online | True |
| `FOLHA_PONTO_DISABLE_REDIS` | cache Redis | False |
| `FOLHA_PONTO_VAPID_PATH` | Web Push keys | `dados/vapid_keys.json` |
| `FOLHA_PONTO_USE_SSL` | HTTPS | False |
| `FOLHA_PONTO_USE_WAITRESS` | WSGI server | auto |
| `FOLHA_PONTO_ENABLE_SCHEDULER` | backup scheduler | 1 |

## 9. Comunicação frontend ↔ backend ↔ banco

- **HTML**: Jinja2 em `templates/`, `TEMPLATES_AUTO_RELOAD=True`, CSP nonce injectado
- **JS**: vanilla em `static/js/`, fetch/XMLHttpRequest, CSRF token via meta ou cookie
- **CSS**: vanilla, `Cache-Control: no-store` para HTML/JS
- **API**: Flask + Flasgger (Swagger UI em `/api/docs`)
- **SSE**: `EventSource` em `static/sw.js` (service worker), endpoint não listado
- **PNG/WebP**: fotos perfis, assinatura, tablet (base64 em JSON)

## 10. Funcionalidades e fluxos principais

| Área | Arquivos principais | Fluxo |
|---|---|---|
| Registro de ponto | `ponto_service.py`, `ponto_rotas.py` | cliente → API → gravar → auditoria → outbox |
| Portal funcionário | `portal_ponto_service.py`, `api_v1_portal_rotas.py` | login → sessão → dados pessoais |
| Tablet offline | `tablet_piloto_service.py`, `tablet_rotas.py` | pareamento → prova ECDSA → GPS → batida → sync |
| Analytics | `analytics_service.py`, `analytics_*.py` | dados → processamento → dashboards |
| Backup | `backup_service.py`, jobs | SQLite WAL → copy → compress → upload |

## 11. Arquivos críticos

| Arquivo | Linhas | Motivo |
|---|---|---|
| `app.py` | 1474 | factory principal, middlewares, workers |
| `servicos/ponto_service.py` | ~850 | cálculo salário, regras de ponto |
| `servicos/tablet_piloto_service.py` | ~1500 | offline facial, ECDSA, nonce, GPS |
| `modelos/sessoes_model.py` | ~250 | sessões, CSRF, tokens |
| `nucleo/database.py` | ~300 | conexão, transações, WAL |
| `servicos/jobs_service.py` | ~400 | workers, retry, backup jobs |
| `nucleo/auth.py` | ~450 | permissões, escopo |

## 12. Diagrama de comunicação (descrição)

```
[Cliente Web] --HTTPS--> [Flask/Werkzeug] --SQLite--> [folha_ponto.db]
       |                     |                        |
       |--SSE--> [service-worker]                     |
       |                                          [WAL Mode]
       |
[tablet] <--WiFi/Network--> [Flask]
       |            (sem WebSocket)  |
       |--Offline ECDSA/GPS--> [tablet_piloto.db]
       |--Sync--> [folha_ponto.db] (migração 16+)

[Prometheus] <--/metrics (admin)--> [Flask]
[Android APK] <--/apk/*--> [Flask]
```

## 13. Limitações

- **Ferramentas ausentes:** Pyright, Bandit, pip-audit, ESLint, Node, Java/Gradle, PSScriptAnalyzer, CLI `sqlite3`. Substituições por revisão manual documentadas.
- **Dados operacionais:** `dados/`, `backups/`, `.env`, `config.ini` NÃO foram abertos.
- **Fotos pessoais:** NÃO usadas. Imagem e vetores sintéticos apenas.
- **Tablet Kiosque:** não testado hardware real.
- **Web Push:** assetlinks não inspecionado além de metadados.
- **Especialistas:** quota free esgotada; continuação pelo coordenador.

## 14. Evidências

- `docs/coverage.json` (v30: 100% linhas, v31: baseline anterior)
- `shell output` (data/hora, file counts, pip check OK, Playwright 1.65.2)
- `app.py` imports análise
- `rotas/__init__.py` blueprints list
- Arquivos inventariados (contagem)

---

**Próximos passos:** 
- Fase 2: auditoria Python (`audit-python`) com Ruff, revisão de segurança, testes críticos.
- Fase 3: auditoria SQLite (`audit-sqlite`) usando cópias sintéticas.
- Fase 4-5: JavaScript/HTML/CSS/UX.
- Fase 6: Java/PowerShell (revisão estática).
- Fase 7: segurança geral (`audit-security`).
- Fase 8: desempenho (`audit-performance`).
- Fase 9: testes (`folha-ponto-testing`, `pytest-coverage-audit`).
- Fase 10: arquitetura (`audit-architecture`).
- Fase 11: relatório consolidado (`audit-reporting`), só após validação.
- Fase 12: correções (após aprovação).