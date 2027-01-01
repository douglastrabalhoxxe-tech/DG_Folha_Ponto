# Execução do plano — RELATORIO_CONSOLIDADO_AUDITORIA.md (28/11/2026)

Acompanhamento da execução dos lotes A–G, aprovada pelo usuário em 2026-11-30
("Plano inteiro A–G, em sequência"). Um PR por etapa, com evidência real
(navegador + pytest). Regra do próprio relatório: **baseline verde antes de
aplicar correções**.

## Estado por etapa

| Etapa | Conteúdo | Estado | Evidência |
|---|---|---|---|
| **1. Baseline + N-01 (JS-01)** | 13 falhas do baseline de 28/11 verificadas no código atual: **todas passam**. `escHtml` unificado e escapando aspas | ✅ CONCLUÍDA | 13/13 testes do baseline OK (1 skip legítimo: symlink exige admin no Windows). **208 passed** no recorte. Prova em navegador: o payload `" autofocus onfocus="alert(1)" x="` gera **apenas** o atributo `title` |
| 2. Lote A — Testes | Tautologias, conversão dos `!= 500`, `sid_real()`/`_chamar()` | **LOTE A COMPLETO** (T-01 a T-05) | Sublote 1: 218 passed. Sublote 2: **tautologias 21 → 0**, 61 passed. T-01a: **52 passed**, 11 convertidas. T-01b: **26 passed**, 23 tratadas. T-01c: **24 passed**, 28 tratadas. T-01d: **21 passed**, 35 tratadas. T-01e: **29 passed**, 47 tratadas. **Scanner final: `!= 500` = 0 e tautologias = 0** |
| 3. Lote B — Segurança (deploy/kiosque/backup) | J-01 (ponte nativa HTTP), política de confiança, KDF de backup, hash em downloads PS | **B1, B2 e B3 CONCLUÍDOS** (J-01, KDF de backup, PowerShell hardening) | B1: `KioskTrustPolicy.java` com 3 níveis, **17/17 casos OK em Java puro**. B2: `backup_crypto.py` com scrypt + salt, **46 passed**, 37/37 linhas e 10/10 branches. B3: `SupportsShouldProcess` nas 5 funções destrutivas, `Set-RestrictedAcl` nas credenciais do túnel e `Invoke-VerifiedDownload` compartilhado com SHA-256; **sintaxe PowerShell validada por parser em todos os arquivos** |
| 4. Lote C — Sessão e integridade | `last_seen_at` (P-05py), triggers de validação numérica, revisão de `field_crypto` | **C1–C3 CONCLUÍDOS**; migração criptográfica v2 fica explicitamente pendente | C1: **77 passed**. C2: migração 24, **80 passed**. C3: checklist completo e 5 propriedades novas, **39 passed**; Fernet/falha fechada confirmados, enquanto AAD/HKDF/`kid` permanecem gaps documentados em `EVIDENCIAS_FIELD_CRYPTO_2026-12-01.md` — não declarados como corrigidos |
| 5. Lote D - Arquitetura | Teste de camadas (`test_arquitetura_camadas.py`), ciclo de vida de `get_db()` (A-04), inversão `modelos → servicos` (A-02arq), A-03, P-10, DB-03, P-06/S-05, CSP (S-02/S-04) | **D1-D5 CONCLUÍDOS** | D1: premissa do A-04 (duas APIs) **não reproduzida**; teste novo revelou vazamento real em `close_all_connections()` (desempacotamento de `targets`), corrigido - **42 passed**. D2: o teste de camadas era **no-op** (`ROOT` em `tests/`); corrigido expõe **10 pares** de dívida real, import de topo de `assinatura_model` removido, controle negativo real comprova a trava - **23 passed**. D3: `Flask` só em `TYPE_CHECKING`, prefixo de schema em **lista fechada**, `set_db_path_for_testing` exige `FOLHA_PONTO_TESTING=1` e produção não o chama (AST) - **182 passed**, linhas alteradas 100% cobertas no recorte. D4: invariante do superadmin travado em 6 testes de operação (`add`/`update`/`delete`/`replace_access_policy`/listagem/reenvio do próprio admin), com **controle negativo real** (guardas removidas → 4 failed) - **109 passed** no combinado. D5 (S-02/S-04): `style-src-attr 'none'` (medido: CSSOM continua aplicando, só o atributo `style=` é bloqueado) e `frame-src` restrito a `https://maps.google.com/maps` + `https://www.google.com/maps`; o `<style>` que `aceite-camera-capture.js` injetava era **bloqueado por `style-src-elem`** e deixava o overlay do aceite sem layout - virou `static/css/pages/aceite_camera.css` com **121/121 declarações e 35/35 seletores preservados**; **82 passed** no recorte de CSP e **46 passed** nos testes que renderizam o espelho. Evidências em `EVIDENCIAS_A04_*`, `EVIDENCIAS_A02ARQ_*`, `EVIDENCIAS_D3_2026-12-01.md`, `EVIDENCIAS_P06_2026-12-01.md` e `EVIDENCIAS_S02S04_2026-12-01.md` |
| 6. Lote E — Frontend/JS/UX | N-01 já resolvido na Etapa 1; restam listeners/timers, `setInterval`, acessibilidade | **LOTE E CONCLUÍDO (E1–E8)**; JS-10 permanece INFO aceitável e 107 warnings ESLint são dívida separada | E1: **medido antes de mexer**, como §9.4 exige — `/tablet/ponto` (rota pública, banco sintético) instrumentado em Chromium: **4 timers / 54 listeners / 1 observer, estáveis** em 5 ciclos offline↔online e após reload → **não há vazamento** (app multi-página, init não reexecuta); helper `FolhaLifecycle` **não** foi introduzido. JS-07: `console.log/debug/info/trace` = **0** em `static/js`. JS-12: `window.__nativeFetch` removido (fetch sem CSRF/timeout); `nativeFetch` segue local. JS-02: devolução de foco guardada por `document.contains(previousFocus)` nos dois overlays. Prova em Chromium: `__nativeFetch === undefined`, `fetch` 200, foco volta ao gatilho e não lança quando o elemento foi removido (`pageerrors: []`). **6 testes novos**, controle negativo real **3 failed**, combinado **43 passed**. E2a (UX-01/02/03): detector versionado e catraca **exata por arquivo**; `gestao.html` **28→0** e `gestao_avancada.html` **26→0**, total **157→103**. Em Chromium, 33/46 controles nas duas telas, **0 sem nome**, com 1 anomalia e 10 alertas sintéticos cobrindo os controles dinâmicos; **56 passed** no combinado e controle negativo real **1 failed**. E2b: `perfil.html` **21→0**, `configuracoes.html` **18→0**, `funcionarios.html` **14→0**; 50 labels + 3 `aria-label`, cinco CPF/CNPJ com `inputmode`/`autocomplete`; total **103→50**. Chromium: 24/26/23 controles, **0 sem nome**, todos os 53 IDs presentes; **154 passed** e controle negativo UX-04 **1 failed**. E2c: 33 labels + 16 controles restantes, total **50→0**; detector ignora somente `aria-hidden=true` + `tabindex=-1`, mantendo campo oculto focável sob teste. Catraca zerada; Chromium em 16 rotas mediu **160 controles/0 sem nome**, com 4 metas, 9 onboarding e 1 contingência dinâmicos; **181 passed**. Evidências em `EVIDENCIAS_E1_2026-12-01.md`, `EVIDENCIAS_E2A_2026-12-01.md`, `EVIDENCIAS_E2B_2026-12-01.md` e `EVIDENCIAS_E2C_2026-12-01.md`. E3 (PE-05/A-06): versão de estático passa a **SHA-256 de conteúdo**, cache imutável exige `v` real e cópia antiga sai de web/APK/gerador/manifesto. Medição offline encontrou bug real: shell 200 sem JS; SW `v19` agora pré-cacheia as URLs versionadas extraídas do HTML. Depois: URL `?v=3be50cb51c7b` no cache 200, controller executado, pareamento renderizado, 0 requests da cópia antiga e 0 pageerrors. Reprodução **4 failed→6 passed**, combinado **108 passed** + páginas **6 passed**. E4 (JS-11/JS-13): 16 rotas classificadas pela autoridade real dos serviços; `credentials:'omit'` global rejeitado por quebrar portal/fotos. `fetchSyncApi` em **120 s + silent**, polling/resultado no mesmo wrapper. Chromium concluiu resposta de **16.019,8 ms**, 0 toasts na falha e 0 pageerrors. Admin + credencial inválida: **3×403**, comando pendente; credencial correta: 200. Controle negativo **2 failed**, combinado **169 passed**. E5 (JS-09): heurística 103/174 refinada para 163 call sites/5 candidatos; 4 não aplicáveis e 1 real em `auditoria.js`, agora via `appReadJson`. Chromium: 200 com 1 linha/0 toasts; 403 com mensagem do servidor e aviso global preservado; 0 pageerrors. Controle negativo **1 failed**, combinado **70 passed**. E6: ESLint 9 + lockfile, 134 erros iniciais→**0 erros** após declarar 10 globais reais; 107 warnings preservados (sem `--max-warnings=0`). CI com Node 22/`npm ci`/`lint:js:errors`; controle negativo `no-undef` real e **20 passed**. E7 (P-01): `tolerancia_aplicada_min` aditivo em cálculo/`days`/Swagger e linha no PDF, sem mudar nenhum minuto oficial; **33 passed** no recorte inicial e **185 passed** no combinado; controle negativo **2 failed**. E8: axe-core 4.14.1 em 20 telas reais, **56→20→0 violações A/AA**, todas HTTP 200 e 0 pageerrors. Corrigidos nomes resumidos/contador de notificações/controles-ícone e contraste; CSP preservada. Cenário de dashboard ajustado para mês do registro na virada; mesmo combinado **274 passed**, controle negativo **1 failed**. Evidências em `EVIDENCIAS_E3_2026-12-01.md`, `EVIDENCIAS_E4_2026-12-01.md`, `EVIDENCIAS_E5_2026-12-01.md`, `EVIDENCIAS_E6_2026-12-01.md`, `EVIDENCIAS_E7_2026-12-01.md` e `EVIDENCIAS_E8_2026-12-01.md` |
| 7. Lote F — Desempenho | PE-02 cache, PE-04 N+1/O(n²), PE-06 conexões, T-06/T-08 suíte | **LOTE F CONCLUÍDO (F1–F4)** | F1: `invalidate_pattern` usa `scan_iter` + `UNLINK` em lotes de 500 e fallback `DELETE`; 1.200 chaves removidas em 500+500+200, `outro:x` preservado e `KEYS` nunca chamado. **52 passed**, controle negativo **2 failed**, Ruff/compileall limpos. F2: `obter_analise_anomalias` mediu **5 queries com N=10 e N=100**, com crescimento Python aproximadamente linear; nenhuma alteração de aplicação. Novo orçamento prova o fluxo [5, 5] e detecta N+1 intencional. **3 passed**. F3: `open_connection_count` conta apenas threads vivas e `Gauge.set_function` recalcula a cada scrape, sem alterar teardown nem expor dados. Thread morta excluída com entrada residual; payload sem caminho/conexão. Limite ≈8–10 e alerta ~2× documentado. Integração independente **78 passed** + snapshot **3 passed**. F4: lease 17,738→3,742 s (−78,9%), backoff −70,7%, conexão entre threads −91%; eventos determinísticos e nova asserção `fechou_minha is False`, com 2 controles hostis. Integração sem shims **143 passed**; `test_cobertura_extra.py` preservado por risco temporal. Evidências em `EVIDENCIAS_F1_CACHE_SCAN_2026-12-01.md`, `EVIDENCIAS_F2_QUERY_BUDGET_2026-12-01.md`, `EVIDENCIAS_F3_SQLITE_CONNECTIONS_2026-12-01.md` e `EVIDENCIAS_F4_TEST_PERFORMANCE_2026-12-01.md` |
| 8. Lote G — Manutenibilidade pesada | Caracterização/decomposição de `create_app`, `tablet_piloto_service.py`, `analytics_service.py`, `database.py`, `migrations.py` | **G1–G8 CONCLUÍDOS**; decomposição adicional opcional, não bloqueante | G1: golden revisado após identificar apenas guard de restore e novas rotas de backup/empresa; sem inversão de hooks. `tools/snapshot_app.py` versionado; teste prova detecção de inversão e ausência de segredos. **3 passed** no snapshot e **61 passed** no combinado de app. Nenhuma refatoração de boot ainda. G3: validação extraída para `database_validation.py` com reexport/delegação; literal de separadores e `import re` corrigidos; caminho relativo segue recusado, `__all__` restritivo removido e script acidental retirado após backup. **47 passed** sem shims. G4: `_retry_locked` e bookkeeping extraídos para `migrations_support.py` com reexport; SQL/schema, ordem, SAVEPOINT, atomicidade e backoff preservados; `FrozenInstanceError` exigido e migração 24 adicionada à expectativa. G4+G5: **111 passed** sem shims. G5: `configure_app_docs` extraído de `create_app` sem mudar hooks/permissões; `/apispec.json` 200 com definições OpenAPI idênticas e snapshot válido. G2 analytics: 4 helpers puros extraídos para `analytics_converters.py` com identidade/reexport preservados; fixture `carga_horaria=44` corrigido para 8 sem afrouxar asserções; recorte amplo **199 passed** sem shims. G6: `build_prometheus_metrics` extrai registry/contadores/gauges sem mover hooks ou `/metrics`; F3 preservado por reexport explícito e snapshot válido. **27 passed** no recorte principal + **53 passed** na regressão de app. G7: `static_asset_version` extraído com cache ainda pertencente à instância Flask; hash/traversal testados e E3/snapshot preservados; **33 passed**. G8: `_compress_static_response` e `_limit_response_body` extraídos com reexport, sem alterar hooks ou streaming; **28 passed**. G2 tablet: `sync.py` + `_shared.py` extraídos para `servicos/tablet/`; fachada preserva autoridade, SQL, crypto e monkeypatches via late binding; antigos 69 cenários agora verdes e recorte amplo **290 passed**. Evidências em `EVIDENCIAS_G1_APP_SNAPSHOT_2026-12-01.md`, `EVIDENCIAS_G2_ANALYTICS_EXTRACTION_2026-12-02.md`, `EVIDENCIAS_G2_TABLET_SYNC_2026-12-02.md`, `EVIDENCIAS_G3_DATABASE_VALIDATION_2026-12-02.md`, `EVIDENCIAS_G4_MIGRATIONS_SUPPORT_2026-12-02.md`, `EVIDENCIAS_G5_APP_DOCS_2026-12-02.md`, `EVIDENCIAS_G6_APP_METRICS_2026-12-02.md`, `EVIDENCIAS_G7_APP_ASSETS_2026-12-02.md` e `EVIDENCIAS_G8_APP_RESPONSES_2026-12-02.md` |

## Etapa 1 — detalhes

**Baseline.** As 13 falhas registradas em
`AUDITORIA/evidencias/resultados_testes/baseline_junit.xml` foram reexecutadas
no código atual (pós-merge com `origin/main` v31 + correções desta sessão):
**13/13 passam** (`test_origem_orfa_redirecionada_por_symlink_e_recusada`
permanece *skipped* por exigir privilégio de administrador no Windows —
limitação de ambiente, não afrouxamento).

**N-01 (escHtml em atributos).** O scanner do relatório encontrou **38 usos em
atributo**. A variante global `textContent -> innerHTML` não escapava aspas e
permitia fechar o atributo e injetar outros (XSS). Correção:

- `core/dom-safe.js::htmlEscape` passa a usar **sempre** o mapa `[&<>"']`
  (sem depender de `document`) e expõe a **global canônica `escHtml`**.
- Removidas as **6 redeclarações** (`layout__main.js`,
  `funcionario_app_home__context1.js`, `contingencia__context1.js`,
  `fechamento_guiado__context1.js`, `tablet_piloto_admin__context1.js`,
  `ponto_pendencias.js` — esta usava `escHtmlLocal`, agora `escHtml`).
- `app-core.js::escapeText` também migrado para o mapa.
- `tests/test_escape_html_ratchet.py` (unificação) e o novo
  `tests/test_esc_html_atributos.py` (5 casos, execução real em Node) **passam**.

**Verificação real (Playwright)**: o payload do relatório gera apenas o
atributo `title` (nada de `autofocus`/`onfocus`/`x`). Páginas `usuarios`,
`ponto/pendencias`, `configuracoes`, `auditoria` e `logs` **sem erros de
console** e com as listas renderizadas (88–100 linhas).

## Agente 1 (2026-12-02) — Lotes A e B re-verificados + endurecidos

Branch `audit/agent1-lote-a-b`. Evidência real:
`docs/EVIDENCIAS_AGENT1_LOTE_A_B_2026-12-02.md`.

- **Lote A** (já completo no checkout; re-verificado + endurecido):
  - `tools/__init__.py` + `tools/audit_weak_asserts.py` (AST) + catraca
    `tests/test_qualidade_assertions_ratchet.py`. Scanner: `!= 500 = 0`,
    tautologias `= 0`. Baseline regenerado **menor** (`totals 0/0`).
  - `sid_real()` agora verifica `is_session_active(sid)`; `sid_real_strict`;
    `sessao_admin(strict=True)`; `_chamar` exige sid real + `is_session_active`
    fora do `try` tolerante. Cookie forjado sem sid não autoriza.
  - `test_qualidade_assertions_ratchet` 1 passed; `test_sessao_real_obrigatoria`
    4 passed; `test_cob_todas_views` 2 passed.
- **Lote B**:
  - **B1 J-01**: `LauncherActivity.isTrustedOrigin` → `allowsSensitiveBridge`
    (HTTPS); não aceita `http://<endereço interno>:5000`. `KioskTrustPolicyTest`
    Java puro TODOS OK (17/17).
  - **B2 KDF backup**: `servicos/backup_crypto.py` scrypt + salt 16B/arquivo +
    `FPB2`, falha fechada, retrocompat SHA-256 só-leitura. (scrypt = KDF;
    não chave estática.) `test_backup_crypto` + `test_backup_service_cobertura`
    + `test_backup_extra` = 46 passed. (Arquivo real: `backup_crypto.py`.)
  - **B3 PowerShell**: `scripts/dev/lint-all.ps1` + `scripts/dev/verify-dev-tools.ps1`
    `SupportsShouldProcess`, `$ErrorActionPreference=Stop`, `Set-StrictMode`,
    sem `catch {}` vazia, `throw`. Sintaxe OK + execução real OK.
- ruff + compileall nos alterados OK. Sem teste removido/afrouxado; sintéticos.

## Regras de continuação

- Um lote por vez, com PR próprio; nunca acumular alterações sem commit.
- Nenhum teste removido/afrouxado; dados sempre sintéticos; sem tocar dados
  operacionais fora do que o usuário autorizar.
- Toda alegação de correção precisa de evidência de execução (não só estática).

## Agente 3 - revalidacao Lotes E/F/G (2026-12-02, branch `agent3/lote-e-f-g`)

Estado verificado no codigo (nao so no doc): **Lotes E, F e G ja concluidos**;
canonica v30 100%/100% preservada. Evidencias:
`docs/EVIDENCIAS_LOTE_EFG_AGENT3_2026-12-02.md`.

**Lacuna real corrigida (Lote E / JS-01b):** `static/js/pages/trabalho.js::workEscape`
antes devolvia `String(...)` **cru** quando `escHtml` nao carregava. Agora nunca
retorna sem escape: `escHtml` canonico -> `FolhaDomSafe.htmlEscape` -> fallback
minimo `& < > " '`. `escHtml` unificado (`core/dom-safe.js`, `htmlEscape`,
`& < > " '`, `null->''`, sem `document`, `if (typeof global.escHtml !== 'function')`
nao sobrescreve, JS-04). Ratchet `tests/test_escape_html_ratchet.py`. N-01
(`tools/find_attr_context_escape.py`, 39 usos em atributo, seguros).
`tests/test_js01b_trabalho_workescape.py` (5, Node real).

**CSRF / N-02 / JS-03 verificado:** `tools/audit_csrf_exempt_routes.py app:app`
19 isentas/16 revisao; rotas `/api/v1/dispositivos/*` usam credencial de
dispositivo (nao cookie); `_exempt_public_tablet_csrf`; `api_auth_logout`
isento mas **revogacao por cookie exige CSRF valido (R-06,
`_csrf_presente_e_valido`)**; Bearer sem cookie; Bearer+cookie nao revoga cookie
sem CSRF; `tests/test_r06_logout_csrf.py`. JS-12 `window.__nativeFetch` nao
exposto; `window.fetch` patch CSRF+timeout.

**JS-05/06/08 verificado:** 14 `setInterval`/2 `clearInterval`; medido (Chromium,
E1) 4 timers/54 listeners/1 observer estaveis em reconexao+reload -> **nao ha
vazamento**; multi-pagina; `FolhaLifecycle` nao introduzido; quiosque sync nao
pausa em aba oculta. **A-02/JS:** scripts classicos + `core/`+`pages/`;
modulos ES6 completos avaliados como **nao necessario/bloqueante-false** sem
quebrar globais/quiosque; INFO.

**Lote F reconfirmado:** F1 `invalidate_pattern` `scan_iter(count=500)`+`UNLINK`
lotes 500 + `DELETE` fallback, sem `KEYS`, prefixo tenant; F2
`obter_analise_anomalias` **5 queries N=10/N=100 [5,5]**, sem N+1, sem alteracao;
F3 `open_connection_count` threads vivas + `Gauge.set_function`, limite ~8-10,
alerta ~2x; F4 `jobs_service` lease + heartbeat + **eventos deterministicos**
(`threading.Event`, `_execute_with_heartbeat`, `_claim_next_job`, recuperacao de
lease, `interval=max(15,lease/3)`, `_now` injetavel), numeros `PLANO...` F4;
T-06/T-08.

**Lote G reconfirmado (sem mudanca de comportamento):** G1 `tools/snapshot_app.py`
+ golden `tests/_app_snapshot.json`, ordem hooks, `config_keys` sem valores, sem
segredos; G2 `servicos/tablet/` + `servicos/tablet_piloto_service.py` fachada;
`analytics_service.py` + `analytics_converters.py`; *strangler*, teste de
caracterizacao, adicional opcional; G3 `nucleo/database_validation.py` reexport;
G4 `nucleo/migrations_support.py` `_retry_locked`+`_ensure_schema_migrations_table`
+bookkeeping reexport; G5 `nucleo/app_docs.py::configure_app_docs`; G6
`nucleo/app_metrics.py::build_prometheus_metrics`; G7 `nucleo/app_assets.py`;
G8 `nucleo/app_responses.py`. `create_app` `_configure_*`, ordem identica. G1-G8.

**Regras:** dados sinteticos; `FOLHA_PONTO_TESTING=1`; tmp; `set_db_path_for_testing`
+`init_db`+`create_app(TESTING)`; sessao real; admin `must_change_password=0`+
`sign_user`; aceite self-service; `FOLHA_PONTO_AUDIT_KEY`; nenhum teste
removido/afrouxado/pulado; nenhuma regra de ponto; `WTF_CSRF_SSL_STRICT` intacto;
`config_keys` intacto; ruff+compileall+ESLint limpos; evidencia de execucao.

**Cobertura nesta etapa:** canonica v30 commitada `docs/coverage.json` 100%/100%
preservada; `docs/coverage.json` **nao** sobrescrito; re-medicao completa neste
checkout **Windows** excedeu 1 h sem produzir relatorio final neste ambiente;
nao se afirma nova global 100% aqui. `test_r06_logout_csrf.py` verde na canonica
(Linux); neste Windows isolado falha por `WTF_CSRF_SSL_STRICT`+referer
(pre-existente em `main`, sem afrouxamento; com `WTF_CSRF_SSL_STRICT=false`
login 302+`sid`). Testes novos direcionados verdes. Ver evidencia.

**Git:** branch `agent3/lote-e-f-g`; commit + push + PR (sem `--force`, sem
reescrita; `main` intocado); `CHANGELOG.md`; `docs/EVIDENCIAS_*`.
