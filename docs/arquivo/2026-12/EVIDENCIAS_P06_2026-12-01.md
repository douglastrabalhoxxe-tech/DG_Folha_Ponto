# D4 — invariante do superadmin (P-06 / S-05)

## Escopo

O achado P-06/S-05 diz que o superadmin é identificado por `username == "admin"`
e que o comportamento é **intencional e documentado**, faltando apenas travar a
regressão. Este sublote **não altera a aplicação**: adiciona o teste de
invariante no nível das operações reais de `modelos/usuarios_model.py`.

## O que já era garantido (inspecionado)

| Operação | Guarda existente |
|---|---|
| `add_usuario(...)` | `_assert_safe_admin_username` recusa criar `admin` |
| `update_usuario(...)` | `_assert_safe_admin_username(current_username=...)` recusa renomear para `admin` |
| `delete_usuario_audited(...)` | `raise ValueError("Usuario nao encontrado.")` quando `username == admin` |
| `replace_access_policy(...)` | `raise ValueError("O usuario admin nao pode ser alterado por esta interface.")` |
| `get_usuarios()` | `WHERE LOWER(TRIM(u.username)) != 'admin'` |

O guard **permite** `update_usuario(admin_id, "admin", ...)`, ou seja, reenviar o
próprio admin mantendo o nome. Isso é intencional (editar senha/perfil do admin
continua possível) e está coberto por teste próprio.

## Testes novos

`tests/test_p06_superadmin_invariants_20261201.py` — 6 casos, cada um com banco
sintético (`set_db_path_for_testing` + `init_db` + `create_app(TESTING)`):

1. `admin`, `"  admin  "` e `"ADMIN"` recusados em `add_usuario`; contagem de
   admin na base continua **1**.
2. Usuário comum não pode ser renomeado para `admin`/` Admin `/`aDmIn`; o nome
   original permanece na base e a contagem de admin continua 1.
3. `get_usuarios()` não lista `admin`, mas `admin` existe na base (prova que a
   ausência é do filtro, não da remoção).
4. `delete_usuario_audited(admin_id)` e `delete_usuario(admin_id)` levantam
   `ValueError`; admin continua na base.
5. `replace_access_policy(admin_id, [...])` levanta `ValueError`; as permissões
   do admin ficam **idênticas** antes/depois e o `profile_key` permanece `""`.
6. Reenvio do próprio admin com o mesmo nome é aceito (documenta o limite do
   guard: ele bloqueia criar/atribuir `admin`, não editar o próprio admin).

## Controle negativo (evidência de que o teste trava algo)

Script descartável removeu temporariamente as três guardas (helper de nome
reservado, exclusão de admin, política de acesso de admin) em
`modelos/usuarios_model.py`, rodou o arquivo novo e restaurou o arquivo
(`git checkout -- modelos/usuarios_model.py`, árvore limpa depois):

```
4 failed, 2 passed
FAILED test_admin_nao_pode_ser_criado_de_novo
FAILED test_nome_reservado_nao_pode_ser_atribuido_a_outro_usuario
FAILED test_admin_nao_pode_ser_excluido
FAILED test_admin_nao_pode_ter_politica_de_acesso_alterada
```

Os 2 que continuam passando são exatamente os que **não** dependem das guardas
removidas (filtro de listagem no SQL e o caminho permitido de reenvio do admin).

## Evidência de execução

| Verificação | Resultado |
|---|---|
| Ruff do arquivo novo | limpo |
| Arquivo novo isolado | **6 passed**, 16,43 s |
| Combinado com `test_usuarios_model_cobertura`, `test_permissoes`, `test_cob_permissoes_v1`, `test_security_integrity_cobertura`, `test_api_v1_cadastros_cobertura` | **109 passed / 0 failed / 0 errors / 0 skipped**, 232,72 s |
| Cobertura no recorte | `modelos/usuarios_model.py` 248/268 linhas, 62/76 branches; `nucleo/security_integrity.py` 155/161 linhas |

Nenhum banco operacional, serviço, chave ou dado pessoal foi acessado.
