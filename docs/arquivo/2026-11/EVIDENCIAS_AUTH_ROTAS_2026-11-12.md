# Evidências — lote/auditoria auth_rotas (2026-11-12)

Pausa urgente do usuário (reinício do PC). **Nenhum pytest ativo no momento
do registro.** Este lote cobre somente `rotas/auth_rotas.py`; os outros sete
módulos do pedido do usuário **não foram iniciados** (ver seção final).

## Implementado

- `tests/test_auth_rotas_cobertura.py` (**60 casos**) — cobertura legítima
  das lacunas v16/v17 do módulo: login web (senha incorreta, lockout por
  5 falhas, conta com integridade tamperada via SQL), `init_auth_routes`
  exigindo rate limit persistente em produção (RuntimeError), logout com
  repositório de sessões falhando (mock de falha sintética), API login
  (lockout, 403 por integridade, 500 por falha ao criar sessão), refresh,
  logout com Bearer, exclusão de sessão via `/api/v1/sessoes` (escopo
  outras/todas), páginas com 302 de portal (login real por
  `/app/funcionario/login`), troca de senha (sucesso/400 atuais errados/fraca),
  API usuários (criação, atualização, remoção, integridade 409, admin
  reservado 400, inelegibilidade de delegação 403, proteção de fronteira de
  admin 403, proteção contra elevação de role, duplicidade, weak password),
  permissões/perfis por usuário (GET/PUT, self-update em sessão, 404,
  integridade 409) e rotas legadas com `ENABLE_RETIRED_API_INTERNAL_ROUTES`
  (padrão da suíte para APIs aposentadas).
- Correção de **cenário** durante o lote: sem permissões → usuário
  redirecionado pós-login (sessão limpa por `redirect_after_login`);
  guards não alcançados. Atributos `ponto.view` atribuídos onde o alvo é só
  o guard de permissões. CSRF obrigatório para rotas de cookie:
  `_csrf(c)` passou a ler token de `/login` **depois** do login
  (sessão é recriada no login); logout form inclui `csrf_token`.

## Testado (coordenador, sequencial; sem agentes)

- Combinado APK-release + analytics_profitability: **37/37** e **59/66,28s**.
- Standalone auth_rotas (retomada 2026-11-12): **60/60 passed** (190,02s),
  run `audit-auth-verify-20261112`. Falha de assert corrigida validada.
  `rotas/auth_rotas.py` mediu **387/434 linhas (86,21%)**, **82/110 branches (74,55%)** no recorte — não é métrica global.
- Combinado auth (retomada 2026-11-12): **72 passed, 203,24s**,
  run `audit-auth-combined-20261112`: `rotas/auth_rotas.py` **419/434 linhas (94,67%)**, **96/110 branches (87,27%)**.
- Ruff e compileall do arquivo de teste: **aprovados**.

## Falha pendente conhecida — **RESOLVIDA NA RETOMADA**

`test_api_logout_cookie_com_csrf_invalido_preserva_sid`: assert comparava
`item["id"]` (id inteiro do banco) com `sid` (token bruto) — nunca igual.
Correção aplicada no arquivo: verificar `item["atual"]` em
`list_active_sessions` (resolve a sessão ativa por token).
**Reexecutada e validada na retomada:** standalone **60/60**, combinado **72/72**.

## Inspecionado

- `/login` redireciona (302) sem `logged_in`; `redirect_after_login` sem
  destino válido → sessão limpa (testei a causa: padrao sem permissões).
- Legacy APIs aposentadas (404) por `retire_legacy_api_routes`; flag de teste
  `ENABLE_RETIRED_API_INTERNAL_ROUTES` é o mecanismo oficial.
- `/api/v1/sessoes` retorna `{"ok": true, "sessoes": [...]}` (não envelope
  data); `/api/auth/logout` sempre chama `session.clear()` no fim.
- `is_super_admin()` exige role `admin` **e** username `admin`.
- Guards de `api_usuarios_*` respondem 403/400 conforme permissão/reserva.

## Não iniciado (dos oito módulos do pedido)

`tablet_rotas.py`, `relatorios_rotas.py`, `config_rotas.py`,
`monitoring_service.py`, `funcionarios_rotas.py`, `app.py`,
`dashboard_rotas.py` — apenas mapeamento leitura v17 (funções × lacunas) feito;
nenhum teste escrito.

## Comandos (reproduzir)

```bash
RUN=/tmp/opencode/audit-auth-cob-XXX
env TMPDIR=$RUN/tmp COVERAGE_FILE=$RUN/tmp/coverage.data XDG_CACHE_HOME=$RUN/cache \
  PYTHONPYCACHEPREFIX=$RUN/pycache FOLHA_PONTO_DISABLE_REDIS=1 \
  FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP=1 FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD='<senha-admin-de-teste>' \
  FOLHA_PONTO_AUDIT_KEY='synthetic-pytest-audit-key-32-characters' PYTEST_ADDOPTS='' \
  .venv/bin/python -m pytest tests/test_auth_rotas_cobertura.py -q \
  --basetemp=$BASE -o cache_dir=$RUN/pytest-cache --cov=rotas.auth_rotas --cov-branch \
  --cov-report=json:$RUN/coverage.json --junitxml=$RUN/pytest.xml
```

## Limites e ressalvas

- Sem agentes, Git, produção; dados/rostos sintéticos; guards intactos.
- Canônica segue **v17** (89,1028% linhas/78,7910% branches).
- Evidências parciais: `pytest-008/010/011/012.xml`, `coverage-008/011/012.json`
  e `SHA256SUMS` nesta pasta.