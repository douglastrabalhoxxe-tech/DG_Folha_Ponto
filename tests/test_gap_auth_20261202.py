"""Fechamento de lacunas de cobertura de ``nucleo/auth.py`` (2026-12-02).

Cobre os ramos ainda abertos com cenarios reais:

* ``_load_verified_user_row``: usuario nao encontrado / integridade falha.
* ``_hydrate_session_from_server_row``: username/sid vazio -> False; usuario
  persistido None -> False; must_change_password False -> nao força troca.
* ``extract_bearer_token``: header malformado (sem Bearer, Bearer sem token).
* ``_bearer_header_present``: header com Bearer em minusculo/maiusculo, sem Bearer.
* ``_expired_cookie_session_response``: API vs portal vs web.
* ``_enforce_password_change``: super admin com must_change_password + rota
  proibida -> 428/redirect; rota permitida -> None; nao-super-admin -> None.
* ``is_admin``/``is_super_admin``/``can_change_privileged_role``/``can_delegate_permissions``
  combinacoes de role.
* ``get_session_funcionario_id``: valores invalidos (None, "", 0, "0").
* ``is_portal_employee``: logged_in False, admin, sem funcionario_id.
* ``portal_home_url``/``redirect_to_portal``: sem fid -> None/login.
* ``try_authenticate_bearer``: token invalido, revogado, usuario sem integridade,
  touch_session False.
* ``_revoke_cookie_session``: sem sid/username, revogada, usuario sem integridade,
  touch_session False, excecao -> 503.
* ``_session_unavailable_response``: API 503 vs HTML 503.
* ``permission_required``/``admin_required``/``login_required``: acesso negado,
  portal employee redirect, Bearer prioridade.

Nenhum pragma ou afrouxamento; usa doubles de conexao/Flask quando necessario.
"""

from __future__ import annotations

import os
import sys
import tempfile

from flask import Flask, request, session

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0")
        for row in conn.execute("SELECT id FROM usuarios").fetchall():
            sign_user(conn, int(row["id"]))
        conn.commit()
    return d, db


def _app():
    """Flask app minimo com os endpoints/templates que os ramos de auth usam.

    Sem esses registros, ``url_for("login")``/``url_for("funcionario_app_home")``
    lancam BuildError e o ``render_template`` de erro falha; a excecao generica
    faria o teste exercitar o ramo errado em vez do ramo pretendido.
    """
    from jinja2 import DictLoader

    a = Flask("test")
    a.config["TESTING"] = True
    a.config["SECRET_KEY"] = "test-secret-key-gap-auth"
    a.add_url_rule("/login", "login", lambda: "login")
    a.add_url_rule("/conta/seguranca", "conta_seguranca", lambda: "conta")
    a.add_url_rule(
        "/app/funcionario/login", "funcionario_app_login", lambda: "portal-login"
    )
    a.add_url_rule(
        "/app/funcionario/<int:fid>/", "funcionario_app_home", lambda fid: "home"
    )
    a.jinja_env.loader = DictLoader(
        {
            "error.html": "{{ message }}",
            "acesso_negado.html": "{{ message }} {{ detail }}",
        }
    )
    return a


def _sessao_real(username, role="padrao", funcionario_id=None):
    """Usuario + sessao persistida reais, para atravessar ``login_required``.

    O decorador valida sid persistido, integridade do usuario e last_activity;
    forjar so o cookie faria o teste parar no 401 antes do ramo pretendido.
    """
    from modelos.sessoes_model import create_session
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO usuarios (username, password, role, funcionario_id, must_change_password) "
            "VALUES (?, 'hash-sintetico', ?, ?, 0)",
            (username, role, funcionario_id),
        )
        row = conn.execute(
            "SELECT id FROM usuarios WHERE username=?", (username,)
        ).fetchone()
        sign_user(conn, int(row["id"]))
        conn.commit()
    return create_session(
        username,
        funcionario_id=funcionario_id,
        ip="127.0.0.1",
        user_agent="teste-gap-auth",
        channel="web",
    )


class _FakeRow(dict):
    def __getitem__(self, key):
        return self.get(key)


def _fake_conn_with_user(user_row_or_none):
    """Double de conexao que devolve a row de usuario quando consultada."""

    class _Cursor:
        def __init__(self, row):
            self._row = row

        def fetchone(self):
            return self._row

    class _Conn:
        def __init__(self, row):
            self._row = row

        def execute(self, sql, params=()):
            return _Cursor(self._row)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    return _Conn(user_row_or_none)


# NOTA: havia uma segunda definicao de _app() aqui (sem os endpoints/templates),
# que sobrescrevia a completa da linha 60 e quebrava os ramos de url_for/render.
# Removida a duplicata; vale a definicao unica acima.


# ---------------------------------------------------------------------------
# _load_verified_user_row
# ---------------------------------------------------------------------------


def test_load_verified_user_row_nao_encontrado():
    _db()
    import nucleo.auth as auth
    import nucleo.database as db_module

    with _app().test_request_context("/"):
        conn = _fake_conn_with_user(None)
        original_get_conn = db_module.get_conn

        def fake_get_conn():
            return conn

        db_module.get_conn = fake_get_conn
        try:
            assert auth._load_verified_user_row("inexistente") is None
        finally:
            db_module.get_conn = original_get_conn


def test_load_verified_user_row_integridade_falha():
    _db()
    import nucleo.auth as auth
    import nucleo.database as db_module
    import nucleo.security_integrity as si

    user_row = _FakeRow({"username": "admin", "integridade_hash": "hash-invalido"})

    with _app().test_request_context("/"):
        conn = _fake_conn_with_user(user_row)
        original_get_conn = db_module.get_conn
        original_verify = si.verify_user_integrity

        def fake_get_conn():
            return conn

        def fake_verify(row):
            return {"ok": False, "status": "tampered"}

        db_module.get_conn = fake_get_conn
        si.verify_user_integrity = fake_verify
        try:
            assert auth._load_verified_user_row("admin") is None
        finally:
            db_module.get_conn = original_get_conn
            si.verify_user_integrity = original_verify


# ---------------------------------------------------------------------------
# _hydrate_session_from_server_row
# ---------------------------------------------------------------------------


def test_hydrate_session_username_vazio():
    from nucleo.auth import _hydrate_session_from_server_row

    with _app().test_request_context("/"):
        session.clear()
        session["sid"] = "sid123"
        row = {"username": "", "funcionario_id": None, "channel": "web", "client_name": ""}
        assert _hydrate_session_from_server_row(row, via="cookie", presented_token="sid123") is False


def test_hydrate_session_sid_vazio():
    from nucleo.auth import _hydrate_session_from_server_row

    with _app().test_request_context("/"):
        session.clear()
        session["username"] = "admin"
        row = {"username": "admin", "funcionario_id": None, "channel": "web", "client_name": ""}
        assert _hydrate_session_from_server_row(row, via="cookie", presented_token="") is False


def test_hydrate_session_usuario_sem_integridade():
    _db()
    import nucleo.auth as auth
    import nucleo.security_integrity as si

    with _app().test_request_context("/"):
        session.clear()
        session["sid"] = "sid123"
        row = {"username": "admin", "funcionario_id": None, "channel": "web", "client_name": ""}
        original_verify = si.verify_user_integrity

        def fake_verify(row):
            return {"ok": False, "status": "invalid"}

        si.verify_user_integrity = fake_verify
        try:
            assert auth._hydrate_session_from_server_row(row, via="cookie", presented_token="sid123") is False
        finally:
            si.verify_user_integrity = original_verify


def test_hydrate_session_must_change_password_false():
    _db()
    from nucleo.auth import _hydrate_session_from_server_row

    with _app().test_request_context("/"):
        session.clear()
        session["sid"] = "sid123"
        row = {"username": "admin", "funcionario_id": None, "channel": "web", "client_name": ""}
        assert _hydrate_session_from_server_row(row, via="cookie", presented_token="sid123") is True
        assert session.get("must_change_password") is False


# ---------------------------------------------------------------------------
# extract_bearer_token / _bearer_header_present
# ---------------------------------------------------------------------------


def test_extract_bearer_token_casos_invalidos():
    from nucleo.auth import extract_bearer_token

    with _app().test_request_context("/"):
        request.headers = {}
        assert extract_bearer_token() is None
        request.headers = {"Authorization": "Bearer"}
        assert extract_bearer_token() is None
        request.headers = {"Authorization": "Bearer  "}
        assert extract_bearer_token() is None
        request.headers = {"Authorization": "Basic xyz"}
        assert extract_bearer_token() is None
        request.headers = {"Authorization": "bearer token-valido"}
        assert extract_bearer_token() == "token-valido"
        request.headers = {"Authorization": "BEARER TOKEN"}
        assert extract_bearer_token() == "TOKEN"


def test_bearer_header_present():
    from nucleo.auth import _bearer_header_present

    with _app().test_request_context("/"):
        request.headers = {}
        assert _bearer_header_present() is False
        request.headers = {"Authorization": "Bearer token"}
        assert _bearer_header_present() is True
        request.headers = {"Authorization": "bearer token"}
        assert _bearer_header_present() is True
        request.headers = {"Authorization": "BEARER token"}
        assert _bearer_header_present() is True
        request.headers = {"Authorization": "Basic xyz"}
        assert _bearer_header_present() is False


# ---------------------------------------------------------------------------
# _expired_cookie_session_response
# ---------------------------------------------------------------------------


def test_expired_cookie_session_response_ramos():
    from flask import Response

    from nucleo.auth import _expired_cookie_session_response

    with _app().test_request_context("/"):
        request.path = "/api/ponto"
        resp = _expired_cookie_session_response()
        # api_error devolve (jsonify(...), 401), nao um Response solto.
        assert isinstance(resp, tuple)
        assert resp[1] == 401

    with _app().test_request_context("/"):
        request.path = "/app/funcionario/1"
        resp = _expired_cookie_session_response()
        assert isinstance(resp, Response)
        assert resp.status_code == 302
        assert "/login" in resp.location

    with _app().test_request_context("/"):
        request.path = "/dashboard"
        resp = _expired_cookie_session_response()
        assert isinstance(resp, Response)
        assert resp.status_code == 302
        assert "/login" in resp.location


# ---------------------------------------------------------------------------
# _enforce_password_change
# ---------------------------------------------------------------------------


def test_enforce_password_change_ramos():
    _db()
    from nucleo.auth import _enforce_password_change

    with _app().test_request_context("/"):
        # super admin sem must_change_password -> None
        session.clear()
        session["logged_in"] = True
        session["username"] = "admin"
        session["must_change_password"] = False
        assert _enforce_password_change() is None

    with _app().test_request_context("/"):
        # nao-super-admin -> None mesmo com must_change_password
        session.clear()
        session["logged_in"] = True
        session["username"] = "gestor"
        session["role"] = "admin"
        session["must_change_password"] = True
        assert _enforce_password_change() is None

    with _app().test_request_context("/"):
        # super admin com must_change_password + rota proibida -> 428 API
        session.clear()
        session["logged_in"] = True
        session["username"] = "admin"
        # is_super_admin() exige role admin ALEM do username reservado; sem isto
        # a funcao retorna None e o ramo de 428 nao seria exercitado.
        session["role"] = "admin"
        session["must_change_password"] = True
        request.path = "/api/ponto"
        resp = _enforce_password_change()
        assert isinstance(resp, tuple)
        assert resp[1] == 428

    with _app().test_request_context("/"):
        # super admin com must_change_password + rota permitida -> None
        session.clear()
        session["logged_in"] = True
        session["username"] = "admin"
        session["must_change_password"] = True
        request.path = "/conta/seguranca"
        assert _enforce_password_change() is None


# ---------------------------------------------------------------------------
# is_admin / is_super_admin / can_change_privileged_role / can_delegate_permissions
# ---------------------------------------------------------------------------


def test_admin_e_super_admin():
    from nucleo.auth import can_change_privileged_role, can_delegate_permissions, is_admin, is_super_admin

    with _app().test_request_context("/"):
        session.clear()
        session["role"] = "admin"
        assert is_admin() is True
        session["username"] = "admin"
        assert is_super_admin() is True
        session["username"] = "gestor"
        assert is_super_admin() is False

    with _app().test_request_context("/"):
        session.clear()
        session["role"] = "padrao"
        assert is_admin() is False

    with _app().test_request_context("/"):
        session.clear()
        session["role"] = "admin"
        assert can_change_privileged_role("admin", "padrao") is True
        assert can_change_privileged_role("padrao", "admin") is True
        session["role"] = "padrao"
        assert can_change_privileged_role("padrao", "admin") is False

    with _app().test_request_context("/"):
        session.clear()
        session["role"] = "admin"
        assert can_delegate_permissions(["ponto.view"]) is True
        session["role"] = "padrao"
        # nao-admin delega -> False (o getter de perms nao importa)
        assert can_delegate_permissions(["ponto.view"]) is False


# ---------------------------------------------------------------------------
# get_session_funcionario_id
# ---------------------------------------------------------------------------


def test_get_session_funcionario_id_invalidos():
    from nucleo.auth import get_session_funcionario_id

    with _app().test_request_context("/"):
        for v in (None, "", 0, "0", "abc"):
            session.clear()
            session["funcionario_id"] = v
            assert get_session_funcionario_id() is None


# ---------------------------------------------------------------------------
# is_portal_employee / portal_home_url / redirect_to_portal
# ---------------------------------------------------------------------------


def test_is_portal_employee():
    from nucleo.auth import get_session_funcionario_id, is_portal_employee

    with _app().test_request_context("/"):
        session.clear()
        assert is_portal_employee() is False
        session["logged_in"] = True
        session["role"] = "admin"
        assert is_portal_employee() is False
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        assert is_portal_employee() is True
        assert get_session_funcionario_id() == 1

    with _app().test_request_context("/"):
        session.clear()
        session["logged_in"] = True
        session["role"] = "padrao"
        session["funcionario_id"] = "0"
        assert is_portal_employee() is False


def test_portal_home_url_e_redirect():
    from flask import Response

    from nucleo.auth import portal_home_url, redirect_to_portal

    with _app().test_request_context("/"):
        session.clear()
        assert portal_home_url() is None
        assert isinstance(redirect_to_portal(), Response)
        session["logged_in"] = True
        session["funcionario_id"] = 42
        url = portal_home_url()
        assert "/app/funcionario/42" in url
        resp = redirect_to_portal()
        assert resp.status_code == 302
        assert "/app/funcionario/42" in resp.location


# ---------------------------------------------------------------------------
# try_authenticate_bearer (com doubles de sessoes_model)
# ---------------------------------------------------------------------------


def test_try_authenticate_bearer_sem_header():
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/"):
        request.headers = {}
        assert try_authenticate_bearer() is False


def test_try_authenticate_bearer_token_invalido_revogado(monkeypatch):
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/"):
        request.headers = {"Authorization": "Bearer token123"}

        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: None)
        assert try_authenticate_bearer() is False

        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: False)
        assert try_authenticate_bearer() is False

        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: None)
        assert try_authenticate_bearer() is False


def test_try_authenticate_bearer_username_diverge(monkeypatch):
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/"):
        request.headers = {"Authorization": "Bearer token123"}
        session["username"] = "outro"

        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "admin"})
        monkeypatch.setattr(sm, "touch_session", lambda t: True)
        assert try_authenticate_bearer() is False


def test_try_authenticate_bearer_touch_session_false(monkeypatch):
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/"):
        request.headers = {"Authorization": "Bearer token123"}
        session.clear()

        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "admin", "funcionario_id": None, "role": "padrao", "profile_key": "", "must_change_password": 0})
        monkeypatch.setattr(sm, "touch_session", lambda t: False)
        assert try_authenticate_bearer() is False
        # session deve ter sido limpa
        assert "logged_in" not in session


# ---------------------------------------------------------------------------
# _revoke_cookie_session
# ---------------------------------------------------------------------------


def test_revoke_cookie_session_sem_sid_ou_username():
    from nucleo.auth import _revoke_cookie_session

    # Path /api/: a rejeicao devolve (response, 401). Em "/" o contrato seria um
    # redirect 302 para o login, nao uma tupla com status.
    with _app().test_request_context("/api/ponto"):
        session.clear()
        resp = _revoke_cookie_session()
        assert resp is not None
        assert resp[1] == 401

    with _app().test_request_context("/api/ponto"):
        session.clear()
        session["sid"] = "sid123"
        resp = _revoke_cookie_session()
        assert resp is not None
        assert resp[1] == 401


def test_revoke_cookie_session_revogada(monkeypatch):
    import modelos.sessoes_model as sm
    from nucleo.auth import _revoke_cookie_session

    with _app().test_request_context("/api/ponto"):
        session.clear()
        session["sid"] = "sid123"
        session["username"] = "admin"
        monkeypatch.setattr(sm, "is_session_active", lambda s: False)
        resp = _revoke_cookie_session()
        assert resp is not None
        assert resp[1] == 401


def test_revoke_cookie_session_usuario_sem_integridade(monkeypatch):
    import modelos.sessoes_model as sm
    import nucleo.auth as auth
    from nucleo.auth import _revoke_cookie_session

    with _app().test_request_context("/api/ponto"):
        session.clear()
        session["sid"] = "sid123"
        session["username"] = "admin"
        monkeypatch.setattr(sm, "is_session_active", lambda s: True)
        monkeypatch.setattr(auth, "_load_verified_user_row", lambda u: None)
        resp = _revoke_cookie_session()
        assert resp is not None
        assert resp[1] == 401


def test_revoke_cookie_session_touch_false(monkeypatch):
    import modelos.sessoes_model as sm
    from nucleo.auth import _revoke_cookie_session

    with _app().test_request_context("/api/ponto"):
        session.clear()
        session["sid"] = "sid123"
        session["username"] = "admin"
        session["funcionario_id"] = None
        session["auth_channel"] = "web"
        session["client_name"] = ""
        monkeypatch.setattr(sm, "is_session_active", lambda s: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "admin"})
        monkeypatch.setattr(sm, "touch_session", lambda s: False)
        resp = _revoke_cookie_session()
        assert resp is not None
        assert resp[1] == 401


def test_revoke_cookie_session_excecao_503(monkeypatch):
    import modelos.sessoes_model as sm
    from nucleo.auth import _revoke_cookie_session

    with _app().test_request_context("/api/ponto"):
        session.clear()
        session["sid"] = "sid123"
        session["username"] = "admin"
        monkeypatch.setattr(sm, "is_session_active", lambda s: (_ for _ in ()).throw(RuntimeError("db")))
        resp = _revoke_cookie_session()
        assert resp is not None
        assert resp[1] == 503


# ---------------------------------------------------------------------------
# _session_unavailable_response
# ---------------------------------------------------------------------------


def test_session_unavailable_response():
    from nucleo.auth import _session_unavailable_response

    with _app().test_request_context("/"):
        request.path = "/api/ponto"
        resp = _session_unavailable_response()
        assert isinstance(resp, tuple)
        assert resp[1] == 503

    with _app().test_request_context("/"):
        request.path = "/dashboard"
        resp = _session_unavailable_response()
        assert isinstance(resp, tuple)
        assert resp[1] == 503


# ---------------------------------------------------------------------------
# login_required: Bearer prioridade, 401, 428, redirect portal
# ---------------------------------------------------------------------------


def test_login_required_bearer_prioridade(monkeypatch):
    import modelos.sessoes_model as sm
    from nucleo.auth import login_required

    app = _app()

    @login_required
    def _view():
        return "OK"

    with app.test_request_context("/api/ponto", headers={"Authorization": "Bearer token123"}):
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "admin", "funcionario_id": None, "role": "padrao", "profile_key": "", "must_change_password": 0})
        monkeypatch.setattr(sm, "touch_session", lambda t: True)
        resp = _view()
        assert resp == "OK"


def test_login_required_bearer_invalido_401(monkeypatch):
    import modelos.sessoes_model as sm
    from nucleo.auth import login_required

    app = _app()

    @login_required
    def _view():
        return "OK"

    with app.test_request_context("/api/ponto", headers={"Authorization": "Bearer ruim"}):
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: None)
        resp = _view()
        assert isinstance(resp, tuple)
        assert resp[1] == 401


# ---------------------------------------------------------------------------
# permission_required / admin_required: negado, portal redirect
# ---------------------------------------------------------------------------


def test_permission_required_sem_permissao():
    _db()
    from nucleo.auth import permission_required, utc_now_iso

    app = _app()

    @permission_required("ponto.import")
    def _view():
        return "OK"

    with app.test_request_context("/api/ponto"):
        session.clear()
        session["logged_in"] = True
        session["username"] = "user"
        session["role"] = "padrao"
        session["permissions"] = []
        # sid persistido + last_activity: sem eles login_required rejeita com 401
        # antes de avaliar a permissao, e o alvo deste teste (403) nao ocorre.
        session["sid"] = _sessao_real("user")
        session["last_activity"] = utc_now_iso()
        resp = _view()
        assert isinstance(resp, tuple)
        assert resp[1] == 403


def test_admin_required_portal_employee_redirect():
    _db()
    from nucleo.auth import admin_required, utc_now_iso

    app = _app()

    @admin_required
    def _view():
        return "OK"

    # Path de pagina (nao /api/): para funcionario do portal o contrato e o
    # redirect para a home dele; em /api/ a resposta seria 403 JSON. O retorno
    # de redirect() e um Response, nao uma tupla (response, status).
    with app.test_request_context("/dashboard"):
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = _sessao_real("func", funcionario_id=1)
        session["last_activity"] = utc_now_iso()
        resp = _view()
        assert resp.status_code == 302
        assert "/app/funcionario/1" in resp.location


def test_admin_required_admin_acesso():
    _db()
    from nucleo.auth import admin_required, utc_now_iso

    app = _app()

    @admin_required
    def _view():
        return "OK"

    with app.test_request_context("/api/admin"):
        session.clear()
        session["logged_in"] = True
        session["username"] = "admin"
        session["role"] = "admin"
        session["sid"] = _sessao_real("admin", role="admin")
        session["last_activity"] = utc_now_iso()
        resp = _view()
        assert resp == "OK"


# ---------------------------------------------------------------------------
# _api_unauthorized / access_denied
# ---------------------------------------------------------------------------


def test_api_unauthorized_e_access_denied():
    from nucleo.auth import _api_unauthorized, access_denied

    with _app().test_request_context("/"):
        request.path = "/api/ponto"
        resp = _api_unauthorized("msg", "err")
        # api_error devolve (jsonify(...), 401).
        assert isinstance(resp, tuple)
        assert resp[1] == 401

    with _app().test_request_context("/"):
        resp = access_denied("msg")
        assert isinstance(resp, tuple)
        assert resp[1] == 403
