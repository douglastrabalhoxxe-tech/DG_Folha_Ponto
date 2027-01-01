# Evidência — Lote G5: extração da configuração Swagger de `create_app`

**Data:** 2026-12-02  
**Escopo:** bloco Flasgger/Swagger, sem alterar ordem de hooks ou demais partes do
boot. Este documento separa implementado, inspecionado e testado.

## Implementado

- Novo `nucleo/app_docs.py::configure_app_docs(app)` contém a configuração que
  antes estava inline em `create_app`: endpoint `/apispec.json`, rota UI
  `/api/docs`, filtros inclusivos, security definitions e `OPENAPI_DEFINITIONS`.
- `app.py` chama `configure_app_docs(app)` no mesmo ponto do boot.
- `tests/test_g5_app_docs_extraction_20261202.py` exige, com sessão admin real:
  HTTP 200, `swagger=2.0`, título/versão, `BearerAuth`, `CookieSession`, paths e
  `document["definitions"] == OPENAPI_DEFINITIONS`.

Nenhuma rota, before/after hook, permissão ou regra de negócio foi alterada.

## Inspecionado

- O bloco não cria hooks, portanto sua extração não muda os nomes registrados no
  snapshot de before/after/teardown.
- `app.py` deixou de importar `Flasgger` e `OPENAPI_DEFINITIONS`; o novo módulo é
  o único responsável por essas dependências.
- Ruff: **All checks passed**.
- `compileall`: aprovado.

## Bloqueio encontrado durante a execução

Antes do teste do G5, uma edição paralela do G3 quebrou a importação de
`nucleo.database`: o caminho padrão relativo chegava a
`validate_managed_path(..., kind="database")` e gerava
`ValueError: O caminho deve ser absoluto.` O agente G3 foi substituído após
limite/indisponibilidade de modelos, com instrução explícita de restaurar esse
contrato antes de concluir sua tarefa.

O G3 foi corrigido e a execução foi refeita sem shims. A primeira rodada teve
110 passed/1 failed apenas porque a asserção nova procurava uma chave
`flasgger` inexistente em `app.extensions`; ela foi substituída por uma
verificação mais forte do contrato: `document["definitions"] ==
OPENAPI_DEFINITIONS`. Nenhum comportamento da aplicação foi alterado para
satisfazer o teste.

## Resultado final

Comando executado:

```powershell
.venv\Scripts\python.exe -m pytest -q `
  tests/test_g5_app_docs_extraction_20261202.py `
  tests/test_app_snapshot.py tests/test_app_lote7.py `
  tests/test_nucleo_contratos.py tests/test_apidocs_acesso.py `
  tests/test_g4_migrations_support_20261202.py `
  tests/test_migration_bookkeeping_retry.py tests/test_migrations_cobertura.py `
  tests/test_numeric_guards.py tests/test_migracoes_versoes.py
```

**111 passed em 53,34 s**, zero falhas/erros/skips, sem shims. Snapshot de
`create_app` preservado; Ruff e compileall limpos.
