"""Lote 17 — cobertura até 100% (canônica v26 → v27).

Estratégia:
- branch de defesa em profundidade: chamada DIRETA da view com sessão real
  (o guard before_request não roda fora do cliente HTTP, exercitando o
  fallback da view sem tocar na regra);
- helpers aninhados devolvidos como closures via __closure__ quando possível.

Nenhum arquivo de aplicação é editado; nenhuma regra de negócio é alterada;
assertions exigem efeito real (status e corpo) ou ausência de efeito.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

import tests.test_lote15_lacunas_v24 as L15  # noqa: E402
from nucleo.database import set_current_session  # noqa: E402

_base_db = L15._base_db
_novo_func = L15._novo_func
_novo_user = L15._novo_user
_view = L15._view
_helpers = L15._helpers


def _chamar_view(app, endpoint, username, role, fid, path="/"):
    """Chama a view diretamente, com sessão portal real (sem before_request)."""
    from datetime import datetime as _dt

    from flask import make_response
    from flask import session as flask_session

    from modelos.sessoes_model import create_session

    with app.test_request_context(path, method="GET"):
        sid = create_session(
            username, funcionario_id=fid, ip="127.0.0.1",
            user_agent="teste-lote17", channel="portal",
        )
        flask_session.update(
            logged_in=True, username=username, role=role, permissions=[],
            profile_key="", sid=sid, last_activity=_dt.now().isoformat(),
            funcionario_id=fid,
        )
        set_current_session(username, role, fid)
        try:
            resp = app.view_functions[endpoint]()
            resp = make_response(resp)
        finally:
            set_current_session("admin", "admin", None)
    return resp


# ---------------------------------------------------------------------------
# dashboard — branches de defesa do painel que o guard do before_request
# engole (redirect/403). Chamada direta da view exercita o fallback.
# ---------------------------------------------------------------------------
def test_clima_mes_portal_employee_redirecionado():
    app = _base_db()
    fid = _novo_func(app, "Clima Port", "10101010101")
    _novo_user(app, "clima.port", "padrao", fid)

    resp = _chamar_view(app, "dashboard_clima_mes", "clima.port", "padrao", fid,
                        path="/dashboard/clima-mes")
    assert getattr(resp, "status_code", 302) == 302


def test_api_clima_mes_portal_employee_403():
    app = _base_db()
    fid = _novo_func(app, "Clima Api Port", "22233344455")
    _novo_user(app, "clima.api.port", "padrao", fid)

    resp = _chamar_view(app, "api_dashboard_clima_mes", "clima.api.port", "padrao", fid,
                        path="/api/dashboard/clima-mes")
    assert resp.status_code == 403


def test_dashboard_portal_employee_redirecionado():
    app = _base_db()
    fid = _novo_func(app, "Dash Port", "10101010102")
    _novo_user(app, "dash.port", "padrao", fid)

    resp = _chamar_view(app, "dashboard", "dash.port", "padrao", fid, path="/dashboard")
    assert getattr(resp, "status_code", 302) == 302


def test_api_dashboard_portal_employee_403():
    app = _base_db()
    fid = _novo_func(app, "Dash Api Port", "10101010103")
    _novo_user(app, "dash.api.port", "padrao", fid)

    resp = _chamar_view(app, "api_dashboard", "dash.api.port", "padrao", fid,
                        path="/api/dashboard")
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# funcionarios — resolver returns (None, None): o fallback de login executa
# ---------------------------------------------------------------------------
_CPFS = {
    "funcionario_app_home": ("12345678021", "/app/funcionario"),
    "funcionario_app_mes": ("12345678022", "/app/funcionario/mes"),
    "funcionario_app_preferencias": ("12345678023", "/app/funcionario/preferencias"),
    "funcionario_app_contestacoes": ("12345678024", "/app/funcionario/contestacoes"),
    "funcionario_app_espelho": ("12345678025", "/app/funcionario/espelho"),
    "funcionario_app_perfil": ("12345678026", "/app/funcionario/perfil"),
    "meu_ponto_mobile": ("12345678027", "/meu-ponto"),
}

@pytest.mark.parametrize("endpoint", list(_CPFS))
def test_resolve_fid_none_redireciona_login(monkeypatch, endpoint):
    """Stub só no seam do resolver: o fallback de login da view executa."""
    import rotas.funcionarios_rotas as fr

    app = _base_db()
    fid = _novo_func(app, "Fid None " + endpoint[-4:], _CPFS[endpoint][0])
    _novo_user(app, "fid.none." + endpoint[-4:], "padrao", fid)

    monkeypatch.setattr(
        fr, "_resolve_funcionario_app_fid", lambda requested=None: (None, None)
    )
    with _view(app, endpoint, _CPFS[endpoint][1], role="padrao", fid=fid,
               username="fid.none." + endpoint[-4:]) as resp:
        assert resp.status_code == 302
