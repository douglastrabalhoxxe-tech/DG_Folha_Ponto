"""Delegação de escopo por gestor real não pode ampliar a própria autoridade."""

import os
import re

import pytest

from modelos.funcionarios_model import add_funcionario, get_funcionario
from modelos.usuarios_model import add_usuario, get_user_permissions, grant_permission
from nucleo.access_scope import get_user_scopes, replace_user_scopes
from nucleo.database import get_conn, set_current_session
from nucleo.security_integrity import sign_user
from tests.test_cadastros_numeric_boundaries import client_admin as client_admin


@pytest.fixture
def scope_case(client_admin):
    client, _headers = client_admin
    set_current_session("admin", "admin", None)
    a = add_funcionario("Pessoa Operacao", "11144477735", "", "", "Cargo", 20, "2025-01-01", "Ativo", departamento="Operacao")
    b = add_funcionario("Pessoa Projetos", "52998224725", "", "", "Cargo", 20, "2025-01-01", "Ativo", departamento="Projetos")
    manager = add_usuario("scope.manager", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    target = add_usuario("scope.target", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    for permission in ("permissions.manage", "funcionarios.manage", "ponto.view"):
        grant_permission("scope.manager", permission)
    with get_conn() as conn:
        replace_user_scopes(conn, "scope.manager", [{"tipo": "setor", "valor": "Operacao"}])
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE id IN (?, ?)", (manager, target))
        sign_user(conn, manager)
        sign_user(conn, target)
    return client.application, target, a, b


def manager_client(app):
    client = app.test_client()
    page = client.get("/login").get_data(as_text=True)
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    login = client.post("/login", data={"username": "scope.manager", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": csrf})
    assert login.status_code == 302
    page = client.get("/usuarios").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert token
    return client, {"X-CSRFToken": token.group(1)}


def policy_of_target():
    with get_conn() as conn:
        scopes = [(row["escopo_tipo"], row["escopo_valor"]) for row in get_user_scopes(conn, "scope.target")]
    return get_user_permissions("scope.target"), scopes


def test_gestor_nao_delega_global_setor_alheio_ou_funcionario_fora_do_escopo(scope_case):
    app, target, _a, b = scope_case
    client, headers = manager_client(app)
    before = policy_of_target()
    invalid = [None, {}, ["not-object"], [{"tipo": "global", "valor": "*"}],
               [{"tipo": "setor", "valor": ""}], [{"tipo": "setor", "valor": "Projetos"}],
               [{"tipo": "funcionario", "valor": "not-integer"}], [{"tipo": "funcionario", "valor": str(b)}],
               [{"tipo": "unknown", "valor": "Operacao"}]]
    for scopes in invalid:
        response = client.put(f"/api/v1/usuarios/{target}/permissoes", json={"permissoes": ["ponto.view"], "escopos": scopes}, headers=headers)
        assert response.status_code == 403, (scopes, response.get_json())
        assert policy_of_target() == before


def test_gestor_delega_somente_escopo_que_possui_e_permissoes_atribuiveis(scope_case):
    app, target, a, _b = scope_case
    client, headers = manager_client(app)
    for scopes, expected in [([{"tipo": "setor", "valor": "Operacao"}], [("setor", "Operacao")]),
                             ([{"tipo": "funcionario", "valor": str(a)}], [("funcionario", str(a))])]:
        response = client.put(f"/api/v1/usuarios/{target}/permissoes", json={"permissoes": ["ponto.view"], "escopos": scopes}, headers=headers)
        assert response.status_code == 200, response.get_json()
        permissions, actual = policy_of_target()
        assert "ponto.view" in permissions
        assert actual == expected
    before = policy_of_target()
    response = client.put(f"/api/v1/usuarios/{target}/permissoes", json={"permissoes": ["logs.export"], "escopos": []}, headers=headers)
    assert response.status_code == 403
    assert policy_of_target() == before


def test_escopo_global_so_e_delegado_quando_persistido_no_gestor(scope_case):
    app, target, _a, _b = scope_case
    set_current_session("admin", "admin", None)
    with get_conn() as conn:
        replace_user_scopes(conn, "scope.manager", [{"tipo": "global", "valor": "*"}])
    client, headers = manager_client(app)
    response = client.put(f"/api/v1/usuarios/{target}/permissoes", json={"permissoes": ["ponto.view"], "escopos": [{"tipo": "global", "valor": "*"}]}, headers=headers)
    assert response.status_code == 200, response.get_json()
    assert policy_of_target()[1] == [("global", "*")]


def test_funcionario_bearer_le_somente_seu_cadastro_e_nao_altera(scope_case):
    from modelos.sessoes_model import create_session

    app, _target, a, b = scope_case
    set_current_session("admin", "admin", None)
    uid = add_usuario("self.employee", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", a)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,))
        sign_user(conn, uid)
    token = create_session("self.employee", funcionario_id=a, channel="api")
    client = app.test_client()
    headers = {"Authorization": f"Bearer {token}"}
    response = client.get("/api/v1/funcionarios?todos=1", headers=headers)
    assert response.status_code == 200, response.get_json()
    assert [item["id"] for item in response.get_json()["data"]] == [a]
    assert client.get(f"/api/v1/funcionarios/{a}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/funcionarios/{b}", headers=headers).status_code == 403
    portal = client.get("/app/funcionario", headers=headers)
    assert portal.status_code == 200
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', portal.get_data(as_text=True))
    assert csrf
    headers["X-CSRFToken"] = csrf.group(1)
    assert client.patch(f"/api/v1/funcionarios/{a}", json={"nome": "nao autorizado"}, headers=headers).status_code == 403
    assert get_funcionario(a, force_all=True)["nome"] == "Pessoa Operacao"
    assert client.get(f"/api/v1/funcionarios/{a}/foto", headers=headers).status_code == 404
    assert client.get(f"/api/v1/funcionarios/{b}/foto", headers=headers).status_code == 403
    with get_conn() as conn:
        assert conn.execute("SELECT count(*) FROM funcionarios").fetchone()[0] == 2
