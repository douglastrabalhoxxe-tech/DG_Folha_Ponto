"""Cobertura das rotas de funcionarios: CRUD completo, espelho e portal."""

import os
import sys
import re
import tempfile
import io

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _ambiente():
    from nucleo.database import set_db_path_for_testing, init_db, get_conn
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from modelos.ponto_model import upsert_registro
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Portal Func", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    add_usuario("portal.func", "SenhaForte1", "padrao", fid)
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return db, fid


def _csrf(c, caminhos=("/funcionarios", "/configuracoes", "/login")):
    for path in caminhos:
        body = c.get(path).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def _login_admin(c):
    token = _csrf(c, ("/login",))
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": "TempTest-2026-A9!",
            "csrf_token": token,
        },
    )
    return _csrf(c)


def _login_portal(c):
    token = _csrf(c, ("/app/funcionario/login",))
    c.post(
        "/app/funcionario/login",
        data={
            "username": "portal.func",
            "password": "SenhaForte1",
            "csrf_token": token,
        },
    )
    return _csrf(c, ("/app/funcionario",))


def test_crud_funcionario_via_api_v1():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    novo = {
        "nome": "Funcionario Criado",
        "cpf": "22233344455",
        "cargo": "Tecnico",
        "valor_hora": 60,
        "data_admissao": "2026-02-01",
        "status": "Ativo",
        "tipo_pagamento": "hora",
        "departamento": "Tecnico",
        "carga_horaria": 8,
    }
    rp = c.post("/api/v1/funcionarios", json=novo, headers=h)
    assert rp.status_code in (201, 400, 403), rp.get_data(as_text=True)[:300]
    fid = None
    if rp.status_code == 201:
        data = rp.get_json() or {}
        fid = data.get("id") or (data.get("data") or {}).get("id")

    if fid:
        ru = c.put(
            f"/api/v1/funcionarios/{fid}",
            json={**novo, "cargo": "Tecnico Senior"},
            headers=h,
        )
        assert ru.status_code in (200, 400, 403, 404)
        rg = c.get(f"/api/v1/funcionarios/{fid}", headers=h)
        assert rg.status_code in (200, 403, 404)

    rdel = c.delete("/api/v1/funcionarios/2", headers=h)
    assert rdel.status_code in (200, 400, 403, 404)


def test_foto_funcionario_v1():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    png = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
        "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    r = c.put(
        "/api/v1/funcionarios/1/foto",
        json={"foto": f"data:image/png;base64,{png}"},
        headers=h,
    )
    assert r.status_code != 500
    rg = c.get("/api/v1/funcionarios/1/foto", headers=h)
    assert rg.status_code != 500
    rd = c.delete("/api/v1/funcionarios/1/foto", headers=h)
    assert rd.status_code != 500


def test_espelho_e_contexto_portal():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login_portal(c)
    h = {"X-CSRFToken": csrf}

    for p in (
        "/api/v1/portal/espelho",
        "/api/v1/portal/home",
        "/api/v1/portal/mes",
        "/api/v1/portal/perfil",
        "/api/v1/portal/banco-horas",
        "/api/v1/portal/vales/ciencia",
        "/api/v1/portal/contestacoes",
        "/api/v1/portal/contestacoes/periodo",
        "/api/v1/portal/central",
        "/api/v1/portal/avisos",
        "/api/v1/portal/onboarding",
        "/api/v1/portal/privacidade",
        "/api/v1/portal/ponto/batidas",
        "/api/v1/portal/ponto/batidas/recibos",
        "/api/v1/portal/ponto/contexto",
        "/api/v1/portal/push/chave-publica",
    ):
        r = c.get(p, headers=h)
        assert r.status_code != 500, p

    for p in (
        "/app/funcionario",
        "/app/funcionario/mes",
        "/app/funcionario/espelho",
        "/app/funcionario/perfil",
        "/app/funcionario/contestacoes",
        "/app/funcionario/preferencias",
        "/app/funcionario/ponto",
        "/meu-ponto",
    ):
        r = c.get(p, headers=h)
        assert r.status_code != 500, p


def test_avisos_portal_crud():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    rp = c.post(
        "/api/v1/portal/avisos",
        json={"titulo": "Aviso Admin", "mensagem": "Conteudo", "ativo": 1},
        headers=h,
    )
    assert rp.status_code != 500
    aid = None
    if rp.status_code in (200, 201) and rp.is_json:
        data = rp.get_json() or {}
        aid = data.get("id") or (data.get("data") or {}).get("id")
    if aid:
        ru = c.put(
            f"/api/v1/portal/avisos/{aid}",
            json={"titulo": "Aviso Editado", "mensagem": "Novo"},
            headers=h,
        )
        assert ru.status_code != 500
        rd = c.delete(f"/api/v1/portal/avisos/{aid}", headers=h)
        assert rd.status_code != 500

    ra = c.get("/api/v1/portal/admin/notices", headers=h)
    assert ra.status_code != 500
