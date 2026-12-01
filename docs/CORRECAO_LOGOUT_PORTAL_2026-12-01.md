# Correção — logout do portal redireciona para `/login`

**Data:** 2026-12-01  
**Relato:** ao clicar em **Sair** no portal do funcionário, o destino era
`/app/funcionario/login`; o destino esperado é `/login`.

## Reprodução

A asserção foi acrescentada ao fluxo real existente em
`tests/test_cob_portal_funcionario2.py`, com login de portal e CSRF válidos.
Antes da correção:

```text
AssertionError: assert '/app/funcionario/login' == '/login'
1 failed
```

## Correção

Em `rotas/funcionarios_rotas.py::funcionario_app_logout`, somente o destino do
redirect foi alterado:

```diff
 session.clear()
-return redirect(url_for("funcionario_app_login"))
+return redirect(url_for("login"))
```

A revogação da sessão persistida (`reason="logout_portal"`), o `session.clear()`
e a tolerância a falha de revogação permanecem inalterados.

## Testes

- Fluxo completo do arquivo de portal: **5 passed**.
- Combinado de portal e autenticação (`test_cob_portal_funcionario2`,
  `test_cov_a_funcionarios_portal_completo`, `test_portal_funcionario_http`,
  `test_auth_rotas_cobertura`): **82 passed em 178,89 s**.
- Ruff e compileall dos dois arquivos alterados: limpos.

O teste agora exige explicitamente `response_logout.headers["Location"] ==
"/login"`, evitando regressão para a tela de login do portal.

Backup de código: `.opencode/safety/portal-logout-20261201/`.
