"""Cobertura dos ramos de fallback do Portal em rotas/portal_ponto_rotas.py.

Cobre o gate de 100% de linhas e ramos da CI: payload que nao e objeto JSON
no fallback offline e sessao invalida caindo para funcionario 0.
Dados sinteticos; nenhuma rede, nenhum banco.
"""

from flask import Flask

import rotas.portal_ponto_rotas as rotas_portal
from nucleo.auth import PortalSessionInvalidError


def _app() -> Flask:
    return Flask(__name__)


def test_fallback_offline_recusa_payload_que_nao_e_objeto_json():
    app = _app()
    with app.test_request_context("/x", method="POST", json=["nao", "e", "objeto"]):
        assert rotas_portal._portal_device_authorized() is False


def test_fallback_offline_recusa_corpo_sem_json():
    app = _app()
    with app.test_request_context("/x", method="POST", data="texto puro"):
        assert rotas_portal._portal_device_authorized() is False


def test_sessao_invalida_resulta_em_funcionario_zero(monkeypatch):
    def _sessao_invalida():
        raise PortalSessionInvalidError("sessao invalida")

    monkeypatch.setattr(rotas_portal, "get_validated_portal_funcionario_id", _sessao_invalida)
    assert rotas_portal._session_employee_id() == 0


def test_sessao_valida_devolve_funcionario_da_sessao(monkeypatch):
    monkeypatch.setattr(rotas_portal, "get_validated_portal_funcionario_id", lambda: 42)
    assert rotas_portal._session_employee_id() == 42
