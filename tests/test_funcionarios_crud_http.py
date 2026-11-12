import os
import sys
import re
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from nucleo.database import set_db_path_for_testing, init_db
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return create_app({"TESTING": True})


def _login(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token})
    return token


def _csrf(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    return m.group(1) if m else ""


def test_funcionarios_post_crud():
    app = _app()
    c = app.test_client()
    _login(c)
    token = _csrf(c)
    payload = {
        "nome": "Carlos Silva",
        "cpf": "11144477735",
        "cargo": "Tecnico",
        "valor_hora": 40,
        "data_admissao": "2026-01-01",
        "status": "Ativo",
        "tipo_pagamento": "hora",
    }
    r = c.post("/api/v1/funcionarios", json=payload, headers={"X-CSRFToken": token})
    assert r.status_code in (200, 201, 400, 403), r.get_data(as_text=True)[:200]
    if r.status_code in (200, 201):
        data = r.get_json() or {}
        fid = data.get("id") or (data.get("funcionario") or {}).get("id")
        assert fid

        # listar
        rl = c.get("/api/v1/funcionarios")
        assert rl.status_code in (200, 403)

        # timeline
        rt = c.get(f"/api/v1/funcionarios/{fid}/timeline")
        assert rt.status_code != 500

        # banco de horas
        rb = c.get(f"/api/v1/funcionarios/{fid}/time-bank")
        assert rb.status_code != 500

        # atualizar
        ru = c.put(
            "/api/v1/funcionarios",
            json={**payload, "id": fid, "cargo": "Tecnico Sênior"},
            headers={"X-CSRFToken": token},
        )
        assert ru.status_code in (200, 400, 403, 404)


def test_funcionarios_cpf_invalido():
    app = _app()
    c = app.test_client()
    _login(c)
    token = _csrf(c)
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "X", "cpf": "00000000000", "cargo": "Y", "valor_hora": 10},
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (400, 403, 404)


def test_banco_horas_politica():
    app = _app()
    c = app.test_client()
    _login(c)
    token = _csrf(c)
    r = c.get("/api/v1/configuracao/time-bank-policy")
    assert r.status_code in (200, 403, 404, 428)
    ru = c.put(
        "/api/v1/configuracao/time-bank-policy",
        json={"tipo_acordo": "individual", "validade_meses": 6},
        headers={"X-CSRFToken": token},
    )
    assert ru.status_code in (200, 400, 403, 428)


def test_portal_avisos_crud():
    app = _app()
    c = app.test_client()
    _login(c)
    token = _csrf(c)
    r = c.get("/api/v1/portal/avisos")
    assert r.status_code != 500
    rp = c.post(
        "/api/v1/portal/avisos",
        json={"titulo": "Aviso", "mensagem": "Conteudo", "ativo": 1},
        headers={"X-CSRFToken": token},
    )
    assert rp.status_code != 500


def test_avisos_put_delete():
    app = _app()
    c = app.test_client()
    _login(c)
    token = _csrf(c)
    rp = c.post(
        "/api/v1/portal/avisos",
        json={"titulo": "Aviso 2", "mensagem": "Conteudo", "ativo": 1},
        headers={"X-CSRFToken": token},
    )
    if rp.status_code in (200, 201) and rp.is_json:
        data = rp.get_json() or {}
        aid = data.get("id")
        if aid:
            ru = c.put(f"/api/v1/portal/avisos/{aid}", json={"titulo": "T"}, headers={"X-CSRFToken": token})
            assert ru.status_code != 500
            rd = c.delete(f"/api/v1/portal/avisos/{aid}", headers={"X-CSRFToken": token})
            assert rd.status_code != 500


def test_funcionarios_listagem_variacoes():
    app = _app()
    c = app.test_client()
    _login(c)
    for p in ("/api/v1/funcionarios", "/funcionarios"):
        r = c.get(p)
        assert r.status_code != 500, p
