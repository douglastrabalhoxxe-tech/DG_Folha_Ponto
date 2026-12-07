"""Testes focados para fechar gaps de rotas/ponto_rotas.py.

Cobertura alvo: controller + workers combinados (union_gaps.py).

Testa as funcoes internas via rota real /api/ponto para cobrir
_can_self_adjust_ponto e _can_import_ponto.
"""

import os
import sys
from unittest.mock import patch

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
    """Cria app com rotas de ponto registradas."""
    from app import create_app
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    return app


# ============================================================================
# rotas/ponto_rotas.py  L[100-103,476] B[(98,100),(101,102),(101,103),(475,476)]
# ============================================================================

def test_ponto_self_adjust_sem_permissao(tmp_path, monkeypatch):
    _db(tmp_path)
    app = _make_test_app(tmp_path)

    # Testa via rota real que usa _can_self_adjust_ponto
    # Usa admin para passar pelo guard de isolamento do portal
    # Desabilita CSRF para este teste
    app.config["WTF_CSRF_ENABLED"] = False

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "admin"
            sess["role"] = "admin"
            sess["funcionario_id"] = 1
            sess["sid"] = "sid123"
            # UTC now ISO format for session last_activity
            from nucleo.time_utils import utc_now_iso
            sess["last_activity"] = utc_now_iso()

        # Admin sem permissao ponto.import (simulado via patch)
        with (
            patch("rotas.ponto_rotas.has_permission", return_value=False),
            patch(
                "nucleo.auth._load_verified_user_row",
                return_value={
                    "username": "admin",
                    "role": "admin",
                    "funcionario_id": 1,
                    "profile_key": "",
                    "must_change_password": 0,
                },
            ),
            patch("modelos.sessoes_model.is_session_active", return_value=True),
            patch("modelos.sessoes_model.touch_session", return_value=True),
        ):
            resp = client.post(
                "/api/ponto",
                json={
                    "funcionario_id": 2,  # Funcionario diferente do admin
                    "data": "2026-06-15",
                    "e1": "08:00",
                    "s1": "12:00",
                    "e2": "13:00",
                    "s2": "17:00",
                },
            )
            # Deve retornar erro de permissao pois admin nao tem ponto.import e nao e proprio ponto
            assert resp.status_code in (400, 403)
            data = resp.get_json()
            assert data.get("code") == "lancamento_manual_funcionario_negado"


def test_ponto_self_adjust_com_permissao(tmp_path, monkeypatch):
    _db(tmp_path)
    app = _make_test_app(tmp_path)

    # Desabilita CSRF para este teste
    app.config["WTF_CSRF_ENABLED"] = False

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "admin"
            sess["role"] = "admin"
            sess["funcionario_id"] = 1
            sess["sid"] = "sid123"

        with (
            patch("rotas.ponto_rotas.has_permission", return_value=True),
            patch(
                "nucleo.auth._load_verified_user_row",
                return_value={
                    "username": "admin",
                    "role": "admin",
                    "funcionario_id": 1,
                    "profile_key": "",
                    "must_change_password": 0,
                },
            ),
            patch("modelos.sessoes_model.is_session_active", return_value=True),
            patch("modelos.sessoes_model.touch_session", return_value=True),
        ):
            resp = client.post(
                "/api/ponto",
                json={
                    "funcionario_id": 1,
                    "data": "2026-06-15",
                    "e1": "08:00",
                    "s1": "12:00",
                    "e2": "13:00",
                    "s2": "17:00",
                },
            )
            # Com permissao, deve processar (pode falhar por outros motivos mas nao por permissao)
            assert (
                resp.status_code != 403
                or "lancamento_manual_funcionario_negado"
                not in resp.get_json().get("code", "")
            )


def test_ponto_self_adjust_proprio_ponto(tmp_path):
    _db(tmp_path)
    app = _make_test_app(tmp_path)

    # Desabilita CSRF para este teste
    app.config["WTF_CSRF_ENABLED"] = False

    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "admin"
            sess["role"] = "admin"
            sess["funcionario_id"] = 1
            sess["sid"] = "sid123"

        # Sem permissao ponto.import, mas ajustando o proprio ponto
        with (
            patch("rotas.ponto_rotas.has_permission", return_value=False),
            patch(
                "nucleo.auth._load_verified_user_row",
                return_value={
                    "username": "admin",
                    "role": "admin",
                    "funcionario_id": 1,
                    "profile_key": "",
                    "must_change_password": 0,
                },
            ),
            patch("modelos.sessoes_model.is_session_active", return_value=True),
            patch("modelos.sessoes_model.touch_session", return_value=True),
        ):
            resp = client.post(
                "/api/ponto",
                json={
                    "funcionario_id": 1,  # Mesmo funcionario da sessao
                    "data": "2026-06-15",
                    "e1": "08:00",
                    "s1": "12:00",
                    "e2": "13:00",
                    "s2": "17:00",
                },
            )
            # _can_self_adjust_ponto deve retornar True para proprio ponto
            # Pode falhar por outros motivos mas nao por lancamento_manual_funcionario_negado
            assert (
                resp.status_code != 403
                or "lancamento_manual_funcionario_negado"
                not in resp.get_json().get("code", "")
            )
