"""Contratos das unidades 1/2/4/5/6/8 da auditoria de 2026-11-26.

Somente dados sintéticos. Nenhum segredo real, dado operacional ou regra de
ponto é alterado.
"""

from __future__ import annotations

import sqlite3

import pytest

import nucleo.api_retirement as retirement
from nucleo import database as db
from nucleo import field_crypto
from nucleo.access_scope import employee_scope_clause
from nucleo.structured_logger import _redact_log_value, redact_log_details

# ---------------------------- Unidade 1: chave de auditoria ----------------------------

def test_audit_key_minimo_32(monkeypatch, tmp_path):
    import modelos.auditoria_model as am

    db.set_db_path_for_testing(str(tmp_path / "auditoria.db"))
    db.init_db()
    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", " ")
    assert am.audit_key_configured() is False
    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "x" * 31)
    assert am.audit_key_configured() is False
    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "x" * 32)
    assert am.audit_key_configured() is True

    monkeypatch.delenv("FOLHA_PONTO_AUDIT_KEY", raising=False)
    sem_chave = am.verify_audit_chain()
    assert sem_chave["ok"] is False and sem_chave["error"] == "audit_key_missing"
    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "z" * 31)
    curta = am.verify_audit_chain()
    assert curta["error"] == "audit_key_too_short"


# ---------------------------- Unidade 2: PRAGMAs ----------------------------

def test_security_pragmas_em_conexao_sintetica():
    conn = sqlite3.connect(":memory:")
    try:
        db._apply_security_pragmas(conn)
        state = db.get_security_pragmas(conn)
        assert state["secure_delete"] == 1
        assert state["trusted_schema"] == 0
        # 'defensive' exige SQLite >= 3.31; builds antigas devolvem None.
        assert state["defensive"] in (1, None)
        conn.execute("PRAGMA secure_delete = OFF")
        assert db.get_security_pragmas(conn)["secure_delete"] == 0
        db._apply_security_pragmas(conn, reaffirm=True)
        assert db.get_security_pragmas(conn)["secure_delete"] == 1
    finally:
        conn.close()


# ---------------------------- Unidade 4: índice de ponto ----------------------------

def test_migracao_23_e_indices_de_periodo(tmp_path):
    db.set_db_path_for_testing(str(tmp_path / "ponto.db"))
    db.init_db()
    with db.get_conn() as conn:
        versoes = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
        assert 23 in versoes
        indices = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
        )}
    assert "idx_ponto_func_mes_ano" in indices
    assert "idx_ponto_func_data" in indices


# ---------------------------- Unidade 5: api_retirement ----------------------------

def test_allowlist_publica_e_metricas_nunca_publicas(monkeypatch):
    probes = retirement.public_probe_paths()
    assert probes == retirement._PUBLIC
    assert "/api/health" not in probes
    for path in ("/metrics", "/api/system/metrics", "/api/v1/system/metrics"):
        assert path in retirement._NEVER_PUBLIC
        assert retirement.is_public_runtime_path(path) is False
    for path in sorted(probes):
        assert retirement.is_public_runtime_path(path) is True
        assert retirement.is_retired_api_path(path) is False
    monkeypatch.setattr(retirement, "_PUBLIC", retirement._PUBLIC | {"/metrics"})
    assert retirement.is_public_runtime_path("/metrics") is False


# ---------------------------- Unidade 6: chaves de campos ----------------------------

def test_field_key_sem_fallback_e_valida_placeholder(monkeypatch, tmp_path):
    cfg = tmp_path / "sem-config.ini"
    monkeypatch.setattr(field_crypto, "_CONFIG_PATH", str(cfg))
    for name in ("FOLHA_PONTO_FIELD_KEY", "FOLHA_PONTO_BACKUP_KEY", "FOLHA_PONTO_SECRET", "FOLHA_PONTO_HMAC_KEY"):
        monkeypatch.delenv(name, raising=False)
    for valor in ("changeme", "<gere-uma-chave>", "curta"):
        monkeypatch.setenv("FOLHA_PONTO_BACKUP_KEY", "b" * 40)
        monkeypatch.setenv("FOLHA_PONTO_SECRET", "s" * 40)
        monkeypatch.setenv("FOLHA_PONTO_FIELD_KEY", valor)
        with pytest.raises(RuntimeError):
            field_crypto._load_key_material()
    monkeypatch.setenv("FOLHA_PONTO_FIELD_KEY", "k" * 40)
    monkeypatch.setattr(field_crypto, "_key_bytes_cache", None)
    monkeypatch.setattr(field_crypto, "_fernet_instance", None)
    monkeypatch.setattr(field_crypto, "_hmac_key_cache", None)
    # Also clear the HMAC key material cache if exists
    if hasattr(field_crypto, "_dedicated_hmac_material_cache"):
        monkeypatch.setattr(field_crypto, "_dedicated_hmac_material_cache", None)
    assert field_crypto._key_bytes() == field_crypto._hmac_key_bytes()


# ---------------------------- Unidade 8: escopo e redação ----------------------------

def _scope_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE funcionarios (id INTEGER PRIMARY KEY, departamento TEXT)")
    conn.execute(
        "CREATE TABLE usuarios (username TEXT PRIMARY KEY, role TEXT, "
        "funcionario_id INTEGER, profile_key TEXT NOT NULL DEFAULT '')"
    )
    conn.execute(
        "CREATE TABLE usuario_escopos (username TEXT, escopo_tipo TEXT, "
        "escopo_valor TEXT, criado_por TEXT, criado_em TEXT)"
    )
    return conn


@pytest.mark.parametrize("bad", ["", "id; DROP TABLE x", "f..id", "a.b.c", "1", "id OR 1=1"])
def test_coluna_escopo_invalida_falha_fechada(bad):
    conn = _scope_conn()
    db.set_current_session("u", "user", 1)
    try:
        with pytest.raises(ValueError):
            employee_scope_clause(conn, bad, force_all=True)
    finally:
        db.set_current_session(None, None, None)
        conn.close()


def test_colunas_validas_de_escopo_continuam_funcionando():
    conn = _scope_conn()
    db.set_current_session("u", "user", 1)
    try:
        for col in ("id", "f.id", "v.funcionario_id", "c.funcionario_id"):
            clause, params = employee_scope_clause(conn, col)
            assert clause == f" AND {col}=?" and params == [1]
    finally:
        db.set_current_session(None, None, None)
        conn.close()


def test_verify_audit_chain_incremental_e_full(tmp_path, monkeypatch):
    import modelos.auditoria_model as am

    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "chave-de-auditoria-32-chars-minimos-ok")
    db.set_db_path_for_testing(str(tmp_path / "cadeia.db"))
    db.init_db()
    am.invalidate_audit_chain_cache()
    for indice in range(25):
        assert am.log_acao("admin", "CONFIG", "config", indice, {"i": indice}) is True

    primeiro = am.verify_audit_chain(limit=10)
    assert (primeiro["checked_now"], primeiro["complete"]) == (10, False)
    segundo = am.verify_audit_chain(limit=10)
    terceiro = am.verify_audit_chain(limit=10)
    assert (segundo["checked"], terceiro["checked"]) == (20, 25)
    assert terceiro["complete"] is True

    # Adulteracao no prefixo so e vista no full scan (risco documentado).
    with db.get_conn() as conn:
        conn.execute("UPDATE auditoria_log SET hash_registro='bad' WHERE id=2")
        conn.commit()
    am.invalidate_audit_chain_cache()
    assert am.verify_audit_chain()["ok"] is False


def test_redacao_pii_mantem_dados_de_auditoria():
    original = {
        "username": "admin",
        "funcionario_id": 7,
        "detalhes": "x",
        "event_type": "UPDATE",
        "resource": "ponto",
        "action": "registrar_ponto",
        "status": "success",
        "timestamp": "2026-11-26T00:00:00",
    }
    saida = redact_log_details(original)
    assert "username" not in saida and "funcionario_id" not in saida
    assert saida["event_type"] == "UPDATE"
    assert saida["action"] == "registrar_ponto"
    assert original["username"] == "admin"
    assert _redact_log_value("username=admin") == "username=[REDACTED]"
    assert _redact_log_value("Bearer abc.def") == "Bearer [REDACTED]"
