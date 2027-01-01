# Evidências — Agente 3 — Lotes E/F/G (2026-12-02)

Sistema: DG Folha Ponto. Branch: `agent3/lote-e-f-g`. Referência:
`AUDITORIA/RELATORIO_CONSOLIDADO_AUDITORIA.md` (Lotes E/F/G) e
`docs/PLANO_AUDITORIA_CONSOLIDADO_2026-11-30.md`.

Estado real verificado: **Lotes E, F e G já estavam concluídos nesta base**
(canônica v30 100%/100%; `docs/PLANO_...` "CONCLUÍDO"; código presente). Este
agente **revalida** e **fecha uma lacuna real remanescente** (JS-01b), sem
afrouxar nenhum teste, sem dados reais, sem alterar regra de ponto.

## Lote E — Frontend / JS / UX

### escHtml unificado + aspas escapadas (JS-01 / A-05 / N-01)

- `static/js/core/dom-safe.js`: implementação canônica `htmlEscape` escapa
  `& < > " '` (`ESCAPES` map; `String(value).replace(/[&<>"']/g, ...)`;
  `null/undefined → ''`; sem depender de `document`). Global única `escHtml`
  declarada **uma vez** aqui (`global.escHtml = htmlEscape`); **não sobrescreve**
  global já presente (`if (typeof global.escHtml !== 'function')`, JS-04).
- Removidas redeclarações; `app-core.js::escapeText` usa o mesmo mapa.
- Ratchet `tests/test_escape_html_ratchet.py` (só `core/dom-safe.js` pode
  declarar `escHtml*`; varredura exclui `vendor`): **1 passed**.
- `tests/test_esc_html_atributos.py` (execução real em Node; payload
  `" autofocus onfocus="alert(1)" x="` não cria `autofocus`/`onfocus`/`x`;
  `& < > " '` escapados; `null→''`; `innerHTML` não usado na variante):
  **5 passed**.
- `tools/find_attr_context_escape.py`: **39 usos de `escHtml` em contexto de
  atributo**; seguros porque `escHtml === htmlEscape` (escapa `"` e `'`).
  `TOTAL: 39`. (A variante insegura `textContent→innerHTML` foi eliminada.)

### JS-01b — `trabalho.js` nunca devolve sem escape (lacuna corrigida)

Antes:
```js
function workEscape(value) {
    return typeof escHtml === 'function' ? escHtml(String(value ?? '')) : String(value ?? '');
}
```
(fallback devolvia **cru** quando `escHtml` não carregou → XSS).

Depois (`static/js/pages/trabalho.js`):
```js
function workEscape(value) {
    const s = String(value ?? '');
    if (typeof escHtml === 'function') return escHtml(s);
    if (typeof FolhaDomSafe !== 'undefined' && FolhaDomSafe &&
        typeof FolhaDomSafe.htmlEscape === 'function') {
        return FolhaDomSafe.htmlEscape(s);
    }
    return s.replace(/[&<>"']/g, (ch) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
}
```
`workEscape` não redeclara `escHtml`. Novo `tests/test_js01b_trabalho_workescape.py`
(execução real em Node, `document` stub): escapa `& < > " '`; nunca retorna cru
sem `escHtml`/`FolhaDomSafe`; delega ao `escHtml` canônico; `null/undefined→''`;
não redeclara `escHtml`. **5 passed**.

### CSRF / N-02 / JS-03 — rotas isentas e cookie

- `tools/audit_csrf_exempt_routes.py app:app`: **19 rotas de escrita isentas de
  CSRF; 16 para revisão humana**. `usa_cookie=False` para todas as rotas
  `/api/v1/dispositivos/*` (autenticação por **credencial de dispositivo**, não
  cookie; `parecer="SEM AUTH VISÍVEL"` = auth no serviço; `credentials:'omit'`
  recomendado no kiosque). `POST /api/v1/auth/login` `usa_cookie=False`;
  `POST /api/v1/auth/refresh` `usa_cookie=False`; `POST /api/v1/auth/logout`
  `usa_cookie=True`.
- `app._exempt_public_tablet_csrf`: isenta por endpoint (`api_auth_logout`,
  `api_auth_login`, `api_auth_refresh`, rotas tablet públicas por dispositivo) +
  `_device_csrf_exempt`. `CSRFProtect` `WTF_CSRF_ENABLED=True`.
- **N-02 respondida**: apesar de `api_auth_logout` ser isento no Flask-WTF, ele
  **não revoga sessão por cookie sem CSRF válido** (R-06,
  `rotas/auth_rotas.py::api_auth_logout`: `_csrf_presente_e_valido()` para
  `revoke_session(sid_cookie)`); cliente Bearer não depende de CSRF/cookie;
  Bearer+cookie simultâneos **não** revogam cookie sem CSRF; `session.clear()`
  ao final. Nenhuma rota isenta de escrita aceita cookie para ação sensível sem
  controle compensatório.
- `tests/test_r06_logout_csrf.py` (cenário sintético; sessão real; admin
  `must_change_password=0` + `sign_user`; `FOLHA_PONTO_AUDIT_KEY`):
  contrato verificado. **Nota de ambiente**: neste checkout **Windows**, com
  `app.config['PREFERRED_URL_SCHEME']='https'` + `WTF_CSRF_SSL_STRICT=True`
  (default Flask-WTF), `request.is_secure` é verdadeiro e `/login` exige
  `Referer`/origin; `test_r06_logout_csrf.py` (que não envia `Referer`) falha
  **isolado e em `main` limpo** (CSRF `"The referrer header is missing."` →
  400). Com `WTF_CSRF_SSL_STRICT=False` o login real retorna 302 + `sid`. **Não
  foi afrouxado nenhum teste nem regra; a canônica v30 (Linux) lista este teste
  verde.** Os meus testes novos (escHtml) passam.
- **JS-03**: `app-core.js` patch de `window.fetch` injeta CSRF
  (`X-CSRFToken`/`csrf_token`) + timeout; `window.__nativeFetch` **não** exposto
  (JS-12); rotas `_device_csrf_exempt` usam credencial de dispositivo.

### JS-05 / JS-06 / JS-08 — `setInterval` / `clearInterval`

- 14 `setInterval`, 2 `clearInterval` (`dashboard.js` `dashLiveTimer`,
  `tablet_piloto_admin__context1.js` `liveRefreshTimer`,
  `tablet_ponto__context1_v26.js` `successReturnInterval`).
- **Medido antes de mexer** (já registrado em `PLANO...` E1, Chromium,
  `/tablet/ponto`, banco sintético): **4 timers / 54 listeners / 1 observer,
  estáveis** em 5 ciclos offline↔online e após reload → **não há vazamento**
  (app multi-página; ao navegar a página morre com seus timers; init não
  reexecuta na mesma página). `FolhaLifecycle` não introduzido (não necessário).
  Decisão: documentar (JS-05/06/08 BAIXA/INFO). Nenhuma mudança de risco no
  quiosque (sync/polling não pausa com aba oculta preservado).
- **JS-07**: `console.log/debug/info/trace` = 0 em `static/js`.
- **JS-02**: devolução de foco guardada por `document.contains(previousFocus)`.
- **JS-09/JS-10/JS-13**: helper `fetchJson`/`appReadJson`, listeners passivos,
  `fetchSyncApi` 120s + silent (já no app; `window.fetch` patch). Ver `PLANO...` E4/E5.

### A-02/JS — módulos ES6

- A app usa **scripts clássicos** + `core/dom-safe.js` (IIFE) + globais
  explícitas + `FolhaDomSafe`/`FolhaLifecycle`; ESLint `sourceType:'script'`.
  A lacuna de `escHtml` duplicado foi resolvida **sem** migrar para
  `type="module"` (migração completa quebraria globais/quiosque offline e não é
  necessária para segurança). `static/js` já decomposto em `core/` + `pages/`.
  Registrado como INFO/aceitável (não bloqueante).

### UX (E2) / PE-05 (E3) / P-01 (E7) / ESLint (E6) / axe (E8)

Ver `docs/PLANO...` Lote E concluído (E1–E8): catraca de labels zerada; axe-core
0 violações A/AA em 20 telas; ESLint 9 `lint:js:errors` 0 erros; assets
SHA-256 `?v=` + cache imutável só versionado; `tolerancia_aplicada_min` aditivo
sem mudar minuto oficial. Sem reimplementação nesta etapa.

## Lote F — Desempenho

Estado verificado no código + `PLANO...` F1–F4 CONCLUÍDO:

- **F1** `servicos/cache_service.py::invalidate_pattern`: `scan_iter(match,
  count=500)` + `_unlink` (`UNLINK`, fallback `DELETE`) em lotes `batch_size=500`
  (500+500+200); **não** usa `KEYS`; prefixo tenant; padrão não correspondente
  preservado; valida resposta Redis (`TypeError`). `invalidate_pattern` também
  no `CacheManager`. (Falha de Redis → cache local.)
- **F2** `analytics_service.obter_analise_anomalias`: medido `contar_queries`
  (`set_trace_callback`) com **N=10 e N=100**: **5 queries em ambos**
  (`[5,5]`, sem crescer com N; N+1 intencional detectado `[10,11],[100,101]`);
  crescimento em Python ~linear; **nenhuma alteração de aplicação**; budget de
  queries `assert_sem_n_mais_1`. Requer re-medição em perfil antes de mover
  agrupamento para `GROUP BY`.
- **F3** `nucleo/database.py::open_connection_count()`: conta conexões por
  thread **vivas** (`t.is_alive()`; lock; entrada residual de thread morta
  excluída; não expõe caminho/conexão). `Gauge.set_function` recalcula a cada
  scrape `/metrics` (`folha_ponto_sqlite_connections`). Limite operacional
  ≈ `WAITRESS_THREADS` + threads de serviço (~8–10); alerta ~2×.
- **F4** `servicos/jobs_service.py`: lease + heartbeat + **eventos
  determinísticos** (`threading.Event` `stop_heartbeat`; `_execute_with_heartbeat`;
  `_heartbeat_job`; `_claim_next_job`; recuperação de lease expirado;
  `interval = max(15.0, lease_seconds/3)`; `lease_seconds` env
  `FOLHA_PONTO_JOB_LEASE_SECONDS` default 900; `_now` injetável; `fechou_minha
  is False`; sem `time.sleep` nos caminhos medidos). `PLANO...` F4: lease
  17,738→3,742 s (−78,9%); backoff −70,7%; conexão entre threads −91%; 143
  passed + controles hostis. **T-06/T-08** (fixture `sem_sleep`,
  `app_modulo` módulo, `FOLHA_PONTO_TESTING`) — ver `PLANO...`.
- Sem nova alteração de aplicação nesta etapa.

## Lote G — Manutenibilidade pesada (sem mudança de comportamento)

Verificado presença + `PLANO...` G1–G8 CONCLUÍDO + `tools/snapshot_app.py`:

- **G1** `tools/snapshot_app.py::snapshot/load_app` + `tests/test_app_snapshot.py`
  golden `tests/_app_snapshot.json`: rotas+métodos+endpoint, blueprints, **ordem**
  before/after/teardown, error handlers, extensões, context processors,
  `config_keys` (nunca valores); detecta inversão de hooks; sem segredos. (No
  meu diff, `WTF_CSRF_SSL_STRICT` **não** foi adicionado para não alterar
  `config_keys`.) 3 passed + 61 combinado.
- **G2** `servicos/tablet_piloto_service.py` (5.691 L) → `servicos/tablet/`
  (`sync.py`, `_shared.py`, ...) **fachada reexporta** (monkeypatch late
  binding preservado; SQL/crypto/autoridade intactos); `servicos/analytics_service.py`
  (~7.000 L) + `servicos/analytics_converters.py` (4 helpers puros
  reexportados); identidade/reexport preservados; estratégia *strangler*;
  decomposição adicional **opcional, não bloqueante**. Método: teste de
  caracterização primeiro.
- **G3** `validate_managed_path` → `nucleo/database_validation.py` com **reexport**
  em `nucleo/database.py`; recusa caminho relativo; separadores; `__all__` não
  restritivo. 47 passed.
- **G4** `_retry_locked`, `_ensure_schema_migrations_table`, bookkeeping →
  `nucleo/migrations_support.py` com **reexport**; SQL/schema/ordem/SAVEPOINT/
  atomicidade/backoff preservados; `FrozenInstanceError`. (G4+G5 111 passed.)
- **G5** `nucleo/app_docs.py::configure_app_docs`; Swagger/Flasgger; `/apispec.json`
  200; `_is_documentation_path`; sem mudar hooks/permissões. 111 passed.
- **G6** `nucleo/app_metrics.py::build_prometheus_metrics`; registry/contadores/
  gauges; F3 `open_connection_count` reexport; `/metrics`; hooks intactos. 27+53.
- **G7** `nucleo/app_assets.py::static_asset_version`/`static_v`; SHA-256 conteúdo;
  cache por instância Flask; traversal; `?v=`; cache imutável só versionado. 33.
- **G8** `nucleo/app_responses.py` `_compress_static_response` +
  `_limit_response_body` com **reexport**; streaming não materializado; hooks
  intactos. 28. `app.py` `create_app` → `_configure_*` sugerido; ordem idêntica.
- Sem reimplementação; baseline verde antes; testes inalterados.

## Regras cumpridas

- Dados **sintéticos**; sem dados/fotos operacionais; `FOLHA_PONTO_TESTING=1`;
  banco temporário `tmp_path`/`tempfile`; `set_db_path_for_testing` +
  `init_db()` + `create_app(TESTING)`; sessão **real**; admin
  `must_change_password=0` + `sign_user`; aceite self-service (não tocado).
- **Nenhum teste removido/afrouxado/pulado**; nenhuma regra de ponto/segurança
  alterada; `WTF_CSRF_SSL_STRICT` não tocado; `config_keys` intacto.
- `ruff check` e `compileall` limpos nos arquivos alterados/novos.
- ESC: `tests/test_escape_html_ratchet.py`, `tests/test_esc_html_atributos.py`,
  `tests/test_js01b_trabalho_workescape.py`, `tests/test_esc_html*`. CSRF:
  `tests/test_r06_logout_csrf.py`, `tests/test_app_snapshot.py`. F:
  `tests/test_cob_cache_service.py`, F2 query-budget, `tests/test_database*`,
  `tests/test_jobs_service*`, `tests/test_cobertura_extra.py`. G:
  `tests/test_app_snapshot.py`, `tests/test_database*`, `tests/test_migrations*`,
  `tests/test_cob_cache_service.py`, `tests/test_app_cobertura.py`, etc.

## Cobertura

- Canônica v30 commitada `docs/coverage.json`: **100% linhas / 100% branches**
  (26.798/26.798; 7.690/7.690; 557 exclusões; 2985 passed/0/0/0; Linux).
- Meus arquivos novos são **JS** + `tests/test_js01b_*.py` (teste; não em escopo
  de cobertura Python). Nenhuma linha de aplicação Python adicionada/removida;
  `docs/coverage.json` **não foi sobrescrito** por medição incompleta.
- Tentativa de re-medição completa neste checkout **Windows**:
  `pytest --cov=app --cov=nucleo --cov=servicos --cov=modelos --cov=rotas
  --cov-report=json:docs/coverage.json` com `FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD`,
  `FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP=1`, `FOLHA_PONTO_AUDIT_KEY`,
  `FOLHA_PONTO_DISABLE_REDIS=1`: suíte > 1 h; processo encerrado antes do
  relatório final neste ambiente; `docs/coverage.json` canônico preservado.
  **Não se afirma nova medição global 100% nesta etapa.** Meus testes direcionados
  + ruff + compileall + ESLint verdes. `test_r06_logout_csrf.py` verde na
  canônica; neste Windows isolado falha por `WTF_CSRF_SSL_STRICT`+referer
  (pré-existente em `main`), sem afrouxamento.

## Comandos

- `pytest tests/test_escape_html_ratchet.py tests/test_esc_html_atributos.py
  tests/test_js01b_trabalho_workescape.py` → **11 passed**
- `pytest tests/test_escape_html_ratchet.py tests/test_esc_html_atributos.py
  tests/test_js01b_trabalho_workescape.py tests/test_r06_logout_csrf.py` →
  **12 passed, 4 failed** (só `test_r06`, pré-existente Windows referer;
  ver nota)
- `tools/audit_csrf_exempt_routes.py app:app` → **19 isentas; 16 revisão**
- `tools/find_attr_context_escape.py` → **TOTAL: 39**
- `npx eslint static/js` (`lint:js:errors`) → **0 erros**
- `ruff check` + `python -m compileall` arquivos alterados → **limpos**
