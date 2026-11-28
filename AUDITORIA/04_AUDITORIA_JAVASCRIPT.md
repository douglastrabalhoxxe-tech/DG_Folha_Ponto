# 04 — Auditoria JavaScript

> **Status:** CONCLUÍDA (Fase 4) — 2026-11-28.
> **Skills:** `audit-javascript`, `code-review`, `audit-security`.
> **Modelo do especialista:** `nvidia/nvidia/nemotron-3.5-lightning-30b-a3b` (variant `high`).
> **Validação:** independente por leitura do coordenador + evidência estática reproduzível
> (`AUDITORIA/evidencias/resultados_testes/verify_js_csrf.py`,
> `classify_js_csrf_candidates.py`, `js_csrf_verificacao.json`).
> **Escopo:** `static/js/**` (65 arquivos `.js`, `vendor/` excluído) + scripts inline em `templates/**`.
> **Nenhum dado real, nenhuma rede, nenhum serviço operacional.**

---

## 1. Escopo e metodologia

1. Leitura integral dos módulos de infraestrutura JS e amostragem dirigida dos 48
   arquivos em `static/js/pages/`.
2. **Verificação estática reproduzível** por script Python (somente leitura) para:
   - contagem exata de declarações de escape (`escHtml`);
   - inventário de `setInterval`/`clearInterval` (vazamento de timer);
   - contagem de `addEventListener` nos módulos do quiosque;
   - inventário de `MutationObserver`/`disconnect`;
   - **classificação de todos os 121 métodos de escrita (`POST/PUT/DELETE/PATCH`)** quanto
     a presença de `X-CSRFToken` ou uso de `robustFetch`.
3. Leitura do patch global de `window.fetch` (`static/js/app-core.js:182-340`) para
   determinar o contrato real de CSRF do frontend.
4. Limitação: ESLint não foi executado nesta fase (configuração ausente no repositório —
   ver `AUDITORIA/09_AUDITORIA_TESTES.md`); a análise é manual + script próprio.

---

## 2. Inventário

| Módulo | Linhas | Responsabilidade |
|---|---:|---|
| `static/js/app-core.js` | ~525 | `robustFetch`, patch global de `window.fetch`, `showToast/Confirm/Prompt`, `loadChartJs` (lazy), `enhanceAppCardsTables`, `toastOnce` (debounce 1200 ms), `bootTableEnhancer` |
| `static/js/pages/layout__main.js` | ~701 | Utilitários globais: toast, confirm, prompt, **`escHtml` global**, timeout de sessão, dark mode, atalhos, busca global, notificações |
| `static/js/app-events.js` | ~82 | Dispatcher de `data-app-action` / `data-app-event` |
| `static/js/core/dom-safe.js` | ~115 | Política central: `FolhaDomSafe.htmlEscape/setText/safeHtml/trust/isTrusted`; aliases `window.htmlEscape` e `window.safeHtml` |
| `static/js/pages/kiosk_offline_face.js` | ~1000+ | Facial offline, download ONNX (`caches.open`), provisionamento de dispositivo |
| `static/js/pages/` | 48 arquivos | Módulos por página/funcionalidade (vales, fechamento, dashboard, 6× analytics, 3× tablet_ponto, tablet admin, contingência, usuários, 7× funcionário_app, batidas, ponto, pendências) |
| `static/js/vendor/` | vendor | Bootstrap 5, Chart.js (lazy), onnxruntime-web (só no quiosque) |

### 2.1 Ordem de carga (verificada)

`templates/base.html:27-30` → `core/dom-safe.js` → `app-events.js` → `pages/base__context1.js`
→ `app-core.js` → `vendor/bootstrap`. `templates/layout.html:263-264` carrega
`pages/layout__main.js` depois de `app-core.js`.

**Consequência relevante:** `pages/base__context1.js:13` executa
`window.csrfToken = __context_value_base__context1(0);` **antes** do patch de `window.fetch`
instalado em `app-core.js:329`. Logo, quando qualquer script de página roda, o token CSRF
já está disponível e a injeção automática é garantida.

---

## 3. Achados

| ID | Categoria | Gravidade | Arquivo:linha | Descrição | Evidência | Impacto | Recomendação | Esforço | Confiança | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| **JS-01** | Manutenibilidade/segurança | **MÉDIA** | `layout__main.js:37`; `contingencia__context1.js:8`; `fechamento_guiado__context1.js:6`; `funcionario_app_home__context1.js:13`; `tablet_piloto_admin__context1.js:80`; `ponto_pendencias.js:1` | **6 implementações** de escape HTML (5× `escHtml` + 1× `escHtmlLocal`) coexistem com `FolhaDomSafe.htmlEscape` em `core/dom-safe.js`. Duas semânticas distintas: `textContent→innerHTML` (`layout__main.js`) vs regex (`[&<>"']`) nas demais | grep recursivo em `static/js/**` | Correção parcial deixa um caminho sem escape; `dom-safe.js` documenta que "cada página adoptante usa um shim mínimo e equivalente que delega ao escHtml global existente" | Consolidar em `FolhaDomSafe`; remover as 6 declarações | M | **Alta** | inspecionado |
| **JS-01b** | **XSS potencial** | **MÉDIA** | `static/js/pages/trabalho.js:4` | Fallback **sem escape**: `return typeof escHtml === 'function' ? escHtml(String(value ?? '')) : String(value ?? '');` — se `escHtml` não estiver carregado (ordem de scripts, carregamento parcial, página sem `layout__main.js`), o valor entra cru no `innerHTML` | leitura direta do arquivo | XSS dependente de ordem de carga; não reproduzido em execução | Eliminar o fallback: usar `FolhaDomSafe.htmlEscape` (sempre disponível, `dom-safe.js` é o 1º script) | **P** | **Alta** | inspecionado, não reproduzido |
| **JS-02** | Estado/eventos | **BAIXA** | `static/js/app-core.js:69` (`showConfirm`), `:118` (`showPrompt`) | Overlays: fecham ao clicar fora (`event.target === overlay`), removem listener `keydown` no close; `showPrompt` gerencia foco/Escape/Tab. Risco residual: `previousFocus` nulo se o elemento for removido do DOM antes do close | leitura de `app-core.js:40-167` | UX; sem impacto de segurança | Guardar `previousFocus` e revalidar `document.contains()` antes de `focus()` | P | Média | **inspecionado, não confirmado** |
| **JS-03** | CSRF | **REFUTADO** | `static/js/app-core.js:190-206` e `:329` | **Não há fetch de escrita sem CSRF.** `window.fetch = robustFetch` (`:329`) é patch **global**; `buildInit` (`:190-206`) injeta `X-CSRFToken` em todo método ≠ GET/HEAD quando o header ainda não existe. `window.csrfToken` é definido em `pages/base__context1.js:13` antes do patch. `nativeFetch` só é referenciado dentro de `app-core.js` (`:10-11`, `:270`) — nenhum outro arquivo o usa | script `verify_js_csrf.py`: **121** métodos de escrita; **92** com header explícito ou `robustFetch` na janela; os **29 restantes** usam `fetch(` (não `nativeFetch`, não XHR) → **todos cobertos pelo patch**; artefato `js_csrf_verificacao.json` + `classify_js_csrf_candidates.py` | — | Nenhuma ação de segurança; manter o patch como contrato único e **documentá-lo** | P | **Alta** | **testado (análise estática)** |
| **JS-04** | Carga de scripts | **BAIXA/INFO** | `templates/base.html:27-30`; `templates/layout.html:263-264`; `static/js/pages/auditoria.js:33` | Ordem intencional, mas com **dependência implícita**: `auditoria.js:33` declara em comentário que não pode redeclarar `escHtml` porque colidiria com a global de `layout__main.js`. `layout__main.js` é carregado **após** `app-core.js`, de forma síncrona (bloqueia parsing) | leitura dos templates + do comentário em `auditoria.js` | Manutenção frágil | Declarar a dependência explicitamente (ou usar `FolhaDomSafe` e eliminar a global) | P | Alta | inspecionado |
| **JS-05** | Vazamento de listeners | **MÉDIA** | `static/js/pages/tablet_ponto__context1_v26.js` (**35** `addEventListener`); `static/js/pages/tablet_ponto__context1.js` (**29**) | Listeners de `click`/`change`/`fullscreenchange`/`orientationchange`/`online`/`offline`/`storage`/`kiosk-native-connection`/`error`/`unhandledrejection`/`beforeunload` acumulados sem remoção | contagem por script (`Select-String`) | Em navegação SPA parcial, múltiplos cliques podem disparar batida/câmera/GPS em duplicidade | Registrar teardown (`removeEventListener`) ou carregar o módulo uma única vez | M | **Alta** | inspecionado, não reproduzido |
| **JS-06** | Vazamento de timers | **MÉDIA** | **11 `setInterval` sem `clearInterval` correspondente em 8 arquivos:** `funcionario_app_base.js:10` (`updateFuncionarioAppClock`, 1000 ms) e `funcionario_app_base.js`/`layout__main.js:436` (`carregarNotificacoes`, 300000 ms — **o arquivo correto é `layout__main.js:436`**), `configuracoes.js:882`, `dashboard.js:115` (`dashLiveTimer`), `logs.js:212`, `meu_ponto_mobile.js:66`, `tablet_ponto__context1_v26.js:3854-3857` (4 timers), `tablet_ponto__context1.js:3651-3654` (4 timers) | grep global `setInterval|clearInterval`: apenas 3 `clearInterval` no projeto (`tablet_piloto_admin__context1.js:711`, `tablet_ponto__context1_v26.js:303`, `tablet_ponto__context1.js:296`) | trabalho de background e polling permanentes; 8 timers de 1 s no quiosque | Guardar o handle e limpar em `beforeunload`/desmontagem; `clearInterval` no teardown | M | **Alta** | inspecionado |
| **JS-07** | Exposição de dados | **BAIXA** | `static/js/pages/funcionario_app_base.js:250` e outros `console.log` | `console.log` com payloads de API/identificadores; `robustFetch` tem modo `silent` (`:218`, `:274`) mas isso **não** suprime `console.log` | leitura + grep | Violação de mínima exposição em produção | Remover ou condicionar a `import.meta.env.DEBUG`/`config.debug` | P | Média | inspecionado |
| **JS-08** | Vazamento de observer | **MÉDIA** | `static/js/app-core.js:502-503` | `new MutationObserver(...)` em `bootTableEnhancer` com `observe(target, {childList:true, subtree:true})`; **não existe `disconnect()` no arquivo** (grep confirmou) | grep `MutationObserver|disconnect` em `app-core.js` | Callback continua ativo após substituição do DOM-alvo → re-renderizações indevidas | Guardar a referência e chamar `disconnect()` no teardown | P | **Alta** | inspecionado |
| **JS-09** | Robustez de rede | **BAIXA** | `analytics__gestao.js:58-60`; `analytics__gestao_avancada__context1.js:95,198,218,238`; `analytics__impactos.js:18,64`; `kiosk_offline_face.js:360-373`; `funcionario_app_base.js:250,270,328,421,551` | `fetch` direto sem `response.ok` e sem timeout próprio — herda o timeout de 20 s do patch, mas **não** o tratamento de `401/403/5xx` nem o `toastOnce` | leitura dos arquivos | `response.json()` em erro 4xx/5xx pode lançar `TypeError` sem mensagem ao usuário | Migrar para `robustFetch`/`appFetch` | M | Média | inspecionado |
| **JS-10** | Performance | **BAIXA/INFO** | `static/js/pages/layout__main.js:100` | Listeners globais `['click','mousemove','keypress','scroll','touchstart']` chamando `resetInactivityTimer` — `scroll` sem throttle | leitura | Operação barata (reinício de timer); impacto trivial | Throttle opcional | P | Alta | inspecionado |
| **JS-11** | Autorização do quiosque | **MÉDIA — inspecionado, não confirmado** | `static/js/pages/tablet_ponto__context1_v26.js:2416-2417` | **Apenas 1** dos 24 POSTs do quiosque envia credencial de dispositivo (`X-Device-Id` + `X-Device-Credential`). Os demais 22 (`tablet_ponto__context1_v26.js:1756,1969,2525,2539,2645,2957,3203,3225,3351,3411,3431,3625`; `tablet_ponto__context1.js:1776,1941,2414,2724,2967,2989,3143,3203,3230,3439`) não têm token de dispositivo **nem** CSRF explícito na janela analisada — ficam só com o patch global (que injeta CSRF quando `window.csrfToken` existe; no quiosque ele pode não existir) | `classify_js_csrf_candidates.py` (classificação por arquivo/linha) | **Não se afirma vulnerabilidade**: o quiosque autentica por credencial de dispositivo e/ou `reconhecimento_token` em rotas específicas; falta rastreabilidade frontend→backend | Mapear endpoint por endpoint a credencial exigida (tabela quiosque↔rota↔autenticação) e centralizar o envio em um wrapper | M | Média | **inspecionado, não confirmado** |
| **JS-12** | Superfície de bypass | **BAIXA/INFO** | `static/js/app-core.js:11` | `window.__nativeFetch = nativeFetch` expõe o fetch **sem** wrapper (sem timeout, sem retry, **sem injeção de CSRF**). Nenhum arquivo do projeto o consome (grep global) | grep `nativeFetch` em `static/js/**` → só `app-core.js` | Superfície de bypass de CSRF para código futuro; sem uso atual | Remover a exposição ou marcar `__nativeFetch` como interno/documentado | P | **Alta** | inspecionado |
| **JS-13** | Comportamento no quiosque | **BAIXA** | `static/js/app-core.js:212-230`; `tablet_ponto__context1_v26.js:3856-3857` | O patch global aplica **timeout de 20 s + `AbortController`** a toda requisição, inclusive a sincronização de fila offline (`schedulePendingQueueSync`) e `pollRemoteSyncCommand`; além disso `navigator.onLine === false` dispara `toastOnce('Sem conexão...')` (`:228-234`) | leitura de `app-core.js` + dos timers do quiosque | Sincronizações longas podem ser abortadas; ruído de toast no quiosque offline | Permitir `timeoutMs`/`silent` por chamada no quiosque (o wrapper já aceita `opts.timeoutMs`/`opts.silent`) | P | Média | inspecionado |

---

## 4. Positivos verificados

- **CSRF coberto por contrato único** (`app-core.js:190-206`, `:329`) — sem exceção por endpoint
  (JS-03 refutado com evidência reproduzível).
- `static/js/pages/auditoria.js:79-86` — `tbody.innerHTML` escapa **cada** célula com `escHtml`.
- `static/js/pages/tablet_piloto_admin__context1.js:87-90` — alert interpolado com `escHtml(message)`.
- CSP respeitada: `templates/configuracoes.html:531` usa `<script nonce="{{ csp_nonce() }}">`;
  `nucleo/security_headers.py` injeta nonce por requisição.
- Chart.js carregado sob demanda (`app-core.js:369-387`); `onnxruntime-web` só nas páginas do quiosque.
- `toastOnce` (`:173-180`) com debounce de 1200 ms evita rajada de toasts em falhas simultâneas.
- `robustFetch` **não** re-tenta métodos de escrita (`retries = 0` para ≠ GET/HEAD, `:219-222`).
- `core/dom-safe.js` já é uma política central bem desenhada (`safeHtml` com `WeakSet` de
  wrappers confiáveis; `trust()` explícito; regra "NUNCA use `trust()` em dados da API").

---

## 5. Limitações

- ESLint não configurado no repositório → sem análise automática de `no-unused-vars`,
  `no-undef`, `eqeqeq` etc. sobre os 65 arquivos. **Lacuna real, não coberta.**
- Análise estática não executa o código: JS-01b, JS-05, JS-06, JS-08 e JS-11 **não foram
  reproduzidos em execução**; ficam como *inspecionado*.
- Nenhuma verificação em navegador real foi executada nesta fase (a varredão Playwright
  de 20 páginas pertence ao handoff anterior de 27/11 e não foi repetida).
- `vendor/` excluído da análise (código de terceiros).

---

## 6. Evidências

| Artefato | Conteúdo |
|---|---|
| `AUDITORIA/evidencias/resultados_testes/verify_js_csrf.py` | Script de varredura de CSRF (somente leitura, reexecutável) |
| `AUDITORIA/evidencias/resultados_testes/classify_js_csrf_candidates.py` | Classificação dos 29 candidatos (fetch vs nativeFetch vs XHR; auth própria) |
| `AUDITORIA/evidencias/resultados_testes/js_csrf_verificacao.json` | Resultado: 121 métodos de escrita, 92 protegidos por header/wrapper, 29 candidatos classificados como `fetch()` (cobertos pelo patch global) |

Comandos de reprodução:

```powershell
.venv\Scripts\python.exe AUDITORIA\evidencias\resultados_testes\verify_js_csrf.py
.venv\Scripts\python.exe AUDITORIA\evidencias\resultados_testes\classify_js_csrf_candidates.py
Get-ChildItem static\js -Recurse -Filter *.js | Select-String -Pattern 'setInterval|clearInterval'
Get-ChildItem static\js -Recurse -Filter *.js | Select-String -Pattern 'function escHtml|escHtmlLocal'
```

---

## 7. Conclusão da fase

13 achados registrados (JS-01…JS-13), sendo **JS-03 refutado** e **JS-11 explicitly
"inspecionado, não confirmado"**. Nenhuma vulnerabilidade CSRF, XSS reproduzida ou bypass
de autenticação foi confirmada no frontend nesta fase. Os riscos reais concentram-se em
**manutenibilidade (JS-01, JS-01b, JS-04)** e **vazamento de recursos (JS-05, JS-06, JS-08)**.
A maior lacuna remanescente é a ausência de lint JS/ESLint no repositório.
