"""Testes focados para fechar gaps de rotas/funcionarios_rotas.py.

Cobertura alvo: controller + workers combinados (union_gaps.py).
"""

import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "A" * 32)
os.environ.setdefault("FOLHA_PONTO_HMAC_KEY", "B" * 32)


def _db(tmp_path):
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()


def _make_test_app(tmp_path):
    """Cria app com rotas de funcionarios registradas."""
    from app import create_app
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    return app


# ============================================================================
# rotas/funcionarios_rotas.py  L[1761,2712,2723,2783] B[(1760,1761),(2711,2712),(2722,2723),(2782,2783)]
# ============================================================================

def test_portal_funcionario_admin_redirect(tmp_path):
    _db(tmp_path)
    app = _make_test_app(tmp_path)
    app.config["WTF_CSRF_ENABLED"] = False

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "admin"
            sess["role"] = "admin"
            sess["sid"] = "sid123"

        resp = client.get("/app/funcionario")
        # Admin deve ser redirecionado para facial admin
        assert resp.status_code == 302


def test_portal_funcionario_sem_fid_redirect_login(tmp_path):
    _db(tmp_path)
    app = _make_test_app(tmp_path)
    app.config["WTF_CSRF_ENABLED"] = False

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "user"
            sess["role"] = "padrao"
            sess["funcionario_id"] = None
            sess["sid"] = "sid123"

        resp = client.get("/app/funcionario")
        # Sem funcionario_id deve redirecionar para login
        assert resp.status_code == 302


def test_avisos_portal_page_portal_employee_redirect(tmp_path):
    _db(tmp_path)
    app = _make_test_app(tmp_path)
    app.config["WTF_CSRF_ENABLED"] = False

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "user"
            sess["role"] = "padrao"
            sess["funcionario_id"] = 1
            sess["sid"] = "sid123"

        with patch("rotas.funcionarios_rotas.is_portal_employee", return_value=True):
            resp = client.get("/avisos-portal")
            assert resp.status_code == 302


def test_avisos_portal_page_sem_permissao_denied(tmp_path):
    _db(tmp_path)
    app = _make_test_app(tmp_path)
    app.config["WTF_CSRF_ENABLED"] = False

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "user"
            sess["role"] = "padrao"
            sess["funcionario_id"] = None
            sess["sid"] = "sid123"

        with patch("rotas.funcionarios_rotas.is_portal_employee", return_value=False):
            with patch("nucleo.auth.has_permission", return_value=False):
                resp = client.get("/avisos-portal")
                # Pode redirecionar para login se sessao invalida
                assert resp.status_code in (302, 403)


def test_api_avisos_portal_admin_portal_employee_denied(tmp_path):
    _db(tmp_path)
    app = _make_test_app(tmp_path)
    app.config["WTF_CSRF_ENABLED"] = False

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "user"
            sess["role"] = "padrao"
            sess["funcionario_id"] = 1
            sess["sid"] = "sid123"

        with patch("rotas.funcionarios_rotas.is_portal_employee", return_value=True):
            resp = client.get("/api/avisos-portal")
            assert resp.status_code == 403


def test_api_avisos_portal_item_portal_employee_denied(tmp_path):
    _db(tmp_path)
    app = _make_test_app(tmp_path)
    app.config["WTF_CSRF_ENABLED"] = False

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "user"
            sess["role"] = "padrao"
            sess["funcionario_id"] = 1
            sess["sid"] = "sid123"

        with patch("rotas.funcionarios_rotas.is_portal_employee", return_value=True):
            resp = client.delete("/api/avisos-portal/1")
            assert resp.status_code == 403
