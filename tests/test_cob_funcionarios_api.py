"""Cobertura da administracao de funcionarios via API legada."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _ambiente():
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Admin API", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return fid


def _login_admin(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
            "csrf_token": m.group(1) if m else "",
        },
    )
    body = c.get("/funcionarios").get_data(as_text=True)
    m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
    return m2.group(1) if m2 else ""


def test_crud_completo_api_funcionarios():
    fid = _ambiente()
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    # Lista.
    r = c.get("/api/funcionarios", headers=h)
    assert r.status_code == 200

    # CPF invalido.
    r = c.post(
        "/api/funcionarios",
        json={
            "nome": "Cpf Ruim",
            "cpf": "11111111111",
            "cargo": "Tecnico",
            "valor_hora": 30,
            "data_admissao": "2026-02-01",
            "status": "Ativo",
        },
        headers=h,
    )
    assert r.status_code == 400

    # Criação válida com login vinculado.
    payload = {
        "nome": "Criado Via API",
        "cpf": "52998224725",
        "cargo": "Tecnico",
        "valor_hora": 40,
        "data_admissao": "2026-02-01",
        "status": "Ativo",
        "tipo_pagamento": "hora",
        "departamento": "Tecnico",
        "carga_horaria": 8,
        "login_username": "criado.api",
        "login_password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
        "login_role": "padrao",
        "salario_mensal": 0,
        "carga_horaria_mensal": 220,
    }
    r = c.post("/api/funcionarios", json=payload, headers=h)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    novo_fid = (r.get_json(silent=True) or {}).get("id")
    assert novo_fid

    # Admin pode classificar login como padrao; cria outro funcionario simples.
    r = c.post(
        "/api/funcionarios",
        json={**payload, "cpf": "98765432100", "login_username": "padrao2", "login_role": "padrao"},
        headers=h,
    )
    assert r.status_code == 200

    # Atualização válida.
    r = c.put(
        "/api/funcionarios",
        json={
            "id": novo_fid,
            "nome": "Criado Via API",
            "cpf": "52998224725",
            "cargo": "Tecnico Senior",
            "valor_hora": 55,
            "data_admissao": "2026-02-01",
            "status": "Ativo",
            "tipo_pagamento": "hora",
            "departamento": "Tecnico",
            "carga_horaria": 8,
            "carga_horaria_mensal": 220,
        },
        headers=h,
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:300]

    # Atualização com CPF inválido.
    r = c.put(
        "/api/funcionarios",
        json={
            "id": novo_fid,
            "nome": "Criado Via API",
            "cpf": "11111111111",
            "cargo": "Tecnico",
            "valor_hora": 55,
            "data_admissao": "2026-02-01",
        },
        headers=h,
    )
    assert r.status_code == 400

    # Atualização autenticando papel do login vinculado (admin pode).
    from nucleo.database import get_conn

    with get_conn() as conn:
        login_id = conn.execute(
            "SELECT id FROM usuarios WHERE username='criado.api'"
        ).fetchone()
        login_id = int(login_id[0]) if login_id else 0
    r = c.put(
        "/api/funcionarios",
        json={
            "id": novo_fid,
            "nome": "Criado Via API",
            "cpf": "52998224725",
            "cargo": "Tecnico Senior",
            "valor_hora": 55,
            "data_admissao": "2026-02-01",
            "edit_login_id": login_id,
            "edit_login_username": "criado.api",
            "edit_login_role": "padrao",
        },
        headers=h,
    )
    assert r.status_code == 200

    # Banco de horas.
    r = c.get(f"/api/funcionarios/{fid}/banco-horas", headers=h)
    assert r.status_code == 200

    r = c.post(
        f"/api/funcionarios/{fid}/banco-horas/ajustes",
        json={"minutos": 30, "motivo": "Ajuste sintetico", "tipo": "credito"},
        headers=h,
    )
    assert r.status_code in (200, 400, 403)

    # Timeline.
    r = c.get(f"/api/funcionarios/{fid}/timeline", headers=h)
    assert r.status_code == 200

    # Com ponto dentro do prazo de guarda, a exclusao e recusada.
    from datetime import date

    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn

    upsert_registro(novo_fid, f"{date.today().year - 1}-03-02", "08:00", "12:00", "", "", "", "")
    r = c.delete("/api/funcionarios", json={"id": novo_fid}, headers=h)
    assert r.status_code == 409 and "inativar" in r.get_json()["error"]
    with get_conn() as conn:
        conn.execute("DELETE FROM registros_ponto WHERE funcionario_id=?", (novo_fid,))
        conn.commit()

    # DELETE do funcionário criado.
    r = c.delete("/api/funcionarios", json={"id": novo_fid}, headers=h)
    assert r.status_code == 200
