---
name: audit-javascript
description: Audita JavaScript do DG Folha Ponto (static/js, scripts inline) para XSS, listeners duplicados, estado, fetch/SSE, CSP e erros; use na fase JavaScript.
---

# Auditoria JavaScript — DG Folha Ponto

## Objetivo
Encontrar bugs, riscos de XSS e problemas de manutenção no frontend JavaScript
sem executar ações destrutivas nem usar dados reais.

## Escopo
- `static/js/**` (~65 arquivos) e scripts inline em `templates/**`.
- `static/sw.js` (service worker), manifest e integração PWA.
- Comunicação com APIs Flask (`fetch`, SSE, formulários, CSRF).

## Procedimento
1. Inventarie arquivos, tamanho, dependências globais e ordem de carregamento.
2. Procure XSS: `innerHTML`, `insertAdjacentHTML`, `document.write`, template
   strings com dados de API, atributos `on*`, `eval`, `new Function`.
3. Verifique o helper de escape global (`escHtml`) e duplicações/redeclarações;
   um `SyntaxError` derruba o arquivo inteiro e deve ser tratado como ALTA.
4. Verifique listeners duplicados, `addEventListener` sem remoção, delegação,
   `DOMContentLoaded` repetido e estado global mutável.
5. Verifique `fetch`: status HTTP, `try/catch`, `AbortController`, timeouts,
   duplicação de requisições, cache e tratamento de erro visível ao usuário.
6. Verifique SSE/reconexão, `EventSource`, heartbeat e vazamento de conexões.
7. Verifique formulários: validação client-side (não substitui servidor), CSRF,
   campos obrigatórios, mensagens e acessibilidade.
8. Verifique CSP: nonce em scripts inline, ausência de `unsafe-inline`, origens.
9. Confirme em navegador com Playwright quando disponível: console, pageerror,
   rede 4xx/5xx e comportamento com dados sintéticos.

## Ferramentas
Node/npm/ESLint ausentes; usar revisão estática e o Playwright Python do `.venv`.
Registrar a limitação. `npm audit` não é executável sem Node.

## Entregáveis
`AUDITORIA/04_AUDITORIA_JAVASCRIPT.md` com bugs, segurança, desempenho e
recomendações. Evidências em `AUDITORIA/evidencias/resultados_testes/`.

## Restrições
- Não usar fotos, dados pessoais ou sessões operacionais.
- Não acionar exclusões, envios, fechamentos ou batidas reais.
- Não declarar ausência de erro só porque a página carregou.
