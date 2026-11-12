"""Regressão da global v15: bookkeeping de migrações deve ser retentado em lock.

A v15 (1232 passed, 1 error) falhou no setup de
``tests/test_tablet_erasure_noop.py::...[present-True]``: a migração 16
(empresa_dominio) aplicou o ALTER com sucesso, mas o INSERT em
``schema_migrations`` logo depois falhou com "database is locked". Como esse
INSERT não estava dentro do retry, a unidade da migração virava erro e a
migração voltava no ROLLBACK — mesmo sob lock temporário passageiro.

Este teste injeta deterministicamente dois erros de lock no INSERT de
bookkeeping e comprova que a inicialização completa e todas as migrações são
aplicadas (incluindo a 16), com o bookkeeping registrado.
"""

from __future__ import annotations

import sqlite3

import pytest

import nucleo.database as database


class _FlakyBookkeepingConn:
    """Delega tudo ao conn real, mas lança lock nos primeiros bookkeeping INSERTs."""

    def __init__(self, conn: sqlite3.Connection, locks: dict[str, int]) -> None:
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_locks", locks)

    def execute(self, sql: str, *args, **kwargs):
        if "INSERT INTO schema_migrations" in sql and self._locks["n"] < 2:
            self._locks["n"] += 1
            raise sqlite3.OperationalError("database is locked")
        return self._conn.execute(sql, *args, **kwargs)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self._conn.close()
        return None

    def __getattr__(self, name: str):
        return getattr(self._conn, name)

    def __setattr__(self, name: str, value) -> None:
        if name in {"_conn", "_locks"}:
            object.__setattr__(self, name, value)
            return
        setattr(self._conn, name, value)


@pytest.fixture()
def _db(tmp_path):
    database.set_db_path_for_testing(str(tmp_path / "bookkeeping.db"))


def test_bookkeeping_de_migracao_e_retentado_em_lock(_db, monkeypatch):
    real_get_conn = database.get_conn
    locks = {"n": 0}

    def flaky_get_conn():
        conn = real_get_conn()
        return _FlakyBookkeepingConn(conn, locks)

    monkeypatch.setattr(database, "get_conn", flaky_get_conn)
    database.init_db()
    monkeypatch.undo()

    assert locks["n"] == 2
    with database.get_conn() as conn:
        rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    versions = {int(row[0] if not isinstance(row, sqlite3.Row) else row["version"]) for row in rows}
    assert 16 in versions
    assert max(versions) >= 20


def test_migration_unit_non_lock_error_nao_e_retentado(_db, monkeypatch):
    """Erros não relacionados a lock não caem no retry (preserva a semântica)."""
    real_get_conn = database.get_conn

    def broken_get_conn():
        conn = real_get_conn()

        class BrokenInsertConn(_FlakyBookkeepingConn):
            def execute(self, sql: str, *args, **kwargs):
                if "INSERT INTO schema_migrations" in sql:
                    raise sqlite3.IntegrityError("synthetic integrity failure")
                return self._conn.execute(sql, *args, **kwargs)

        return BrokenInsertConn(conn, {"n": 0})

    monkeypatch.setattr(database, "get_conn", broken_get_conn)
    with pytest.raises(sqlite3.IntegrityError, match="synthetic integrity failure"):
        database.init_db()
    monkeypatch.undo()

    # A migração não é marcada como aplicada quando o bookkeeping falha de forma definitiva.
    with database.get_conn() as conn:
        versions = {int(row["version"]) for row in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    assert 20 not in versions


def test_run_migrations_idempotent_apos_falha_definitiva(_db, monkeypatch):
    """Após falha definitiva no bookkeeping, uma nova chamada reaplica de forma íntegra."""
    real_get_conn = database.get_conn
    locks = {"n": 0}

    class FaultyOnceConn(_FlakyBookkeepingConn):
        def execute(self, sql: str, *args, **kwargs):
            if "INSERT INTO schema_migrations" in sql and self._locks["n"] < 1:
                self._locks["n"] += 1
                raise sqlite3.IntegrityError("synthetic integrity failure")
            return self._conn.execute(sql, *args, **kwargs)

    def flaky_once_get_conn():
        return FaultyOnceConn(real_get_conn(), locks)

    monkeypatch.setattr(database, "get_conn", flaky_once_get_conn)
    with pytest.raises(sqlite3.IntegrityError):
        database.init_db()
    monkeypatch.undo()

    database.init_db()
    with database.get_conn() as conn:
        versions = {int(row["version"]) for row in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    assert 16 in versions
    assert max(versions) >= 20
