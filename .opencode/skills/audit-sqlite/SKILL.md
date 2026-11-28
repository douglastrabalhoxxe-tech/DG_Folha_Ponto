---
name: audit-sqlite
description: Audita schema, integridade, índices, consultas, transações, WAL e backup SQLite do DG Folha Ponto usando cópias sintéticas; use na fase SQLite e em correções de banco.
---

# Auditoria SQLite — DG Folha Ponto

## Objetivo
Avaliar estrutura, integridade, desempenho e segurança do SQLite sem abrir o banco
operacional e sem alterar dados reais.

## Bases conhecidas (nomes, não conteúdo)
- `dados/folha_ponto.db` — base principal; **proibida para leitura direta**.
- `dados/ponto_tablet_piloto.db` — base do tablet/kiosque.
- Bases temporárias de teste em `tmp_path`/`TEMP` criadas por fixtures.
- Backups em `backups/` e `dados/backup_*` — não abrir sem autorização.

## Procedimento
1. Inventarie schemas por código (`nucleo/database.py`, `nucleo/migrations.py`,
   `modelos/*`, `servicos/tablet_piloto_db.py`), não por acesso à base real.
2. Crie uma cópia sintética com a API `sqlite3.Connection.backup()` a partir de
   uma base de teste/fixture; nunca copie o arquivo principal com WAL ativo.
3. Execute, somente na cópia: `PRAGMA integrity_check`, `PRAGMA foreign_key_check`,
   `PRAGMA journal_mode`, `PRAGMA busy_timeout`, `PRAGMA synchronous`,
   `PRAGMA cache_size`, `PRAGMA foreign_keys`.
4. Inventarie tabelas, colunas, PK/FK, índices, triggers e defaults; procure
   redundância, normalização excessiva/insuficiente e índices órfãos.
5. Para consultas críticas, use `EXPLAIN QUERY PLAN` e procure full scans, N+1,
   filtros sem índice e ordenações custosas.
6. Verifique transações: `BEGIN IMMEDIATE`/rollback, atomicidade ponto+auditoria+
   outbox, retry de lock, idempotência de migrações e recuperação após falha.
7. Verifique segurança: consultas parametrizadas, SQL dinâmico com identificadores
   validados, permissões de arquivo e exposição de dados sensíveis.
8. Verifique backup/restore: consistência WAL, retenção, criptografia e teste de
   restauração em cópia sintética.

## Ferramentas
CLI `sqlite3` ausente. Usar o módulo `sqlite3` do `.venv\Scripts\python.exe` em
scripts somente-leitura sobre cópias. Registrar a limitação.

## Entregáveis
`AUDITORIA/03_AUDITORIA_SQLITE.md` com schema, integridade, desempenho, segurança,
índices, backup e recomendações. Evidências em `AUDITORIA/evidencias/consultas_sql/`.

## Restrições
- Não executar `VACUUM`, `ALTER`, `DELETE`, `UPDATE` ou migração em base real.
- Não usar `dados/`, `backups/` ou `config.ini` como fonte de teste.
- Não declarar integridade sem `integrity_check` executado e registrado.
