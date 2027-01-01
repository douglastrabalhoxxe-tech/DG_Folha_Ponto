# Evidência — Lote E1: medições de JS e remoção da superfície de bypass

**Data:** 2026-12-01
**Achados:** JS-05, JS-06, JS-07, JS-08 (medir antes de mexer) e JS-02, JS-12
(correções pequenas).
**Regra aplicada:** o próprio relatório diz, em §9.4, "se não crescer, JS-06 vira
*documentar* e está encerrado". Portanto a medição vem antes de qualquer código.

---

## 1. JS-05 / JS-06 / JS-08 — medido, **não reproduzido**

### Método

Instrumentação injetada **antes** de qualquer script da página (`add_init_script`):

- `setInterval`/`clearInterval` contados num `Set` vivo;
- `EventTarget.prototype.addEventListener`/`removeEventListener` contados;
- `MutationObserver` subclassado para contar `observe()`/`disconnect()`.

Página medida: **`/tablet/ponto`** — a rota que o relatório aponta como o caso
real (quiosque que vive numa única página). Ela é **pública** (sem
`@login_required`; só `?origem=portal` exige sessão de portal), então a medição
usa a aplicação real.

Banco **sintético**: `tempfile.mkdtemp()` +
`set_db_path_for_testing(...)` + `init_db()` + `create_app({"TESTING": True})`.
Nenhum dado operacional é tocado.

Cenário: carrega a página, mede; depois **5 ciclos** `context.set_offline(True)`
→ 500 ms → `set_offline(False)` → 700 ms, medindo após cada ciclo; por fim
`reload()` para provar que a página nova recomeça do zero.

### Resultado

| Fase | timers vivos | listeners (adds) | observers (observe) |
|---|---:|---:|---:|
| inicial | 4 | 54 | 1 |
| ciclo 1 | 4 | 54 | 1 |
| ciclo 2 | 4 | 54 | 1 |
| ciclo 3 | 4 | 54 | 1 |
| ciclo 4 | 4 | 54 | 1 |
| ciclo 5 | 4 | 54 | 1 |
| após reload | 4 | 54 | 1 |

```
timers_cresceram: false
pageerrors: []
veredito: SEM VAZAMENTO por reconexao (contagem estavel)
```

**Conclusão honesta:** a hipótese do relatório se confirma — num app
**multi-página** os timers/listeners/observers morrem com a página, e a rotina de
init **não** é reexecutada em queda/reconexão de rede nessa tela. Não há
vazamento a corrigir, e o helper `FolhaLifecycle` de §9.4 **não foi introduzido**
(seria complexidade sem defeito correspondente).

**Limite:** a medição cobre `/tablet/ponto`, a tela citada pelo achado. Não foi
feita varredura das outras 60 páginas; se um init passar a rodar duas vezes numa
tela específica, o teste `test_e1_frontend_hardening_20261201.py` não detecta —
é preciso repetir este método lá.

## 2. JS-07 — `console.log` com payload: **0 ocorrências**

```
grep console\.(log|debug|info|trace) em static/js (sem vendor) -> 0
```

Já estava resolvido (o frontend usa `console.warn`/`console.error`). O achado é
fechado por medição, e a ausência vira **ratchet** de teste (§4).

## 3. JS-12 — `window.__nativeFetch` removido

`static/js/app-core.js` expunha:

```js
const nativeFetch = window.fetch.bind(window);
window.__nativeFetch = nativeFetch;      // <- removido
```

`nativeFetch` continua **local** (é a base do `robustFetch`, usado em
`nativeFetch(resource, ...)`); o que sai é a **exposição global** de um fetch sem
CSRF, sem timeout e sem retry.

Prova em Chromium real (página com o `app-core.js` de produção):

```
native_fetch_exposto: "undefined"
fetch_patch: "function"
fetch_funciona: { status: 200, body: { ok: true } }
```

## 4. JS-02 — foco devolvido só se o elemento ainda existir

`showConfirm`/`showPrompt` faziam `if (previousFocus && previousFocus.focus)`.
Agora:

```js
if (previousFocus && document.contains(previousFocus) && previousFocus.focus) {
    previousFocus.focus();
}
```

Prova em Chromium real:

| Cenário | Resultado |
|---|---|
| elemento **ainda no DOM** ao fechar | `resolvido: true`, `document.activeElement.id == "gatilho"`, overlay removido |
| elemento **removido** durante o overlay | `resolvido: true`, foco em `BODY`, **sem exceção**, overlay removido |

`pageerrors: []` nos dois casos.

---

## 5. Testes

`tests/test_e1_frontend_hardening_20261201.py` (6 casos):

- nenhum arquivo de `static/js` (sem vendor) atribui `window.__nativeFetch`;
- `app-core.js` mantém `nativeFetch` local e não expõe nada em `window`;
- as **duas** devoluções de foco usam `document.contains(previousFocus)`;
- não existe mais o padrão sem guarda;
- `showConfirm`/`showPrompt` continuam existindo;
- nenhum `console.log/debug/info/trace` em `static/js` (ratchet de JS-07);
- `console.warn`/`error` continuam presentes (a regra não os proíbe).

### Controle negativo (real, não simulado)

Anexando `window.__nativeFetch = nativeFetch;` a `app-core.js` e
`console.log('payload', { a: 1 });` a `pages/logs.js`:

```
FAILED test_nenhum_arquivo_expoe_native_fetch
FAILED test_app_core_mantem_native_fetch_apenas_local
FAILED test_nenhum_console_log_em_static_js
3 failed, 3 passed
```

Arquivos restaurados preservando CRLF; `git status` volta a mostrar apenas a
mudança legítima e o teste novo.

### Recortes combinados

| Combinado | Resultado |
|---|---|
| `test_e1_frontend_hardening` + `test_dom_safe_contracts` + `test_esc_html_atributos` + `test_escape_html_ratchet` + `test_app_lote7` + `test_d5_csp_hardening` | **43 passed** (43,68 s) |
| `test_e1_frontend_hardening` isolado | **6 passed** |

`node --check static/js/app-core.js` OK.

---

## 6. O que **não** foi feito neste sublote

- **JS-09** (`fetch` sem `response.ok`): medido — **103 de 174** call sites sem
  `.ok` na janela de 8 linhas seguintes. É um refactor amplo; fica para sublote
  próprio com o helper `fetchJson` de §9.5 e conversão em lotes verificáveis.
- **JS-11 / JS-13** (credencial de dispositivo e timeout de 20 s no quiosque):
  dependem da resposta de N-02 (qual autenticação cada rota do quiosque exige);
  ficam para sublote próprio.
- **JS-10** (`{ passive: true }` em listeners globais): o próprio relatório (§11)
  classifica como INFO e "aceitável como está (documentar)".
- **§9.6 ESLint**: infraestrutura própria; sublote separado.
- Sem suíte global após este sublote.
