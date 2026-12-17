# Handoff — Trilha B (performance de testes) + correções de testes gap (2026-12-03)

**Pausa para troca de modelo. Nenhum pytest em execução. Todo o trabalho está
commitado na branch `perf/etapa0-medicao-20261203` (PR #116).**

## 1. Onde trabalhar

- Worktree: `C:\Users\Douglas-Casa\AppData\Local\Temp\opencode\wt-perf-etapa0`
- Branch: `perf/etapa0-medicao-20261203` → **PR #116** (base `origin/main` = 57f340c)
- Worktree principal `D:\DG_Folha_Ponto`: branch `security/ajustes-s01-ci-bind-20261203`
  @ `0db0f40` (PR #113). **Está sujo com arquivos que NÃO devem ser commitados**:
  `.opencode/ownership.json`, `README.md`, `docs/DOCUMENTACAO_GERAL.md`,
  `static/branding/manifest.json`, `coverage_local.json`.
- Python/Ruff: `D:\DG_Folha_Ponto\.venv\Scripts\python.exe` e `...\ruff.exe`
  (o worktree não tem `.venv`; usar o do repo principal com cwd = worktree).
- Git: `C:\Program Files\Git\bin\git.exe` (fora do PATH). `gh` CLI disponível e
  autenticado (`douglastrabalhoxxe-tech/DG_Folha_Ponto`).
- PRs abertos: **#113** (segurança), **#114** (multiempresa Etapa 0/tarefas),
  **#115** (auditoria fase 1), **#116** (esta trilha).

## 2. Entregue — Etapa 0 (medição), commit `64f05db`

Suíte completa, 1 processo, commit medido `0db0f40`, início 17:40:50 fim 20:07:27:

- **3.523 coletados → 3.499 passed / 23 failed / 1 skipped**, `8786,96 s` (2h26).
- Fases: setup 458,8 s / call 8.302,1 s / teardown 7,6 s.
- Contadores: `init_db` **3.588**, `create_app` **604**, scrypt **3.547**,
  `create_session` 1.762, `run_migrations` 3.613.
- Distribuição bimodal: **812 testes >5 s = 84% do tempo**; mediana 0,547 s;
  p90 8,874; p99 9,858; máx 50,825.
- Custos unitários medidos: `create_app` **1,445 s** (Flasgger/Werkzeug);
  scrypt **0,235 s/hash**; `init_db` fresco **0,727 s** vs inicializado **0,010 s**;
  cópia de banco-modelo 2,7 ms; `time.sleep` **só no SSE** (10×0,5 s).
- Mesmo teste custa ~2,5–3× mais na suíte longa (~30% CPU; 3.517 pastas temp).
- Evidências: `docs/PERFORMANCE_ETAPA0_2026-12-03.md`,
  `docs/EVIDENCIAS_PERFORMANCE_ETAPA0_2026-12-03/` (plugin `perf_phase_plugin.py`,
  `parse_etapa0.py`, cProfiles em texto),
  `AUDITORIA/evidencias/resultados_testes/perf_etapa0_20261203_*`.
- **Rodada das 16:30 foi descartada**: `.env` operacional vaza para os testes
  (`conftest` não fixa `TRUST_PROXY`/`COOKIE_SECURE`/`FORCE_HTTPS`/`FORCE_HSTS`;
  `app._load_local_env()` só preenche o que está `None`) → HTTPS +
  `WTF_CSRF_SSL_STRICT` → login 400 em massa (~258 F + ~468 E). Não é regressão.

### Ambiente determinístico obrigatório (usar em TODA execução)

```powershell
$env:FOLHA_PONTO_TRUST_PROXY="0"; $env:FOLHA_PONTO_COOKIE_SECURE="0"
$env:FOLHA_PONTO_FORCE_HTTPS="0"; $env:FOLHA_PONTO_FORCE_HSTS="0"
$env:FOLHA_PONTO_DISABLE_REDIS="1"; $env:FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD="<senha-admin-de-teste>"
$env:FOLHA_PONTO_AUDIT_KEY="test-audit-key-32-chars-minimum!!"
$env:FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP="1"
& "D:\DG_Folha_Ponto\.venv\Scripts\python.exe" -m pytest -q -p no:cacheprovider <alvos>
```

(O worktree não tem `.env`, então já é deterministico por padrão. `conftest.py`
sobrescreve os limites de login para `1000 per minute`.)

## 3. Entregue — correção das 23 falhas (62 testes verdes)

**Nenhum arquivo de produção foi alterado** (`app.py`, `nucleo/`, `servicos/`,
`rotas/`, `modelos/` intactos). Só 3 arquivos de teste, todos criados em 02/12:

| Arquivo | Antes | Depois | Causas raiz |
|---|---:|---:|---|
| `tests/test_gap_auth_20261202.py` | 13 F | **30 passed** | `_app()` Flask pelado + **duplicado** (2ª definição sem endpoints/templates sobrescrevia a 1ª); paths `/` onde o contrato exige `/api/`; `_api_unauthorized` devolve tupla (não Response); `role` ausente p/ `is_super_admin()`; `login_required` exige sid persistido + `last_activity` |
| `tests/test_gap_auth_final2_20261202.py` | 4 F | **15 passed** | coluna `password_hash` → `password`; sessão não re-semeada após `session.clear()`; hydrate precisava de `touch_session=True` e path `/api/` |
| `tests/test_gap_jobs_service_20261202.py` | 6 F | **17 passed** | heartbeat nunca disparava (intervalo ≥15 s) → double de `threading` local; SQL multi-linha (`SET status='running'`); `scheduled_for` futuro impedia o claim; atributo real `_worker_thread`; contratos reais **propagam exceção** |

- Helper novo `_sessao_real()` cria usuário + `sign_user` + `create_session` reais.
- Removida a definição duplicada de `_app()` (nenhum teste removido).
- **Contratos reais confirmados no código** (não alterados): `drain_outbox`,
  `enqueue_backup_job*` e o `UPDATE` de `_claim_next_job` **propagam exceção**;
  `stop_worker` **levanta `TimeoutError`**. Os testes foram reescritos para o
  contrato real **com verificação de estado extra** (ex.: job continua `pending`).
- Validação: **62 passed em 43,33 s** nos 3 arquivos combinados; Ruff limpo;
  compileall exit 0.

## 4. Próximos passos (ordem acordada)

1. **Etapa 1 — banco-modelo + cópia por teste** (B-01 do plano). Desenho já validado:
   - `init_db` é idempotente (detecta schema em `sqlite_master`; base inicializada
     → só `migrate_security_integrity` + `run_migrations`, ~0,010 s).
   - WAL sempre ativo (`nucleo/database.py:567-569`) → copiar com
     **`sqlite3.Connection.backup()`**, não `copy2`.
   - 198 arquivos fazem `from nucleo.database import init_db, set_db_path_for_testing`
     **dentro de funções** → interceptar em `tests/conftest.py` antes da coleta
     alcança tudo sem editar chamadas (só 11 usam `database.init_db()`).
   - Copiar **somente se o alvo estiver ausente/sem tabelas** (testes de schema
     legado continuam no caminho original).
   - Seed do `init_db`: admin (`must_change_password=1`), `empresa id=1`,
     permissões padrão, `schema_migrations` — sem timestamps comparados por testes.
   - Obrigatório: regressões de **equivalência de schema/versão**, **isolamento
     entre 2 testes**, **invalidação por hash de `nucleo/migrations.py`**, e cópia
     passando pelo `SQLiteTestBoundary` (`tests/_sqlite_safety.py`).
   - Ganho esperado: elimina DDL+migrações+**hash scrypt do admin** por teste.
2. **Etapa 2 — `pytest-xdist`** (NÃO instalado; pinar em `requirements-dev.txt`),
   temp/DB/COVERAGE_FILE/portas por worker; `-n 1` vs `-n auto` 3× com mesmo resultado.
3. **Etapa 3 — 16+ testes >5 s**: relógio virtual local no SSE
   (`rotas/tablet_rotas.py:1016`, hoje 13,9 s), reuso de app onde não há mutação
   de config (604 apps × 1,445 s).
4. **Etapa 4 — RAM disk/exclusão de AV documentada** (opt-in por env; nunca
   automatizar antivírus; `synchronous=OFF`/`journal_mode=MEMORY` só em banco de
   teste sob `FOLHA_PONTO_TESTING`, com teste de que produção não herda).
5. **Aceite**: mesmos testes aprovados (agora **3.522** = 3.499 + 23 corrigidos),
   zero removidos/enfraquecidos, cobertura igual ou maior, ganho medido por etapa
   com a mesma instrumentação da Etapa 0, meta de referência <10 min.

### Candidatos de melhoria de PRODUTO (preocupação explícita do usuário)

O usuário só quer seguir se houver ganho real de sistema. Achados com evidência:
- `servicos/jobs_service.py`: `process_next_job` chama `drain_outbox()` fora de
  try/except; `enqueue_backup_job*` propaga exceção ao chamador — **verificar nas
  rotas se há 500 para o usuário** antes de propor mudança.
- `create_app` = 1,445 s por boot (Flasgger `utils.py:976(wrapper)` 1.530 calls,
  Werkzeug `rules.py:698(compile)` 1.536 calls) — custo real a cada restart.
- Fixar `TRUST_PROXY`/`COOKIE_SECURE`/`FORCE_HTTPS`/`FORCE_HSTS` no `conftest.py`
  para imunizar a suíte ao `.env` (hoje só o runner neutraliza).

## 5. Restrições ativas

- Nunca tocar dados/serviços/firewall/Cloudflare/Oracle/antivírus sem autorização
  escrita. `.env` **não foi aberto** (não abrir).
- Não remover/afrouxar testes; não acelerar hashes; não compartilhar banco entre
  testes; dados sempre sintéticos em temp.
- Commit + push + PR ao final de cada pedido (regra de ouro).
- Se algo divergir do descrito: **parar e relatar**.
