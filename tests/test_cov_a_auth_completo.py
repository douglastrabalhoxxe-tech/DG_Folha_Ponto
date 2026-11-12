"""Cobertura direta de nucleo.auth: decorators, sessao portal e isolamento."""

import os
import sys
import tempfile
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _app():
    from flask import Flask

    from nucleo.auth import (
        admin_required,
        login_required,
        permission_required,
        register_access_guards,
    )

    app = Flask(
        __name__,
        template_folder=os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "templates"
        ),
    )
    app.secret_key = "segredo-de-teste"
    app.jinja_env.globals["csrf_token"] = lambda: "token-teste"
    app.jinja_env.globals["static_asset_version"] = lambda _name: "1"
    app.jinja_env.globals["asset_version"] = "1"
    app.config["SESSION_TIMEOUT_MINUTES"] = 10

    @app.route("/login")
    def login():
        return "login"

    @app.route("/logout", methods=["POST"])
    def logout():
        return "logout"

    @app.route("/conta/seguranca")
    @login_required
    def conta_seguranca():
        return "seguranca"

    @app.route("/dashboard")
    def dashboard():
        return "dash"

    @app.route("/app/funcionario/login")
    def funcionario_app_login():
        return "portal-login"

    @app.route("/app/funcionario/<int:fid>")
    def funcionario_app_home(fid):
        return f"portal-{fid}"

    @app.route("/trabalho")
    def trabalho_home():
        return "trabalho"

    @app.route("/api/portal/guard")
    @login_required
    def api_guard():
        return "ok-api"

    @app.route("/guard")
    @login_required
    def guard():
        return "ok"

    @app.route("/app/funcionario/guard")
    @login_required
    def app_guard():
        return "ok-app"

    @app.route("/api/admin")
    @admin_required
    def api_admin():
        return "admin"

    @app.route("/admin")
    @admin_required
    def admin():
        return "admin-html"

    @app.route("/api/perm")
    @permission_required("x.permission")
    def api_perm():
        return "perm"

    @app.route("/api/rev")
    @login_required
    def api_rev():
        return "rev"

    register_access_guards(app)
    return app


def _db():
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.database import init_db, set_db_path_for_testing

    raiz = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(raiz, "t.db"))
    init_db()
    fid = add_funcionario(
        "Emp Auth", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    add_usuario("emp", "SenhaForte1", "padrao", fid)
    return fid


def _status(resp):
    if isinstance(resp, tuple):
        return resp[1]
    return resp.status_code


def _login_session(client, **extra):
    with client.session_transaction() as sess:
        sess.clear()
        sess.update(extra)


def test_helpers_permissao_e_privilegios(monkeypatch):
    _db()
    app = _app()
    import nucleo.auth as A

    with app.test_request_context("/"):
        assert A.can_delegate_permissions(["x"]) is False  # sem sessao: username vazio
        from flask import session

        session["logged_in"] = True
        session["role"] = "admin"
        assert A.can_delegate_permissions(["qualquer"]) is True
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        assert A.can_delegate_permissions(["x"]) is False
        session["funcionario_id"] = None
        session["username"] = ""
        assert A.can_delegate_permissions(["x"]) is False
        monkeypatch.setattr(A, "get_user_permissions", lambda _u: ["outra"])
        session["username"] = "gestor"
        assert A.can_delegate_permissions(["x"]) is False
        monkeypatch.setattr(
            A, "get_user_permissions", lambda _u: ["permissions.manage", "a.b"]
        )
        assert A.can_delegate_permissions(["a.b"]) is True
        assert A.can_delegate_permissions(["a.b", "c.d"]) is False
        assert A.can_delegate_permissions([None, " a.b "]) is False

        assert A.can_change_privileged_role(None, None) is True
        assert A.can_change_privileged_role("admin", "padrao") is False
        session["role"] = "admin"
        assert A.can_change_privileged_role("admin", "admin") is True
        assert A.is_reserved_admin_username(" ADMIN ") is True
        assert A.is_reserved_admin_username("admin2") is False

        # get_permissions / has_permission / has_current_permission.
        session.clear()
        assert A.get_permissions() == set()
        session["username"] = "emp"
        monkeypatch.setattr(A, "get_user_permissions", lambda _u: ["x.permission"])
        assert A.get_permissions() == {"x.permission"}
        assert A.has_permission("x.permission") is True
        assert A.has_current_permission("x.permission") is True
        session["permissions"] = ["cache.permission"]
        assert A.get_permissions() == {"cache.permission"}
        session["role"] = "admin"
        session["username"] = "admin"
        assert A.has_current_permission("qualquer") is True
        session["username"] = ""
        assert A.has_current_permission("x") is False
        assert A.has_permission("x") is False
        session["role"] = "padrao"
        session["logged_in"] = True
        session["funcionario_id"] = 1
        assert A.has_permission("outra") is False
        assert A.has_current_permission("outra") is False
        session["permissions"] = ["analytics.view"]
        session["logged_in"] = False
        session["role"] = "padrao"
        session["funcionario_id"] = None
        assert A.can_access_analytics() is True
        session["role"] = "admin"
        session["username"] = "admin"
        session["logged_in"] = True
        assert A.is_portal_employee() is False
        assert A.has_permission("qualquer") is True

        # update_activity.
        A.update_activity()
        assert session["last_activity"]
        session.clear()
        A.update_activity()

        # get_session_funcionario_id.
        session["funcionario_id"] = "abc"
        assert A.get_session_funcionario_id() is None
        session["funcionario_id"] = "7"
        assert A.get_session_funcionario_id() == 7
        session["funcionario_id"] = 0
        assert A.get_session_funcionario_id() is None

        # wants_json_response / extract_bearer_token.

        assert A.wants_json_response() is False
        assert A.extract_bearer_token() is None
        with app.test_request_context("/x", headers={"Authorization": "Bearer abc"}):
            assert A.wants_json_response() is False
            assert A.extract_bearer_token() == "abc"
        with app.test_request_context("/api/x"):
            assert A.wants_json_response() is True
        with app.test_request_context("/x", headers={"X-Requested-With": "XMLHttpRequest"}):
            assert A.wants_json_response() is True
        with app.test_request_context("/x", headers={"Accept": "application/json"}):
            assert A.wants_json_response() is True
        with app.test_request_context(
            "/x", headers={"Authorization": "Bearer"}
        ):
            assert A.extract_bearer_token() is None
        with app.test_request_context(
            "/x", headers={"Authorization": "Basic abc"}
        ):
            assert A.extract_bearer_token() is None

        # access_denied HTML com empresa indisponivel.
        import modelos.empresa_model as E

        monkeypatch.setattr(E, "get_empresa", lambda: (_ for _ in ()).throw(RuntimeError("x")))
        resp = A.access_denied("Sem acesso", detail="detalhe", error_code="x")
        assert resp[1] == 403


def test_redirects_e_isolamento_portal(monkeypatch):
    _db()
    app = _app()
    from flask import session

    import nucleo.auth as A

    with app.test_request_context("/"):
        assert A.portal_home_url() is None
        assert A.redirect_to_portal().status_code == 302
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = 5
        assert A.portal_home_url() == "/app/funcionario/5"
        assert A.portal_home_url(9) == "/app/funcionario/9"
        assert A.redirect_to_portal().status_code == 302
        assert A.redirect_after_login().status_code == 302

        # Admin.
        session["role"] = "admin"
        session["username"] = "admin"
        assert A.redirect_after_login().headers["Location"].endswith("/dashboard")
        session["must_change_password"] = True
        assert A.redirect_after_login().headers["Location"].endswith("/conta/seguranca")

        # Operador com permissoes.
        session.clear()
        session["logged_in"] = True
        session["username"] = "op"
        monkeypatch.setattr(A, "get_permissions", lambda: {"x"})
        assert A.redirect_after_login().headers["Location"].endswith("/trabalho")
        monkeypatch.setattr(A, "get_permissions", lambda: set())
        assert A.redirect_after_login().headers["Location"].endswith("/login")
        assert session.get("logged_in") is None

        # Paths permitidos.
        assert A._path_allowed_for_portal_employee("") is False
        assert A._path_allowed_for_portal_employee("/health") is True
        assert A._path_allowed_for_portal_employee("/static/app.js") is True
        assert A._path_allowed_for_portal_employee("/api/portal/x") is True
        assert A._path_allowed_for_portal_employee("/api/v1/sessoes") is True
        assert A._path_allowed_for_portal_employee("/relatorio/imprimir/1") is True
        assert A._path_allowed_for_portal_employee("/app/funcionario") is True
        assert A._path_allowed_for_portal_employee("/dashboard") is False

    # enforce_portal_employee_isolation.
    with app.test_request_context("/dashboard"):
        assert A.enforce_portal_employee_isolation() is None
    with app.test_request_context("/login"):
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        assert A.enforce_portal_employee_isolation().status_code == 302
    with app.test_request_context("/app/funcionario/1"):
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        assert A.enforce_portal_employee_isolation() is None
    with app.test_request_context("/api/qualquer"):
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        assert _status(A.enforce_portal_employee_isolation()) == 403
    with app.test_request_context("/outra"):
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        assert A.enforce_portal_employee_isolation().status_code == 302


def test_deny_privilege_change(monkeypatch):
    _db()
    app = _app()
    from flask import session

    import modelos.auditoria_model as AUD
    import nucleo.auth as A

    with app.test_request_context("/api/x"):
        session["username"] = "admin"
        monkeypatch.setattr(AUD, "log_acao", lambda *_a, **_k: True)
        resp = A.deny_privilege_change(
            "alterar",
            target_user_id="12",
            current_role="padrao",
            requested_role="admin",
            requested_permissions=["a", None, "b"],
        )
        assert _status(resp) == 403
        body = resp[0] if isinstance(resp, tuple) else resp
        assert body.get_json()["error"] == "privilege_change_denied"

        monkeypatch.setattr(AUD, "log_acao", lambda *_a, **_k: False)
        assert _status(A.deny_privilege_change("x")) == 503
        monkeypatch.setattr(
            AUD, "log_acao", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("x"))
        )
        assert _status(A.deny_privilege_change("x", target_user_id="invalido")) == 503

        # Sem JSON preferido -> HTML.
        monkeypatch.setattr(AUD, "log_acao", lambda *_a, **_k: True)
        resp = A.deny_privilege_change("x", target_user_id=object())
        assert resp[1] == 403


def test_login_required_branches(monkeypatch):
    _db()
    app = _app()
    from flask import session

    import modelos.sessoes_model as S
    import nucleo.auth as A

    c = app.test_client()
    app.before_request_funcs.clear()
    assert c.get("/api/portal/guard").status_code == 401
    assert c.get("/guard").status_code == 302
    assert c.get("/app/funcionario/guard").status_code == 302

    # Bearer invalido e valido.
    monkeypatch.setattr(A, "extract_bearer_token", lambda: "x")
    monkeypatch.setattr(A, "try_authenticate_bearer", lambda: False)
    assert c.get("/api/portal/guard").status_code == 401
    monkeypatch.setattr(A, "try_authenticate_bearer", lambda: True)

    def _fake():
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        return True

    monkeypatch.setattr(A, "try_authenticate_bearer", _fake)
    assert c.get("/api/portal/guard").status_code == 200
    monkeypatch.setattr(A, "extract_bearer_token", lambda: None)

    # Sem sid / sessao revogada.
    _login_session(c, logged_in=True, username="emp", role="padrao", funcionario_id=1)
    monkeypatch.setattr(S, "is_session_active", lambda _t: False)
    assert c.get("/api/portal/guard").status_code == 401
    assert c.get("/guard").status_code == 302
    assert c.get("/app/funcionario/guard").status_code == 302
    monkeypatch.setattr(S, "is_session_active", lambda _t: True)
    monkeypatch.setattr(S, "touch_session", lambda _t: True)
    _login_session(
        c,
        logged_in=True,
        username="emp",
        role="padrao",
        funcionario_id=1,
        sid="sid-1",
        last_activity=datetime.now().isoformat(),
    )
    assert c.get("/guard").status_code == 200

    # Cookie legado sem sid -> redireciona login/portal.
    for path in ("/guard", "/app/funcionario/guard"):
        _login_session(
            c,
            logged_in=True,
            username="emp",
            role="padrao",
            funcionario_id=1,
            last_activity=datetime.now().isoformat(),
        )
        assert c.get(path).status_code == 302

    # Sessao revogada -> redireciona login/portal.
    monkeypatch.setattr(S, "is_session_active", lambda _t: False)
    for path in ("/guard", "/app/funcionario/guard"):
        _login_session(
            c,
            logged_in=True,
            username="emp",
            role="padrao",
            funcionario_id=1,
            sid="sid-1",
            last_activity=datetime.now().isoformat(),
        )
        assert c.get(path).status_code == 302
    _login_session(
        c,
        logged_in=True,
        username="emp",
        role="padrao",
        funcionario_id=1,
        sid="sid-1",
        last_activity=datetime.now().isoformat(),
    )
    assert c.get("/api/portal/guard").status_code == 401
    monkeypatch.setattr(S, "is_session_active", lambda _t: True)

    # Falha do SQLite na validacao (touch) -> 503 API/HTML.
    _login_session(
        c,
        logged_in=True,
        username="emp",
        role="padrao",
        funcionario_id=1,
        sid="sid-1",
        last_activity=datetime.now().isoformat(),
    )
    monkeypatch.setattr(S, "is_session_active", lambda _t: True)
    monkeypatch.setattr(
        S, "touch_session", lambda _t: (_ for _ in ()).throw(RuntimeError("x"))
    )
    assert c.get("/api/portal/guard").status_code == 503
    assert c.get("/guard").status_code == 503
    monkeypatch.setattr(S, "touch_session", lambda _t: True)

    # Inatividade com revogacao falhando.
    monkeypatch.setattr(S, "is_session_active", lambda _t: True)
    monkeypatch.setattr(
        S, "revoke_session", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("x"))
    )
    _login_session(
        c,
        logged_in=True,
        username="emp",
        role="padrao",
        funcionario_id=1,
        sid="sid-1",
        last_activity=(datetime.now() - timedelta(minutes=60)).isoformat(),
    )
    app.config["SESSION_TIMEOUT_MINUTES"] = 10
    assert c.get("/api/portal/guard").status_code == 401
    assert c.get("/guard").status_code == 302
    assert c.get("/app/funcionario/guard").status_code == 302

    # last_activity invalida nao quebra.
    _login_session(
        c,
        logged_in=True,
        username="emp",
        role="padrao",
        funcionario_id=1,
        sid="sid-1",
        last_activity="nao-data",
    )
    assert c.get("/guard").status_code == 200

    # Timeout especifico do app do funcionario.
    app.config["FUNCIONARIO_APP_SESSION_TIMEOUT_MINUTES"] = 1
    _login_session(
        c,
        logged_in=True,
        username="emp",
        role="padrao",
        funcionario_id=1,
        sid="sid-1",
        last_activity=(datetime.now() - timedelta(minutes=5)).isoformat(),
    )
    assert c.get("/app/funcionario/guard").status_code == 302
    _login_session(
        c,
        logged_in=True,
        username="emp",
        role="padrao",
        funcionario_id=1,
        sid="sid-1",
        last_activity=(datetime.now() - timedelta(minutes=15)).isoformat(),
    )
    assert c.get("/guard").status_code == 302
    app.config.pop("FUNCIONARIO_APP_SESSION_TIMEOUT_MINUTES")

    # Troca de senha obrigatoria.
    _login_session(
        c,
        logged_in=True,
        username="admin",
        role="admin",
        funcionario_id=None,
        sid="sid-1",
        must_change_password=True,
        last_activity=datetime.now().isoformat(),
    )
    assert c.get("/api/portal/guard").status_code == 428
    assert c.get("/guard").status_code == 302
    assert c.get("/login").status_code == 200
    assert c.post("/logout").status_code == 200
    assert c.get("/conta/seguranca").status_code == 200


def test_admin_required_e_permission_required(monkeypatch):
    _db()
    app = _app()
    import nucleo.auth as A

    c = app.test_client()
    app.before_request_funcs.clear()
    _login_session(
        c,
        logged_in=True,
        username="emp",
        role="padrao",
        funcionario_id=1,
        sid="sid-1",
        last_activity=datetime.now().isoformat(),
    )
    monkeypatch.setattr(
        "modelos.sessoes_model.is_session_active", lambda _t: True
    )
    monkeypatch.setattr("modelos.sessoes_model.touch_session", lambda _t: True)
    monkeypatch.setattr(A, "get_permissions", lambda: set())
    assert c.get("/api/admin").status_code == 403
    assert c.get("/admin").status_code == 302
    assert c.get("/api/perm").status_code == 403

    # Admin libera admin_required.
    _login_session(
        c,
        logged_in=True,
        username="root2",
        role="admin",
        funcionario_id=None,
        sid="sid-1",
        last_activity=datetime.now().isoformat(),
    )
    assert c.get("/api/admin").status_code == 200
    monkeypatch.setattr(A, "has_permission", lambda _p: True)
    assert c.get("/api/perm").status_code == 200

    # Usuario sem funcionario e sem permissao: HTML 403.
    _login_session(
        c,
        logged_in=True,
        username="op",
        role="padrao",
        funcionario_id=None,
        sid="sid-1",
        last_activity=datetime.now().isoformat(),
    )
    assert c.get("/admin").status_code == 403


def test_get_validated_portal_funcionario_id(monkeypatch):
    fid = _db()
    app = _app()
    from flask import session

    import modelos.sessoes_model as S
    import nucleo.auth as A

    with app.test_request_context("/app/funcionario/1"):
        assert A.get_validated_portal_funcionario_id() is None
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = fid
        try:
            A.get_validated_portal_funcionario_id()
        except A.PortalSessionInvalidError as exc:
            assert "invalida" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("esperava PortalSessionInvalidError")

        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = fid
        session["sid"] = "sid-1"
        session["username"] = "emp"
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid,
                "last_seen_at": datetime.now().isoformat(),
            },
        )
        monkeypatch.setattr(S, "is_access_token_valid", lambda _r: True)
        monkeypatch.setattr(S, "touch_session", lambda _t: True)
        assert A.get_validated_portal_funcionario_id() == fid

        # Row invalida.
        monkeypatch.setattr(S, "get_session_row_by_token", lambda _t: None)
        try:
            A.get_validated_portal_funcionario_id()
        except A.PortalSessionInvalidError:
            pass
        else:  # pragma: no cover
            raise AssertionError("esperava erro")

        # Vinculo divergente (restaura a sessao limpa pelo caso anterior).
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = fid
        session["sid"] = "sid-1"
        session["username"] = "emp"
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid + 1,
                "last_seen_at": datetime.now().isoformat(),
            },
        )
        try:
            A.get_validated_portal_funcionario_id()
        except A.PortalSessionInvalidError as exc:
            assert "Vinculo" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("esperava erro")

        # Usuario que virou admin.
        from nucleo.database import get_conn

        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = fid
        session["sid"] = "sid-1"
        session["username"] = "emp"
        with get_conn() as conn:
            conn.execute("UPDATE usuarios SET role='admin' WHERE username='emp'")
            conn.commit()
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid,
                "last_seen_at": datetime.now().isoformat(),
            },
        )
        try:
            A.get_validated_portal_funcionario_id()
        except A.PortalSessionInvalidError:
            pass
        else:  # pragma: no cover
            raise AssertionError("esperava erro")
        with get_conn() as conn:
            conn.execute("UPDATE usuarios SET role='padrao' WHERE username='emp'")
            conn.commit()

        # Timeout por inatividade.
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = fid
        session["sid"] = "sid-1"
        session["username"] = "emp"
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid,
                "last_seen_at": (datetime.now() - timedelta(minutes=60)).isoformat(),
            },
        )
        revoked = []
        monkeypatch.setattr(S, "revoke_session", lambda t, reason="": revoked.append((t, reason)) or True)
        try:
            A.get_validated_portal_funcionario_id()
        except A.PortalSessionInvalidError as exc:
            assert "inatividade" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("esperava erro")
        assert revoked and revoked[0][1] == "timeout"

        # touch_session falso.
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = fid
        session["sid"] = "sid-1"
        session["username"] = "emp"
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid,
                "last_seen_at": datetime.now().isoformat(),
            },
        )
        monkeypatch.setattr(S, "touch_session", lambda _t: False)
        try:
            A.get_validated_portal_funcionario_id()
        except A.PortalSessionInvalidError:
            pass
        else:  # pragma: no cover
            raise AssertionError("esperava erro")

        # Erro inesperado (data invalida).
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = fid
        session["sid"] = "sid-1"
        session["username"] = "emp"
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid,
                "last_seen_at": "invalida",
            },
        )
        try:
            A.get_validated_portal_funcionario_id()
        except A.PortalSessionInvalidError as exc:
            assert "validar" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("esperava erro")


def test_hydrate_e_bearer(monkeypatch):
    _db()
    app = _app()
    from flask import session

    import modelos.sessoes_model as S
    import nucleo.auth as A

    with app.test_request_context("/"):
        assert A._hydrate_session_from_server_row({}) is False
        assert A._hydrate_session_from_server_row({"username": "emp"}) is False
        session["sid"] = "sid-x"
        assert A._hydrate_session_from_server_row(
            {"username": "nao-existe", "id": 1}
        ) is False
        session["funcionario_id"] = None
        assert A._hydrate_session_from_server_row(
            {"username": "emp", "id": 2, "channel": "API", "client_name": "app"}
        ) is True
        assert session["auth_channel"] == "api"
        assert session["client_name"] == "app"

        # Falha de banco.
        import nucleo.database as D

        class Boom:
            def __enter__(self):
                raise RuntimeError("x")

            def __exit__(self, *_a):
                return False

        monkeypatch.setattr(D, "get_conn", lambda: Boom())
        assert A._hydrate_session_from_server_row(
            {"username": "emp", "id": 3}
        ) is False
        monkeypatch.undo()

    # try_authenticate_bearer.
    with app.test_request_context("/", headers={"Authorization": "Bearer tok"}):
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {"username": "emp", "id": 1, "access_expires_at": "2999-01-01T00:00:00"},
        )
        monkeypatch.setattr(S, "is_access_token_valid", lambda _r: False)
        assert A.try_authenticate_bearer() is False

        monkeypatch.setattr(S, "is_access_token_valid", lambda _r: True)
        monkeypatch.setattr(S, "touch_session", lambda _t: True)
        monkeypatch.setattr(A, "_hydrate_session_from_server_row", lambda *_a, **_k: False)
        assert A.try_authenticate_bearer() is False
        monkeypatch.setattr(A, "_hydrate_session_from_server_row", lambda *_a, **_k: True)
        assert A.try_authenticate_bearer() is True

        monkeypatch.setattr(
            S, "get_session_row_by_token", lambda _t: (_ for _ in ()).throw(RuntimeError("x"))
        )
        assert A.try_authenticate_bearer() is False

    with app.test_request_context("/"):
        assert A.try_authenticate_bearer() is False


def test_require_validated_session_permission(monkeypatch):
    fid = _db()
    app = _app()
    from flask import session

    import modelos.sessoes_model as S
    import nucleo.auth as A
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    # Sem token nem cookie.
    with app.test_request_context("/api/x"):
        assert _status(A.require_validated_session_permission("x")) == 401

    # Cookie logado mas sessao invalida.
    with app.test_request_context("/api/x"):
        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "sid-1"
        monkeypatch.setattr(S, "get_session_row_by_token", lambda _t: None)
        assert _status(A.require_validated_session_permission("x")) == 401

        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "sid-1"
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "outro",
                "funcionario_id": fid,
                "last_seen_at": datetime.now().isoformat(),
            },
        )
        monkeypatch.setattr(S, "is_access_token_valid", lambda _r: True)
        assert _status(A.require_validated_session_permission("x")) == 401

        # Integridade invalida.
        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "sid-1"
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid,
                "last_seen_at": datetime.now().isoformat(),
            },
        )
        with get_conn() as conn:
            conn.execute("UPDATE usuarios SET integridade_hash='quebrada' WHERE username='emp'")
            conn.commit()
        assert _status(A.require_validated_session_permission("x")) == 401
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='emp'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()

        # Timeout com data invalida -> 401.
        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "sid-1"
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid,
                "last_seen_at": "invalida",
            },
        )
        assert _status(A.require_validated_session_permission("x")) == 401

        # Timeout expirado.
        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "sid-1"
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid,
                "last_seen_at": (datetime.now() - timedelta(minutes=60)).isoformat(),
            },
        )
        monkeypatch.setattr(S, "revoke_session", lambda *_a, **_k: True)
        assert _status(A.require_validated_session_permission("x")) == 401

        # Caminho feliz com permissao.
        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "sid-1"
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid,
                "last_seen_at": datetime.now().isoformat(),
            },
        )
        monkeypatch.setattr(S, "touch_session", lambda _t: True)
        monkeypatch.setattr(A, "has_current_permission", lambda _p: True)
        assert A.require_validated_session_permission("x") is None
        monkeypatch.setattr(A, "has_current_permission", lambda _p: False)
        assert _status(A.require_validated_session_permission("x")) == 403

        # Hidratacao recusada -> 503.
        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "sid-1"
        monkeypatch.setattr(A, "_hydrate_session_from_server_row", lambda *_a, **_k: False)
        assert _status(A.require_validated_session_permission("x")) == 503
        monkeypatch.setattr(A, "_hydrate_session_from_server_row", lambda *_a, **_k: True)

        # Troca de senha obrigatoria -> 428.
        session["logged_in"] = True
        session["username"] = "admin"
        session["role"] = "admin"
        session["sid"] = "sid-1"
        session["must_change_password"] = True
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "admin",
                "funcionario_id": None,
                "last_seen_at": datetime.now().isoformat(),
            },
        )
        assert _status(A.require_validated_session_permission("x")) == 428
        session.pop("must_change_password", None)
        session["username"] = "emp"
        session["role"] = "padrao"

        # touch falsy -> 401.
        monkeypatch.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: {
                "username": "emp",
                "funcionario_id": fid,
                "last_seen_at": datetime.now().isoformat(),
            },
        )
        monkeypatch.setattr(S, "touch_session", lambda _t: False)
        assert _status(A.require_validated_session_permission("x")) == 401

        # Excecao inesperada -> 503.
        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "sid-1"
        monkeypatch.setattr(
            S, "get_session_row_by_token", lambda _t: (_ for _ in ()).throw(RuntimeError("x"))
        )
        assert _status(A.require_validated_session_permission("x")) == 503

    # Bearer invalido nao apaga cookie independente.
    with app.test_request_context("/api/x", headers={"Authorization": "Bearer ruim"}):
        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "cookie-1"
        monkeypatch.setattr(S, "get_session_row_by_token", lambda _t: None)
        assert _status(A.require_validated_session_permission("x")) == 401
        assert session.get("username") == "emp"


def test_guard_hydrates_bearer_sem_sessao(monkeypatch):
    _db()
    app = _app()
    import nucleo.auth as A

    chamadas = []
    monkeypatch.setattr(A, "extract_bearer_token", lambda: "tok")
    monkeypatch.setattr(A, "try_authenticate_bearer", lambda: chamadas.append(1) or True)
    with app.test_client() as c:
        assert c.get("/nao-existe", headers={"Authorization": "Bearer tok"}).status_code == 404
    assert chamadas == [1]
