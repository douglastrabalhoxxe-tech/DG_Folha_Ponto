import os
import sys
import re
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from nucleo.database import set_db_path_for_testing, init_db
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from modelos.ponto_model import upsert_registro
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    add_usuario("ana.portal", "SenhaForte1", "padrao", fid)
    return create_app({"TESTING": True}), fid


def _csrf(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    return m.group(1) if m else ""


def test_login_portal_funcionario():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    r = c.post(
        "/login",
        data={"username": "ana.portal", "password": "SenhaForte1", "csrf_token": csrf},
    )
    assert r.status_code in (200, 302, 401, 403, 428)


def test_rotas_portal_apos_login_admin():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf})
    paths = [
        "/api/portal/home", "/api/portal/mes", "/api/portal/espelho",
        "/api/portal/justificativas", "/api/portal/vales/ciencia",
        "/api/portal/banco-horas", "/api/portal/perfil", "/api/portal/onboarding",
        "/api/portal/push/vapid-public", "/api/portal/notificacoes",
        "/api/portal/espelho/contestacoes", "/api/portal/contestacoes",
        "/api/avisos-portal",
    ]
    for p in paths:
        r = c.get(p)
        assert r.status_code != 500, p


def test_rotas_app_funcionario():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf})
    paths = [
        "/app/funcionario", "/app/funcionario/mes", "/app/funcionario/preferencias",
        "/app/funcionario/contestacoes", "/app/funcionario/espelho",
        "/app/funcionario/perfil", "/app/funcionario/ponto", "/meu-ponto",
        "/app/funcionario/facial", "/app/funcionario/sw.js",
        "/portal-funcionario", "/avisos-portal",
    ]
    for p in paths:
        r = c.get(p)
        assert r.status_code != 500, p


def test_post_portal_justificativa_sem_funcionario():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf})
    r = c.post(
        "/api/portal/justificativas",
        json={"data": "2026-01-05", "descricao": "Motivo valido do teste"},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code != 500


def test_portal_push_subscribe_unsubscribe():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf})
    r = c.post(
        "/api/portal/push/subscribe",
        json={"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {}},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code != 500
    ru = c.post(
        "/api/portal/push/unsubscribe",
        json={"endpoint": "https://fcm.googleapis.com/fcm/send/abc"},
        headers={"X-CSRFToken": csrf},
    )
    assert ru.status_code != 500


def test_portal_notificacao_lida():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf})
    r = c.post("/api/portal/notificacoes/1/lida", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code != 500


def test_portal_espelho_contestar():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf})
    r = c.post(
        "/api/portal/espelho/contestar",
        json={"motivo": "Contestacao de teste"},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code != 500
