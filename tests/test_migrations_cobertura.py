"""Cobertura direta de nucleo/migrations.py — migrações legadas 008/009/013."""

import hashlib
import os
import secrets
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _conn(tmp_path, name="m.db"):
    conn = sqlite3.connect(str(tmp_path / name))
    conn.row_factory = sqlite3.Row
    return conn


# ============================================================================
# A) _migration_008 — rebuild facial_cleanup_outbox legado
# ============================================================================

def test_migracao_008_tabela_completa_noop(tmp_path):
    from nucleo.migrations import _migration_008_profile_contacts_and_cleanup_history

    conn = _conn(tmp_path, "mig8a.db")
    conn.execute("""
        CREATE TABLE facial_cleanup_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            motivo TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pendente'
                CHECK (status IN ('pendente', 'processando', 'concluido', 'falhou')),
            tentativas INTEGER NOT NULL DEFAULT 0,
            proxima_tentativa_em TEXT NOT NULL DEFAULT '',
            ultimo_erro TEXT NOT NULL DEFAULT '',
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            concluido_em TEXT NOT NULL DEFAULT ''
        )
        """)
    conn.commit()
    _migration_008_profile_contacts_and_cleanup_history(conn)
    # idempotente
    _migration_008_profile_contacts_and_cleanup_history(conn)
    conn.close()


def test_migracao_008_rebuild_com_dados_preservados(tmp_path):
    from nucleo.migrations import _migration_008_profile_contacts_and_cleanup_history

    conn = _conn(tmp_path, "mig8b.db")
    conn.execute("""
        CREATE TABLE funcionarios(id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL)
        """)
    conn.execute("INSERT INTO funcionarios(nome) VALUES ('Ana')")
    conn.execute("""
        CREATE TABLE facial_cleanup_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            motivo TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pendente',
            tentativas INTEGER NOT NULL DEFAULT 0,
            proxima_tentativa_em TEXT NOT NULL DEFAULT '',
            ultimo_erro TEXT NOT NULL DEFAULT '',
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            concluido_em TEXT NOT NULL DEFAULT '',
            UNIQUE(funcionario_id, status)
        )
        """)
    conn.execute("""
        INSERT INTO facial_cleanup_outbox(funcionario_id, motivo, status, tentativas, proxima_tentativa_em, ultimo_erro, criado_em, atualizado_em, concluido_em)
        VALUES (1, 'motivo', 'pendente', 0, '', '', '2026-01-01', '2026-01-01', '')
        """)
    conn.commit()
    _migration_008_profile_contacts_and_cleanup_history(conn)
    rows = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='facial_cleanup_outbox'"
    ).fetchall()
    assert rows
    sql = str(rows[0][0]).replace(" ", "").lower()
    assert "unique(funcionario_id,status)" not in sql
    data = conn.execute("SELECT funcionario_id, status FROM facial_cleanup_outbox").fetchall()
    assert len(data) >= 1
    conn.close()


def test_migracao_008_sem_unique_legado(tmp_path):
    from nucleo.migrations import _migration_008_profile_contacts_and_cleanup_history

    conn = _conn(tmp_path, "mig8c.db")
    conn.execute("""
        CREATE TABLE facial_cleanup_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            motivo TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pendente'
                CHECK (status IN ('pendente', 'processando', 'concluido', 'falhou')),
            tentativas INTEGER NOT NULL DEFAULT 0,
            proxima_tentativa_em TEXT NOT NULL DEFAULT '',
            ultimo_erro TEXT NOT NULL DEFAULT '',
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            concluido_em TEXT NOT NULL DEFAULT ''
        )
        """)
    conn.execute("""
        INSERT INTO facial_cleanup_outbox(funcionario_id, status, criado_em, atualizado_em)
        VALUES (1, 'concluido', '2026-01-01', '2026-01-01')
        """)
    conn.commit()
    _migration_008_profile_contacts_and_cleanup_history(conn)
    conn.close()


# ============================================================================
# B) _migration_009 — portal_onboarding
# ============================================================================

def test_migracao_009_cria_tabela_do_zero(tmp_path):
    from nucleo.migrations import _migration_009_portal_onboarding_account_identity

    conn = _conn(tmp_path, "mig9a.db")
    _migration_009_portal_onboarding_account_identity(conn)
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='portal_onboarding'"
    ).fetchall()
    assert rows
    conn.close()


def test_migracao_009_usuario_id_presente_noop(tmp_path):
    from nucleo.migrations import _migration_009_portal_onboarding_account_identity

    conn = _conn(tmp_path, "mig9b.db")
    conn.execute("""
        CREATE TABLE portal_onboarding (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id INTEGER NOT NULL,
            funcionario_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        )
        """)
    conn.commit()
    before = conn.execute("SELECT sql FROM sqlite_master WHERE name='portal_onboarding'").fetchone()[0]
    _migration_009_portal_onboarding_account_identity(conn)
    after = conn.execute("SELECT sql FROM sqlite_master WHERE name='portal_onboarding'").fetchone()[0]
    assert before == after
    conn.close()


def test_migracao_009_converte_username_para_id(tmp_path):
    from nucleo.migrations import _migration_009_portal_onboarding_account_identity

    conn = _conn(tmp_path, "mig9c.db")
    conn.execute("""
        CREATE TABLE usuarios(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            role TEXT NOT NULL
        )
        """)
    conn.execute("INSERT INTO usuarios(username, role) VALUES ('ana', 'admin')")
    conn.execute("""
        CREATE TABLE funcionarios(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL
        )
        """)
    conn.execute("INSERT INTO funcionarios(nome) VALUES ('Ana')")
    conn.execute("""
        CREATE TABLE portal_onboarding (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            funcionario_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        )
        """)
    conn.execute("""
        INSERT INTO portal_onboarding(username, funcionario_id, status, criado_em, atualizado_em)
        VALUES ('ana', 1, 'concluido', '2026-01-01', '2026-01-01')
        """)
    conn.commit()
    _migration_009_portal_onboarding_account_identity(conn)
    row = conn.execute(
        "SELECT usuario_id, funcionario_id FROM portal_onboarding"
    ).fetchone()
    assert int(row[0]) == 1
    assert int(row[1]) == 1
    legacy = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='portal_onboarding_username_legacy_v9'"
    ).fetchall()
    assert not legacy
    conn.close()


# ============================================================================
# C) _migration_013 — sessão opaca/legada
# ============================================================================

def _schema_sessoes(conn):
    conn.execute("""
        CREATE TABLE usuarios(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, authz_version INTEGER NOT NULL DEFAULT 1)
        """)
    conn.execute("""
        CREATE TABLE sessoes_ativas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_token TEXT NOT NULL,
            username TEXT NOT NULL,
            funcionario_id INTEGER,
            created_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            ip TEXT DEFAULT '',
            user_agent TEXT DEFAULT '',
            channel TEXT DEFAULT 'web',
            client_name TEXT DEFAULT '',
            access_expires_at TEXT DEFAULT '',
            authz_version INTEGER NOT NULL DEFAULT 1,
            revoked_at TEXT DEFAULT '',
            revoke_reason TEXT DEFAULT ''
        )
        """)
    conn.execute("""
        CREATE TABLE sessoes_refresh (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            token_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            revoked_at TEXT DEFAULT ''
        )
        """)


def test_migracao_013_sem_tabela(tmp_path):
    from nucleo.migrations import _migration_013_retire_plaintext_session_tokens

    conn = _conn(tmp_path, "mig13a.db")
    _migration_013_retire_plaintext_session_tokens(conn)
    conn.close()


def test_migracao_013_tokens_opacos_preservados(tmp_path):
    from nucleo.migrations import _migration_013_retire_plaintext_session_tokens

    conn = _conn(tmp_path, "mig13b.db")
    _schema_sessoes(conn)
    digest = secrets.token_hex(32)
    conn.execute("INSERT INTO usuarios(username) VALUES ('ana')")
    conn.execute("""
        INSERT INTO sessoes_ativas(session_token, username, funcionario_id, created_at, last_seen_at, channel, authz_version)
        VALUES (?, 'ana', 1, '2026-01-01', '2026-01-01', 'web', 1)
        """, (digest,))
    conn.commit()
    _migration_013_retire_plaintext_session_tokens(conn)
    row = conn.execute("SELECT session_token FROM sessoes_ativas").fetchone()
    assert row[0] == digest
    conn.close()


def test_migracao_013_token_legado_rotado_e_revogado(tmp_path):
    from nucleo.migrations import _migration_013_retire_plaintext_session_tokens

    conn = _conn(tmp_path, "mig13c.db")
    _schema_sessoes(conn)
    legacy = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO usuarios(username) VALUES ('ana')")
    conn.execute("""
        INSERT INTO sessoes_ativas(session_token, username, funcionario_id, created_at, last_seen_at, channel, authz_version)
        VALUES (?, 'ana', 1, '2026-01-01', '2026-01-01', 'web', 1)
        """, (legacy,))
    conn.execute(
        "INSERT INTO sessoes_refresh(session_id, token_hash, created_at, expires_at) "
        "VALUES (1, ?, '2026-01-01', '2099-01-01')",
        (hashlib.sha256(legacy.encode()).hexdigest(),),
    )
    conn.commit()
    _migration_013_retire_plaintext_session_tokens(conn)
    row = conn.execute("SELECT session_token, revoked_at FROM sessoes_ativas").fetchone()
    assert str(row[1]) != ""
    assert row[0] == hashlib.sha256(legacy.encode()).hexdigest()
    refresh = conn.execute("SELECT revoked_at FROM sessoes_refresh WHERE session_id=1").fetchone()
    assert str(refresh[0]) != ""
    conn.close()


def test_migracao_013_formato_desconhecido_erro(tmp_path):
    from nucleo.migrations import _migration_013_retire_plaintext_session_tokens

    conn = _conn(tmp_path, "mig13d.db")
    _schema_sessoes(conn)
    conn.execute("INSERT INTO usuarios(username) VALUES ('ana')")
    conn.execute("""
        INSERT INTO sessoes_ativas(session_token, username, funcionario_id, created_at, last_seen_at, channel, authz_version)
        VALUES ('formato-desconhecido$$', 'ana', 1, '2026-01-01', '2026-01-01', 'web', 1)
        """)
    conn.commit()
    try:
        _migration_013_retire_plaintext_session_tokens(conn)
        raise AssertionError()
    except RuntimeError as exc:
        assert "SEC-019" in str(exc)
    conn.close()


def test_migracao_013_colisao_tokens(tmp_path):
    from nucleo.migrations import _migration_013_retire_plaintext_session_tokens

    conn = _conn(tmp_path, "mig13e.db")
    _schema_sessoes(conn)
    legacy = secrets.token_urlsafe(32)
    digest = hashlib.sha256(legacy.encode()).hexdigest()
    conn.execute("INSERT INTO usuarios(username) VALUES ('ana')")
    conn.execute("""
        INSERT INTO sessoes_ativas(session_token, username, funcionario_id, created_at, last_seen_at, channel, authz_version)
        VALUES (?, 'ana', 1, '2026-01-01', '2026-01-01', 'web', 1)
        """, (digest,))
    conn.execute("""
        INSERT INTO sessoes_ativas(session_token, username, funcionario_id, created_at, last_seen_at, channel, authz_version)
        VALUES (?, 'ana', 1, '2026-01-01', '2026-01-01', 'web', 1)
        """, (legacy,))
    conn.commit()
    try:
        _migration_013_retire_plaintext_session_tokens(conn)
        raise AssertionError()
    except RuntimeError as exc:
        assert "colisão" in str(exc) or "colisao" in str(exc).lower()
    conn.close()


def test_migracao_013_tokens_legacy_ja_revogados(tmp_path):
    from nucleo.migrations import _migration_013_retire_plaintext_session_tokens

    conn = _conn(tmp_path, "mig13f.db")
    _schema_sessoes(conn)
    legacy = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO usuarios(username) VALUES ('ana')")
    conn.execute("""
        INSERT INTO sessoes_ativas(session_token, username, funcionario_id, created_at, last_seen_at, channel, authz_version, revoked_at, revoke_reason)
        VALUES (?, 'ana', 1, '2026-01-01', '2026-01-01', 'web', 1, '2026-06-01', 'logout')
        """, (legacy,))
    conn.commit()
    _migration_013_retire_plaintext_session_tokens(conn)
    row = conn.execute("SELECT session_token, revoked_at FROM sessoes_ativas").fetchone()
    assert row[0] == hashlib.sha256(legacy.encode()).hexdigest()
    assert row[1] == "2026-06-01"
    conn.close()


# ============================================================================
# D) _retry_locked — esgotamento das tentativas
# ============================================================================

def test_retry_locked_esgota_tentativas_e_levanta():
    import sqlite3

    from nucleo.migrations import _retry_locked

    attempts = {"n": 0}

    def _operacao():
        attempts["n"] += 1
        raise sqlite3.OperationalError("database is locked")

    try:
        _retry_locked(_operacao, version=99, attempts=3, delay_seconds=0.01)
        raise AssertionError()
    except sqlite3.OperationalError:
        assert attempts["n"] == 3


def test_retry_locked_erro_nao_lock_levanta_imediato():
    import sqlite3

    from nucleo.migrations import _retry_locked

    attempts = {"n": 0}

    def _operacao():
        attempts["n"] += 1
        raise sqlite3.OperationalError("no such table: inexistente")

    try:
        _retry_locked(_operacao, version=99, attempts=3, delay_seconds=0.01)
        raise AssertionError()
    except sqlite3.OperationalError:
        assert attempts["n"] == 1


def test_retry_locked_sucesso():
    from nucleo.migrations import _retry_locked

    attempts = {"n": 0}

    def _operacao():
        attempts["n"] += 1

    _retry_locked(_operacao, version=99, attempts=3, delay_seconds=0.01)
    assert attempts["n"] == 1


# ============================================================================
# E) Helpers de digest
# ============================================================================

def test_is_session_token_digest():
    from nucleo.migrations import _is_session_token_digest

    assert _is_session_token_digest("a" * 64) is True
    assert _is_session_token_digest("A" * 64) is False
    assert _is_session_token_digest("x" * 63) is False


def test_is_legacy_session_token():
    from nucleo.migrations import _is_legacy_session_token

    assert _is_legacy_session_token(secrets.token_urlsafe(32)) is True
    assert _is_legacy_session_token("a" * 64) is False
    assert _is_legacy_session_token("") is False
    assert _is_legacy_session_token("x" * 43) is True
    assert _is_legacy_session_token("x" * 44) is False
