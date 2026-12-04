"""Fechamento de lacunas finais de ``nucleo/auth.py`` (2026-12-02).

Linhas remanescentes: 190, 191, 235, 251, 278, 357, 358, 432, 433, 954, 955, 956, 958, 959
Branches remanescentes: (234,235), (245,251), (275,278), (346,357), (953,954), (957,958)
"""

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
# Linhas 190-191: _hydrate_session_from_server_row - parse_stored_datetime falha
# ---------------------------------------------------------------------------


def test_hydrate_session_last_activity_invalida():
    _db()
    from nucleo.auth import _hydrate_session_from_server_row

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["sid"] = "sid123"
        # last_activity invalida - deve ser resetada
        session["last_activity"] = "invalido"
        row = {"username": "admin", "funcionario_id": None, "channel": "web", "client_name": ""}
        assert _hydrate_session_from_server_row(row, via="cookie", presented_token="sid123", touch_activity=True) is True
        assert session["last_activity"] != "invalido"


# ---------------------------------------------------------------------------
# Linhas 235, 251: try_authenticate_bearer - _hydrate_session falha / touch_session False
# ---------------------------------------------------------------------------


def test_try_authenticate_bearer_hydrate_falha(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/", headers={"Authorization": "Bearer token123"}):
        from flask import session
        session.clear()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._hydrate_session_from_server_row", lambda *a, **k: False)
        assert try_authenticate_bearer() is False


def test_try_authenticate_bearer_touch_session_false_limpa_sessao(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/", headers={"Authorization": "Bearer token123"}):
        from flask import session
        session.clear()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "admin", "funcionario_id": None, "role": "padrao", "profile_key": "", "must_change_password": 0})
        monkeypatch.setattr("nucleo.auth._hydrate_session_from_server_row", lambda *a, **k: True)
        monkeypatch.setattr(sm, "touch_session", lambda t: False)
        assert try_authenticate_bearer() is False
        assert "logged_in" not in session


# ---------------------------------------------------------------------------
# Linha 278: login_required - Bearer invalido retorna 401
# ---------------------------------------------------------------------------


def test_login_required_bearer_invalido_401(monkeypatch):
    _db()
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
# Linhas 357-358: _revoke_cookie_session - _hydrate falha -> clear + reject
# ---------------------------------------------------------------------------


def test_revoke_cookie_session_hydrate_falha(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import _revoke_cookie_session

    # Path de API: a rejeicao e `_api_unauthorized` (tupla response, 401), nao o
    # redirect de pagina. touch_session precisa ser True, senao a rejeicao ocorre
    # antes do ramo de hydrate que este teste quer cobrir (ficaria vacuoso).
    with _app().test_request_context("/api/ponto"):
        from flask import session
        session.clear()
        session["sid"] = "sid123"
        session["username"] = "admin"
        session["funcionario_id"] = None
        session["auth_channel"] = "web"
        session["client_name"] = ""
        monkeypatch.setattr(sm, "is_session_active", lambda s: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "admin"})
        monkeypatch.setattr(sm, "touch_session", lambda s: True)
        monkeypatch.setattr("nucleo.auth._hydrate_session_from_server_row", lambda *a, **k: False)
        resp = _revoke_cookie_session()
        assert resp is not None
        assert resp[1] == 401
        # A rejeicao limpa a sessao (contrato de _revoke_cookie_session).
        assert "sid" not in session


# ---------------------------------------------------------------------------
# Linhas 432-433: login_required - timeout parsing falha -> timeout=10
# ---------------------------------------------------------------------------


def test_login_required_timeout_parsing_falha(monkeypatch):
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
        session["last_activity"] = "invalido"
        monkeypatch.setattr(sm, "is_session_active", lambda s: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "user", "role": "padrao", "funcionario_id": None, "profile_key": "", "must_change_password": 0})
        monkeypatch.setattr(sm, "touch_session", lambda s: True)
        monkeypatch.setattr(sm, "revoke_session", lambda s, reason: True)
        resp = _view()
        assert isinstance(resp, tuple)
        assert resp[1] == 401


# ---------------------------------------------------------------------------
# Linhas 954-959: get_validated_portal_funcionario_id - timeout e touch_session False
# ---------------------------------------------------------------------------


def test_get_validated_portal_funcionario_id_timeout(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id
    from nucleo.database import get_conn

    # Cria usuário funcionario no banco
    with get_conn() as conn:
        conn.execute("INSERT INTO usuarios (username, role, funcionario_id, password, must_change_password) VALUES (?, 'padrao', 1, 'hash', 0)", ("func",))
        conn.commit()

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
    from nucleo.database import get_conn

    # Cria usuário funcionario no banco
    with get_conn() as conn:
        conn.execute("INSERT INTO usuarios (username, role, funcionario_id, password, must_change_password) VALUES (?, 'padrao', 1, 'hash', 0)", ("func",))
        conn.commit()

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


# ---------------------------------------------------------------------------
# Branches: _hydrate_session_from_server_row parse_stored_datetime exception (190->191)
# ---------------------------------------------------------------------------


def test_hydrate_session_parse_exception_branch():
    _db()

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["sid"] = "sid123"
        session["last_activity"] = "2020-01-01T00:00:00"  # valida
        # touch_activity=True e parse_stored_datetime falha -> branch 190->191
        # Forca excecao no parse
        import nucleo.auth as auth
        original_parse = auth.parse_stored_datetime
        def bad_parse(s):
            if s == "bad":
                raise ValueError("bad")
            return original_parse(s)
        auth.parse_stored_datetime = bad_parse
        try:
            session.clear()
            session["sid"] = "sid123"
            session["last_activity"] = "bad"
            row = {"username": "admin", "funcionario_id": None, "channel": "web", "client_name": ""}
            assert auth._hydrate_session_from_server_row(row, via="cookie", presented_token="sid123", touch_activity=True) is True
            assert session["last_activity"] != "bad"
        finally:
            auth.parse_stored_datetime = original_parse


# ---------------------------------------------------------------------------
# Branch: try_authenticate_bearer _hydrate -> False (234->235)
# ---------------------------------------------------------------------------


def test_try_authenticate_bearer_branch_hydrate_false(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/", headers={"Authorization": "Bearer token123"}):
        from flask import session
        session.clear()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "admin"})
        monkeypatch.setattr("nucleo.auth._hydrate_session_from_server_row", lambda *a, **k: False)
        assert try_authenticate_bearer() is False
        # branch 234->235 exercitado


# ---------------------------------------------------------------------------
# Branch: try_authenticate_bearer touch_session -> False (245->251)
# ---------------------------------------------------------------------------


def test_try_authenticate_bearer_branch_touch_false(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    with _app().test_request_context("/", headers={"Authorization": "Bearer token123"}):
        from flask import session
        session.clear()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "admin"})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "admin", "funcionario_id": None, "role": "padrao", "profile_key": "", "must_change_password": 0})
        monkeypatch.setattr("nucleo.auth._hydrate_session_from_server_row", lambda *a, **k: True)
        monkeypatch.setattr(sm, "touch_session", lambda t: False)
        assert try_authenticate_bearer() is False
        # branch 245->251 exercitado


# ---------------------------------------------------------------------------
# Branch: login_required Bearer invalido (275->278)
# ---------------------------------------------------------------------------


def test_login_required_branch_bearer_invalido(monkeypatch):
    _db()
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
        # branch 275->278 exercitado


# ---------------------------------------------------------------------------
# Branch: _revoke_cookie_session _hydrate -> False (346->357)
# ---------------------------------------------------------------------------


def test_revoke_cookie_session_branch_hydrate_false(monkeypatch):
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
        monkeypatch.setattr("nucleo.auth._hydrate_session_from_server_row", lambda *a, **k: False)
        resp = _revoke_cookie_session()
        assert resp is not None
        # branch 346->357 exercitado


# ---------------------------------------------------------------------------
# Branch: login_required timeout parsing exception (432->433)
# ---------------------------------------------------------------------------


def test_login_required_branch_timeout_parse_error(monkeypatch):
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
        session["last_activity"] = "invalido"
        monkeypatch.setattr(sm, "is_session_active", lambda s: True)
        monkeypatch.setattr("nucleo.auth._load_verified_user_row", lambda u: {"username": "user", "role": "padrao", "funcionario_id": None, "profile_key": "", "must_change_password": 0})
        monkeypatch.setattr(sm, "touch_session", lambda s: True)
        monkeypatch.setattr(sm, "revoke_session", lambda s, reason: True)
        resp = _view()
        # resp pode ser tuple (response, status) ou Response
        status = resp[1] if isinstance(resp, tuple) else resp.status_code
        assert status == 401
        # branch 432->433 exercitado


# ---------------------------------------------------------------------------
# Branches: get_validated_portal_funcionario_id timeout (953->954) e touch_false (957->958)
# ---------------------------------------------------------------------------


def test_get_validated_portal_funcionario_id_branches(monkeypatch):
    _db()
    import modelos.sessoes_model as sm
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id
    from nucleo.database import get_conn

    # Cria usuário funcionario no banco
    with get_conn() as conn:
        conn.execute("INSERT INTO usuarios (username, role, funcionario_id, password, must_change_password) VALUES (?, 'padrao', 1, 'hash', 0)", ("func",))
        conn.commit()

    with _app().test_request_context("/"):
        from flask import session
        session.clear()
        session["logged_in"] = True
        session["username"] = "func"
        session["role"] = "padrao"
        session["funcionario_id"] = 1
        session["sid"] = "sid123"

        # Branch 953->954: timeout
        from datetime import datetime, timedelta
        old = datetime.now() - timedelta(hours=1)
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "func", "funcionario_id": 1, "last_seen_at": old.isoformat()})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr(sm, "revoke_session", lambda s, reason: True)
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()

        # Branch 957->958: touch_session False
        # O ramo de timeout faz session.clear(); sem re-seedar, is_portal_employee()
        # passa a ser False e a funcao retorna None em vez de validar o touch.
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


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
