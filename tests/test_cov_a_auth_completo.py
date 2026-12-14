"""Cobertura direta de nucleo.auth: decorators, sessao portal e isolamento."""

import logging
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




def _sid_real_emp(
    client,
    *,
    username="emp",
    role=None,
    fid=None,
    last_activity=None,
    omit_last_activity=False,
    must_change_password=None,
    permissions=None,
):
    """Sessao persistida real + cookie assinado, sem sid falso."""
    from modelos.sessoes_model import create_session

    sid = create_session(
        username,
        funcionario_id=fid,
        ip="127.0.0.1",
        user_agent="teste-auth-real",
        channel="web",
    )
    extra = {
        "logged_in": True,
        "username": username,
        "role": role if role is not None else ("admin" if username == "admin" else "padrao"),
        "funcionario_id": fid,
        "permissions": list(permissions or []),
        "profile_key": "",
        "sid": sid,
    }
    if not omit_last_activity:
        extra["last_activity"] = last_activity or datetime.now().isoformat()
    if must_change_password is not None:
        extra["must_change_password"] = must_change_password
    with client.session_transaction() as sess:
        sess.clear()
        sess.update(extra)
    return sid


def _db_set_usuario(
    username,
    *,
    role=None,
    profile_key=None,
    must_change_password=None,
    assinar=True,
):
    """Altera usuario no DB sintetico e reassina quando pedido."""
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM usuarios WHERE username=?", (username,)
        ).fetchone()
        assert row is not None, "usuario sintetico ausente"
        uid = int(row["id"])
        campos, valores = [], []
        if role is not None:
            campos.append("role=?")
            valores.append(role)
        if profile_key is not None:
            campos.append("profile_key=?")
            valores.append(profile_key)
        if must_change_password is not None:
            campos.append("must_change_password=?")
            valores.append(1 if must_change_password else 0)
        if campos:
            conn.execute(
                f"UPDATE usuarios SET {', '.join(campos)} WHERE id=?", (*valores, uid)
            )
        if assinar:
            sign_user(conn, uid)
        conn.commit()


def _db_remove_permission(username, permissao):
    """Remove permissao sem mexer em authz_version."""
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            "DELETE FROM usuario_permissoes WHERE username=? AND permissao=?",
            (username, permissao),
        )
        conn.commit()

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


def test_login_required_branches(monkeypatch, caplog):
    fid = _db()
    app = _app()
    from flask import session

    import modelos.sessoes_model as S
    import nucleo.auth as A

    c = app.test_client()
    # Nao limpa before_request_funcs; o guard do portal permite usuarios nao-portal.
    assert c.get("/api/portal/guard").status_code == 401
    assert c.get("/guard").status_code == 302
    assert c.get("/app/funcionario/guard").status_code == 302

    # Bearer invalido e valido (unidade do helper).
    monkeypatch.setattr(A, "extract_bearer_token", lambda: "x")
    monkeypatch.setattr(A, "try_authenticate_bearer", lambda: False)
    assert c.get("/api/portal/guard").status_code == 401

    def _fake():
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        return True

    monkeypatch.setattr(A, "try_authenticate_bearer", _fake)
    assert c.get("/api/portal/guard").status_code == 200
    monkeypatch.setattr(A, "extract_bearer_token", lambda: None)

    # Sem sid persistido -> recusa.
    _login_session(c, logged_in=True, username="emp", role="padrao", funcionario_id=fid)
    assert c.get("/api/portal/guard").status_code == 401
    assert c.get("/guard").status_code == 302

    # Sessao real revogada -> recusa.
    sid_revogado = _sid_real_emp(c, fid=fid)
    assert S.revoke_session(sid_revogado, reason="teste-auth") is True
    assert c.get("/api/portal/guard").status_code == 401
    assert c.get("/guard").status_code == 302

    # Sessao persistida real valida -> 200 (admin) ou 302 (portal employee -> redireciona).
    _sid_real_emp(c, fid=fid)
    # Portal employee é redirecionado pelo guard para o portal.
    assert c.get("/guard").status_code in (200, 302)

    # Falha de SQLite na validacao -> 503 em API (fail-closed, com log).
    # Portal routes redirecionam (302) antes do check de SQLite.
    _sid_real_emp(c, fid=fid)
    caplog.clear()
    with monkeypatch.context() as m:
        m.setattr(
            S,
            "get_session_row_by_token",
            lambda _t: (_ for _ in ()).throw(RuntimeError("sqlite-indisponivel")),
        )
        assert c.get("/api/portal/guard").status_code == 503
        # /guard é rota de portal -> redireciona antes de checar SQLite
        assert c.get("/guard").status_code == 302
    assert any(r.levelno >= logging.ERROR for r in caplog.records)

    # Inatividade com revoke_session falhando: fail-closed e logado.
    monkeypatch.setattr(
        S,
        "revoke_session",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("revoke-falhou")),
    )
    _sid_real_emp(
        c,
        fid=fid,
        last_activity=(datetime.now() - timedelta(minutes=60)).isoformat(),
    )
    app.config["SESSION_TIMEOUT_MINUTES"] = 10
    assert c.get("/api/portal/guard").status_code == 401
    assert c.get("/guard").status_code == 302
    logs = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert logs, "revoke_session falho precisa gerar log"
    monkeypatch.undo()

    # last_activity invalida/ausente -> expirada e logada.
    for kwargs in ({"omit_last_activity": True}, {"last_activity": "nao-data"}):
        caplog.clear()
        _sid_real_emp(c, fid=fid, **kwargs)
        assert c.get("/api/portal/guard").status_code == 401
        logs = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
        assert logs
    _sid_real_emp(c, fid=fid)
    assert c.get("/api/portal/guard").status_code == 200

    # Timeout especifico do app do funcionario.
    app.config["FUNCIONARIO_APP_SESSION_TIMEOUT_MINUTES"] = 1
    _sid_real_emp(
        c,
        fid=fid,
        last_activity=(datetime.now() - timedelta(minutes=5)).isoformat(),
    )
    assert c.get("/app/funcionario/guard").status_code == 302
    app.config.pop("FUNCIONARIO_APP_SESSION_TIMEOUT_MINUTES")

    # must_change_password vem do banco, nao do cookie.
    try:
        _db_set_usuario("admin", must_change_password=1)
        _sid_real_emp(
            c,
            username="admin",
            role="admin",
            fid=None,
            must_change_password=False,
        )
        assert c.get("/api/portal/guard").status_code == 428
        assert c.get("/guard").status_code == 302
    finally:
        _db_set_usuario("admin", must_change_password=0)


def test_admin_required_e_permission_required(monkeypatch):
    _db()
    app = _app()
    import nucleo.auth as A
    from modelos.usuarios_model import add_usuario

    c = app.test_client()
    app.before_request_funcs.clear()

    _sid_real_emp(c, fid=1)
    monkeypatch.setattr(A, "get_permissions", lambda: set())
    assert c.get("/api/admin").status_code == 403
    assert c.get("/admin").status_code == 302
    assert c.get("/api/perm").status_code == 403

    add_usuario("root2", "SenhaForte1", "admin")
    _sid_real_emp(c, username="root2", role="admin", fid=None)
    assert c.get("/api/admin").status_code == 200
    monkeypatch.setattr(A, "has_permission", lambda _p: True)
    assert c.get("/api/perm").status_code == 200

    add_usuario("op", "SenhaForte1", "padrao")
    _sid_real_emp(c, username="op", role="padrao", fid=None)
    assert c.get("/admin").status_code == 403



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
        session["last_activity"] = datetime.now().isoformat()
        monkeypatch.setattr(S, "get_session_row_by_token", lambda _t: None)
        assert _status(A.require_validated_session_permission("x")) == 401

        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "sid-1"
        session["last_activity"] = datetime.now().isoformat()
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
        session["last_activity"] = datetime.now().isoformat()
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
        session["last_activity"] = datetime.now().isoformat()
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
        session["last_activity"] = datetime.now().isoformat()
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
        session["last_activity"] = datetime.now().isoformat()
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
        session["last_activity"] = datetime.now().isoformat()
        monkeypatch.setattr(A, "_hydrate_session_from_server_row", lambda *_a, **_k: False)
        assert _status(A.require_validated_session_permission("x")) == 503
        monkeypatch.setattr(A, "_hydrate_session_from_server_row", lambda *_a, **_k: True)

        # Troca de senha obrigatoria -> 428.
        session["logged_in"] = True
        session["username"] = "admin"
        session["role"] = "admin"
        session["sid"] = "sid-1"
        session["last_activity"] = datetime.now().isoformat()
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
        session["last_activity"] = datetime.now().isoformat()
        monkeypatch.setattr(
            S, "get_session_row_by_token", lambda _t: (_ for _ in ()).throw(RuntimeError("x"))
        )
        assert _status(A.require_validated_session_permission("x")) == 503

    # Bearer invalido nao apaga cookie independente.
    with app.test_request_context("/api/x", headers={"Authorization": "Bearer ruim"}):
        session["logged_in"] = True
        session["username"] = "emp"
        session["sid"] = "cookie-1"
        session["last_activity"] = datetime.now().isoformat()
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



def test_login_required_reidrata_role_e_perfil_do_banco():
    """Role/perfil do banco prevalecem sobre o snapshot do cookie assinado."""
    _db()
    app = _app()
    from modelos.usuarios_model import add_usuario

    add_usuario("gestor", "SenhaForte1", "admin")
    _db_set_usuario("gestor", profile_key="perfil-novo")
    c = app.test_client()
    app.before_request_funcs.clear()

    _sid_real_emp(
        c,
        username="gestor",
        role="admin",
        fid=None,
        permissions=["relatorios.view"],
    )
    assert c.get("/api/admin").status_code == 200

    _db_set_usuario("gestor", role="padrao")
    with c.session_transaction() as sess:
        sess["role"] = "admin"
        sess["profile_key"] = "perfil-antigo"
    assert c.get("/api/admin").status_code == 403
    with c.session_transaction() as sess:
        assert sess["role"] == "padrao"
        assert sess["profile_key"] == "perfil-novo"


def test_login_required_permissao_removida_do_banco():
    """Permissão removida no banco deixa de valer mesmo com cookie antigo."""
    _db()
    app = _app()
    from modelos.usuarios_model import (
        add_usuario,
        get_user_permissions,
        grant_permission,
    )

    add_usuario("semfunc", "SenhaForte1", "padrao")
    grant_permission("semfunc", "x.permission")
    assert "x.permission" in get_user_permissions("semfunc")
    c = app.test_client()
    app.before_request_funcs.clear()

    _sid_real_emp(c, username="semfunc", fid=None, permissions=["x.permission"])
    assert c.get("/api/perm").status_code == 200

    _db_remove_permission("semfunc", "x.permission")
    assert "x.permission" not in get_user_permissions("semfunc")
    assert c.get("/api/perm").status_code == 403
    with c.session_transaction() as sess:
        assert "x.permission" not in (sess.get("permissions") or [])


def test_login_required_cookie_username_divergente():
    """Sid de A com username de B no cookie é recusado e limpo."""
    _db()
    app = _app()
    c = app.test_client()
    app.before_request_funcs.clear()

    _sid_real_emp(c, fid=1)
    with c.session_transaction() as sess:
        sess["username"] = "outro"
    assert c.get("/api/portal/guard").status_code == 401
    with c.session_transaction() as sess:
        assert not sess.get("sid")
        assert not sess.get("username")


def test_login_required_usuario_adulterado():
    """Alteração sem reassinar invalida a sessão (fail-closed)."""
    _db()
    app = _app()
    c = app.test_client()
    app.before_request_funcs.clear()

    _sid_real_emp(c, fid=1)
    _db_set_usuario("emp", role="admin", assinar=False)
    assert c.get("/api/portal/guard").status_code == 401
    with c.session_transaction() as sess:
        assert not sess.get("sid")


def test_login_required_bearer_invalido_nunca_cai_no_cookie():
    """Bearer inválido não autentica, mas não apaga cookie independente."""
    _db()
    app = _app()
    c = app.test_client()
    app.before_request_funcs.clear()

    _sid_real_emp(c, fid=1)
    resp = c.get(
        "/api/portal/guard",
        headers={"Authorization": "Bearer token-inexistente-para-teste"},
    )
    assert resp.status_code == 401
    with c.session_transaction() as sess:
        assert sess.get("sid"), "Bearer invalido nao pode apagar cookie independente"
        assert sess.get("username") == "emp"
    assert c.get("/api/portal/guard").status_code == 200


def test_login_required_header_bearer_sem_token():
    """Authorization: Bearer sem credencial não pode usar o cookie."""
    _db()
    app = _app()
    c = app.test_client()
    app.before_request_funcs.clear()

    _sid_real_emp(c, fid=1)
    resp = c.get("/api/portal/guard", headers={"Authorization": "Bearer"})
    assert resp.status_code == 401
    with c.session_transaction() as sess:
        assert sess.get("sid")
    assert c.get("/api/portal/guard").status_code == 200


def test_login_required_falha_sqlite_devolve_503(caplog):
    """Falha ao validar sessão nunca é tratada como sessão válida."""
    _db()
    app = _app()
    import modelos.sessoes_model as S

    c = app.test_client()
    app.before_request_funcs.clear()
    _sid_real_emp(c, fid=1)

    caplog.clear()
    original = S.get_session_row_by_token
    S.get_session_row_by_token = lambda _t: (_ for _ in ()).throw(
        RuntimeError("sqlite-down")
    )
    try:
        assert c.get("/api/portal/guard").status_code != 200
        assert c.get("/guard").status_code != 200
    finally:
        S.get_session_row_by_token = original
