"""Regressao (2026-12-08): assets publicos de branding para o Portal.

O funcionario do portal e isolado do painel administrativo, mas precisa
continuar acessando os assets visuais publicos do proprio tenant
(/branding/<icone> e /tenant-logo/<arquivo>). Antes, o guard redirecionava
essas requisicoes para a home do Portal e devolvia HTML no lugar da imagem —
o que quebrava o logo e os icones de instalacao da PWA (e o shell offline).
"""

import base64
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

from nucleo.database import init_db, set_db_path_for_testing  # noqa: E402


def _app(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(tmp_path))
    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", str(tmp_path / "branding"))
    monkeypatch.setenv("FOLHA_PONTO_DB", str(tmp_path / "teste.db"))
    set_db_path_for_testing(str(tmp_path / "teste.db"))
    init_db()

    from app import create_app

    return create_app({"TESTING": True})


def _portal_session(app, tmp_path):
    """Sessao real de funcionario do portal (usuario padrao + funcionario)."""
    from flask import session

    from modelos.funcionarios_model import add_funcionario
    from modelos.sessoes_model import create_session
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    fid = add_funcionario(
        nome="Funcionario Portal",
        cpf="52998224725",
        cnpj_terc="",
        pix="",
        cargo="Analista",
        valor_hora=50,
        data_admissao="2025-01-01",
        status="Ativo",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
        carga_horaria=8,
        departamento="Operacao",
    )
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO usuarios (username, password, role, funcionario_id) VALUES (?, ?, ?, ?)",
            ("portal.teste", "x", "padrao", fid),
        )
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username=?", ("portal.teste",)).fetchone()["id"])
        sign_user(conn, uid)
        conn.commit()
    sid = create_session(
        "portal.teste",
        funcionario_id=fid,
        ip="127.0.0.1",
        user_agent="teste-portal-branding",
        channel="web",
    )
    assert sid
    session["logged_in"] = True
    session["username"] = "portal.teste"
    session["role"] = "padrao"
    session["permissions"] = []
    session["profile_key"] = ""
    session["sid"] = sid
    session["funcionario_id"] = fid
    session["last_activity"] = "2026-12-08T12:00:00"
    return fid


def test_icone_branding_para_funcionario_do_portal(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    with app.test_request_context("/app/funcionario"):
        _portal_session(app, tmp_path)
        response = app.test_client().get("/branding/icon-192.png")
    assert response.status_code == 200
    assert response.mimetype == "image/png"
    assert response.data[:4] == b"\x89PNG"


def test_logo_do_tenant_para_funcionario_do_portal(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    branding = tmp_path / "branding"
    branding.mkdir(parents=True, exist_ok=True)
    payload = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    (branding / "logo.png").write_bytes(payload)
    with app.test_request_context("/app/funcionario"):
        _portal_session(app, tmp_path)
        response = app.test_client().get("/tenant-logo/logo.png")
    assert response.status_code == 200
    assert response.data[:4] == b"\x89PNG"


def test_painel_administrativo_continua_bloqueado_para_o_portal(tmp_path, monkeypatch):
    """A liberacao e apenas dos assets publicos: o painel continua isolado."""
    app = _app(tmp_path, monkeypatch)
    with app.test_request_context("/app/funcionario"):
        _portal_session(app, tmp_path)
        response = app.test_client().get("/dashboard")
    assert response.status_code in (302, 303, 307, 308, 403)
    assert response.status_code != 200


def test_manifest_do_portal_so_oferece_icones_que_preenchem_o_quadrado(tmp_path, monkeypatch):
    """Com icone maskable o HyperOS recorta em circulo e poe moldura preta."""
    client = _app(tmp_path, monkeypatch).test_client()
    icones = client.get("/static/dg_projetos_manifest.webmanifest").get_json(force=True)["icons"]
    assert {i["purpose"] for i in icones} == {"any"}
    assert {i["sizes"] for i in icones} == {"192x192", "512x512"}
    assert all(client.get(i["src"]).status_code == 200 for i in icones)


def test_login_informa_o_icone_do_app_ao_celular(tmp_path, monkeypatch):
    """Sem o manifest no login, o Chrome instala o app com o logo cru."""
    html = _app(tmp_path, monkeypatch).test_client().get("/login").get_data(as_text=True)
    assert html.count('rel="manifest"') == 1
    assert "dg_projetos_manifest.webmanifest" in html
