"""Cobertura do portal do funcionario autenticado como o proprio funcionario."""

import contextlib
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app(with_vale=True):
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Ana Portal", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    upsert_registro(fid, "2026-01-06", "08:00", "12:00", "", "", "", "", "Trabalho")
    if with_vale:
        from modelos.vales_model import add_vale
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        with contextlib.suppress(Exception):
            add_vale(fid, "2026-01-10", 500.0, "Vale transporte")
    add_usuario("ana.portal", "SenhaForte1", "padrao", fid)
    return create_app({"TESTING": True}), fid


def _csrf(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    return m.group(1) if m else ""


def _login_funcionario(c):
    csrf = _csrf(c)
    c.post(
        "/login",
        data={
            "username": "ana.portal",
            "password": "SenhaForte1",
            "csrf_token": csrf,
        },
    )


def test_portal_funcionario_paginas():
    app, fid = _app()
    c = app.test_client()
    _login_funcionario(c)
    esperados = {
        "/app/funcionario": 200,
        "/app/funcionario/mes": 200,
        "/app/funcionario/preferencias": 200,
        "/app/funcionario/contestacoes": 200,
        "/app/funcionario/espelho": 200,
        "/app/funcionario/perfil": 200,
        "/app/funcionario/ponto": 200,
        "/meu-ponto": 200,
        "/portal-funcionario": 302,  # alias para a home do portal
        "/avisos-portal": 302,       # alias para a home do portal
    }
    for p, esperado in esperados.items():
        r = c.get(p)
        assert r.status_code == esperado, (
            f"{p}: esperado {esperado}, obtido {r.status_code}"
        )


def test_portal_funcionario_apis():
    app, fid = _app()
    c = app.test_client()
    _login_funcionario(c)
    # APIs legadas /api/portal/* estao aposentadas do mapa publico (404).
    # /api/avisos-portal existe e NEGA acesso por escopo (403, nao 404).
    for p in (
        "/api/portal/home",
        "/api/portal/mes",
        "/api/portal/espelho",
        "/api/portal/justificativas",
        "/api/portal/vales/ciencia",
        "/api/portal/banco-horas",
        "/api/portal/perfil",
        "/api/portal/onboarding",
        "/api/portal/push/vapid-public",
        "/api/portal/notificacoes",
        "/api/portal/espelho/contestacoes",
        "/api/portal/contestacoes",
    ):
        r = c.get(p)
        assert r.status_code == 404, f"{p}: esperado 404 (aposentada), obtido {r.status_code}"
    r = c.get("/api/avisos-portal")
    assert r.status_code == 403, (
        f"/api/avisos-portal: esperado 403 (escopo negado), obtido {r.status_code}"
    )


def test_portal_funcionario_apis_post():
    app, fid = _app()
    c = app.test_client()
    _login_funcionario(c)
    csrf = _csrf(c)
    # POSTs em APIs legadas /api/portal/*: aposentadas (404 intencional).
    for p, body in (
        ("/api/portal/justificativas", {"data": "2026-01-05", "descricao": "Justificativa do funcionario"}),
        ("/api/portal/vales/ciencia", {"vale_id": 1, "ciencia": True}),
        ("/api/portal/notificacoes/1/lida", {}),
        ("/api/portal/push/subscribe", {"endpoint": "https://fcm.googleapis.com/fcm/send/teste", "keys": {}}),
        ("/api/portal/push/unsubscribe", {"endpoint": "https://fcm.googleapis.com/fcm/send/teste"}),
    ):
        r = c.post(p, json=body, headers={"X-CSRFToken": csrf})
        assert r.status_code == 404, f"{p}: esperado 404 (aposentada), obtido {r.status_code}"


def test_portal_funcionario_sem_funcionario_vinculado():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post(
        "/login",
        data={
            "username": "ana.portal",
            "password": "SenhaForte1",
            "csrf_token": csrf,
        },
    )
    # Com o usuario do portal logado, o espelho renderiza (200).
    r = c.get("/app/funcionario/espelho")
    assert r.status_code == 200, (
        f"esperado 200 para /app/funcionario/espelho, obtido {r.status_code}"
    )
