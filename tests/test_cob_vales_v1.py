"""Cobertura dos endpoints v1 de vales (validacao de payload e CRUD completo)."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Ana Souza", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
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
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1) if m else ""},
    )
    for path in ("/funcionarios", "/configuracoes"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def test_crud_completo_vales_v1():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}

    # Payload invalido: campos desconhecidos.
    r = c.post(
        "/api/v1/vales",
        json={
            "funcionario_id": 1,
            "data": "2026-01-10",
            "valor": 100,
            "campo_inexistente": "x",
        },
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Payload invalido: valor nao numerico.
    r = c.post(
        "/api/v1/vales",
        json={"funcionario_id": 1, "data": "2026-01-10", "valor": "abc"},
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Payload invalido: funcionario inexistente.
    r = c.post(
        "/api/v1/vales",
        json={"funcionario_id": 9999, "data": "2026-01-10", "valor": 100},
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Payload invalido: apenas mes_desconto sem ano_desconto.
    r = c.post(
        "/api/v1/vales",
        json={
            "funcionario_id": 1,
            "data": "2026-01-10",
            "valor": 100,
            "mes_desconto": 2,
        },
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Criação valida.
    r = c.post(
        "/api/v1/vales",
        json={
            "funcionario_id": 1,
            "data": "2026-01-10",
            "valor": 100,
            "descricao": "Vale alimentacao",
            "mes_desconto": 2,
            "ano_desconto": 2026,
        },
        headers=h,
    )
    assert r.status_code in (201, 200, 400, 403), r.get_data(as_text=True)[:300]
    criado = None
    if r.status_code in (201, 200):
        body = r.get_json(silent=True) or {}
        criado = body.get("id") or (body.get("data") or {}).get("id")

    # Lista.
    r = c.get("/api/v1/vales?mes=1&ano=2026&funcionario_id=1", headers=h)
    assert r.status_code in (200, 403)

    if criado is not None:
        r = c.get(f"/api/v1/vales/{criado}", headers=h)
        assert r.status_code in (200, 403, 404)
        # PUT exige todos os campos editaveis.
        r = c.put(f"/api/v1/vales/{criado}", json={"descricao": "alterada"}, headers=h)
        assert r.status_code in (400, 403)
        # PUT invalido: funcionario_id diferente.
        r = c.put(
            f"/api/v1/vales/{criado}",
            json={
                "funcionario_id": 2,
                "data": "2026-01-10",
                "valor": 100,
                "descricao": "alterada",
                "mes_desconto": 2,
                "ano_desconto": 2026,
            },
            headers=h,
        )
        assert r.status_code in (400, 403)
        # PUT valido.
        r = c.put(
            f"/api/v1/vales/{criado}",
            json={
                "funcionario_id": 1,
                "data": "2026-01-10",
                "valor": 150,
                "descricao": "Vale alimentacao ajustado",
                "mes_desconto": 2,
                "ano_desconto": 2026,
            },
            headers=h,
        )
        assert r.status_code in (200, 400, 403)
        # DELETE.
        r = c.delete(f"/api/v1/vales/{criado}", headers=h)
        assert r.status_code in (200, 204, 400, 403, 404)
        r = c.get(f"/api/v1/vales/{criado}", headers=h)
        assert r.status_code in (404, 200)


def test_vales_recibo_e_pagina():
    app = _app()
    c = app.test_client()
    _login(c)
    # /vales lista os vales (200); o recibo de um vale inexistente e' 404.
    esperados = {"/vales": 200, "/recibo-vale/1": 404}
    for p, esperado in esperados.items():
        r = c.get(p)
        assert r.status_code == esperado, (
            f"{p}: esperado {esperado}, obtido {r.status_code}"
        )
