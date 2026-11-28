# 03 — Auditoria SQLite e SQL

> **Status:** aguardando Fase 3.
> **Skills:** `audit-sqlite`, `audit-python`, `audit-security`, `audit-performance`,
> `sqlite-integrity`.
> **Modelo:** `opencode/deepseek-v4.1-flash-free#high`.
> **Validação:** segunda leitura independente.

## 1. Escopo e metodologia
Inventário por código e por cópias sintéticas; `PRAGMA integrity_check`,
`foreign_key_check`, `EXPLAIN QUERY PLAN`, transações e backup. O banco
operacional `dados/folha_ponto.db` não será aberto.

## 2. Estrutura do banco
_(pendente)_

## 3. Integridade e relacionamentos
_(pendente)_

## 4. Desempenho SQL e índices
_(pendente)_

## 5. Transações, concorrência e WAL
_(pendente)_

## 6. Segurança SQL
_(pendente)_

## 7. Backup e recuperação
_(pendente)_

## 8. Achados
| ID | Gravidade | Arquivo:linha | Descrição | Evidência | Status |
|---|---|---|---|---|---|
| — | — | — | — | — | — |

## 9. Limitações
- CLI `sqlite3` ausente; uso do módulo Python sobre cópias.
- Sem acesso ao banco operacional ou backups reais.

## 10. Evidências
_(pendente — `AUDITORIA/evidencias/consultas_sql/`)_
