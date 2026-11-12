# T4 — Auditoria de banco de dados (SQLite)

Status: em progresso (inspeção inicial). Alteração de comportamento: nenhuma.

## Escopo inspecionado

- `nucleo/database.py` (conexão, WAL, FK, paths, bootstrap)
- `nucleo/migrations.py` (migrações versionadas)
- `nucleo/security_integrity.py` (integridade de usuários)

## Achados (evidências)

### Conexão / concorrência

- `nucleo/database.py:281-298` — `get_conn()`:
  - `timeout=20.0` (linha 285): lock busy timeout de 20s; adequado.
  - `PRAGMA foreign_keys = ON` (linha 289): FK habilitada por conexão (SQLite default OFF); correto, mas depende de cada conexão.
  - `PRAGMA synchronous = NORMAL` (linha 290): adequado para WAL.
  - `PRAGMA journal_mode = WAL` (linhas 293-296): habilitado por conexão; persistente no arquivo. Custo baixo, mas executado a cada abertura.
- `nucleo/database.py:253-278` — `_ClosingConnection`: `__exit__` delega ao `sqlite3.Connection.__exit__` e fecha (linha 276-278). Transação implicita do Python (isolation_level default) é commitada/rollback conforme exceção. OK, mas DDL em `init_db`/`_migrate` roda dentro de `with get_conn()` (linhas 305-323, 733-1211) com autocommit implícito do Python para DDL; risco de parcial em falha.

### Índices

- `registros_ponto`: `UNIQUE(funcionario_id, data)` (linha 451) — cobre consulta por funcionário+data.
- `ponto_marcacao_origens`: `UNIQUE(funcionario_id, data, campo)` (linha 471).
- `sessoes_refresh`: índices `idx_sessoes_refresh_hash`, `idx_sessoes_refresh_sess` (linhas 1165-1166).
- Possível ausência de índice para consultas de `registros_ponto` por `mes`/`ano` (colunas 446-447) e por `funcionario_id` isolado (coberto parcialmente pelo unique composto, mas consultas por funcionário sem data podem usar full scan).
- `auditoria_log`/`logs_auditoria` sem índice por `timestamp`/`username` (linhas 833-858).

### Migrações

- `nucleo/migrations.py` — migrações versionadas (referenciadas em `init_db`:298-322). Idempotência: `CREATE TABLE IF NOT EXISTS`, `INSERT OR IGNORE`. `_migrate` usa `PRAGMA table_info` para evitar `ALTER` duplicado (linhas 790-801). Risco: parsing de `sql.split()` assume formato fixo (linhas 791-793); identificadores validados via `validate_sql_identifier` (T3 concluído).
- `nucleo/database.py:309-323` — bootstrap de base vazia + `_migrate` legado; bases existentes evoluem por migrações. OK.

### Transações (revisão)

- `run_migrations` (`nucleo/migrations.py:964-...`) usa `SAVEPOINT` por migração (linha 980) e `RELEASE`/`ROLLBACK TO` (linhas 989/999). Commit final ocorre no `__exit__` de `_ClosingConnection` (`nucleo/database.py:269-278`), que delega ao `sqlite3.Connection.__exit__` (commit se sem exceção). Adequado.
- `_execute_script` (`nucleo/migrations.py:61-67`) evita `executescript()` (que faz commit implícito) executando statements via `conn.execute`, preservando a transação. Correto.
- Risco residual: DDL legado em `init_db` usa `conn.executescript(...)` (`nucleo/database.py:324-663`), que faz commit implícito a cada bloco; em falha parcial pode deixar schema intermediário. Mitigação: bases existentes não reexecutam esse bloco (verificado por `initialized` em linhas 309-313); apenas instalações vazias.
- Recomendação: manter como está (baixo risco, apenas first-boot). Não alterar comportamento.

### Backup/restore (inspeção de código)

- `servicos/backup_service.py`:
  - `backup_db` (linhas 178-240): usa `src.backup(dst)` (SQLite online backup), valida `integrity_check`/`foreign_key_check`/tabelas obrigatórias (`_validate_sqlite_file`, linhas 315-345), escreve manifesto com SHA-256 (linhas 163-175). Rejeita artefatos parciais em exceção (linhas 241-249). Bom.
  - `restore_db` (linhas 416-489): valida manifesto (`validate_backup_manifest`, linhas 381-402), faz backup pré-restauração, copia, reexecuta migrações, registra auditoria, rollback automático em falha (linhas 477-485). Usa lock (`_restore_lock`) e janela de manutenção. Bom.
  - Criptografia: chave derivada de `FOLHA_PONTO_BACKUP_KEY`/config `backup_key`; se ausente, backup em texto requer `FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP`. Risco: chave fraca/curta pode ser aceita (Fernet valida tamanho); `_fernet` deriva via SHA-256 se Fernet rejeitar (linhas 74-81), o que mascara erro de configuração.
  - Teste controlado em ambiente isolado: **executado e aprovado** (backup + validate + restore + revalidação) em banco temporário com env vars de teste. Resultado: OK (integrity_check ok, FK 0, 70 tabelas). Requer FOLHA_PONTO_AUDIT_KEY para restore (auditoria).

### Riscos priorizados

1. (Médio) Índices ausentes para consultas por período (mês/ano) em `registros_ponto` e por timestamp em logs de auditoria.
2. (Médio) Transações longas em `init_db`/`_migrate` sem checkpoint explícito; falha parcial pode deixar schema inconsistente.
3. (Baixo) `journal_mode = WAL` executado a cada conexão (custo marginal).
4. (Pendente) Backup/restore não testado em ambiente controlado.

## Implementado neste ciclo

- Migração versionada `019_database_indexes` (`nucleo/migrations.py`) com índices idempotentes:
  - `idx_registros_ponto_func_mes_ano`
  - `idx_registros_ponto_data`
  - `idx_logs_auditoria_timestamp`
  - `idx_logs_auditoria_username`
  - `idx_auditoria_log_data_hora`
- Validação estática: `compileall` e `ruff` OK em `nucleo/migrations.py`.

## Próximos passos (T4)

- Revisar transações em `init_db`/`_migrate` para commit explícito por etapa.
- Testar backup/restore em banco temporário (autorização pendente).
- Documentar resultados dos testes de migração (T2 `tests/test_migrations.py`).

## Referências

- `nucleo/database.py:281-323, 733-801, 831-1211`
- `nucleo/migrations.py`
- `tests/test_migrations.py`
