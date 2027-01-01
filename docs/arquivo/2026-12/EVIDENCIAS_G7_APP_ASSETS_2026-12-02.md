# Evidência — Lote G7: versionamento de assets extraído de `create_app`

**Data:** 2026-12-02  
**Escopo:** cálculo SHA-256 de assets, preservando cache e context processor.

## Implementado

- Novo `nucleo/app_assets.py::static_asset_version(filename, static_root,
  version_cache)` contém a lógica antes inline: 12 hex de SHA-256, cache por
  assinatura `mtime_ns`/`ctime_ns`/tamanho, e fallback vazio para ausência,
  diretório ou path traversal.
- `inject_asset_version` e o `version_cache` permanecem em `create_app`; a função
  aninhada apenas delega ao helper. Assim cada instância Flask mantém seu cache,
  e o snapshot de context processors não muda.
- `app.py` deixou de importar `hashlib`; o novo módulo é o único responsável.

## Testado

- Novo teste direto: hash esperado, reuso do mesmo cache, mudança de conteúdo,
  ausência, diretório e `../fora.js`.
- Recorte G7 + todos os contratos E3 + snapshot + app/lote7 + headers:
  **33 passed em 45,63 s**.
- Ruff e compileall: limpos.

Backups: `.opencode/safety/g7-app-assets-20261202/`.

## Limites

- Não houve suíte global nem servidor operacional consultado.
- A extração de outras partes de `create_app` continua fora deste PR.
