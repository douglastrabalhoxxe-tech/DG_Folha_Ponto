# Evidência — Lote G8: compressão e limite de respostas extraídos

**Data:** 2026-12-02  
**Escopo:** helpers de resposta, sem mover hooks ou alterar streaming.

## Implementado

- Novo `nucleo/app_responses.py` com `_compress_static_response` e
  `_limit_response_body`, verbatim.
- `app.py` reexporta os dois nomes por atribuição explícita para preservar os
  contratos existentes e os testes diretos.
- Hooks `capture_request_metrics` e `_no_cache_html` permanecem em `create_app`;
  nenhuma ordem de execução mudou.
- `app.py` deixou de importar `gzip` diretamente.

## Testado

- G8 + `test_cob_app_py` + `test_cob_app_auth` + `test_response_streaming` +
  snapshot + headers: **28 passed em 32,51 s**.
- Compressão gzip, limites 413 e preservação de streams SSE sem tamanho declarado
  permanecem verificados.
- Reexport confirma identidade dos dois objetos; snapshot preservado.
- Ruff e compileall: limpos.

Backups: `.opencode/safety/g8-app-responses-20261202/`.

## Limites

Não houve suíte global nem servidor operacional consultado. Outras partes de
`create_app` continuam fora deste PR.
