"""Testes focados para fechar gaps de nucleo/auth.py.

Cobertura alvo: controller + workers combinados (union_gaps.py).
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "A" * 32)
os.environ.setdefault("FOLHA_PONTO_HMAC_KEY", "B" * 32)


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _app():
    from app import create_app
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


# ============================================================================
# nucleo/auth.py  L[235,258,259,260,278,432,433,954,955,956] B[(234,235),(275,278),(953,954)]
# ============================================================================

def test_try_authenticate_bearer_username_vazio_rejeita(tmp_path, monkeypatch):
    _db(tmp_path)
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    app = _app()

    with app.test_request_context("/", headers={"Authorization": "Bearer token123"}):
        from flask import session
        session.clear()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": ""})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        assert try_authenticate_bearer() is False


def test_try_authenticate_bearer_exception_retorna_false(tmp_path, monkeypatch):
    _db(tmp_path)
    import modelos.sessoes_model as sm
    from nucleo.auth import try_authenticate_bearer

    app = _app()

    with app.test_request_context("/", headers={"Authorization": "Bearer token123"}):
        from flask import session
        session.clear()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: (_ for _ in ()).throw(RuntimeError("boom")))
        assert try_authenticate_bearer() is False


def test_login_required_timeout_parsing_falha_cobre_432_433(tmp_path, monkeypatch):
    _db(tmp_path)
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


def test_get_validated_portal_funcionario_id_timeout_cobre_954_955_956(tmp_path, monkeypatch):
    _db(tmp_path)
    import modelos.sessoes_model as sm
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id
    from nucleo.database import get_conn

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

        old = datetime.now() - timedelta(hours=1)
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "func", "funcionario_id": 1, "last_seen_at": old.isoformat()})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr(sm, "revoke_session", lambda s, reason: True)
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()


def test_get_validated_portal_funcionario_id_touch_false_cobre_957_959(tmp_path, monkeypatch):
    _db(tmp_path)
    import modelos.sessoes_model as sm
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id
    from nucleo.database import get_conn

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

        now = datetime.now()
        monkeypatch.setattr(sm, "get_session_row_by_token", lambda t: {"username": "func", "funcionario_id": 1, "last_seen_at": now.isoformat()})
        monkeypatch.setattr(sm, "is_access_token_valid", lambda r: True)
        monkeypatch.setattr(sm, "revoke_session", lambda s, reason: True)
        monkeypatch.setattr(sm, "touch_session", lambda s: False)
        with pytest.raises(PortalSessionInvalidError):
            get_validated_portal_funcionario_id()
