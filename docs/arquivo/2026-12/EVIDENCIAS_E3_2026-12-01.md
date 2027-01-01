# Evidência — Lote E3: assets por hash, cópia única e quiosque offline real

**Data:** 2026-12-01  
**Achados:** PE-05 / A-06 (§9.2 do relatório consolidado).  
**Escopo:** versionamento de estáticos, cache, duplicidade do controller do
quiosque, gerador/manifesto offline Android e service worker.

## 1. Medição e reprodução antes da correção

`tests/test_e3_static_assets_20261201.py` foi executado primeiro contra o código
original: **4 failed / 1 passed**.

1. `static_asset_version` retornava `mtime` (`1796154975`), não o SHA-256
   esperado (`4ca97bf23320`).
2. `/static/js/app-core.js?notv=1` recebia indevidamente
   `Cache-Control: public, max-age=31536000, immutable`, porque o cabeçalho
   procurava a substring `v=` em toda a query.
3. `static/js/pages/tablet_ponto__context1.js` ainda existia.
4. O gerador Android ainda incluía as duas cópias.

A cópia antiga não era referenciada por `templates/tablet_ponto.html`, mas era
copiada pelo `STATIC_FILES` do gerador e constava no manifesto offline. As duas
cópias divergiam em **465 inserções/256 remoções**; cada arquivo antigo ocupava
**151.672 bytes**.

## 2. Implementado

### Hash de conteúdo e cache

- `app.py::static_asset_version` agora retorna os primeiros 12 hexadecimais do
  SHA-256 do conteúdo. Um pequeno cache usa caminho, `mtime_ns`, `ctime_ns` e
  tamanho para evitar releituras entre includes do mesmo arquivo inalterado.
- Ausência, diretório e path traversal retornam `""`; não se inventa mais uma
  versão baseada no relógio a cada render.
- `nucleo/security_headers.py` exige o parâmetro real `request.args.get("v")`
  para marcar um asset como imutável. `?notv=1` deixou de ser falso positivo.
- O contrato sem query não foi alterado: permanece `public, max-age=3600`.
  HTML do quiosque continua `no-store`.

### Uma única cópia do controller

Foram removidos:

- `static/js/pages/tablet_ponto__context1.js`;
- a cópia equivalente em `android/.../assets/kiosk/static/js/pages/`;
- sua entrada em `STATIC_FILES` e em `assets-manifest.json`.

A cópia vigente `tablet_ponto__context1_v26.js` permanece no template, no APK e
no manifesto, cujo SHA-256/tamanho são conferidos contra os dois arquivos
vigentes (fonte e asset gerado). Redução de **151.672 bytes** em cada árvore.

## 3. Bug offline encontrado pela medição — e corrigido

A primeira prova de reload offline **não passou**. O HTML retornou 200, mas:

```text
KioskOfflineFace: undefined
TABLET_DB_NAME: null
CacheStorage para o controller versionado: 0
```

Causa: na primeira navegação o controller era solicitado antes de o service
worker controlar a página. A lista fixa `KIOSK_ASSETS` não incluía suas URLs
`?v=<hash>`, portanto o shell offline voltava **sem o JavaScript do quiosque**.

Correção em `static/tablet_piloto_sw.js`:

- cache promovido para `tablet-ponto-v19-kiosk-shell`;
- ao buscar `/tablet/ponto`, o SW extrai dos atributos `src`/`href` somente URLs
  iniciadas por `/static/`, incluindo a query `?v=<hash>`;
- esses assets são cacheados individualmente junto com o shell;
- APIs continuam explicitamente fora desse cache.

Não se trocou o cache por um `ignoreSearch` genérico, que poderia selecionar uma
versão antiga de uma URL com o mesmo pathname.

## 4. Prova final em Chromium real

Aplicação real e banco exclusivamente sintético em tempdir:

| Medição | Resultado |
|---|---|
| URL do controller | `/static/js/pages/tablet_ponto__context1_v26.js?v=3be50cb51c7b` |
| Hash esperado do arquivo | `3be50cb51c7b` (SHA-256 completo conferido) |
| Resposta online | 200, `public, max-age=31536000, immutable` |
| Service worker | `activated`, escopo `/tablet/` |
| Requisições da cópia antiga | **0 online e 0 offline** |
| Reload offline | HTTP **200**, controller de SW presente |
| Controller versionado no `CacheStorage` | **200** |
| Execução do JS | `TABLET_DB_NAME = "folhaPontoTabletPiloto"`; `KioskOfflineFace` = objeto |
| Interface offline | tela de pareamento renderizada, não apenas HTML estático de carregamento |
| `pageerrors` | **0** |

O teste anterior à correção do SW serve como controle negativo real: o mesmo
cenário deixava o controller ausente e não executava o JS.

## 5. Testes

- Contratos E3: **6 passed** (antes da correção inicial: 4 failed/1 passed).
- Combinado de E3, headers, app, streaming, tablet, Android e CSP/frontend:
  **108 passed em 123,56 s**.
- Páginas HTML, sistema e views públicas com sessão: **6 passed em 36,18 s**.
- `node --check static/tablet_piloto_sw.js`: limpo.
- Ruff e compileall de `app.py`, `security_headers.py`, gerador e teste: limpos.

Backups somente de código/manifesto e hashes:
`.opencode/safety/e3-static-assets-20261201/`.

## 6. Limites

- O APK não foi recompilado (SDK Android ausente); o gerador e os assets foram
  validados estaticamente, com hash/tamanho do asset vigente e sem copiar modelos
  biométricos.
- Não houve suíte global nem acesso a dados/serviços operacionais.
- A medição offline cobre o shell e o controller do quiosque em Chromium; não é
  uma certificação de inferência facial nem de um dispositivo Android físico.
