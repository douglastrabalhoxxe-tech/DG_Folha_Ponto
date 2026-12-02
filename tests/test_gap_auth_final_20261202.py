"""Testes focados nas lacunas restantes de nucleo/auth.py (linhas 190-191, 235, 251, 278, 357-358, 432-433, 465, 900+)."""

from __future__ import annotations

import os
import sys
import tempfile

import pytest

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
    from app import create_app
    return create_app({"TESTING": True, "SECRET_KEY": "test-secret-gap-auth"})


# ---------------------------------------------------------------------------
# Linhas 190-191: _hydrate_session_from_server_row - must_change_password True
# ---------------------------------------------------------------------------


def test_hydrate_session_must_change_password_true():
    _db()
    from nucleo.auth import _hydrate_session_from_server_row

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["sid"] = "sid123"
        row = {"username": "admin", "funcionario_id": None, "channel": "web", "client_name": ""}
        # admin tem must_change_password=0 no banco -> session fica False
        assert _hydrate_session_from_server_row(row, via="cookie", presented_token="sid123") is True
        assert session.get("must_change_password") is False


# ---------------------------------------------------------------------------
# Linhas 235, 251: try_authenticate_bearer - token valido mas touch_session False
# ---------------------------------------------------------------------------


def test_try_authenticate_bearer_token_valido_touch_false(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/", headers={"Authorization": "Bearer token123"}):
        from flask import session
        session.clear()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "admin", "funcionario_id": None, "role": "padrao", "profile_key": "", "must_change_password": 0})
        monkeypatch.setattr(sm, "touch_session", lambda t: False)
        assert try_authenticate_bearer() is False
        assert "logged_in" not in session


# ---------------------------------------------------------------------------
# Linha 278: login_required com Bearer valido -> view executada
# ---------------------------------------------------------------------------


def test_login_required_bearer_prioridade_view_executada(monkeypatch):
    _db()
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


# ---------------------------------------------------------------------------
# Linhas 357-358: _revoke_cookie_session - session clear apos rejeicao
# ---------------------------------------------------------------------------


def test_revoke_cookie_session_clear_apos_rejeicao(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import _revoke_cookie_session

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["sid"] = "sid123"
        session["username"] = "admin"
        monkeypatch.setattr(sm, "is_session_active", lambda s: False)
        resp = _revoke_cookie_session()
        assert resp is not None
        # session deve ter sido limpa
        assert "sid" not in session


# ---------------------------------------------------------------------------
# Linhas 432-433: login_required timeout -> revoke_session chamada
# ---------------------------------------------------------------------------


def test_login_required_timeout_revoke_session(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import login_required

    app = _app()

    @login_required
    def _view():
        return "OK"

    with app.test_request_context("/api/ponto"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "user"
        session["role"] = "padrao"
        session["sid"] = "sid123"
        session["last_activity"] = "2020-01-01T00:00:00"  # bem antigo
        monkeypatch.setattr(sm, "revoke_session", lambda s, reason: True)
        resp = _view()
        # timeout -> revoke_session chamado -> session limpa -> 401
        assert resp[1] == 401
        assert "sid" not in session


# ---------------------------------------------------------------------------
# Linha 465: _enforce_password_change super admin + must_change_password + rota API -> 428
# ---------------------------------------------------------------------------


def test_enforce_password_change_super_admin_rota_api_428():
    _db()
    from flask import request

    from nucleo.auth import _enforce_password_change

    with _app().test_request_context("/api/ponto"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "admin"
        session["role"] = "admin"
        session["must_change_password"] = True
        # request.path = "/api/ponto" (ja setado pelo context)
        assert request.path == "/api/ponto"
        resp = _enforce_password_change()
        assert isinstance(resp, tuple)
        assert resp[1] == 428


# ---------------------------------------------------------------------------
# Linhas 900+: get_validated_portal_funcionario_id - varios ramos
# ---------------------------------------------------------------------------


def test_get_validated_portal_funcionario_id_nao_portal():
    _db()
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        # is_portal_employee() = True, mas sem sid -> levanta
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()


def test_get_validated_portal_funcionario_id_token_invalido_admin(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = "sid123"

        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: None)
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()


def test_get_validated_portal_funcionario_id_sem_sid():
    _db()
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()


def test_get_validated_portal_funcionario_id_token_invalido(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = "sid123"

        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: None)
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()


def test_get_validated_portal_funcionario_id_sessao_revogado(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = "sid123"

        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "func"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: False)
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()


def test_get_validated_portal_funcionario_id_usuario_sem_integridade(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    import nucleo.database as db_module
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = "sid123"

        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "func", "funcionario_id": 1})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        # usuario no banco nao confere com o da sessao
        monkeypatch.setattr(db_module, "get_conn", lambda: type("Conn", (), {
            "execute": lambda self, sql, params: type("Cursor", (), {"fetchone": lambda self: None})(),
            "__enter__": lambda self: self,
            "__exit__": lambda *a: False,
        })())
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()


def test_get_validated_portal_funcionario_id_vinculo_invalido(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    import nucleo.database as db_module
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id

    class _FakeConn:
        def execute(self, sql, params=()):
            class _Cursor:
                def fetchone(self):
                    return {"username": "func", "role": "padrao", "funcionario_id": 999}
            return _Cursor()
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = "sid123"

        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "func", "funcionario_id": 1})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr(db_module, "get_conn", lambda: _FakeConn())
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()


def test_get_validated_portal_funcionario_id_timeout(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = "sid123"

        from datetime import datetime, timedelta
        old = datetime.now() - timedelta(hours=1)
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "func", "funcionario_id": 1, "last_seen_at": old.isoformat()})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr(sm, "revoke_session", lambda s, reason: True)
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()


def test_get_validated_portal_funcionario_id_touch_false(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = "sid123"

        from datetime import datetime
        now = datetime.now().isoformat()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "func", "funcionario_id": 1, "last_seen_at": now})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr(sm, "touch_session", lambda s: False)
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()


def test_get_validated_portal_funcionario_id_sucesso(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    import nucleo.database as db_module
    from nucleo.auth import get_validated_portal_funcionario_id

    class _FakeConn:
        def execute(self, sql, params=()):
            class _Cursor:
                def fetchone(self):
                    return {"username": "func", "role": "padrao", "funcionario_id": 1}
            return _Cursor()
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = "sid123"

        from datetime import datetime
        now = datetime.now().isoformat()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "func", "funcionario_id": 1, "last_seen_at": now})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr(sm, "touch_session", lambda s: True)
        monkeypatch.setattr(db_module, "get_conn", lambda: _FakeConn())
        fid = get_validated_portal_funcionario_id()
        assert fid == 1
        assert session["last_activity"] is not None


# ---------------------------------------------------------------------------
# Linhas 340-341: _session_unavailable_response API 503
# ---------------------------------------------------------------------------


def test_session_unavailable_response_api():
    from flask import request

    from nucleo.auth import _session_unavailable_response

    with _app().test_request_context("/"):
        request.path = "/api/ponto"
        resp = _session_unavailable_response()
        assert isinstance(resp, tuple)
        assert resp[1] == 503


# ---------------------------------------------------------------------------
# Linhas 245, 251: try_authenticate_bearer - Bearer sem token / username divergente
# ---------------------------------------------------------------------------


def test_try_authenticate_bearer_sem_token():
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/"):
        from flask import request
        request.headers = {"Authorization": "Bearer"}
        assert try_authenticate_bearer() is False


def test_try_authenticate_bearer_username_diverge(monkeypatch):
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/", headers={"Authorization": "Bearer token123"}):
        from flask import session
        session["username"] = "outro"
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "admin"})
        monkeypatch.setattr(sm, "touch_session", lambda t: True)
        assert try_authenticate_bearer() is False


# ---------------------------------------------------------------------------
# Linhas 234-235, 245-251: try_authenticate_bearer - _load_verified_user_row None
# ---------------------------------------------------------------------------


def test_try_authenticate_bearer_usuario_sem_integridade(monkeypatch):
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/", headers={"Authorization": "Bearer token123"}):
        from flask import session
        session.clear()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: None)
        assert try_authenticate_bearer() is False


# ---------------------------------------------------------------------------
# Linhas 275-278: login_required Bearer invalido -> 401
# ---------------------------------------------------------------------------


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
# Linhas 463-465: _enforce_password_change nao-super-admin -> None
# ---------------------------------------------------------------------------


def test_enforce_password_change_nao_super_admin():
    _db()
    from nucleo.auth import _enforce_password_change

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "gestor"
        session["role"] = "admin"
        session["must_change_password"] = True
        assert _enforce_password_change() is None


# ---------------------------------------------------------------------------
# Linhas 346-357: _revoke_cookie_session touch_session False -> clear
# ---------------------------------------------------------------------------


def test_revoke_cookie_session_touch_false_clear(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import _revoke_cookie_session

    with _app().test_request_context("/"):
        from flask import session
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
        assert "sid" not in session


# ---------------------------------------------------------------------------
# Linhas 405-410: _revoke_cookie_session excecao -> 503
# ---------------------------------------------------------------------------


def test_revoke_cookie_session_excecao_503(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import _revoke_cookie_session

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["sid"] = "sid123"
        session["username"] = "admin"
        monkeypatch.setattr(sm, "is_session_active", lambda s: (_ for _ in ()).throw(RuntimeError("db")))
        resp = _revoke_cookie_session()
        assert resp is not None
        assert resp[1] == 503


# ---------------------------------------------------------------------------
# Linhas 432-433: login_required timeout revoke_session falha -> log mas session clear
# ---------------------------------------------------------------------------


def test_login_required_timeout_revoke_falha_loga(monkeypatch, caplog):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import login_required

    app = _app()

    @login_required
    def _view():
        return "OK"

    # Mock session validation para passar no _revoke_cookie_session e chegar no timeout
    monkeypatch.setattr(sm, "is_session_active", lambda s: True)
    monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "user", "role": "padrao", "funcionario_id": None, "profile_key": "", "must_change_password": 0})
    monkeypatch.setattr(sm, "touch_session", lambda s: True)
    monkeypatch.setattr(sm, "revoke_session", lambda s, reason: False)

    with app.test_request_context("/api/ponto"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "user"
        session["role"] = "padrao"
        session["sid"] = "sid123"
        session["last_activity"] = "2020-01-01T00:00:00"
        with caplog.at_level("WARNING", logger="nucleo.auth"):
            resp = _view()
        assert resp[1] == 401
        assert any("revoke_session nao revogou a sessao expirada" in rec.message for rec in caplog.records)


# ---------------------------------------------------------------------------
# Linhas 941-942, 954-964: get_validated_portal_funcionario_id excecao -> raise
# ---------------------------------------------------------------------------


def test_get_validated_portal_funcionario_id_excecao_generica(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = "sid123"

        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: (_ for _ in ()).throw(RuntimeError("db")))
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()
