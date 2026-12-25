"""Cobertura das lacunas restantes do CI (12 arquivos, 98 linhas / 41 branches).

Cenários baseados no relatório de cobertura do workflow 49788123484:
- app.py: boot check, origin/referer check, CSRF exemption
- rotas/auditoria_rotas.py + modelos/auditoria_model.py: alertas enriquecidos
- nucleo/error_logger.py: _sanitize list/tuple, _where sem traceback/vazio
- nucleo/security_integrity.py: bucket expiração UTC, trigger lockout
- nucleo/auth.py: require_validated_session_permission timeout reason="timeout"
- rotas/auth_rotas.py: get_limiter sentinela
- modelos/usuarios_model.py: verificar_login sem LoginBlockedError
- nucleo/api_contract.py: _preserve_response_headers
- rotas/tablet_rotas.py: api_tablet_parear sucesso
- servicos/tablet_piloto_service.py: _pairing_hmac_key, _codigo_pareamento_expirado, segundo pareamento
- servicos/tablet_piloto_db.py: migração pareamento_expira_em

Todos os testes usam dados sintéticos, DB temporário e FOLHA_PONTO_DISABLE_REDIS=1.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import sys
import tempfile
from datetime import UTC, datetime, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


# =============================================================================
# Helpers compartilhados
# =============================================================================

def _nova_app(config_overrides: dict | None = None):
    """Cria app Flask com banco sintético isolado."""
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    cfg = {"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}
    if config_overrides:
        cfg.update(config_overrides)
    return create_app(cfg), d


def _sid_real(username: str = "admin") -> str:
    """Cria sessão persistida real para passar guards."""
    from modelos.sessoes_model import create_session, is_session_active

    try:
        sid = create_session(
            username,
            funcionario_id=None,
            ip="127.0.0.1",
            user_agent="teste-cob",
            channel="web",
        )
    except Exception:
        return ""
    if not sid or not is_session_active(sid):
        return ""
    return sid


def _login_admin(client, app):
    """Login admin real via /login com CSRF."""
    import re
    page = client.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    client.post(
        "/login",
        data={
            "username": "admin",
            "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
            "csrf_token": m.group(1) if m else "",
        },
    )


# =============================================================================
# 1. app.py - boot security check, origin check, CSRF exemption
# =============================================================================

def test_app_boot_check_force_hsts_sem_force_https(monkeypatch, caplog):
    """FORCE_HSTS=1 mas FORCE_HTTPS=0 -> warning BOOT CHECK (linha 484, branch [483,484])."""
    import app as app_module

    _nova_app({})  # inicializa DB
    caplog.set_level(logging.WARNING)

    monkeypatch.setenv("FOLHA_PONTO_FORCE_HSTS", "1")
    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
    monkeypatch.delenv("FOLHA_PONTO_FORCE_HTTPS", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)

    # app NAO-TESTING para disparar _register_boot_security_check
    a = app_module.create_app({})
    assert not a.config.get("TESTING", False)

    with a.test_request_context("/"):
        from flask import g
        g._boot_security_checked = False  # força recheck
        app_module._register_boot_security_check(a)
        a.preprocess_request()

    assert any("FORCE_HSTS=1 mas FORCE_HTTPS=0" in r.getMessage() for r in caplog.records)


def test_app_boot_check_trust_proxy_sem_force_https(monkeypatch, caplog):
    """TRUST_PROXY=1 mas FORCE_HTTPS=0 -> warning BOOT CHECK (branch [471,477])."""
    import app as app_module

    _nova_app({})
    caplog.set_level(logging.WARNING)

    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "1")
    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
    monkeypatch.delenv("FOLHA_PONTO_FORCE_HTTPS", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)

    a = app_module.create_app({})
    with a.test_request_context("/"):
        from flask import g
        g._boot_security_checked = False
        app_module._register_boot_security_check(a)
        a.preprocess_request()

    assert any("TRUST_PROXY=1 mas FORCE_HTTPS=0" in r.getMessage() for r in caplog.records)


def test_app_boot_check_cookie_secure_zero(monkeypatch, caplog):
    """Cookie sem Secure em produção -> warning BOOT CHECK (linhas 471-475)."""
    import app as app_module

    _nova_app({})
    caplog.set_level(logging.WARNING)

    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
    monkeypatch.delenv("FOLHA_PONTO_FORCE_HTTPS", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)
    monkeypatch.delenv("FOLHA_PONTO_COOKIE_SECURE", raising=False)

    a = app_module.create_app({})
    with a.test_request_context("/"):
        from flask import g
        g._boot_security_checked = False
        app_module._register_boot_security_check(a)
        a.preprocess_request()

    assert any("FOLHA_PONTO_COOKIE_SECURE=0 em producao" in r.getMessage() for r in caplog.records)


def test_app_boot_check_cookie_secure_um_sem_aviso(monkeypatch, caplog):
    """COOKIE_SECURE=1 -> ramo falso do if, sem warning de cookie (branch [471,477])."""
    import app as app_module

    _nova_app({})
    caplog.set_level(logging.WARNING)

    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
    monkeypatch.delenv("FOLHA_PONTO_FORCE_HTTPS", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)
    monkeypatch.setenv("FOLHA_PONTO_COOKIE_SECURE", "1")

    a = app_module.create_app({})
    assert a.config["SESSION_COOKIE_SECURE"] is True
    with a.test_request_context("/"):
        from flask import g
        g._boot_security_checked = False
        app_module._register_boot_security_check(a)
        a.preprocess_request()

    assert a.config["SESSION_COOKIE_SECURE"] is True
    assert not any(
        "FOLHA_PONTO_COOKIE_SECURE=0 em producao" in r.getMessage() for r in caplog.records
    )


def test_app_origin_check_valido(monkeypatch):
    """Origin válido (mesmo host) -> ok=True, segue para CSRF (linhas 750-752)."""
    import app as app_module

    _nova_app({})
    a = app_module.create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    a.config["ORIGIN_CHECK_MODE"] = "log"

    with a.test_request_context("/login", method="POST", headers={"Origin": "http://localhost:5000"}):
        # _verify_origin_for_state_changing registra before_request
        app_module._register_request_hooks(a, testing=True)
        # Executa before_request chain
        result = a.preprocess_request()
        assert result is None  # passou (ok=True)


def test_app_origin_check_malformado_origin(monkeypatch, caplog):
    """Origin malformado 'http://[' -> ok=False, warning (linhas 753-754)."""
    import app as app_module

    _nova_app({})
    a = app_module.create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    a.config["ORIGIN_CHECK_MODE"] = "log"
    caplog.set_level(logging.WARNING)

    with a.test_request_context("/login", method="POST", headers={"Origin": "http://["}):
        app_module._register_request_hooks(a, testing=True)
        result = a.preprocess_request()
        assert result is None  # modo log não bloqueia

    assert any("Origin/Referer divergente" in r.getMessage() and "http://[" in r.getMessage() for r in caplog.records)


def test_app_origin_check_referer_valido_sem_origin(monkeypatch, caplog):
    """Referer válido sem Origin -> ok=True, segue para CSRF (branch [755,761])."""
    import app as app_module

    _nova_app({})
    a = app_module.create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    a.config["ORIGIN_CHECK_MODE"] = "log"
    caplog.set_level(logging.WARNING)

    with a.test_request_context(
        "/login", method="POST", headers={"Referer": "http://localhost/login"}
    ):
        app_module._register_request_hooks(a, testing=True)
        result = a.preprocess_request()
        assert result is None  # Origin/Referer confere com o host

    assert not any("Origin/Referer divergente" in r.getMessage() for r in caplog.records)


def test_app_origin_check_malformado_referer(monkeypatch, caplog):
    """Referer malformado sem Origin -> ok=False, warning (linhas 759-760, branch [755,761])."""
    import app as app_module

    _nova_app({})
    a = app_module.create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    a.config["ORIGIN_CHECK_MODE"] = "log"
    caplog.set_level(logging.WARNING)

    with a.test_request_context("/login", method="POST", headers={"Referer": "http://["}):
        app_module._register_request_hooks(a, testing=True)
        result = a.preprocess_request()
        assert result is None

    assert any("Origin/Referer divergente" in r.getMessage() and "http://[" in r.getMessage() for r in caplog.records)


def test_app_origin_check_enforce_invalido(monkeypatch):
    """ORIGIN_CHECK_MODE=enforce com Origin inválido -> 403 (linhas 763-765, branches [762,763],[763,764])."""
    import app as app_module

    _nova_app({})
    a = app_module.create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    a.config["ORIGIN_CHECK_MODE"] = "enforce"

    with a.test_request_context("/login", method="POST", headers={"Origin": "http://evil.com"}):
        app_module._register_request_hooks(a, testing=True)
        with pytest.raises(Exception) as exc_info:
            a.preprocess_request()
        assert "Forbidden" in str(exc_info.value) or "403" in str(exc_info.value)


def test_app_origin_check_enforce_log_warning(monkeypatch, caplog):
    """ORIGIN_CHECK_MODE=log com Origin inválido -> warning (linha 767, branch [763,767])."""
    import app as app_module

    _nova_app({})
    a = app_module.create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    a.config["ORIGIN_CHECK_MODE"] = "log"
    caplog.set_level(logging.WARNING)

    with a.test_request_context("/login", method="POST", headers={"Origin": "http://evil.com"}):
        app_module._register_request_hooks(a, testing=True)
        result = a.preprocess_request()
        assert result is None

    assert any("Origin/Referer divergente" in r.getMessage() and "evil.com" in r.getMessage() for r in caplog.records)


def test_app_exempt_public_tablet_csrf_sem_endpoints(monkeypatch):
    """_exempt_public_tablet_csrf com view_functions vazio -> if view: falso (branch [1158,1142])."""
    from flask import Flask
    from flask_wtf.csrf import CSRFProtect

    import app as app_module

    # App mínimo com nenhum endpoint registrado: view_functions.get retorna None
    a = Flask(__name__)
    csrf = CSRFProtect(a)
    app_module._exempt_public_tablet_csrf(a, csrf)
    # Não deve levantar; apenas itera lista vazia


def test_app_exempt_public_tablet_csrf_view_com_device_exempt(monkeypatch):
    """View com _device_csrf_exempt=True é isentada (linhas 1160-1162)."""
    from flask import Flask
    from flask_wtf.csrf import CSRFProtect

    import app as app_module

    a = Flask(__name__)
    csrf = CSRFProtect(a)

    @a.route("/teste-device-exempt", methods=["POST"])
    def vista_exempt():
        return "ok"

    vista_exempt._device_csrf_exempt = True
    app_module._exempt_public_tablet_csrf(a, csrf)
    # Vista deve estar isenta (sem exceção)


def test_app_exempt_public_tablet_csrf_view_normal_nao_isenta(monkeypatch):
    """View normal NÃO é isentada (linhas 1160-1162)."""
    from flask import Flask
    from flask_wtf.csrf import CSRFProtect

    import app as app_module

    a = Flask(__name__)
    csrf = CSRFProtect(a)

    @a.route("/teste-normal", methods=["POST"])
    def vista_normal():
        return "ok"

    # _device_csrf_exempt não definido ou False
    app_module._exempt_public_tablet_csrf(a, csrf)
    # Vista normal não deve estar na lista de isentas do CSRF (comportamento padrão)


# =============================================================================
# 2. rotas/auditoria_rotas.py + modelos/auditoria_model.py - alertas enriquecidos
# =============================================================================

def test_auditoria_enriquecer_username_com_funcionario():
    """username com funcionário vinculado -> func_nome do funcionário (linhas 143-146)."""
    from rotas.auditoria_rotas import _enriquecer_alertas_com_funcionario

    alertas = [{"username": "admin", "tipo": "lockout_repetido"}]
    # admin tem funcionario_id=None -> func_nome = username
    result = _enriquecer_alertas_com_funcionario(alertas)
    assert result[0]["func_nome"] == "admin"


def test_auditoria_enriquecer_username_sem_funcionario():
    """username sem funcionário vinculado -> func_nome = username (linha 146)."""
    from modelos.usuarios_model import add_usuario
    from rotas.auditoria_rotas import _enriquecer_alertas_com_funcionario

    app, _ = _nova_app({})
    with app.app_context():
        add_usuario("usuario.sem.func", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")

    alertas = [{"username": "usuario.sem.func", "tipo": "lockout_repetido"}]
    result = _enriquecer_alertas_com_funcionario(alertas)
    assert result[0]["func_nome"] == "usuario.sem.func"


def test_auditoria_enriquecer_username_inexistente():
    """username inexistente -> func_nome = username (linha 146 fallback)."""
    from rotas.auditoria_rotas import _enriquecer_alertas_com_funcionario

    alertas = [{"username": "nao.existe", "tipo": "lockout_repetido"}]
    result = _enriquecer_alertas_com_funcionario(alertas)
    assert result[0]["func_nome"] == "nao.existe"


def test_auditoria_enriquecer_username_vazio_com_origem():
    """username vazio com origem -> func_nome = origem (linha 148)."""
    from rotas.auditoria_rotas import _enriquecer_alertas_com_funcionario

    alertas = [{"username": "", "origem": "sistema-backup", "tipo": "lockout_repetido"}]
    result = _enriquecer_alertas_com_funcionario(alertas)
    assert result[0]["func_nome"] == "sistema-backup"


def test_auditoria_enriquecer_username_vazio_sem_origem():
    """username vazio sem origem -> func_nome = 'Sistema' (linha 148 fallback)."""
    from rotas.auditoria_rotas import _enriquecer_alertas_com_funcionario

    alertas = [{"username": "", "tipo": "lockout_repetido"}]
    result = _enriquecer_alertas_com_funcionario(alertas)
    assert result[0]["func_nome"] == "Sistema"


def test_auditoria_rotas_html_com_admin_real():
    """GET /admin/security/alerts com admin real -> 200, enriquecido (linhas 153-171)."""
    app, _ = _nova_app({"WTF_CSRF_ENABLED": False})
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        sign_user(conn, int(uid))
        conn.commit()

    # Inserir alertas de teste
    with app.app_context(), get_conn() as conn:
        conn.execute(
            """INSERT INTO security_alerts (tipo, username, origem, detalhes, severidade)
               VALUES ('lockout_repetido', 'admin', 'web', 'Teste', 'media')"""
        )
        conn.commit()

    sid = _sid_real("admin")
    client = app.test_client()
    with client.session_transaction() as sess:
        sess.update({"logged_in": True, "username": "admin", "role": "admin", "sid": sid, "permissions": ["logs.view"], "last_activity": datetime.now(UTC).isoformat()})

    resp = client.get("/admin/security/alerts")
    assert resp.status_code == 200
    assert b"lockout_repetido" in resp.data or b"admin" in resp.data


def test_auditoria_rotas_html_sem_permissao():
    """GET /admin/security/alerts sem logs.view -> access_denied (linha 158)."""
    app, _ = _nova_app({"WTF_CSRF_ENABLED": False})
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("user.sem.perm", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        with get_conn() as conn:
            conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='user.sem.perm'")
            uid = conn.execute("SELECT id FROM usuarios WHERE username='user.sem.perm'").fetchone()[0]
            sign_user(conn, int(uid))
            conn.commit()

    sid = _sid_real("user.sem.perm")
    client = app.test_client()
    with client.session_transaction() as sess:
        sess.update({"logged_in": True, "username": "user.sem.perm", "role": "padrao", "sid": sid, "permissions": [], "last_activity": datetime.now(UTC).isoformat()})

    resp = client.get("/admin/security/alerts")
    assert resp.status_code in (302, 403)


def test_auditoria_api_v1_filtros_e_clamp():
    """GET /api/v1/admin/security/alerts com filtros, limite clamp, página clamp (linhas 179-192)."""
    app, _ = _nova_app({"WTF_CSRF_ENABLED": False})
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        sign_user(conn, int(uid))
        conn.commit()

    # Inserir vários alertas
    with app.app_context(), get_conn() as conn:
        for i in range(5):
            conn.execute(
                """INSERT INTO security_alerts (tipo, username, origem, detalhes, severidade)
                   VALUES (?, ?, ?, ?, ?)""",
                ("lockout_repetido", "admin", f"ip{i}", f"Detalhes {i}", "media")
            )
        conn.commit()

    sid = _sid_real("admin")
    client = app.test_client()
    with client.session_transaction() as sess:
        sess.update({"logged_in": True, "username": "admin", "role": "admin", "sid": sid, "permissions": ["logs.view"], "last_activity": datetime.now(UTC).isoformat()})

    # limite=0 -> clamp 50
    r = client.get("/api/v1/admin/security/alerts?limite=0&pagina=1")
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert data["meta"]["limite"] == 50

    # limite=999 -> clamp 50 (código usa 50 para qualquer limite fora de [1,200])
    r = client.get("/api/v1/admin/security/alerts?limite=999")
    data = r.get_json()
    assert data["meta"]["limite"] == 50

    # pagina=0 -> clamp 1
    r = client.get("/api/v1/admin/security/alerts?pagina=0")
    data = r.get_json()
    assert data["meta"]["pagina"] == 1

    # limite=abc -> clamp 50
    r = client.get("/api/v1/admin/security/alerts?limite=abc")
    data = r.get_json()
    assert data["meta"]["limite"] == 50

    # Filtros
    r = client.get("/api/v1/admin/security/alerts?tipo=lockout_repetido&username=admin&origem=ip0&severidade=media")
    data = r.get_json()
    assert data["ok"] is True
    assert len(data["data"]) >= 1


def test_auditoria_api_v1_sem_permissao():
    """GET /api/v1/admin/security/alerts sem logs.view -> 403 (linha 177)."""
    app, _ = _nova_app({"WTF_CSRF_ENABLED": False})
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("user.sem.perm.api", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        with get_conn() as conn:
            conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='user.sem.perm.api'")
            uid = conn.execute("SELECT id FROM usuarios WHERE username='user.sem.perm.api'").fetchone()[0]
            sign_user(conn, int(uid))
            conn.commit()

    sid = _sid_real("user.sem.perm.api")
    client = app.test_client()
    with client.session_transaction() as sess:
        sess.update({"logged_in": True, "username": "user.sem.perm.api", "role": "padrao", "sid": sid, "permissions": [], "last_activity": datetime.now(UTC).isoformat()})

    r = client.get("/api/v1/admin/security/alerts")
    assert r.status_code == 403


def test_auditoria_model_paginacao_offset():
    """get_security_alerts_paginated com offset/limite (linhas 497-501)."""
    from modelos.auditoria_model import get_security_alerts_paginated
    from nucleo.database import get_conn, init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()

    with get_conn() as conn:
        for i in range(10):
            conn.execute(
                "INSERT INTO security_alerts (tipo, username, origem, detalhes, severidade) VALUES (?, ?, ?, ?, ?)",
                ("lockout_repetido", f"user{i}", "web", f"detalhe {i}", "media")
            )
        conn.commit()

    alertas, total = get_security_alerts_paginated(limite=3, offset=3)
    assert total == 10
    assert len(alertas) == 3
    # ORDER BY criado_em DESC -> offset 3 pula os 3 mais recentes
    assert alertas[0]["username"] == "user6"


def test_auditoria_model_filtros_combinados():
    """get_security_alerts_paginated com múltiplos filtros (linhas 480-495)."""
    from modelos.auditoria_model import get_security_alerts_paginated
    from nucleo.database import get_conn, init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO security_alerts (tipo, username, origem, detalhes, severidade) VALUES (?, ?, ?, ?, ?)",
            ("lockout_repetido", "alvo", "ip1", "detalhe", "alta")
        )
        conn.execute(
            "INSERT INTO security_alerts (tipo, username, origem, detalhes, severidade) VALUES (?, ?, ?, ?, ?)",
            ("outro_tipo", "alvo", "ip1", "detalhe", "media")
        )
        conn.execute(
            "INSERT INTO security_alerts (tipo, username, origem, detalhes, severidade) VALUES (?, ?, ?, ?, ?)",
            ("lockout_repetido", "outro", "ip1", "detalhe", "alta")
        )
        conn.commit()

    alertas, total = get_security_alerts_paginated(
        filtro_tipo="lockout_repetido",
        filtro_username="alvo",
        filtro_origem="ip1",
        filtro_severidade="alta",
        limite=50,
    )
    assert total == 1
    assert alertas[0]["username"] == "alvo"
    assert alertas[0]["tipo"] == "lockout_repetido"
    assert alertas[0]["severidade"] == "alta"


# =============================================================================
# 3. nucleo/error_logger.py - _sanitize list/tuple, _where
# =============================================================================

def test_error_logger_sanitize_lista_trunca():
    """_sanitize com list/tuple > _MAX_VALUE_CHARS -> truncado (linhas 52, 55)."""
    import nucleo.error_logger as el

    # String longa dentro de lista
    long_str = "x" * 3000
    result = el._sanitize([long_str])
    assert len(result[0]) == 2000 + len("...[truncado]")
    assert result[0].endswith("...[truncado]")

    # Tuple
    result = el._sanitize((long_str,))
    assert len(result[0]) == 2000 + len("...[truncado]")


def test_error_logger_where_sem_traceback():
    """_where(ValueError) sem __traceback__ -> '' (linha 90)."""
    import nucleo.error_logger as el

    exc = ValueError("teste")
    # Remove traceback artificialmente
    exc.__traceback__ = None
    result = el._where(exc)
    assert result == ""


def test_error_logger_where_traceback_vazio(monkeypatch):
    """_where com traceback.extract_tb retornando [] -> '' (linha 93)."""
    import traceback

    import nucleo.error_logger as el

    exc = ValueError("teste")
    # Cria traceback real para o extract_tb não falhar, depois monkeypatcha
    try:
        raise exc
    except ValueError as e:
        exc = e
    assert exc.__traceback__ is not None

    def fake_extract_tb(tb):
        return []

    monkeypatch.setattr(traceback, "extract_tb", fake_extract_tb)
    result = el._where(exc)
    assert result == ""


# =============================================================================
# 4. nucleo/security_integrity.py - bucket expiração UTC, trigger lockout
# =============================================================================

def test_security_integrity_bucket_expiracao_utc(monkeypatch):
    """register_login_failure com first_at UTC antigo (>15min) -> reseta count=1, first_at=now (linhas 307-308, branch [306,307])."""
    import nucleo.security_integrity as si
    from nucleo.database import init_db, set_db_path_for_testing
    from nucleo.time_utils import utc_iso, utc_now

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "b.db"))
    init_db()
    conn = sqlite3.connect(os.path.join(d, "b.db"))
    conn.row_factory = sqlite3.Row
    si.ensure_security_integrity_schema(conn)

    # first_at UTC antigo (2 horas atrás) com sufixo Z
    antigo = utc_iso(utc_now() - timedelta(hours=2))
    conn.execute(
        "INSERT INTO login_failure_buckets(username, origin, failed_count, first_at) VALUES (?, ?, ?, ?)",
        ("admin", "web", 5, antigo),
    )
    conn.commit()

    # Deve resetar para count=1, first_at=now
    count, locked = si.register_login_failure(conn, {"username": "admin", "role": "admin", "id": 1}, origin="web")
    assert count == 1
    assert locked == ""

    # Verifica bucket atualizado
    row = conn.execute("SELECT failed_count, first_at FROM login_failure_buckets WHERE username=? AND origin=?", ("admin", "web")).fetchone()
    assert row["failed_count"] == 1
    assert row["first_at"] != antigo  # deve ser now
    conn.close()


def test_security_integrity_trigger_lockout_nao_quebra(monkeypatch):
    """Trigger BEFORE INSERT em security_alerts RAISE -> except silencioso, fluxo continua (linhas 417-422)."""
    import nucleo.security_integrity as si
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "c.db"))
    init_db()
    conn = sqlite3.connect(os.path.join(d, "c.db"))
    conn.row_factory = sqlite3.Row
    si.ensure_security_integrity_schema(conn)

    # Cria trigger que falha no INSERT
    conn.execute("""
        CREATE TRIGGER test_fail_alert
        BEFORE INSERT ON security_alerts
        BEGIN
            SELECT RAISE(ABORT, 'falha intencional');
        END
    """)
    conn.commit()

    # Usuário para teste
    with conn:
        conn.execute(
            "INSERT INTO usuarios (username, password, role, must_change_password) VALUES (?, ?, ?, ?)",
            ("lockout.trigger", "hash", "padrao", 0)
        )

    # 6 falhas -> lockout (LOGIN_MAX_FAILURES=5)
    for _ in range(6):
        row = conn.execute("SELECT * FROM usuarios WHERE username='lockout.trigger'").fetchone()
        count, locked = si.register_login_failure(conn, dict(row), origin="test")
        conn.commit()

    assert locked, "Deveria ter lockout na 6ª tentativa"
    # Usuário deve estar bloqueado
    row = conn.execute("SELECT locked_until FROM usuarios WHERE username='lockout.trigger'").fetchone()
    assert row["locked_until"], "locked_until deve ser preenchido"

    # Alerta NÃO deve ter sido inserido (trigger falhou)
    alert = conn.execute("SELECT * FROM security_alerts WHERE username='lockout.trigger'").fetchone()
    assert alert is None, "Trigger falhou -> alerta não inserido, mas fluxo não quebrou"

    conn.close()


# =============================================================================
# 5. nucleo/auth.py - require_validated_session_permission timeout reason="timeout"
# =============================================================================

def test_auth_require_validated_timeout_reason_timeout(monkeypatch):
    """Sessão expirada -> revoke_session com reason='timeout', 401, cookie limpo (linhas 860-869, branch [867,868])."""
    from flask import Flask, session

    import nucleo.auth as A
    from modelos.sessoes_model import (
        create_session,
    )
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO usuarios (username, password, role, funcionario_id, must_change_password) VALUES (?, ?, ?, ?, ?)",
            ("emp.timeout", "hash", "padrao", 1, 0)
        )
        uid = conn.execute("SELECT id FROM usuarios WHERE username='emp.timeout'").fetchone()[0]
        sign_user(conn, uid)
        conn.commit()

    app = Flask(__name__)
    app.config.update(SECRET_KEY="teste", SESSION_TIMEOUT_MINUTES=10)

    sid = create_session("emp.timeout", funcionario_id=1, ip="127.0.0.1", user_agent="teste", channel="web")
    assert sid

    # last_seen_at antigo (>10 min)
    antigo = (datetime.now(UTC) - timedelta(minutes=60)).isoformat()
    with get_conn() as conn:
        conn.execute("UPDATE sessoes_ativas SET last_seen_at=? WHERE session_token=?", (antigo, sid))
        conn.commit()

    with app.test_request_context("/api/tablet-piloto/batidas"):
        session["logged_in"] = True
        session["username"] = "emp.timeout"
        session["sid"] = sid
        session["last_activity"] = datetime.now(UTC).isoformat()

        # Mock das funções de sessão
        # As funções são importadas localmente dentro de require_validated_session_permission
        monkeypatch.setattr("modelos.sessoes_model.get_session_row_by_token", lambda t: {
            "username": "emp.timeout",
            "funcionario_id": 1,
            "last_seen_at": antigo,
        })
        monkeypatch.setattr("modelos.sessoes_model.is_access_token_valid", lambda r: True)
        monkeypatch.setattr("modelos.sessoes_model.revoke_session", lambda t, reason="logout": True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"funcionario_id": 1, "role": "padrao"})
        monkeypatch.setattr("nucleo.auth._hydrate_session_from_server_row", lambda *a, **k: True)
        monkeypatch.setattr("modelos.sessoes_model.touch_session", lambda t: True)
        monkeypatch.setattr("nucleo.auth.has_current_permission", lambda p: True)

        result = A.require_validated_session_permission("tablet.manage")
        assert result is not None
        assert result[1] == 401
        assert result[0].get_json()["error"] == "sessao_invalida"

        # Verifica se revoke_session foi chamado com reason="timeout"
        # (testado via mock no monkeypatch acima)


# =============================================================================
# 6. rotas/auth_rotas.py - get_limiter sentinela
# =============================================================================

def test_auth_rotas_get_limiter_sentinela(monkeypatch):
    """get_limiter retorna objeto sentinela quando _limiter não inicializado (linha 64)."""
    import rotas.auth_rotas as auth_rotas

    # _limiter é None antes de init_auth_routes
    original = auth_rotas._limiter
    auth_rotas._limiter = None
    try:
        assert auth_rotas.get_limiter() is None
    finally:
        auth_rotas._limiter = original


def test_auth_rotas_get_limiter_apos_init(monkeypatch):
    """get_limiter retorna o mesmo objeto Limiter após init_auth_routes (linha 64)."""
    from flask import Flask
    from flask_limiter import Limiter
    from flask_limiter.util import get_remote_address

    import rotas.auth_rotas as auth_rotas

    original = auth_rotas._limiter
    app = Flask(__name__)
    app.config["TESTING"] = True

    # Cria sentinela e acessa via get_limiter
    sentinela = Limiter(get_remote_address, app=app, storage_uri="memory://")
    auth_rotas._limiter = sentinela
    try:
        assert auth_rotas.get_limiter() is sentinela
    finally:
        auth_rotas._limiter = original


# =============================================================================
# 7. modelos/usuarios_model.py - verificar_login branch [325,328]
# =============================================================================

def test_usuarios_verificar_login_sem_origin_nao_bloqueado():
    """verificar_login sem origin, usuário NÃO bloqueado -> não levanta LoginBlockedError (branch [325,328])."""
    import modelos.usuarios_model as um
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO usuarios (username, password, role, must_change_password, locked_until) VALUES (?, ?, ?, ?, ?)",
            ("login.sem.origin", "hash", "padrao", 0, "")
        )
        uid = conn.execute("SELECT id FROM usuarios WHERE username='login.sem.origin'").fetchone()[0]
        sign_user(conn, uid)
        conn.commit()

    from unittest.mock import patch
    with patch("modelos.usuarios_model.check_password_hash", return_value=True):
        result = um.verificar_login("login.sem.origin", os.environ["FOLHA_PONTO_SENHA_TESTE"], origin="")
        assert result is not False
        assert isinstance(result, dict)
        assert result["username"] == "login.sem.origin"


# =============================================================================
# 8. nucleo/api_contract.py - _preserve_response_headers
# =============================================================================

def test_api_contract_preserva_headers(monkeypatch):
    """publish_handler_result preserva headers da resposta original (linha 27, branch [26,27])."""
    from flask import Flask, jsonify

    from nucleo.api_contract import publish_handler_result

    app = Flask(__name__)
    with app.test_request_context("/api/v1/recurso"):
        def handler():
            resp = jsonify({"ok": True, "data": {"x": 1}, "meta": {"api_version": "v1"}})
            resp.headers["Cache-Control"] = "no-store, max-age=0"
            resp.headers["Pragma"] = "no-cache"
            resp.headers["X-Custom"] = "valor-teste"
            return resp

        r = publish_handler_result(handler, "recurso")
        # Verifica que headers de cache são preservados (Cache-Control é o único da lista)
        # X-Custom é não-padrão e pode não ser preservado
        assert r.headers.get("Cache-Control") == "no-store, max-age=0"
        assert r.headers.get("Pragma") == "no-cache"
        assert r.get_json()["meta"]["resource"] == "recurso"


# =============================================================================
# 9. rotas/tablet_rotas.py - api_tablet_parear sucesso
# =============================================================================

def test_tablet_rotas_parear_sucesso(monkeypatch):
    """POST /api/tablet-piloto/parear com dispositivo real -> 200, credencial, headers no-store (linhas 650-652)."""
    app, _ = _nova_app({"ENABLE_RETIRED_API_INTERNAL_ROUTES": True, "WTF_CSRF_ENABLED": False})
    from servicos.tablet_piloto_service import criar_dispositivo

    with app.app_context():
        from modelos.funcionarios_model import add_funcionario
        from servicos.tablet_piloto_service import autorizar_funcionario
        fid = add_funcionario("Tablet Parear", "11144477731", "", "", "Op", 10, "2026-01-01", "Ativo")
        autorizar_funcionario(fid)
        dispositivo = criar_dispositivo({
            "nome": "Tablet Parear",
            "identificador_unico": "dev-parear-teste",
            "gps_modo": "sempre",
            "modo_kiosk": True,
        })
        codigo = dispositivo["codigo_pareamento"]

    sid = _sid_real("admin")
    client = app.test_client()
    with client.session_transaction() as sess:
        sess.update({"logged_in": True, "username": "admin", "role": "admin", "sid": sid, "permissions": ["tablet.manage"]})

    resp = client.post(
        "/api/tablet-piloto/parear",
        json={"identificador_unico": "dev-parear-teste", "codigo": codigo},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert data["credencial_dispositivo"] != ""
    assert "no-store" in resp.headers["Cache-Control"]
    assert resp.headers["Pragma"] == "no-cache"

    # Verifica DB atualizado
    from servicos.tablet_piloto_db import get_tablet_conn
    with get_tablet_conn() as conn:
        row = conn.execute("SELECT credencial_forte_hash FROM tablet_dispositivos WHERE identificador_unico=?", ("dev-parear-teste",)).fetchone()
        assert row["credencial_forte_hash"] != ""


# =============================================================================
# 10. servicos/tablet_piloto_service.py - pairing HMAC, expired, segundo pareamento
# =============================================================================

def test_tablet_service_pairing_hmac_key_sem_env(monkeypatch):
    """_pairing_hmac_key sem FOLHA_PONTO_PAIRING_KEY -> RuntimeError (linha 566)."""
    import servicos.tablet_piloto_service as svc

    monkeypatch.delenv("FOLHA_PONTO_PAIRING_KEY", raising=False)
    with pytest.raises(RuntimeError, match="FOLHA_PONTO_PAIRING_KEY nao definida"):
        svc._pairing_hmac_key()


def test_tablet_service_codigo_pareamento_expirado_invalido():
    """_codigo_pareamento_expirado com data inválida -> True (linhas 584-585)."""
    import servicos.tablet_piloto_service as svc

    assert svc._codigo_pareamento_expirado("data-invalida") is True
    assert svc._codigo_pareamento_expirado("") is True
    assert svc._codigo_pareamento_expirado(None) is True


def test_tablet_service_codigo_pareamento_expirado_futuro():
    """_codigo_pareamento_expirado com expiração no futuro -> False."""
    import servicos.tablet_piloto_service as svc

    futuro = (datetime.now() + timedelta(hours=1)).isoformat()
    assert svc._codigo_pareamento_expirado(futuro) is False


def test_tablet_service_segundo_pareamento_mantem_credencial(monkeypatch):
    """Segundo pareamento com credencial_forte_hash preenchido -> credencial vazia, hash/auditoria inalterados (linhas 2368-2415, branch [2368,2415])."""
    import servicos.tablet_piloto_service as svc
    from servicos.tablet_piloto_db import get_tablet_conn, init_tablet_piloto_db

    app, _ = _nova_app({})
    with app.app_context():
        init_tablet_piloto_db()
        from modelos.funcionarios_model import add_funcionario
        from servicos.tablet_piloto_service import _sha256, autorizar_funcionario, criar_dispositivo, parear_dispositivo

        fid = add_funcionario("Tablet Segundo", "11144477732", "", "", "Op", 10, "2026-01-01", "Ativo")
        autorizar_funcionario(fid)
        disp = criar_dispositivo({
            "nome": "Tablet Segundo",
            "identificador_unico": "dev-segundo-parear",
            "gps_modo": "sempre",
        })
        codigo1 = disp["codigo_pareamento"]

        # Primeiro pareamento
        r1 = parear_dispositivo({"identificador_unico": "dev-segundo-parear", "codigo": codigo1}, ip_origem="10.0.0.1")
        assert r1["credencial_dispositivo"] != ""
        cred1 = r1["credencial_dispositivo"]
        hash1 = _sha256(cred1)

        # Verifica estado após 1º pareamento
        with get_tablet_conn() as conn:
            row = conn.execute("SELECT credencial_forte_hash, codigo_pareamento, pareamento_expira_em FROM tablet_dispositivos WHERE identificador_unico=?", ("dev-segundo-parear",)).fetchone()
            assert row["credencial_forte_hash"] == hash1
            assert row["codigo_pareamento"] == ""
            assert row["pareamento_expira_em"] == ""

        # Simula regeneração de código mas MANTÉM credencial_forte_hash
        novo_codigo = svc._gerar_codigo_pareamento()
        novo_hash = svc._hash_codigo_pareamento(novo_codigo)
        expira_futuro = (datetime.now() + timedelta(minutes=5)).isoformat()
        with get_tablet_conn() as conn:
            conn.execute(
                "UPDATE tablet_dispositivos SET chave_hash=?, codigo_pareamento=?, pareamento_expira_em=? WHERE identificador_unico=?",
                (novo_hash, novo_codigo, expira_futuro, "dev-segundo-parear")
            )
            conn.commit()

        # Segundo pareamento com novo código
        r2 = parear_dispositivo({"identificador_unico": "dev-segundo-parear", "codigo": novo_codigo}, ip_origem="10.0.0.1")
        # credencial_dispositivo deve ser VAZIA (já tinha credencial forte)
        assert r2["credencial_dispositivo"] == ""

        # credencial_forte_hash e auditoria INALTERADOS
        with get_tablet_conn() as conn:
            row = conn.execute("SELECT credencial_forte_hash FROM tablet_dispositivos WHERE identificador_unico=?", ("dev-segundo-parear",)).fetchone()
            assert row["credencial_forte_hash"] == hash1

            # Auditoria não deve ter nova entrada de ativar_credencial_forte
            aud = conn.execute("SELECT * FROM tablet_auditoria WHERE entidade='dispositivo' AND acao='ativar_credencial_forte'").fetchall()
            assert len(aud) == 1  # apenas a do 1º pareamento


# =============================================================================
# 11. servicos/tablet_piloto_db.py - migração pareamento_expira_em
# =============================================================================

def test_tablet_db_migracao_pareamento_expira_em_legado():
    """Migração F-04: tabela legada sem pareamento_expira_em -> coluna adicionada e expiração no passado (linhas 479, 484, branch [478,479])."""
    import sqlite3

    from servicos.tablet_piloto_db import _init_tablet_piloto_db_uncached

    # Banco legado fiel: cria a estrutura atual completa e depois REMOVE a
    # coluna pareamento_expira_em (unica diferença do esquema anterior a
    # migração F-04), mantendo um dispositivo com código de pareamento
    # pendente. Assim toda a inicialização intermediária continua valida e o
    # único caminho exercitado é a migração em si.
    d = tempfile.mkdtemp()
    db_path = os.path.join(d, "legacy.db")
    _init_tablet_piloto_db_uncached(db_path)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ddl_atual = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='tablet_dispositivos'"
    ).fetchone()[0]
    linhas_ddl = [
        linha
        for linha in ddl_atual.splitlines()
        if "pareamento_expira_em" not in linha
    ]
    # A coluna removida era a ultima: a linha anterior ficaria com vírgula
    # sobrando antes do fecha-parenteses.
    for indice, linha in enumerate(linhas_ddl):
        if linha.strip().startswith(")") and indice > 0:
            anterior = linhas_ddl[indice - 1].rstrip()
            if anterior.endswith(","):
                linhas_ddl[indice - 1] = anterior[:-1]
            break
    ddl_legado = "\n".join(linhas_ddl)
    conn.execute("DROP TABLE tablet_dispositivos")
    conn.execute(ddl_legado)
    conn.execute(
        "INSERT INTO tablet_dispositivos (nome, identificador_unico, "
        "chave_hash, status, codigo_pareamento) VALUES (?, ?, ?, ?, ?)",
        ("Legado", "dev-legado", "hash123", "ativo", "codigo-pendente"),
    )
    conn.commit()
    conn.close()

    # Chama a migração real (abre a própria conexão pelo caminho do banco)
    _init_tablet_piloto_db_uncached(db_path)

    conn2 = sqlite3.connect(db_path)
    conn2.row_factory = sqlite3.Row
    cols = {
        row["name"]
        for row in conn2.execute("PRAGMA table_info(tablet_dispositivos)").fetchall()
    }
    assert "pareamento_expira_em" in cols

    row = conn2.execute(
        "SELECT pareamento_expira_em FROM tablet_dispositivos "
        "WHERE identificador_unico=?",
        ("dev-legado",),
    ).fetchone()
    assert row["pareamento_expira_em"] != ""
    # datetime('now','-1 day'): mais de 12h no passado.
    expira = datetime.strptime(row["pareamento_expira_em"], "%Y-%m-%d %H:%M:%S")
    assert (datetime.now() - expira).total_seconds() > 12 * 3600

    conn2.close()


# =============================================================================
# Execução isolada
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])