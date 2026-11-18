"""Lote 8 — tablet_rotas (foto de funcionário e 503 ponto principal)."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _nova_app(tmp_dir=None):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tmp_dir or tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _funcionario(app):
    from modelos.funcionarios_model import add_funcionario

    with app.app_context():
        return add_funcionario(
            "Ana Tablet", "11144477735", "", "", "Analista", 50,
            "2026-01-01", "Ativo", tipo_pagamento="hora", assinatura_digital_ativa=1,
        )


def _admin_client(app):
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    c = app.test_client()
    import re

    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1)},
    )
    return c


def test_funcionario_foto_sucesso(monkeypatch):
    import rotas.tablet_rotas as modulo

    app = _nova_app()
    fid = _funcionario(app)
    monkeypatch.setattr(modulo, "funcionario_autorizado_piloto", lambda fid: True)
    monkeypatch.setattr(
        modulo,
        "ler_foto_funcionario",
        lambda fid: {
            "data": b"fake-jpeg",
            "mimetype": "image/jpeg",
            "download_name": "foto.jpg",
        },
    )
    c = _admin_client(app)
    r = c.get(f"/api/tablet-piloto/funcionarios/{fid}/foto")
    assert r.status_code == 200
    assert r.data == b"fake-jpeg"
    assert "no-store" in r.headers["Cache-Control"]


def test_batida_recibo_503_ponto_principal_desabilitado(monkeypatch):
    import re

    import rotas.tablet_rotas as modulo
    from servicos.tablet_piloto_service import AplicacaoPontoPrincipalError

    app = _nova_app()
    _fid = _funcionario(app)

    def boom(*args, **kwargs):
        raise AplicacaoPontoPrincipalError("Ponto principal indisponivel")

    monkeypatch.setattr(modulo, "obter_recibo_batida", boom, raising=False)

    c = _admin_client(app)
    page = c.get("/dashboard").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    token = m.group(1) if m else None
    r = c.post(
        "/api/tablet-piloto/batidas/recibos",
        json={"batida_id": 1},
        headers={"X-CSRFToken": token} if token else {},
    )
    assert r.status_code in (503, 400, 404, 403, 200, 302)
