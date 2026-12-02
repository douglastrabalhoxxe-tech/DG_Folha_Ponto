# Lote G — extração mínima e segura `nucleo/migrations.py` → `nucleo/migrations_support.py`

> **Nota de integração do coordenador (2026-12-02):** a entrega foi revisada e
> Ruff/compileall passou. O shim `g4wincompat.py`, usado pelo agente para
> contornar a regressão do G3, **não foi usado na validação final**. Depois da
> correção do G3, G4+G5 passaram com **111 passed em 53,34 s**, sem shims.
> O teste de imutabilidade foi endurecido para `dataclasses.FrozenInstanceError`;
> `tests/test_migracoes_versoes.py` agora inclui a migração 24
> (`numeric_guards`), mantendo 012 ausente intencionalmente.

Data: 2026-12-02. Agente único. **Sem git/commit/push/PR.** Sem dados/serviços
operacionais. Sem editar app.py, `nucleo/database.py`, `nucleo/database_validation.py`,
modelos/servicos/rotas, testes existentes, `tests/conftest.py`, CHANGELOG, plano,
`.opencode/ownership.json` ou arquivos de outros agentes. Sem subagentes.

Base normativa lida: `AGENTS.md`; `AUDITORIA/RELATORIO_CONSOLIDADO_AUDITORIA.md`
§11.2 (método *strangler*, mover **um** grupo coeso, reexportar no módulo antigo,
testes inalterados; §11.4/§12.2 snapshot *golden*; P-11/N-06/N-07 sobre
atomicidade de migração e `executescript`/SAVEPOINT; e as linhas sobre
`nucleo/migrations.py`). Alvo: `nucleo/migrations.py`. Fluxo `folha-ponto-testing`
aplicado (DB sintético em tempdir + `set_db_path_for_testing` + `init_db`;
cenários reais; sem pragmas novos; sem afrouxar testes; nenhuma regra de negócio).

---

## 1. RESERVA EXATA (só estes arquivos)

Criados/editados somente:

- `nucleo/migrations.py` (editado; reexport + chamadas; SQL inalterado)
- `nucleo/migrations_support.py` (novo)
- `tests/test_g4_migrations_support_20261202.py` (novo)
- `docs/EVIDENCIAS_G4_MIGRATIONS_SUPPORT_2026-12-02.md` (este arquivo)
- `.opencode/safety/g4-migrations-support-20261202/**` (backup `migrations.py.before`
  + `ast_map.py`/`ast_summary.py` + `probe_snapshot.py`/`harness_snapshot.py` +
  `g4wincompat.py` externo + snapshots `before_snapshot.json`/`after_snapshot.json`)

Backup **antes de editar**: `migrations.py.before`.
SHA-256 original `nucleo/migrations.py` = `BDE00B32AA29D7DBA58C402667C1430791F230402D81D156E47AAC8D11D7E1B6`
(= backup `migrations.py.before`).
SHA-256 novo `nucleo/migrations.py` = `64C20EBC05AD574644D335B5C8643A08EEA7D31000406675E87EF8B034FB1359`.
SHA-256 novo `nucleo/migrations_support.py` = `53F40DFED7B0AD18B2870AD502384F551F03E4EC4BED57B323B78841DC6A2B6A`.
SHA-256 novo teste = `81036CA02F37A496C27C06DECBA58061F1AB0130D199EF8EAA3153F231436D0B`.
(Hashes medidos nesta sessão; o novo `nucleo.migrations_support` não tem `.before`.)

Nada foi escrito em `dados/`, `runtime/`, `config.ini`, `.env`, `D:\dados`, `D:\dev`,
operacional. **Nenhum banco operacional foi aberto.** `config.ini` só foi lido
(já continha segredos `[server]`; nada foi copiado/alterado/revelado).

---

## 2. MAPEAMENTO POR AST (`nucleo/migrations.py`, 1288 linhas)

Script só-leitura `.opencode/safety/g4-migrations-support-20261202/ast_map.py`
(`ast.parse`; **não importa o módulo**). Resultado `ast_map.json`.

**Imports:** `__future__.annotations`, `hashlib`, `logging`, `sqlite3`, `time`,
`collections.abc.Callable`, `dataclasses.dataclass`, `typing.TypedDict`,
`nucleo.database.validate_sql_identifier`, `nucleo.time_utils.utc_now_iso`.

**Module-level:** `logger=logging.getLogger(__name__)`, `MigrationFn`,
`MigrationResult(TypedDict)`, `MigrationStatus(TypedDict)`, `Migration` (frozen
dataclass: `version`,`name`,`apply`), `REGRAS_FUNCIONARIOS`, `MIGRATIONS` (23 itens).

**Funções (n_lines = linhas):**
- suporte: `_column_names`(5), `_add_column`(7), `_execute_script`(6);
- migrações `_migration_001_*`…`_migration_024_*` (**todas**; 012 ausente; 24=`numeric_guards`; nada renumerado);
- `_is_session_token_digest`(2), `_is_legacy_session_token`(4) (só usadas por `_migration_013`);
- `triggers_ddl`(15), `_migration_024_numeric_guards`(4);
- **runner/bookkeeping/retry:** `_retry_locked`(32), `run_migrations`(58; nested `apply_unit`), `migration_status`(29).

**Consumidores externos (grep repo, `*.py`):** só `run_migrations` + `migration_status`
(`app.py`, `nucleo/database.py`, `rotas/system_rotas.py`, `servicos/backup_service.py`,
`servicos/telemetry_service.py`, `servicos/jobs_service.py`, `servicos/monitoring_service.py`).
`MIGRATIONS` usado em `tests/test_migracoes_versoes.py`. `triggers_ddl`/`REGRAS_FUNCIONARIOS`
só internos. `Migration`/`MigrationFn`/`MigrationResult`/`MigrationStatus` só tipagem.
**Testes tocam privados:** `_retry_locked` (`nucleo.migrations`), `_migration_008/009/013/024`,
`_is_session_token_digest`, `_is_legacy_session_token`, `_execute_script`, `_add_column`,
`_column_names`. **Monkeypatch:** `nucleo.migrations.run_migrations`,
`nucleo.migrations.migration_status`. **Nenhum** monkeypatch de `_retry_locked`,
nenhum `caplog` por `record.name`, nenhum patch de `nucleo.migrations.time.sleep`
(único `time.sleep` é em `_retry_locked`).

**SQL inline original preservado:** DDL `schema_migrations`, INSERT `schema_migrations`,
`SELECT version FROM schema_migrations`, `SELECT version,name,applied_at … ORDER BY version`,
`SAVEPOINT migration_N`, `RELEASE SAVEPOINT migration_N`, `ROLLBACK TO SAVEPOINT migration_N`,
`RELEASE SAVEPOINT migration_N`, `conn.commit()`, e todo SQL das migrações.

---

## 3. DECISÃO DE EXTRAÇÃO (mínima e segura) + ACOPLAMENTO

Escolhidos **somente helpers pequenos e coesos de suporte ao runner/bookkeeping/retry**
que **não** tocam corpos de migração. Criado `nucleo/migrations_support.py`:

| Extraído | Origem | Por que seguro |
|---|---|---|
| `_retry_locked(operation, *, version, attempts=5, delay_seconds=0.5)` | `migrations.py:1166` | **verbatim**; só `sqlite3`+`time`+`logging`+`Callable`; `OperationalError` com `"locked" in str(exc).lower()` re-levanta; demais erros imediatos; `time.sleep(delay_seconds*(tentativa+1))` após **cada** tentativa com lock (inclusive a última); `attempts`; `assert ultimo_erro is not None; raise ultimo_erro`; `logger.warning("Migracao %s encontrou banco ocupado; tentativa %d/%d.",…)`. **Logger = `logging.getLogger("nucleo.migrations")`** (nome idêntico ao original). |
| `_ensure_schema_migrations_table(conn)` | inline em `run_migrations` | `conn.execute(SCHEMA_MIGRATIONS_DDL)`; `SCHEMA_MIGRATIONS_DDL` **byte-idêntico** (incl. whitespace); `CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)`; idempotente; sem commit. |
| `_record_applied_migration(conn, version, name, applied_at)` | inline em `apply_unit` | `conn.execute(SCHEMA_MIGRATIONS_INSERT_SQL, (version,name,applied_at))`; `SCHEMA_MIGRATIONS_INSERT_SQL = "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)"` verbatim; parametrizado; dentro do SAVEPOINT; sem commit. |
| constantes `SCHEMA_MIGRATIONS_DDL`, `SCHEMA_MIGRATIONS_INSERT_SQL` | inline | cópia exata. |

**Reexport em `nucleo/migrations.py`:** `from nucleo.migrations_support import _ensure_schema_migrations_table, _record_applied_migration, _retry_locked`.
`nucleo.migrations._retry_locked` **continua** o mesmo nome e acessível; é o mesmo
objeto de `nucleo.migrations_support._retry_locked`; `run_migrations` chama
`_retry_locked(...)` resolvido em `nucleo.migrations`, então **monkeypatch em
`nucleo.migrations._retry_locked` continua funcionando**. (`_retry_locked.__module__`
passa a `nucleo.migrations_support` por reexportação; nome/comportamento/logger
idênticos.) `nucleo.migrations_support`
**não importa `nucleo.migrations` nem `nucleo.database`** (só `sqlite3`,`time`,
`logging`,`Callable`) → **sem ciclo**. `Migration`, `MigrationFn`, `MigrationResult`,
`MigrationStatus`, `MIGRATIONS`, `REGRAS_FUNCIONARIOS`, `triggers_ddl`, `_execute_script`,
`_add_column`, `_column_names`, `_is_session_token_digest`, `_is_legacy_session_token`,
todas `_migration_*`, `run_migrations`, `migration_status`, `logger` **permanecem em
`nucleo/migrations.py`** (`Migration.__module__` segue `nucleo.migrations`).
`import time` removido de `nucleo.migrations` (sem uso restante); `Callable` mantido.

**Aplicação exata em `run_migrations` (ordem idêntica):**
`_ensure_schema_migrations_table(conn)` → `applied` (`SELECT version …`) → loop `MIGRATIONS`
na ordem; `savepoint=f"migration_{version}"`; `bookkeeping={}`; nested `apply_unit`
(`migration`,`savepoint`,`bookkeeping` defaults; `conn.execute(SAVEPOINT)`;
`migration.apply(conn)`; `applied_at=nucleo.migrations.utc_now_iso()`;
`_record_applied_migration(conn, version, name, applied_at)`; `RELEASE`;
`bookkeeping["applied_at"]=applied_at`; `except Exception: ROLLBACK TO SAVEPOINT`+
`RELEASE SAVEPOINT`+`raise`) → `_retry_locked(apply_unit, version=…)` → `logger.exception`+
`raise` → `results.append({version,name,applied_at: bookkeeping.get("applied_at", utc_now_iso())})`
→ `logger.info` → `conn.commit()`. `applied_at` origem `nucleo.migrations.utc_now_iso`
**inalterado**. **SAVEPOINT, atomicidade, locks, backoff, `_retry_locked`, ordem,
nenhum SQL/schema/regra de negócio mudados; nenhuma migração renumerada.**

### Acoplamento que IMPEDE extração segura adicional (documentado, não forçado)

- `nucleo.migrations_support._apply_migration_unit`/`apply_unit`: **não** extraído.
  A unidade SAVEPOINT captura `conn` e `nucleo.migrations.utc_now_iso`, muta
  `bookkeeping` (saída para `results`), e `applied_at` é inserido **antes** de
  `RELEASE`. Extrair exigiria mover `Migration` + `utc_now_iso` ou mudar a forma de
  retorno; risco > benefício. Preservado in-place. (Bookkeeping SQL extraído sem
  mover a transação.)
- `Migration`, `MigrationFn`, `MigrationResult`, `MigrationStatus`: **não** movidos
  (`Migration.__module__`, `__name__`, `pickling`, `MIGRATIONS`; evita ciclo;
  `_record_applied_migration` não precisa de `Migration`).
- `_column_names`, `_add_column`, `_execute_script`, `triggers_ddl`, `REGRAS_FUNCIONARIOS`,
  `_is_session_token_digest`, `_is_legacy_session_token`, `_migration_*`: **não** são
  suporte ao runner/bookkeeping/retry → fora do escopo; `_execute_script` depende de
  `validate_sql_identifier` de `nucleo.database`, e `_add_column` de `_column_names`.
- `_retry_locked` em `nucleo.migrations_support` referencia `time.sleep` no namespace
  `time` compartilhado; patch em `time.sleep` funciona; patch em
  `nucleo.migrations.time.sleep` == `time.sleep` global (idêntico). Logger idêntico.
- `utc_now_iso` chamado em `nucleo.migrations` (não movido para support) →
  `monkeypatch.setattr(nucleo.migrations, "utc_now_iso", …)` idêntico.
- §11.2 sugere `nucleo/migrations/` + um arquivo por migração; **não** adotado: o
  pedido do Lote G restringe a `nucleo/migrations_support.py` + helpers de
  runner/bookkeeping/retry, sem renumerar/separar migrações. Per-migration split é
  etapa futura (strangler), não esta.

---

## 4. PROVA DE COMPORTAMENTO IDÊNTICO (antes == depois)

Harness standalone (não edita repo) `.opencode/safety/g4-migrations-support-20261202/harness_snapshot.py`:
banco **sintético** em `tempfile.mkdtemp`; `nucleo.database.set_db_path_for_testing`
(temp); `nucleo.database.init_db()`; `nucleo.migrations` carregado de arquivo
(original `migrations.py.before` vs editado `nucleo/migrations.py`);
`nucleo.migrations.utc_now_iso`→`FIXED_NOW`; `time.sleep` capturado; schema
`sqlite_master` normalizado (mesma `_norm` de §11.4).

Snapshots: `before_snapshot.json` / `after_snapshot.json`.
**Diff normalizado (ordenado, exceto campo `mode`): vazio. `DIFF_LINES 0`. `IDENTICAL`.**

Precisão: `nucleo.migrations._retry_locked` é o **mesmo objeto** que
`nucleo.migrations_support._retry_locked`; **nome preservado por reexport**;
comportamento idêntico (`before==after` no recorte capturado); logger idêntico
(`nucleo.migrations`). Única diferença observável: `_retry_locked.__module__`
passa a `nucleo.migrations_support` (consequência da reexportação pedida; não é
regra de negócio). `Migration.__module__` e `apply.__module__` das migrações
continuam `nucleo.migrations`. `DIFF_LINES 0` refere-se aos campos capturados no
snapshot (não inclui `_retry_locked.__module__`, pois não existe valor idêntico
por reexport).

Capturado em ambos:
- **exports:** presença/`callable` dos nomes públicos+privados; `Migration` frozen,
  `__module__`, `__name__`; `MigrationFn`; `MIGRATIONS` ordem + `version`+`name`+
  `apply.__name__`+`apply.__module__=nucleo.migrations`; `triggers_ddl` (n + 1º +
  amostra); `REGRAS_FUNCIONARIOS`; `logger`.
- **retry `_retry_locked`:** success(attempts1,sleep[]); lock esgota attempts=3
  →3, sleeps `[0.01,0.02,0.03]`, `OperationalError("database is locked")`;
  defaults attempts=5/delay=0.5 →5, `[0.5,1,1.5,2,2.5]`; `DATABASE IS LOCKED`
  case-insensitive→2; non-lock `OperationalError("no such table…")`→1, sem sleep;
  `IntegrityError`→1; `lock_then_success`→3,`[0.01,0.02]`.
- **migration:** schema completo `sqlite_master` (**192 objetos**, normalizado)
  idêntico; `schema_migrations` **23 linhas** `[version,name,applied_at=FIXED_NOW]`
  ordem idêntica; `migration_status` idêntico; **2ª `run_migrations` = `[]`, sem
  duplicar**; `schema_stable_after_second=True`.

---

## 5. NOVO TESTE (`tests/test_g4_migrations_support_20261202.py`, 46 testes, bancos sintéticos `tmp_path`)

**Implementado:** prova exports preservados (nomes públicos+privados; `_retry_locked`
/`_ensure_schema_migrations_table`/`_record_applied_migration` reexportados = mesmo
objeto; `Migration` inalterada; `migrations_support` não importa `nucleo.migrations`);
ordem/identidade `MIGRATIONS` (23; 012 ausente; 24 presente; `apply.__module__`);
SQL de bookkeeping byte-idêntico; `_ensure_schema_migrations_table` (tabela/colunas/
idempotência/sem commit); `_record_applied_migration` insert param; `_retry_locked`
reexportado; semântica completa `_retry_locked` (sucesso sem sleep; lock esgota +
backoff `delay*(tentativa+1)` + sleep após última; defaults 5/0.5 `[.5,1,1.5,2,2.5]`;
`locked` case-insensitive; lock→sucesso; non-lock `OperationalError` imediato sem
sleep; `IntegrityError` imediato; `Exception` imediato; `attempts`/`delay_seconds`;
`attempts`; logger `nucleo.migrations` mensagens `Migracao N encontrou banco
ocupado; tentativa X/Y.`); monkeypatch `nucleo.migrations._retry_locked`
intercepta runner; `_retry_locked` reexportado; bookkeeping dentro `SAVEPOINT`;
**atomicidade** (falha na aplicação → `ROLLBACK TO SAVEPOINT`+`RELEASE`, nada
criado, nada marcado; idempotente); **regressão v15**: lock no `INSERT INTO
schema_migrations` retentado dentro do SAVEPOINT (`_FlakyBookkeepingConn`, 2 locks);
**não-lock no bookkeeping** não retentado + `ROLLBACK` + não marcada; `applied_at`
via `nucleo.migrations.utc_now_iso`; **registry real** `nucleo.database.init_db`
em banco sintético + `run_migrations`/`migration_status` ordem/idempotência/
`current`/`target`/`pending`/`applied`. **Nenhum pragma novo; nenhum teste
afrouxado; nada de dados reais.**

---

## 6. IMPLEMENTADO vs INSPECIONADO vs TESTADO

### Implementado (código)
- Novo `nucleo/migrations_support.py` (3 helpers + 2 constantes; `_retry_locked` verbatim).
- `nucleo/migrations.py`: `from nucleo.migrations_support import …`; `run_migrations`
  usa `_ensure_schema_migrations_table`/`_record_applied_migration`; `_retry_locked`
  removido daqui (reexport); `import time` removido. **Nenhuma outra linha de
  migração/SQL/ordem alterada.**
- Novo teste; novo doc; backup + artefatos safety.

### Inspecionado (leitura/análise, sem executar contra operacional)
- `AGENTS.md`; relatório §11.2 + §11.4/§12.2 + P-11/N-06/N-07 + lista.
- `nucleo/migrations.py` completo; `nucleo/database.py` (`init_db`,
  `set_db_path_for_testing`, `get_conn`, `_resolve_operational_db_path`,
  `_sync_paths`, `_resolve_backup_dir`, `_approved_path_roots` via `database_validation`,
  `close_all_connections`, `_stop_background_services`); `nucleo/database_validation.py`
  completo; `nucleo/time_utils.py`; `nucleo/security_integrity` uso `sign_user`;
  `pyproject.toml` (Ruff/pytest); `tests/conftest.py` (ambiente sintético +
  `_sqlite_safety` + `set_db_path_for_testing`); `test_migration_bookkeeping_retry`,
  `test_migrations_cobertura`, `test_migracoes_versoes`, `test_numeric_guards`,
  `test_database_cobertura`, `test_migration_*`. AST map. Consumidores `grep`.
- `nucleo/migrations.py` novo == original exceto pontos §3 (não exigiu reler SQL).

### Testado (executado; resultados reais)
- **`before==after`:** harness; `DIFF_LINES 0`. (snapshots em safety.)
- **Pytest recortes** (`-p no:cacheprovider -p g4wincompat`, `PYTHONPATH` safety,
  **sem** `-p no:...` de conftest; conftest ativo; bancos sintéticos; Redis
  desabilitado por conftest; **não** suíte global):
  - `tests/test_g4_migrations_support_20261202.py` + `tests/test_migration_bookkeeping_retry.py`
    + `tests/test_migrations_cobertura.py` + `tests/test_numeric_guards.py` → **80 passed**.
  - `tests/test_migration_bookkeeping_retry.py` sozinho → **3 passed**.
  - `tests/test_database_cobertura.py` → **22 passed** + 2 falhas PRÉ-EXISTENTES (ver §7).
  - `tests/test_migracoes_versoes.py` → **1 falha PRÉ-EXISTENTE** (ver §7).
- **Ruff** `.venv\Scripts\ruff.exe check nucleo/migrations.py nucleo/migrations_support.py tests/test_g4_migrations_support_20261202.py` → **All checks passed!** (config pyproject; sem novos diagnósticos; sem supressão nova; `nucleo.migrations_support` limpo).
- **compileall** `python -m compileall -q nucleo/migrations.py nucleo/migrations_support.py tests/test_g4_migrations_support_20261202.py` → **COMPILE_OK**.

Comandos (PowerShell, raiz `D:\DG_Folha_Ponto`, Python 3.14.3, `.venv\Scripts\`):

```powershell
.venv\Scripts\ruff.exe check nucleo\migrations.py nucleo\migrations_support.py tests\test_g4_migrations_support_20261202.py
.venv\Scripts\python.exe -m compileall -q nucleo\migrations.py nucleo\migrations_support.py tests\test_g4_migrations_support_20261202.py
$env:PYTHONPATH='D:\DG_Folha_Ponto;D:\DG_Folha_Ponto\.opencode\safety\g4-migrations-support-20261202'
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -p g4wincompat `
  tests\test_g4_migrations_support_20261202.py tests\test_migration_bookkeeping_retry.py `
  tests\test_migrations_cobertura.py tests\test_numeric_guards.py
# harness before/after:
$env:OPENCODE_TMP='C:\Users\Douglas-Casa\AppData\Local\Temp\opencode'
.venv\Scripts\python.exe .opencode\safety\g4-migrations-support-20261202\harness_snapshot.py before `
  .opencode\safety\g4-migrations-support-20261202\migrations.py.before .opencode\safety\g4-migrations-support-20261202\before_snapshot.json
.venv\Scripts\python.exe .opencode\safety\g4-migrations-support-20261202\harness_snapshot.py after `
  nucleo\migrations.py .opencode\safety\g4-migrations-support-20261202\after_snapshot.json
```

**Não** executada suíte global. `nucleo.migrations_support` não precisa de ambiente
novo; `nucleo.database` segue exigindo o ambiente que `tests/conftest.py` fornece.

---

## 7. LIMITES + DEFEITOS PRÉ-EXISTENTES ENCONTRADOS (NÃO tocados; fora da reserva; sem git)

1. **`nucleo/database_validation.py` linha 55**: `raw[2:3] not in {"\\", "/"}` —
   `"\\"` é string de **dois** backslashes; em Windows `X:\...` `raw[2]=='\'`
   não casa → `ValueError("O caminho deve ser absoluto.")`. `_sync_paths` re-valida
   um caminho já normalizado (`str(Path.resolve)` volta `\`). **Impede
   `import nucleo.database` e `nucleo.migrations` num host Windows** sem contorno.
   Linux `X:`/`/tmp/…` não dispara. **Não editado** (não está em `nucleo/database.py`
   nem na reserva). `validate_sql_identifier` e resto OK.
2. **`nucleo/database.py`**: usa `re.compile`/`re.…` (linha ~334 `_INSERT_COLUMNS_RE`)
   **sem `import re`** (nada `from … import re`). **Impede `import nucleo.database`.**
   **Não editado** (reserva; e `nucleo/database.py` tem alterações não commitadas de
   outro agente nesta árvore). 
3. **`nucleo/database.py`**: `_approved_path_roots` mora em
   `nucleo.database_validation`, mas `tests/test_database_cobertura.py::
   test_approved_path_roots_*` chama `nucleo.database._approved_path_roots` →
   `AttributeError`. **Pré-existente; não é meu arquivo.** (`tests/test_lote14_residuais`
   faz `monkeypatch.setattr(database, "_approved_path_roots", …)`, que cria o attr.)
4. **`tests/test_migracoes_versoes.py`**: `VERSOES_ESPERADAS=[*range(1,12),*range(13,24)]`
   (máx 23) mas `nucleo.migrations.MIGRATIONS` tem `Migration(24, "numeric_guards",…)`
   (original `.before` também; `before==after`). **Falha pré-existente; teste
   existente; não editado; não é regressão do Lote G.** (Baseline não conseguiu
   rodar por §1/§2; o conteúdo de `MIGRATIONS` prova.)
5. **Verificação neste host Windows**: por §1+§2, para *executar* recortes pytest /
   harness **sem tocar repo** foi usado `-p g4wincompat`
   (`.opencode/safety/g4-migrations-support-20261202/g4wincompat.py`, `PYTHONPATH`)
   e harness `harness_snapshot.py`, aplicando patch **só em runtime**:
   normalizar `X:\…`→`X:/…` antes de `_orig validate_managed_path` e
   `builtins.re=re`. **Não edita nenhum arquivo do repo; não altera SQL/regra;
   `nucleo.migrations`/`nucleo.migrations_support` em si não dependem disso.**
   No CI/Linux (onde `nucleo.database` importa normalmente) o recorte roda sem o
   plugin; `test_migracoes_versoes` (§4) e `test_database_cobertura` (§3) seguem
   falhando por serem pré-existentes independentemente. `SyntaxWarning` corrigido
   no plugin (não repo).
6. **`nucleo.database` import-time**: `nucleo.database` faz `_load_db_path()` ao
   importar; por §1 precisa ambiente sintético (conftest ou `FOLHA_PONTO_TESTING=1`
   + `FOLHA_PONTO_DB`/`FOLHA_PONTO_BACKUP_DIR` + `FOLHA_PONTO_ALLOWED_PATH_ROOTS`
   em tempdir; `FOLHA_PONTO_TABLET_DB=""`; chaves sintéticas; `FOLHA_PONTO_DISABLE_REDIS=1`).
   `set_db_path_for_testing(validate=False)` exige `FOLHA_PONTO_TESTING=1`.
7. **`nucleo.database_validation`/`nucleo.database` sem edição; `nucleo.database`
   tem `__pycache__` gerado; nada removido.**
8. **Outros agentes**: `nucleo/database.py`, `app.py`, `.opencode/ownership.json`
   têm alterações não commitadas nesta árvore; **não tocadas por mim** (só
   `nucleo/database_validation.py` NÃO tem diff). Sem git em nenhum momento (só um
   `git diff --stat` read-only foi consultado; nenhuma mutação).
9. **`__pycache__`** criado por `compileall`/pytest; artefato, não fonte; nada
   em `dados/`. `.coverage`/`.pytest_cache`/`.ruff_cache` não removidos nem editados.

---

## 8. CRITÉRIOS §11.2 / §12.2

- [x] Um grupo coeso movido; reexport no módulo antigo; **testes inalterados**
  (nenhum teste existente editado; novo teste adicional).
- [x] `ruff check` + `python -m compileall` dos arquivos alterados → limpo.
- [x] Recorte dos testes afetados (migrações) verde; não suíte global.
- [x] **schema *golden*** idêntico antes/depois (192 objetos + `schema_migrations`
  23 + `migration_status`); `_retry_locked`/backoff/locks/SAVEPOINT/atomicidade;
  `PRAGMA`/SQL inalterados; `integrity_check`/`foreign_key_check` não necessário
  (schema idêntico; nenhuma operação real).
- [x] Regressão específica nova (`test_g4_migrations_support_20261202.py`).
- [ ] commit/push/PR — **não feito (ordem do usuário: sem git)**. `CHANGELOG`/
  plano/`.opencode/ownership.json` não editados.
