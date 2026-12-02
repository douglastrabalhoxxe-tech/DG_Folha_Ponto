# Evidência — Lote G1: caracterização estrutural de `create_app`

**Data:** 2026-12-01  
**Achado:** A-08 / PE-01, etapa obrigatória antes de decompor `create_app`.  
**Escopo:** snapshot, golden e detector de inversão. **Nenhuma mudança de
aplicação ou refatoração de boot foi feita.**

## 1. Reprodução inicial

`tests/test_app_snapshot.py` falhava em `before_request`. A comparação completa
entre o golden e a aplicação atual encontrou apenas duas famílias de mudanças
legítimas acumuladas:

1. guard `_allow_large_restore_uploads` antes do CSRF;
2. novas rotas de backup completo/upload/serviço e o método POST adicional em
   `/api/v1/configuracao/empresa`.

Não houve inversão de hooks nem mudança inesperada em teardown, error handlers,
extensões, context processors ou demais rotas. O golden tinha ficado obsoleto,
não havia defeito de boot a corrigir neste sublote.

## 2. Implementado

- `tools/snapshot_app.py` versionado e formatado, sem alterar o conteúdo medido:
  rotas/métodos/endpoints, blueprints, ordem de before/after/teardown, error
  handlers, extensões, context processors e **somente chaves** de config.
- `tests/_app_snapshot.json` atualizado com essa baseline identificada:
  **10 inserções**, nenhuma remoção arbitrária de comportamento atual.
- `tests/test_app_snapshot.py` mantém a comparação do app ao golden e acrescenta:
  - inversão dos dois primeiros hooks deve falhar com `mudou: before_request`;
  - snapshot idêntico continua válido;
  - senha e chave de auditoria sintéticas não aparecem serializadas;
  - `config_keys` permanece ordenado.

## 3. Testes

- Snapshot/golden/controle de inversão/segredos: **3 passed em 5,77 s**.
- Combinado de snapshot, app/lote7, app cobertura e helpers:
  **61 passed em 51,25 s**.
- Ruff e compileall de `tools/snapshot_app.py` e `tests/test_app_snapshot.py`:
  limpos.

Backups: `.opencode/safety/g1-app-snapshot-20261201/`.

## 4. Próximo passo e limites

A extração de funções de `create_app` só pode começar agora, uma função por vez,
comparando este snapshot a cada mudança. Este sublote **não** declara nenhuma
decomposição concluída nem mede a suíte global.
