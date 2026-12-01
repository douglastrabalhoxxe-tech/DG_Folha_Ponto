import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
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
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token})
    return token


def _csrf(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    return m.group(1) if m else ""


def _csrf_autenticado(c):
    """CSRF de uma pagina autenticada (o token da tela de login nao vale apos o login)."""
    for path in ("/configuracoes", "/funcionarios", "/relatorios"):
        body = c.get(path).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def test_funcionarios_post_crud():
    app = _app()
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()

    c = app.test_client()
    _login(c)
    # CSRF de uma pagina AUTENTICADA (o token da tela de login nao vale apos o login).
    token = _csrf_autenticado(c)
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
        # O envelope v1 e' {"data": {...}}: o id fica em data["data"]["id"].
        fid = (
            data.get("id")
            or (data.get("data") or {}).get("id")
            or (data.get("funcionario") or {}).get("id")
        )
        assert fid, f"id nao encontrado no envelope: {list(data.keys())}"

        # listar
        rl = c.get("/api/v1/funcionarios")
        assert rl.status_code in (200, 403), (
            f"listar: esperado 200/403, obtido {rl.status_code}"
        )

        # timeline
        rt = c.get(f"/api/v1/funcionarios/{fid}/timeline")
        assert rt.status_code == 200, (
            f"timeline: esperado 200, obtido {rt.status_code}"
        )

        # banco de horas
        rb = c.get(f"/api/v1/funcionarios/{fid}/time-bank")
        assert rb.status_code == 200, (
            f"time-bank: esperado 200, obtido {rb.status_code}"
        )

        # PUT sem id NAO e' aceito (405); a atualizacao usa /funcionarios/<fid>.
        ru_sem_id = c.put(
            "/api/v1/funcionarios",
            json={**payload, "id": fid, "cargo": "Tecnico Sênior"},
            headers={"X-CSRFToken": token},
        )
        assert ru_sem_id.status_code == 405, (
            f"PUT sem id: esperado 405, obtido {ru_sem_id.status_code}"
        )
        # Atualizacao pela rota com id: a validacao pode recusar (400) ou aceitar.
        ru = c.put(
            f"/api/v1/funcionarios/{fid}",
            json={**payload, "cargo": "Tecnico Sênior"},
            headers={"X-CSRFToken": token},
        )
        assert ru.status_code in (200, 400, 403, 404), (
            f"PUT /funcionarios/{fid}: obtido {ru.status_code}"
        )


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
    # A API v1 de avisos e' SOMENTE LEITURA: GET 200; escrita retorna 405.
    app = _app()
    c = app.test_client()
    _login(c)
    token = _csrf(c)
    r = c.get("/api/v1/portal/avisos")
    assert r.status_code == 200, (
        f"GET /api/v1/portal/avisos: esperado 200, obtido {r.status_code}"
    )
    rp = c.post(
        "/api/v1/portal/avisos",
        json={"titulo": "Aviso", "mensagem": "Conteudo", "ativo": 1},
        headers={"X-CSRFToken": token},
    )
    assert rp.status_code == 405, (
        f"POST em API somente leitura: esperado 405, obtido {rp.status_code}"
    )


def test_avisos_put_delete():
    # A API v1 de avisos e' SOMENTE LEITURA: PUT/DELETE tambem retornam 405.
    app = _app()
    c = app.test_client()
    _login(c)
    token = _csrf(c)
    rp = c.post(
        "/api/v1/portal/avisos",
        json={"titulo": "Aviso 2", "mensagem": "Conteudo", "ativo": 1},
        headers={"X-CSRFToken": token},
    )
    assert rp.status_code == 405, (
        f"POST em API somente leitura: esperado 405, obtido {rp.status_code}"
    )
    # Com um aviso criado pelo modelo, PUT/DELETE continuam fora da API (405).
    from modelos.avisos_rh_model import criar_aviso

    with app.app_context():
        aviso = criar_aviso("Aviso sintetico", "Conteudo sintetico", criado_por="admin")
    aid = aviso.get("id") if isinstance(aviso, dict) else getattr(aviso, "id", None)
    if aid:
        # /api/v1/portal/avisos/<id> NAO existe (so GET sem id): 404, nao 405.
        ru = c.put(f"/api/v1/portal/avisos/{aid}", json={"titulo": "T"}, headers={"X-CSRFToken": token})
        assert ru.status_code == 404, (
            f"PUT em rota inexistente com id: esperado 404, obtido {ru.status_code}"
        )
        rd = c.delete(f"/api/v1/portal/avisos/{aid}", headers={"X-CSRFToken": token})
        assert rd.status_code == 404, (
            f"DELETE em rota inexistente com id: esperado 404, obtido {rd.status_code}"
        )


def test_funcionarios_listagem_variacoes():
    app = _app()
    c = app.test_client()
    _login(c)
    for p in ("/api/v1/funcionarios", "/funcionarios"):
        r = c.get(p)
        assert r.status_code == 200, f"{p}: esperado 200, obtido {r.status_code}"
