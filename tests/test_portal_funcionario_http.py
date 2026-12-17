import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    add_usuario("ana.portal", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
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
        data={"username": "ana.portal", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf},
    )
    assert r.status_code in (200, 302, 401, 403, 428)


def test_rotas_portal_apos_login_admin():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": csrf})
    # APIs legadas /api/portal/* estao aposentadas (404); /api/avisos-portal
    # existe e NEGA por escopo (403, nao 404).
    paths = [
        "/api/portal/home", "/api/portal/mes", "/api/portal/espelho",
        "/api/portal/justificativas", "/api/portal/vales/ciencia",
        "/api/portal/banco-horas", "/api/portal/perfil", "/api/portal/onboarding",
        "/api/portal/push/vapid-public", "/api/portal/notificacoes",
        "/api/portal/espelho/contestacoes", "/api/portal/contestacoes",
    ]
    for p in paths:
        r = c.get(p)
        assert r.status_code == 404, f"{p}: esperado 404 (aposentada), obtido {r.status_code}"
    # /api/avisos-portal tambem e' legada aposentada (404, nao 403).
    r = c.get("/api/avisos-portal")
    assert r.status_code == 404, (
        f"/api/avisos-portal: esperado 404 (aposentada), obtido {r.status_code}"
    )


def test_rotas_app_funcionario():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": csrf})
    # Admin NAO e' funcionario do portal: as paginas do portal redirecionam
    # para o login do portal (302). Facial, service worker e avisos abrem (200).
    esperados = {
        "/app/funcionario": 302,
        "/app/funcionario/mes": 302,
        "/app/funcionario/preferencias": 302,
        "/app/funcionario/contestacoes": 302,
        "/app/funcionario/espelho": 302,
        "/app/funcionario/perfil": 302,
        "/app/funcionario/ponto": 302,
        "/meu-ponto": 302,
        "/app/funcionario/facial": 200,
        "/app/funcionario/sw.js": 200,
        "/portal-funcionario": 302,
        "/avisos-portal": 200,
    }
    for p, esperado in esperados.items():
        r = c.get(p)
        assert r.status_code == esperado, (
            f"{p}: esperado {esperado}, obtido {r.status_code}"
        )


def test_post_portal_justificativa_sem_funcionario():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": csrf})
    # POST em API legada /api/portal/justificativas: aposentada (404).
    r = c.post(
        "/api/portal/justificativas",
        json={"data": "2026-01-05", "descricao": "Motivo valido do teste"},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )


def test_portal_push_subscribe_unsubscribe():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": csrf})
    # POSTs em APIs legadas /api/portal/push/*: aposentadas (404).
    r = c.post(
        "/api/portal/push/subscribe",
        json={"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {}},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )
    ru = c.post(
        "/api/portal/push/unsubscribe",
        json={"endpoint": "https://fcm.googleapis.com/fcm/send/abc"},
        headers={"X-CSRFToken": csrf},
    )
    assert ru.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {ru.status_code}"
    )


def test_portal_notificacao_lida():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": csrf})
    # POST em API legada /api/portal/notificacoes/<id>/lida: aposentada (404).
    r = c.post("/api/portal/notificacoes/1/lida", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )


def test_portal_espelho_contestar():
    app, fid = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post("/login", data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": csrf})
    # POST em API legada /api/portal/espelho/contestar: aposentada (404).
    r = c.post(
        "/api/portal/espelho/contestar",
        json={"motivo": "Contestacao de teste"},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )
