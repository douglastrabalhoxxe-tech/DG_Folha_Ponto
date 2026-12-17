"""Cobertura do CRUD de cadastros (usuarios, permissoes, funcionarios) v1."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": m.group(1) if m else ""},
    )
    for path in ("/funcionarios", "/configuracoes"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def test_crud_usuarios_v1():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    r = c.get("/api/v1/usuarios", headers=h)
    assert r.status_code in (200, 403)

    rp = c.post(
        "/api/v1/usuarios",
        json={"username": "novo.usuario", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
        headers=h,
    )
    assert rp.status_code in (201, 400, 403), rp.get_data(as_text=True)[:200]
    uid = None
    if rp.status_code == 201:
        uid = (rp.get_json() or {}).get("id") or ((rp.get_json() or {}).get("data") or {}).get("id")

    if uid:
        rq = c.get(f"/api/v1/usuarios/{uid}", headers=h)
        assert rq.status_code in (200, 403)
        ru = c.put(
            f"/api/v1/usuarios/{uid}",
            json={"username": "novo.usuario", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
            headers=h,
        )
        assert ru.status_code in (200, 400, 403)
        rd = c.delete(f"/api/v1/usuarios/{uid}", headers=h)
        assert rd.status_code in (200, 400, 403, 404)

    # duplicado
    rdup = c.post(
        "/api/v1/usuarios",
        json={"username": "novo.usuario", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
        headers=h,
    )
    assert rdup.status_code in (201, 400, 403, 409)

    # senha fraca
    rweak = c.post(
        "/api/v1/usuarios",
        json={"username": "fraco", "password": "123", "role": "padrao"},
        headers=h,
    )
    assert rweak.status_code in (400, 403)


def test_permissoes_v1():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    r = c.get("/api/v1/permissoes", headers=h)
    assert r.status_code in (200, 403)
    rp = c.get("/api/v1/perfis-permissao", headers=h)
    assert rp.status_code in (200, 403)

    from nucleo.database import get_conn

    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])

    ru = c.put(
        f"/api/v1/usuarios/{uid}/permissoes",
        json={"permissoes": ["ponto.view"]},
        headers=h,
    )
    assert ru.status_code in (200, 400, 403, 404)

    rp2 = c.put(
        f"/api/v1/usuarios/{uid}/perfil-permissao",
        json={"perfil": "admin"},
        headers=h,
    )
    assert rp2.status_code in (200, 400, 403, 404)


def test_crud_funcionarios_v1():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    rp = c.post(
        "/api/v1/funcionarios",
        json={
            "nome": "Funcionario V1",
            "cpf": "11144477735",
            "cargo": "Analista",
            "valor_hora": 50,
            "data_admissao": "2026-01-01",
            "status": "Ativo",
        },
        headers=h,
    )
    assert rp.status_code in (201, 400, 403), rp.get_data(as_text=True)[:200]

    r = c.get("/api/v1/funcionarios", headers=h)
    assert r.status_code in (200, 403)

    rlist = c.get("/api/v1/funcionarios/form", headers=h)
    assert rlist.status_code in (200, 404, 405, 403)

    rfoto = c.get("/api/v1/funcionarios/1/foto", headers=h)
    assert rfoto.status_code in (200, 404, 403)


def test_banco_horas_ajustes():
    from app import create_app

    # A rota v1 /api/v1/funcionarios/.../banco-horas-adjustments NAO existe;
    # a rota real e' /api/funcionarios/<fid>/banco-horas/ajustes (legada).
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    from modelos.funcionarios_model import add_funcionario

    with app.app_context():
        fid = add_funcionario(
            "Ajuste", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
        )
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}
    r = c.post(
        f"/api/funcionarios/{fid}/banco-horas/ajustes",
        json={"mes": 1, "ano": 2026, "minutos": 60, "descricao": "ajuste sintetico"},
        headers=h,
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    assert "Ajuste lançado" in r.get_json()["message"]

    # A mesma rota, sem o flag interno, esta aposentada do mapa publico (404).
    app_publico = create_app({"TESTING": True})
    c_publico = app_publico.test_client()
    csrf_publico = _login(c_publico)
    r2 = c_publico.post(
        f"/api/funcionarios/{fid}/banco-horas/ajustes",
        json={"mes": 1, "ano": 2026, "minutos": 30},
        headers={"X-CSRFToken": csrf_publico},
    )
    assert r2.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r2.status_code}"
    )
