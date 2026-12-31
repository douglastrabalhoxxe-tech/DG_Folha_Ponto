"""Lote G — extracao segura para `nucleo.migrations_support`.

Prova, com bancos SINTETICOS em `tmp_path` (nunca o banco operacional):

- exports preservados por import/reexport em `nucleo.migrations` (nomes
  publicos e privados inalterados; `_retry_locked` continua acessivel em
  `nucleo.migrations`, agora reexportado de `nucleo.migrations_support`);
- helpers extraidos (`_retry_locked`, `_ensure_schema_migrations_table`,
  `_record_applied_migration`, constantes de SQL) com SQL identico;
- retry de lock `database is locked` (case-insensitive) com backoff
  `delay_seconds * (tentativa + 1)`, `attempts`/`delay_seconds`, re-raise do
  ultimo erro, `attempts` preservado;
- erro NAO-lock (`OperationalError` sem "locked"; `IntegrityError`; demais
  `Exception`) re-levantado imediatamente, sem retry nem sleep;
- bookkeeping `schema_migrations` (DDL + INSERT) dentro do `SAVEPOINT`;
- atomicidade: falha na aplicacao OU no bookkeeping -> ROLLBACK TO SAVEPOINT +
  RELEASE; migracao nao marcada como aplicada; reaplicacao integra;
- retry de lock no INSERT de bookkeeping (regressao v15) preservado;
- ordem de `MIGRATIONS`, `applied_at` via `nucleo.migrations.utc_now_iso`,
  idempotencia, `migration_status`.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

import nucleo.migrations as migrations
import nucleo.migrations_support as support

FIXED_NOW = "2026-12-02T00:00:00Z"

# --------------------------------------------------------------------------
# Exports preservados (nomes publicos + privados, import/reexport)
# --------------------------------------------------------------------------

PUBLIC_NAMES = (
    "Migration",
    "MigrationFn",
    "MigrationResult",
    "MigrationStatus",
    "MIGRATIONS",
    "REGRAS_FUNCIONARIOS",
    "triggers_ddl",
    "run_migrations",
    "migration_status",
)
PRIVATE_NAMES = (
    "_retry_locked",
    "_column_names",
    "_add_column",
    "_execute_script",
    "_is_session_token_digest",
    "_is_legacy_session_token",
    "_migration_001_operational_core",
    "_migration_024_numeric_guards",
    "_migration_013_retire_plaintext_session_tokens",
    "_ensure_schema_migrations_table",
    "_record_applied_migration",
)


def test_modulo_suporte_existe_e_nao_importa_nucleo_migrations() -> None:
    assert support.__name__ == "nucleo.migrations_support"
    src = Path(support.__file__).read_text(encoding="utf-8")
    assert "nucleo.migrations import" not in src
    assert "from nucleo.migrations import" not in src


@pytest.mark.parametrize("name", PUBLIC_NAMES + PRIVATE_NAMES)
def test_nomes_preservados_em_nucleo_migrations(name: str) -> None:
    assert hasattr(migrations, name), name


def test_retry_locked_reexportado_mesmo_objeto() -> None:
    assert migrations._retry_locked is support._retry_locked
    assert migrations._retry_locked.__name__ == "_retry_locked"
    assert migrations._retry_locked.__module__ == "nucleo.migrations_support"


def test_bookkeeping_helpers_reexportados_mesmo_objeto() -> None:
    assert migrations._ensure_schema_migrations_table is support._ensure_schema_migrations_table
    assert migrations._record_applied_migration is support._record_applied_migration


def test_migration_dataclass_inalterada() -> None:
    assert migrations.Migration.__module__ == "nucleo.migrations"
    m = migrations.Migration(999, "synthetic", lambda conn: None)
    assert (m.version, m.name) == (999, "synthetic")
    with pytest.raises(FrozenInstanceError):
        m.version = 1  # type: ignore[misc]


def test_ordem_e_identidade_das_migracoes_inalteradas() -> None:
    versions = [m.version for m in migrations.MIGRATIONS]
    assert versions == sorted(versions)
    assert versions == [*range(1, 12), *range(13, 35), 40]  # 12 nunca renumerada; 34 itens
    assert len(migrations.MIGRATIONS) == 34
    for m in migrations.MIGRATIONS:
        assert isinstance(m, migrations.Migration)
        assert m.apply.__module__ == "nucleo.migrations"
        assert m.name


# --------------------------------------------------------------------------
# SQL de bookkeeping identico
# --------------------------------------------------------------------------

def test_schema_migrations_ddl_sql_identico() -> None:
    assert support.SCHEMA_MIGRATIONS_DDL == (
        "\n        CREATE TABLE IF NOT EXISTS schema_migrations (\n"
        "            version INTEGER PRIMARY KEY,\n"
        "            name TEXT NOT NULL,\n"
        "            applied_at TEXT NOT NULL\n"
        "        )\n        "
    )


def test_schema_migrations_insert_sql_identico() -> None:
    assert support.SCHEMA_MIGRATIONS_INSERT_SQL == (
        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)"
    )


def _memory(tmp_path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(tmp_path / "synthetic.db"))
    conn.row_factory = sqlite3.Row
    return conn


def test_ensure_schema_migrations_table(tmp_path) -> None:
    conn = _memory(tmp_path)
    support._ensure_schema_migrations_table(conn)
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    assert row is not None
    cols = {r[1] for r in conn.execute("PRAGMA table_info(schema_migrations)").fetchall()}
    assert cols == {"version", "name", "applied_at"}
    # idempotente
    support._ensure_schema_migrations_table(conn)
    # nao faz commit implicito
    conn.rollback()
    conn.close()


def test_record_applied_migration_insere_parametrizado(tmp_path) -> None:
    conn = _memory(tmp_path)
    support._ensure_schema_migrations_table(conn)
    support._record_applied_migration(conn, 7, "money_cents", FIXED_NOW)
    rows = conn.execute("SELECT version, name, applied_at FROM schema_migrations").fetchall()
    assert [tuple(r) for r in rows] == [(7, "money_cents", FIXED_NOW)]
    conn.close()


def test_retry_locked_reexportado_funciona() -> None:
    calls = {"n": 0}

    def ok() -> None:
        calls["n"] += 1

    migrations._retry_locked(ok, version=1, attempts=3, delay_seconds=0.0)
    assert calls["n"] == 1


# --------------------------------------------------------------------------
# _retry_locked semantica (retry lock + nao-lock + backoff + logger)
# --------------------------------------------------------------------------

def _no_sleep(monkeypatch) -> list[float]:
    sleeps: list[float] = []
    monkeypatch.setattr(time, "sleep", lambda s: sleeps.append(s))
    return sleeps


def test_retry_locked_sucesso_sem_sleep(monkeypatch) -> None:
    sleeps = _no_sleep(monkeypatch)
    n = {"c": 0}

    def ok() -> None:
        n["c"] += 1

    migrations._retry_locked(ok, version=99, attempts=3, delay_seconds=0.01)
    assert n["c"] == 1
    assert sleeps == []


def test_retry_locked_lock_esgota_attempts_e_levanta_ultimo(monkeypatch) -> None:
    sleeps = _no_sleep(monkeypatch)
    n = {"c": 0}

    def locked() -> None:
        n["c"] += 1
        raise sqlite3.OperationalError("database is locked")

    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        migrations._retry_locked(locked, version=99, attempts=3, delay_seconds=0.01)
    assert n["c"] == 3
    assert sleeps == [0.01, 0.02, 0.03]  # backoff linear delay*(tentativa+1); sleep apos cada tentativa com lock


def test_retry_locked_defaults_attempts5_delay05(monkeypatch) -> None:
    sleeps = _no_sleep(monkeypatch)
    n = {"c": 0}

    def locked() -> None:
        n["c"] += 1
        raise sqlite3.OperationalError("database is locked")

    with pytest.raises(sqlite3.OperationalError):
        migrations._retry_locked(locked, version=99)
    assert n["c"] == 5
    assert sleeps == [0.5, 1.0, 1.5, 2.0, 2.5]  # sleep apos cada tentativa com lock, inclusive a ultima


def test_retry_locked_locked_case_insensitive(monkeypatch) -> None:
    _no_sleep(monkeypatch)
    n = {"c": 0}

    def locked() -> None:
        n["c"] += 1
        raise sqlite3.OperationalError("DATABASE IS LOCKED")

    with pytest.raises(sqlite3.OperationalError):
        migrations._retry_locked(locked, version=99, attempts=2, delay_seconds=0.01)
    assert n["c"] == 2


def test_retry_locked_lock_entao_sucesso(monkeypatch) -> None:
    sleeps = _no_sleep(monkeypatch)
    n = {"c": 0}

    def flaky() -> None:
        n["c"] += 1
        if n["c"] < 3:
            raise sqlite3.OperationalError("database is locked")

    migrations._retry_locked(flaky, version=99, attempts=5, delay_seconds=0.01)
    assert n["c"] == 3
    assert sleeps == [0.01, 0.02]


def test_retry_locked_erro_nao_lock_operational_imediato(monkeypatch) -> None:
    sleeps = _no_sleep(monkeypatch)
    n = {"c": 0}

    def notable() -> None:
        n["c"] += 1
        raise sqlite3.OperationalError("no such table: inexistente")

    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        migrations._retry_locked(notable, version=99, attempts=3, delay_seconds=0.01)
    assert n["c"] == 1
    assert sleeps == []


def test_retry_locked_integrity_error_imediato(monkeypatch) -> None:
    sleeps = _no_sleep(monkeypatch)
    n = {"c": 0}

    def integrity() -> None:
        n["c"] += 1
        raise sqlite3.IntegrityError("synthetic integrity failure")

    with pytest.raises(sqlite3.IntegrityError, match="synthetic integrity failure"):
        migrations._retry_locked(integrity, version=99, attempts=3, delay_seconds=0.01)
    assert n["c"] == 1
    assert sleeps == []


def test_retry_locked_excecao_qualquer_imediata(monkeypatch) -> None:
    sleeps = _no_sleep(monkeypatch)
    n = {"c": 0}

    def boom() -> None:
        n["c"] += 1
        raise ValueError("x")

    with pytest.raises(ValueError, match="x"):
        migrations._retry_locked(boom, version=99, attempts=3, delay_seconds=0.01)
    assert n["c"] == 1
    assert sleeps == []


def test_retry_locked_logger_nucleo_migrations(monkeypatch, caplog) -> None:
    _no_sleep(monkeypatch)

    def locked() -> None:
        raise sqlite3.OperationalError("database is locked")

    with caplog.at_level(logging.WARNING, logger="nucleo.migrations"), pytest.raises(sqlite3.OperationalError):
        migrations._retry_locked(locked, version=42, attempts=2, delay_seconds=0.0)
    msgs = [r.getMessage() for r in caplog.records if r.name == "nucleo.migrations"]
    assert msgs == [
        "Migracao 42 encontrou banco ocupado; tentativa 1/2.",
        "Migracao 42 encontrou banco ocupado; tentativa 2/2.",
    ]


def test_retry_locked_parametros_attempts_delay(monkeypatch) -> None:
    sleeps = _no_sleep(monkeypatch)
    n = {"c": 0}

    def locked() -> None:
        n["c"] += 1
        raise sqlite3.OperationalError("database is locked")

    with pytest.raises(sqlite3.OperationalError):
        migrations._retry_locked(locked, version=1, attempts=4, delay_seconds=0.25)
    assert n["c"] == 4
    assert sleeps == [0.25, 0.5, 0.75, 1.0]


def test_retry_locked_reexport_e_monkeypatch_nucleo_migrations(monkeypatch, tmp_path) -> None:
    """Patch em `nucleo.migrations._retry_locked` continua interceptando o runner."""
    conn = _memory(tmp_path)
    called = {"n": 0}

    def fake(operation: Callable[[], None], **kwargs) -> None:  # noqa: ANN003
        called["n"] += 1
        operation()

    monkeypatch.setattr(migrations, "_retry_locked", fake)
    monkeypatch.setattr(migrations, "MIGRATIONS", (migrations.Migration(1, "x", lambda c: None),))
    migrations.run_migrations(conn)
    assert called["n"] == 1
    conn.close()


# --------------------------------------------------------------------------
# Bookkeeping + SAVEPOINT + atomicidade + retry de lock no bookkeeping
# --------------------------------------------------------------------------

def _synthetic_conn(tmp_path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(tmp_path / "synthetic_mig.db"))
    conn.row_factory = sqlite3.Row
    return conn


def test_run_migrations_bookkeeping_dentro_savepoint(tmp_path, monkeypatch) -> None:
    conn = _synthetic_conn(tmp_path)
    monkeypatch.setattr(migrations, "utc_now_iso", lambda *a, **k: FIXED_NOW)

    def apply(conn: sqlite3.Connection) -> None:
        conn.execute("CREATE TABLE synthetic_t (id INTEGER PRIMARY KEY, v TEXT)")

    monkeypatch.setattr(migrations, "MIGRATIONS", (migrations.Migration(1, "x", apply),))
    results = migrations.run_migrations(conn)

    assert results == [{"version": 1, "name": "x", "applied_at": FIXED_NOW}]
    mig_rows = conn.execute("SELECT version, name, applied_at FROM schema_migrations").fetchall()
    assert [tuple(r) for r in mig_rows] == [(1, "x", FIXED_NOW)]
    assert conn.execute("SELECT name FROM sqlite_master WHERE name='synthetic_t'").fetchone()
    # idempotente
    assert migrations.run_migrations(conn) == []
    assert len(conn.execute("SELECT version FROM schema_migrations").fetchall()) == 1
    conn.close()


def test_run_migrations_atomico_rollback_aplicacao(tmp_path, monkeypatch) -> None:
    conn = _synthetic_conn(tmp_path)

    def apply(conn: sqlite3.Connection) -> None:
        conn.execute("CREATE TABLE synthetic_t (id INTEGER PRIMARY KEY)")
        raise sqlite3.OperationalError("no such table: nope")

    monkeypatch.setattr(migrations, "MIGRATIONS", (migrations.Migration(1, "x", apply),))
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        migrations.run_migrations(conn)
    assert conn.execute("SELECT name FROM sqlite_master WHERE name='synthetic_t'").fetchone() is None
    assert conn.execute("SELECT version FROM schema_migrations").fetchall() == []
    conn.close()


class _FlakyBookkeepingConn:
    """Delega ao conn real; injeta `locks['n']` falhas de lock no INSERT de bookkeeping."""

    def __init__(self, conn: sqlite3.Connection, locks: dict[str, int], mode: str = "locked") -> None:
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_locks", locks)
        object.__setattr__(self, "_mode", mode)

    def execute(self, sql: str, *args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        if "INSERT INTO schema_migrations" in sql:
            if self._mode == "locked" and self._locks["n"] < self._locks["limit"]:
                self._locks["n"] += 1
                raise sqlite3.OperationalError("database is locked")
            if self._mode == "integrity":
                raise sqlite3.IntegrityError("synthetic integrity failure")
        return self._conn.execute(sql, *args, **kwargs)

    def __getattr__(self, name: str):  # noqa: ANN202
        return getattr(self._conn, name)


def test_bookkeeping_lock_retentado_regressao_v15(tmp_path, monkeypatch) -> None:
    """Lock no INSERT de bookkeeping e retentado dentro do SAVEPOINT (v15)."""
    raw = _synthetic_conn(tmp_path)
    locks = {"n": 0, "limit": 2}
    conn = _FlakyBookkeepingConn(raw, locks, mode="locked")

    def apply(c: sqlite3.Connection) -> None:
        c.execute("CREATE TABLE synthetic_t (id INTEGER PRIMARY KEY)")

    monkeypatch.setattr(migrations, "MIGRATIONS", (migrations.Migration(1, "x", apply),))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    results = migrations.run_migrations(conn)  # type: ignore[arg-type]
    assert locks["n"] == 2
    assert results and results[0]["version"] == 1
    versions = {int(r["version"]) for r in raw.execute("SELECT version FROM schema_migrations").fetchall()}
    assert 1 in versions
    raw.close()


def test_bookkeeping_nao_lock_nao_retentado_e_atomico(tmp_path, monkeypatch) -> None:
    """Erro NAO-lock no bookkeeping: sem retry; ROLLBACK; migracao nao marcada."""
    raw = _synthetic_conn(tmp_path)
    conn = _FlakyBookkeepingConn(raw, {"n": 0, "limit": 0}, mode="integrity")

    def apply(c: sqlite3.Connection) -> None:
        c.execute("CREATE TABLE synthetic_t (id INTEGER PRIMARY KEY)")

    monkeypatch.setattr(migrations, "MIGRATIONS", (migrations.Migration(1, "x", apply),))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    with pytest.raises(sqlite3.IntegrityError, match="synthetic integrity failure"):
        migrations.run_migrations(conn)  # type: ignore[arg-type]
    assert raw.execute("SELECT name FROM sqlite_master WHERE name='synthetic_t'").fetchone() is None
    assert raw.execute("SELECT version FROM schema_migrations").fetchall() == []
    raw.close()


# --------------------------------------------------------------------------
# Full registry real em banco sintetico + order + status
# --------------------------------------------------------------------------

def test_registry_real_ordem_idempotencia_status(tmp_path, monkeypatch) -> None:
    """nucleo.database.init_db em banco sintetico + run_migrations inalterado."""
    import nucleo.database as database

    db = tmp_path / "real_registry.db"
    database.set_db_path_for_testing(str(db))
    monkeypatch.setattr(migrations, "utc_now_iso", lambda *a, **k: FIXED_NOW)
    database.init_db()

    with database.get_conn() as conn:
        rows = conn.execute("SELECT version, name FROM schema_migrations ORDER BY version").fetchall()
        got = [(int(r["version"]), r["name"]) for r in rows]
        expected = sorted((m.version, m.name) for m in migrations.MIGRATIONS)
        assert got == expected
        # ordem exata do registry
        assert [v for v, _ in got] == [m.version for m in migrations.MIGRATIONS]
        # applied_at via nucleo.migrations.utc_now_iso
        ats = {r[0] for r in conn.execute("SELECT DISTINCT applied_at FROM schema_migrations").fetchall()}
        assert ats == {FIXED_NOW}
        # idempotente
        assert migrations.run_migrations(conn) == []
        assert len(conn.execute("SELECT version FROM schema_migrations").fetchall()) == len(migrations.MIGRATIONS)
        status = migrations.migration_status(conn)
        assert status["current"] == max(v for v, _ in got)
        assert status["target"] == max(m.version for m in migrations.MIGRATIONS)
        assert status["pending"] == 0
        assert status["pending_versions"] == []
        assert [a["version"] for a in status["applied"]] == sorted(v for v, _ in got)
