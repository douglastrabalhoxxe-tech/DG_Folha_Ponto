"""Suporte ao runner e ao bookkeeping de migrações (Lote G / extração segura).

Helpers pequenos e coesos extraídos de `nucleo.migrations`, preservando
nomes, ordem, atomicidade, SAVEPOINT, `_retry_locked`, backoff, locks e todo
comportamento. `nucleo.migrations` reexporta estes nomes (import/reexport);
nenhum import externo muda. Não altera SQL, schema nem regras de negócio.

O logger usado por `_retry_locked` permanece o logger ``nucleo.migrations``
para preservar exatamente a emissão de log anterior.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable

# Logger identico ao original (`nucleo.migrations`), preservando saida de log.
logger = logging.getLogger("nucleo.migrations")

# --- Bookkeeping de migracoes (schema_migrations) --------------------------

SCHEMA_MIGRATIONS_DDL = """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """

SCHEMA_MIGRATIONS_INSERT_SQL = (
    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)"
)


def _ensure_schema_migrations_table(conn: sqlite3.Connection) -> None:
    """Cria a tabela de bookkeeping `schema_migrations` (idempotente).

    SQL identico ao original; nao faz commit (o chamador controla a
    transacao e o `SAVEPOINT` por migracao).
    """
    conn.execute(SCHEMA_MIGRATIONS_DDL)


def _record_applied_migration(
    conn: sqlite3.Connection, version: int, name: str, applied_at: str
) -> None:
    """Registra uma migracao aplicada no bookkeeping `schema_migrations`.

    SQL identico ao original; parametrizado; executado dentro do SAVEPOINT
    da migracao pelo chamador; nao faz commit.
    """
    conn.execute(SCHEMA_MIGRATIONS_INSERT_SQL, (version, name, applied_at))


# --- Retry com lock --------------------------------------------------------


def _retry_locked(
    operation: Callable[[], None],
    *,
    version: int,
    attempts: int = 5,
    delay_seconds: float = 0.5,
) -> None:
    """Repete a unidade de trabalho da migracao tolerando lock temporario de outra conexao.

    DDL em SQLite pode falhar com "database is locked" quando outro processo
    (worker de jobs, backup, telemetria) segura escrita no mesmo arquivo.
    Cada tentativa roda dentro de um savepoint proprio, aplicado e registrado
    atomicamente pelo chamador; o erro so escapa depois das tentativas.
    """
    ultimo_erro: Exception | None = None
    for tentativa in range(attempts):
        try:
            operation()
            return
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower():
                raise
            ultimo_erro = exc
            logger.warning(
                "Migracao %s encontrou banco ocupado; tentativa %d/%d.",
                version,
                tentativa + 1,
                attempts,
            )
            time.sleep(delay_seconds * (tentativa + 1))
    assert ultimo_erro is not None
    raise ultimo_erro
