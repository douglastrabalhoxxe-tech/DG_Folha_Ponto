# A-04 — ciclo de vida de `get_db()` e correção do pool

## Premissa do relatório

O relatório descrevia `get_db()` como uma conexão independente que o chamador
precisava fechar e propunha uma segunda API (`db_session`). A premissa **não foi
reproduzida** no código atual:

- fora do Flask, `get_db()` delega diretamente a `get_conn()` e reutiliza a
  conexão da thread;
- dentro do Flask, `get_db()` guarda a mesma conexão em `g`;
- `init_app()` registra `close_db` no teardown, que remove o registro do pool e
  fecha a conexão.

Portanto, adicionar uma API dedicada agora não corrigiria o contrato atual e
aumentaria o número de ciclos de vida concorrentes.

## Achado real reproduzido durante a revalidação

O teste novo
`tests/test_get_db_lifecycle_contract.py::test_get_db_fora_do_flask_reutiliza_pool_e_fecha_explicitamente`
falhou antes da correção:

```text
assert primeira.closed
E assert False
```

Causa raiz: `close_all_connections()` monta `targets` como
`(thread, (path, conn))`, mas desempacotava como `(_path, conn)`. O segundo item
era a tupla `(path, conn)`, então a chamada era `tupla.close()`. O
`AttributeError` era engolido por `contextlib.suppress(Exception)`: o registro
era removido, mas o SQLite continuava aberto.

Correção mínima:

```python
for _owner, (_path, conn) in targets:
    with contextlib.suppress(Exception):
        conn.close()
```

Nenhum contrato público, transação ou caminho de banco foi alterado.

## Testes

- Controle negativo executado antes da correção: **1 failed / 41 passed**.
- Depois da correção, arquivo novo isolado: **2 passed**.
- Combinado com `test_connection_pool.py`, `test_test_database_lifecycle.py` e
  `test_database_cobertura.py`: **42 passed / 0 failed / 0 errors / 0 skipped**
  em 26,79 s.
- Ruff e compileall: limpos.

Todos os bancos foram criados em `tmp_path`; nenhum banco operacional foi aberto.
