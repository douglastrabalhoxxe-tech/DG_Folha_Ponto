# D3 — endurecimentos pequenos do Lote D (A-03, P-10, DB-03)

## Escopo

Três itens de baixo risco do Lote D, executados juntos por serem independentes
entre si e não alterarem regra de negócio:

| Item | Antes | Depois |
|---|---|---|
| A-03 | `servicos/security_monitor.py` importava `Flask` em runtime | `from __future__ import annotations` + `if TYPE_CHECKING: from flask import Flask` |
| P-10 | `table_prefix = f"{tablet_schema}." if tablet_schema else ""` | `_table_prefix()` com **lista fechada** de schemas |
| DB-03 | `set_db_path_for_testing` trocava o banco sem marcador | exige `FOLHA_PONTO_TESTING=1`, definido pelo `tests/conftest.py` |

## A-03 — Flask só como tipo

- `security_monitor.py` usava `Flask` apenas nas anotações de
  `_scan_interval_seconds` e `maybe_scan`. Passou a importar dentro de
  `TYPE_CHECKING`, com `from __future__ import annotations`.
- Os outros quatro serviços que usam `current_app`/`has_request_context`
  (`alerts_service`, `kiosk_offline_facial_service`, `portal_ponto_service`,
  `tablet_piloto_service`) tiveram o requisito de *app context* documentado no
  docstring do módulo, como o relatório pede. Nenhum deles passou a importar
  Flask de forma condicional, porque de fato o usam em runtime.

## P-10 — lista fechada para o prefixo de schema

```python
_TABLET_SCHEMA_PREFIXES = {"": "", "tablet_store": "tablet_store."}

def _table_prefix(tablet_schema: str) -> str:
    try:
        return _TABLET_SCHEMA_PREFIXES[tablet_schema]
    except KeyError:
        raise ValueError(f"schema do tablet desconhecido: {tablet_schema!r}") from None
```

`excluir_biometria` passou a usar `_table_prefix(tablet_schema)`. O SQL que já
era seguro (literal fixo) deixa de depender de interpolação: qualquer valor não
previsto — inclusive tentativa de injeção — falha com `ValueError` antes de
montar a query.

## DB-03 — `validate=False` só em teste

`set_db_path_for_testing` chama `_sync_paths(path, validate=False)`, ou seja,
pula `validate_managed_path`. Agora:

```python
if os.getenv("FOLHA_PONTO_TESTING") != "1":
    raise RuntimeError(...)
```

`tests/conftest.py` define `FOLHA_PONTO_TESTING=1` antes da coleta, no mesmo
bloco que já fixa chaves e diretórios sintéticos. Uma varredura AST confirma que
**nenhum** arquivo de produção (`app.py`, `nucleo/`, `modelos/`, `servicos/`,
`rotas/`) chama a função.

## Testes novos

`tests/test_d3_hardening_20261201.py` (15 casos):

- `Flask` não está em `vars(security_monitor)` e as anotações continuam
  declaradas como texto;
- `_scan_interval_seconds` funciona com um `Flask` real: valor explícito,
  valor inválido, `None` lendo `app.config`, config inválida caindo no ambiente
  e ambiente inválido caindo no default;
- `_table_prefix` aceita exatamente `""` e `"tablet_store"` e recusa
  `outro`, `tablet_store.`, `tablet_store; DROP TABLE x`, `" "` e `main`;
- `set_db_path_for_testing` recusa sem o marcador (banco e arquivo inalterados)
  e funciona com o marcador, executando `init_db()` e uma consulta real;
- varredura AST de produção sem chamadas à função de teste.

## Evidência de execução

| Verificação | Resultado |
|---|---|
| Ruff + compileall dos 7 arquivos alterados | limpos |
| `test_d3_hardening_20261201.py` isolado | **12 passed** (antes dos casos de config/ambiente) |
| Combinado de 17 arquivos (banco, pool, monitor, tablet, app, isolamento) | **182 passed / 0 failed / 0 errors / 0 skipped**, 127,09 s |
| Cobertura das linhas alteradas (`database.py` 226-250, `tablet_piloto_service.py` 5459-5473, `security_monitor.py` 553-580) | **nenhuma linha faltando** no recorte |

Nenhum banco operacional, serviço, chave ou dado pessoal foi acessado.
