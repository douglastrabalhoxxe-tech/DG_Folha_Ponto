# Evidência — Lote E5: JS-09 medido com precisão e erro HTTP em auditoria

**Data:** 2026-12-01  
**Achado:** JS-09 (`fetch` sem tratamento de `response.ok`).  
**Escopo:** revisão dos call sites de `static/js` e correção de `pages/auditoria.js`.

## 1. Medição antes de alterar

A primeira heurística (`await fetch` sem `.ok` nas 8 linhas seguintes) apontava
**103 de 174** call sites. A inspeção mostrou que esse número não representava
defeitos: o projeto já tem `appReadJson`, além de `readJson` locais que verificam
`response.ok` e normalizam erros.

A medição foi refeita considerando `.ok`, `appReadJson`, `readJsonResponse`,
`.then(readJson)` e `.then(appReadJson)`, com uma janela de 25 linhas. Resultado:
**163 call sites, 158 com tratamento e apenas 5 candidatos**.

Revisão dos cinco:

| Candidato | Conclusão |
|---|---|
| `kiosk_offline_face.js:655` | `fetch(dataUrl)` para obter `Blob`; não é resposta HTTP de API |
| `kiosk_offline_face.js:913` | `fetch(dataUrl)` para hash de bytes; não é resposta HTTP de API |
| `tablet_ponto__context1_v26.js:171` | `fetchSyncApi` retorna deliberadamente `Response`; o chamador usa `readJson` |
| `tablet_ponto__context1_v26.js:2611` | `fetch(imageData)` para o detector facial local; não é resposta HTTP de API |
| `pages/auditoria.js:51` | **Caso real:** `r.json()` sem verificar HTTP antes de montar a tabela |

Portanto não foi criado um segundo helper `fetchJson`: `appReadJson` já cumpre o
contrato necessário, inclusive erro v1 `{error: {code, message}}`, `status`,
`code` e `payload`.

## 2. Implementado

Em `static/js/pages/auditoria.js`:

```diff
- const payload = await r.json();
+ const payload = await appReadJson(r);
```

A estrutura de sucesso (`data.logs` e metadados de paginação) não mudou. Em erro,
`appReadJson` lança antes da montagem da tabela e o `catch` existente apresenta
`Erro ao carregar logs: <mensagem do servidor>`.

## 3. Evidência em Chromium real

Aplicação real, login admin e banco sintético; respostas da API controladas pelo
Playwright:

| Cenário | Resultado |
|---|---|
| 200 com um log sintético | **1 linha** com `admin-sintetico`, **0 toasts** |
| 403 v1 `Sem permissão sintética` | mensagem específica **`Erro ao carregar logs: Sem permissão sintética`** |
| Avisos globais | o `robustFetch` também apresenta `Acesso negado para esta ação.`; não foi suprimido |
| `pageerrors` | **0** |

A primeira asserção do roteiro esperava exatamente um toast e foi corrigida: há
dois avisos legítimos, o global e o da tela. Nenhum aviso foi removido para
satisfazer o teste.

## 4. Testes e controle negativo

- `tests/test_e5_js09_auditoria_20261201.py`: **1 passed**.
- Controle negativo real: `appReadJson(r)` revertido para `r.json()` →
  **1 failed**, com restauração byte a byte.
- Combinado de auditoria, app, frontend, CSP e páginas HTML:
  **70 passed em 52,77 s**.
- Ruff, compileall e `node --check`: limpos.

Backup de código: `.opencode/safety/e5-js09-20261201/`.

## 5. Limites

- A revisão estática cobre os 163 call sites encontrados pela heurística atual;
  não é um parser JavaScript completo nem prova de todos os fluxos dinâmicos.
- Não houve suíte global nem acesso a dados/serviços operacionais.
