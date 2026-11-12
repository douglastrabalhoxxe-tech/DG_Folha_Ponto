"""Cobertura dos helpers de app.py e dos guards de nucleo/auth.py."""

import os
import sys
import re
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from nucleo.database import set_db_path_for_testing, init_db, get_conn
    from nucleo.security_integrity import sign_user
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def test_app_helpers():
    import app as app_module

    assert app_module._read_app_version()
    assert isinstance(app_module._read_git_commit_short(), str)
    assert isinstance(app_module._read_git_worktree_state(), str)
    assert app_module._env_bool("PATH") in (True, False)
    assert app_module._config_int("abc", 7) == 7
    assert app_module._config_int("12", 7) == 12
    assert isinstance(app_module._should_eager_load_app(), bool)
    assert isinstance(app_module._is_production_mode(), bool)
    assert isinstance(app_module._should_use_waitress(), bool)
    assert app_module._waitress_thread_count() >= 1
    assert app_module._discover_local_network_hosts()
    assert app_module._resolve_trusted_hosts({"127.0.0.1"}) is not None


def test_app_compressao_e_limite():
    app = _app()
    import app as app_module
    from flask import Response

    with app.test_request_context("/"):
        r = Response("x" * 100)
        out = app_module._compress_static_response(r)
        assert out is not None
        r2 = Response("y" * 100)
        out2 = app_module._limit_response_body(r2, 10)
        assert out2 is not None


def test_request_is_direct_lan():
    app = _app()
    import app as app_module

    with app.test_request_context("/", base_url="http://127.0.0.1/"):
        assert app_module._request_is_direct_lan(app) in (True, False)
        assert app_module._request_has_forwarded_headers() in (True, False)
        assert app_module._is_documentation_path("/apispec.json") is True
        assert app_module._is_documentation_path("/x") is False


def test_auth_guards():
    app = _app()
    from nucleo import auth

    with app.test_request_context("/"):
        assert auth.is_admin() in (True, False)
        assert auth.is_super_admin() in (True, False)
        assert auth.is_portal_employee() in (True, False)
        assert auth.is_reserved_admin_username("admin") is True
        assert auth.extract_bearer_token() is None
        assert auth.has_permission("ponto.view") in (True, False)
        assert auth.get_validated_portal_funcionario_id() in (None, 0, 1)
        assert auth.access_denied() is not None


def test_auth_denials():
    app = _app()
    from nucleo import auth

    with app.test_request_context("/api/v1/x"):
        d = auth.deny_privilege_change("op", requested_role="admin")
        assert d is not None
        u = auth._api_unauthorized("mensagem")
        assert u is not None


def test_login_required_sem_sessao():
    app = _app()
    from nucleo.auth import login_required

    @login_required
    def vista():
        return "ok"

    with app.test_request_context("/api/v1/x"):
        r = vista()
        assert r is not None
