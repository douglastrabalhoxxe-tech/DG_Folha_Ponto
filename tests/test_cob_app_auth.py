"""Cobertura dos helpers de app.py e dos guards de nucleo/auth.py."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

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


def test_app_helpers(monkeypatch):
    import app as app_module

    assert app_module._read_app_version()
    assert isinstance(app_module._read_git_commit_short(), str)
    assert isinstance(app_module._read_git_worktree_state(), str)
    # _env_bool: comportamento real para cada valor aceito/ausente.
    monkeypatch.setenv("FOLHA_PONTO_TESTE_BOOL", "1")
    assert app_module._env_bool("FOLHA_PONTO_TESTE_BOOL") is True
    monkeypatch.setenv("FOLHA_PONTO_TESTE_BOOL", "0")
    assert app_module._env_bool("FOLHA_PONTO_TESTE_BOOL") is False
    monkeypatch.delenv("FOLHA_PONTO_TESTE_BOOL", raising=False)
    assert app_module._env_bool("FOLHA_PONTO_TESTE_BOOL", True) is True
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
    from flask import Response

    import app as app_module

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
        assert isinstance(app_module._request_is_direct_lan(app), bool)
        # Sem cabecalhos X-Forwarded-*, a funcao NAO detecta proxy.
        assert app_module._request_has_forwarded_headers() is False
        assert app_module._is_documentation_path("/apispec.json") is True
        assert app_module._is_documentation_path("/x") is False
    with app.test_request_context(
        "/", base_url="http://127.0.0.1/", headers={"X-Forwarded-For": "10.0.0.1"}
    ):
        assert app_module._request_has_forwarded_headers() is True


def test_auth_guards():
    app = _app()
    from nucleo import auth

    with app.test_request_context("/"):
        # Anonimo: todas as guards de admin/permissao NEGAM (par negativo).
        assert auth.is_admin() is False
        assert auth.is_super_admin() is False
        assert auth.is_portal_employee() is False
        assert auth.has_permission("ponto.view") is False
        assert auth.is_reserved_admin_username("admin") is True
        assert auth.extract_bearer_token() is None
        assert auth.get_validated_portal_funcionario_id() in (None, 0, 1)
        assert auth.access_denied() is not None

        # Admin com sid real: admin/super_admin/permissao concedem (par positivo).
        from tests._cob_helpers import sessao_admin

        sessao_admin(app)
        assert auth.is_admin() is True
        assert auth.is_super_admin() is True
        # Admin NAO e' funcionario do portal (regra de dominio).
        assert auth.is_portal_employee() is False
        assert auth.has_permission("ponto.view") is True


def test_portal_employee_e_permissao_limitada():
    """Par de is_portal_employee/has_permission para usuario do portal."""
    app = _app()
    from modelos.funcionarios_model import add_funcionario
    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import add_usuario
    from nucleo import auth

    fid = add_funcionario(
        "Pessoa Portal", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    add_usuario("portal.user", "SenhaForte1", "padrao", fid)
    with app.test_request_context("/"):
        from flask import session

        session.clear()
        session.update(
            logged_in=True,
            username="portal.user",
            role="padrao",
            funcionario_id=fid,
            sid=create_session("portal.user", funcionario_id=fid),
        )
        assert auth.is_portal_employee() is True
        assert auth.is_admin() is False
        # Sem grant explicito, a permissao administrativa NAO e' concedida.
        assert auth.has_permission("ponto.view") is False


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
