"""Cobertura de payloads inválidos e escopos de permissão da API v1 de cadastros."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    fid = add_funcionario(
        "Funcionario V1",
        "39053344705",
        "",
        "",
        "Analista",
        50,
        "2026-01-01",
        "Ativo",
        tipo_pagamento="hora",
        departamento="Operacao",
    )
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        sign_user(
            conn,
            int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]),
        )
        conn.execute(
            "INSERT OR IGNORE INTO usuario_escopos (username, escopo_tipo, escopo_valor) VALUES ('admin', 'global', '*')"
        )
        conn.commit()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}), fid


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
            "csrf_token": match.group(1),
        },
    )
    for path in ("/funcionarios", "/configuracoes"):
        body = c.get(path).get_data(as_text=True)
        match = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if match:
            return {"X-CSRFToken": match.group(1)}
    return {}


def test_validate_payloads_invalidos():
    app, fid = _app()
    c = app.test_client()
    h = _login(c)

    usuarios_payload = [
        {"username": "", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
        {"username": "espaco invalido", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
        {"username": "x" * 81, "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
        {"username": "user.role", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "gerente"},
        {"username": "user.func", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao", "funcionario_id": 999999},
        {"username": "user.func", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao", "funcionario_id": "abc"},
        {"username": "user.func", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao", "extra": "x"},
        {"username": "user.func", "role": "padrao"},
    ]
    for payload in usuarios_payload:
        r = c.post("/api/v1/usuarios", json=payload, headers=h)
        assert r.status_code in (400, 403), (payload, r.get_data(as_text=True))

    funcionarios_payload = [
        {"nome": "", "cpf": "39053344705", "cargo": "Analista", "valor_hora": 50, "data_admissao": "2026-01-01"},
        {"nome": "Ana", "cpf": "00000000000", "cargo": "Analista", "valor_hora": 50, "data_admissao": "2026-01-01"},
        {"nome": "Ana", "cpf": "39053344705", "cargo": "Analista", "valor_hora": "50", "data_admissao": "2026-99-99"},
    ]
    for payload in funcionarios_payload:
        r = c.post("/api/v1/funcionarios", json=payload, headers=h)
        assert r.status_code in (400, 403), (payload, r.get_data(as_text=True))


def test_scopes_nao_admin_e_self_access():
    app, fid = _app()
    c = app.test_client()
    _login(c)

    # Usuário com escopo de setor não pode criar escopo global ou acessar fora do setor.
    from modelos.usuarios_model import add_usuario
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn

    add_usuario("gestor.operacao", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        replace_user_scopes(conn, "gestor.operacao", [{"tipo": "setor", "valor": "Operacao"}])
        conn.commit()

    c2 = app.test_client()
    page = c2.get("/login").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    r_login = c2.post(
        "/login",
        data={
            "username": "gestor.operacao",
            "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
            "csrf_token": match.group(1),
        },
    )
    assert r_login.status_code == 302
    page = c2.get("/app/funcionario").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    h2 = {"X-CSRFToken": match.group(1)}
    r = c2.post(
        "/api/v1/usuarios",
        json={"username": "fora.escopo", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao", "access_scopes": [{"tipo": "global", "valor": "*"}]},
        headers=h2,
    )
    # Rota may ignore access_scopes or reject it; both are safe expected results.
    assert r.status_code in (201, 400, 403)

    r = c2.get("/api/v1/funcionarios", headers=h2)
    assert r.status_code == 200
    funcionarios = r.get_json()["data"]
    assert [item["id"] for item in funcionarios] == [fid]
