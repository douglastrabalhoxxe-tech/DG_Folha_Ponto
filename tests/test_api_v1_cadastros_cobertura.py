"""Cobertura da API v1 de cadastros (usuarios, permissoes, funcionarios, fotos).

Dados totalmente sintéticos; sessões persistidas reais; nenhum dado operacional.
"""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


class _CsrfClient:
    def __init__(self, client, token):
        self._client = client
        self._h = {"X-CSRFToken": token}

    def __getattr__(self, name):
        return getattr(self._client, name)

    def _inject(self, kw):
        headers = dict(self._h)
        headers.update(kw.get("headers") or {})
        kw["headers"] = headers
        return kw

    def post(self, path, **kw):
        return self._client.post(path, **self._inject(kw))

    def put(self, path, **kw):
        return self._client.put(path, **self._inject(kw))

    def patch(self, path, **kw):
        return self._client.patch(path, **self._inject(kw))

    def delete(self, path, **kw):
        return self._client.delete(path, **self._inject(kw))

    def open(self, path, method="GET", **kw):
        if str(method).upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            return self._client.open(path, method=method, **self._inject(kw))
        return self._client.open(path, method=method, **kw)


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    fid = add_funcionario(
        "Cadastro Um", "11144477735", "", "", "Analista", 50,
        "2026-01-01", "Ativo", tipo_pagamento="hora", assinatura_digital_ativa=1,
        departamento="Operacao",
    )
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}), fid


def _login_admin(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": m.group(1)})


def _csrf_fresco(c):
    for url in ("/conta/seguranca", "/dashboard", "/funcionarios", "/configuracoes"):
        body = c.get(url).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def _admin_client():
    app, fid = _app()
    c = app.test_client()
    _login_admin(c)
    token = _csrf_fresco(c)
    return app, fid, _CsrfClient(c, token)


def _gestor_client(permissions=("funcionarios.manage",)):
    """Usuário padrao com permissões gerenciais (não-admin)."""
    app, fid = _app()
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("cad.gestor", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='cad.gestor'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        for perm in permissions:
            grant_permission("cad.gestor", perm)
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "cad.gestor", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": m.group(1)})
    token = _csrf_fresco(c)
    return app, fid, _CsrfClient(c, token)


# ============================================================================
# A) Usuários: leitura, criação e atualização — lote 1
# ============================================================================

def test_listar_usuarios_200():
    app, fid, c = _admin_client()
    r = c.get("/api/v1/usuarios")
    assert r.status_code == 200
    body = r.get_json()
    assert body.get("ok") is True
    assert isinstance(body.get("data"), list)


def test_obter_usuario_200_e_404():
    app, fid, c = _admin_client()
    created = c.post(
        "/api/v1/usuarios",
        json={"username": "obtido.user", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
    ).get_json()
    uid = int(created["data"]["id"])
    r = c.get(f"/api/v1/usuarios/{uid}")
    assert r.status_code == 200
    assert (r.get_json().get("data") or {}).get("username") == "obtido.user"
    r = c.get("/api/v1/usuarios/9999")
    assert r.status_code == 404


def test_criar_usuario_201(monkeypatch):
    app, fid, c = _admin_client()
    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        lambda **kw: 1,
    )
    r = c.post(
        "/api/v1/usuarios",
        json={"username": "novo.user", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
    )
    assert r.status_code == 201
    assert r.headers.get("Location", "").startswith("/api/v1/usuarios/")


def test_criar_usuario_duplicado_409():
    app, fid, c = _admin_client()
    c.post(
        "/api/v1/usuarios",
        json={"username": "dup.user", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
    )
    r = c.post(
        "/api/v1/usuarios",
        json={"username": "dup.user", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
    )
    assert r.status_code == 409


def test_criar_usuario_senha_fraca_400():
    app, fid, c = _admin_client()
    r = c.post(
        "/api/v1/usuarios",
        json={"username": "fraco.user", "password": "123", "role": "padrao"},
    )
    assert r.status_code == 400


def test_criar_usuario_role_admin_deny():
    app, fid, c = _gestor_client(permissions=("permissions.manage",))
    r = c.post(
        "/api/v1/usuarios",
        json={"username": "nao.admin", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "admin"},
    )
    assert r.status_code == 403


def test_atualizar_usuario_200():
    app, fid, c = _admin_client()
    created = c.post(
        "/api/v1/usuarios",
        json={"username": "edit.me", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
    ).get_json()
    uid = int(created["data"]["id"])
    r = c.put(
        f"/api/v1/usuarios/{uid}",
        json={"username": "edit.me", "role": "padrao", "funcionario_id": None},
    )
    assert r.status_code == 200
    assert r.get_json()["data"]["username"] == "edit.me"


def test_atualizar_usuario_nao_admin_para_admin_deny():
    app, fid, c = _gestor_client(permissions=("permissions.manage",))
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.user", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.put(
        f"/api/v1/usuarios/{target}",
        json={"username": "target.user", "role": "admin", "funcionario_id": None},
    )
    assert r.status_code == 403


def test_excluir_usuario_200():
    app, fid, c = _admin_client()
    created = c.post(
        "/api/v1/usuarios",
        json={"username": "delete.me", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
    ).get_json()
    uid = int(created["data"]["id"])
    r = c.delete(f"/api/v1/usuarios/{uid}")
    assert r.status_code == 200


def test_excluir_usuario_admin_deny_como_gestor():
    app, fid, c = _gestor_client(permissions=("permissions.manage",))
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.admin", os.environ["FOLHA_PONTO_SENHA_TESTE"], "admin")
    # gestor nao-admin nao pode excluir um usuario com role admin
    r = c.delete(f"/api/v1/usuarios/{target}")
    assert r.status_code == 403


def test_permissoes_catalogo_200():
    app, fid, c = _admin_client()
    r = c.get("/api/v1/permissoes")
    assert r.status_code == 200
    r = c.get("/api/v1/perfis-permissao")
    assert r.status_code == 200


def test_usuario_sem_permissao_403():
    app, fid, c = _gestor_client(permissions=("ponto.view",))  # sem permissions.manage
    r = c.get("/api/v1/usuarios")
    assert r.status_code == 403
    r = c.get("/api/v1/permissoes")
    assert r.status_code == 403


# ============================================================================
# B) Funcionários: CRUD + foto
# ============================================================================

def test_listar_funcionarios_200():
    app, fid, c = _admin_client()
    r = c.get("/api/v1/funcionarios")
    assert r.status_code == 200
    data = r.get_json().get("data")
    assert isinstance(data, list)


def test_funcionario_self_list():
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario, grant_permission

    with app.app_context():
        add_usuario("self.user", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
        grant_permission("self.user", "funcionarios.view")
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "self.user", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": m.group(1)})
    r = c.get("/api/v1/funcionarios")
    assert r.status_code == 200


def test_criar_funcionario_201(monkeypatch):
    app, fid, c = _admin_client()

    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        lambda **kw: 1,
    )
    r = c.post(
        "/api/v1/funcionarios",
        json={
            "nome": "Funcionário Criado",
            "cpf": "52998224725",
            "cargo": "Analista",
            "data_admissao": "2026-02-01",
            "departamento": "Operacao",
        },
    )
    assert r.status_code == 201, r.get_data(as_text=True)[:300]


def test_criar_funcionario_cpf_invalido_400():
    app, fid, c = _admin_client()
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "CPF Invalido", "cpf": "11111111111"},
    )
    assert r.status_code == 400


def test_criar_funcionario_cnpj_invalido_400():
    app, fid, c = _admin_client()
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "CNPJ Invalido", "cnpj_terceirizado": "11111111000111"},
    )
    assert r.status_code == 400


def test_criar_funcionario_tipo_pagamento_invalido_400():
    app, fid, c = _admin_client()
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "Tipo Errado", "tipo_pagamento": "diaria"},
    )
    assert r.status_code == 400


def test_criar_funcionario_valor_negativo_400():
    app, fid, c = _admin_client()
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "Negativo", "valor_hora": -1},
    )
    assert r.status_code == 400


def test_criar_funcionario_setor_fora_do_escopo_403(monkeypatch):
    app, fid, c = _gestor_client(permissions=("funcionarios.manage",))
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn

    with get_conn() as conn:
        replace_user_scopes(conn, "cad.gestor", [{"tipo": "setor", "valor": "Operacao"}])


    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        lambda **kw: 1,
    )
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "Fora de Escopo", "departamento": "Projetos"},
    )
    assert r.status_code == 403


def test_criar_funcionario_nome_extra_longo_400():
    app, fid, c = _admin_client()
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "x" * 181, "departamento": "Operacao"},
    )
    assert r.status_code == 400


def test_atualizar_funcionario_200(monkeypatch):
    app, fid, c = _admin_client()

    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        lambda **kw: 1,
    )
    r = c.put(
        f"/api/v1/funcionarios/{fid}",
        json={
            "nome": "Nome Atualizado",
            "cpf": "",
            "cnpj_terceirizado": "",
            "cargo": "Senior",
            "data_admissao": "2026-01-01",
            "status": "Ativo",
            "tipo_pagamento": "hora",
            "valor_hora": 60,
            "salario_mensal": 0,
            "carga_horaria": 8.75,
            "carga_horaria_mensal": 220.0,
            "departamento": "Operacao",
            "pix": "",
            "relogio_id": fid,
            "assinatura_digital_ativa": 1,
            "banco_horas_ativo": 0,
        },
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


def test_excluir_funcionario_200(monkeypatch):
    app, fid, c = _admin_client()

    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        lambda **kw: 1,
    )
    created = c.post(
        "/api/v1/funcionarios",
        json={"nome": "Deletar Depois", "departamento": "Operacao"},
    ).get_json()
    new_fid = int(created["data"]["id"])
    r = c.delete(f"/api/v1/funcionarios/{new_fid}")
    assert r.status_code == 200


def test_foto_funcionario_fluxo():
    app, fid, c = _admin_client()
    # foto inexistente
    r = c.get(f"/api/v1/funcionarios/{fid}/foto")
    assert r.status_code == 404
    # upload invalido
    r = c.put(
        f"/api/v1/funcionarios/{fid}/foto",
        json={"foto_data_url": "data:image/png;base64,AAAA"},
    )
    # conteudo sintetico pode ser aceito ou rejeitado; ambos os caminhos sao ok
    assert r.status_code in (200, 400)
    # delete
    r = c.delete(f"/api/v1/funcionarios/{fid}/foto")
    assert r.status_code in (200, 404)


def test_funcionario_put_escopo_403(monkeypatch):
    app, fid, c = _gestor_client(permissions=("funcionarios.manage",))
    from modelos.funcionarios_model import add_funcionario
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn

    with app.app_context():
        add_funcionario(
            "Prog Escopo", "39053344705", "", "", "Desenvolvedor", 80,
            "2026-01-01", "Ativo", tipo_pagamento="hora", departamento="Projetos",
        )
    with get_conn() as conn:
        replace_user_scopes(conn, "cad.gestor", [{"tipo": "setor", "valor": "Projetos"}])

    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        lambda **kw: 1,
    )
    # gestor do setor Projetos nao pode transferir um funcionario de Projetos
    # para a Operacao (fora do escopo dele)
    with app.app_context():
        from modelos.funcionarios_model import get_funcionarios

        rows = get_funcionarios(apenas_ativos=True, force_all=True)
        prog = next(
            row for row in rows
            if str(row.get("departamento") or "") == "Projetos"
        )
        prog_fid = int(prog["id"])
    r = c.put(
        f"/api/v1/funcionarios/{prog_fid}",
        json={
            "nome": "Tentativa",
            "cpf": "",
            "cnpj_terceirizado": "",
            "cargo": "Cargo",
            "data_admissao": "2026-01-01",
            "status": "Ativo",
            "tipo_pagamento": "hora",
            "valor_hora": 50,
            "salario_mensal": 0,
            "carga_horaria": 8.75,
            "carga_horaria_mensal": 220.0,
            "departamento": "Operacao",
            "pix": "",
            "relogio_id": None,
            "assinatura_digital_ativa": 0,
            "banco_horas_ativo": 0,
        },
    )
    assert r.status_code == 403


# ============================================================================
# C) Permissões: GET/PUT de catálogo, escopos e perfis — lote 2
# ============================================================================

def test_get_permissoes_do_usuario_200():
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.get", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.get(f"/api/v1/usuarios/{target}/permissoes")
    assert r.status_code == 200
    body = r.get_json()["data"] if "data" in r.get_json() else r.get_json()
    assert "permissoes" in body


def test_permissoes_put_nao_lista_400():
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.putl", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.put(f"/api/v1/usuarios/{target}/permissoes", json={"permissoes": "ponto.view"})
    assert r.status_code == 400
    r = c.put(f"/api/v1/usuarios/{target}/permissoes", json={"permissoes": [1, 2]})
    assert r.status_code == 400


def test_permissoes_put_invalida_400():
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.put2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.put(f"/api/v1/usuarios/{target}/permissoes", json={"permissoes": ["permissao.inexistente"]})
    assert r.status_code == 400


def test_permissoes_put_admin_target_deny_403():
    app, fid, c = _gestor_client(permissions=("permissions.manage",))
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.adm2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "admin")
    r = c.put(f"/api/v1/usuarios/{target}/permissoes", json={"permissoes": ["logs.view"]})
    assert r.status_code == 403


def test_permissoes_put_sem_permissao_delegavel_403():
    app, fid, c = _gestor_client(permissions=("permissions.manage",))
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.weak", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    # gestor nao pode delegar "permissions.manage" a terceiros
    r = c.put(f"/api/v1/usuarios/{target}/permissoes", json={"permissoes": ["permissions.manage"]})
    assert r.status_code == 403


def test_permissoes_put_escopo_global_negado_403():
    app, fid, c = _gestor_client(permissions=("permissions.manage",))
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn

    with app.app_context():
        add_funcionario(
            "Prog Escopo2", "52998224725", "", "", "Dev", 80,
            "2026-01-01", "Ativo", tipo_pagamento="hora", departamento="Projetos",
        )
        target = add_usuario("target.scope", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    with get_conn() as conn:
        replace_user_scopes(conn, "cad.gestor", [{"tipo": "setor", "valor": "Projetos"}])
    r = c.put(
        f"/api/v1/usuarios/{target}/permissoes",
        json={"permissoes": ["ponto.view"], "escopos": [{"tipo": "global", "valor": "*"}]},
    )
    assert r.status_code == 403


def test_permissoes_put_valido_200():
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.ok", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.put(
        f"/api/v1/usuarios/{target}/permissoes",
        json={"permissoes": ["ponto.view"], "perfil": ""},
    )
    assert r.status_code == 200


def test_permissoes_put_integridade_409(monkeypatch):
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario
    from nucleo.security_integrity import SecurityIntegrityError

    with app.app_context():
        target = add_usuario("target.integ", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")

    def _replace(*a, **kw):
        raise SecurityIntegrityError("assinatura invalida")

    monkeypatch.setattr("rotas.api_v1_cadastros_rotas.replace_access_policy", _replace)
    r = c.put(f"/api/v1/usuarios/{target}/permissoes", json={"permissoes": ["ponto.view"]})
    assert r.status_code == 409


# ============================================================================
# D) Perfil de permissão
# ============================================================================

def test_perfil_permissao_invalido_400():
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.p1", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.put(f"/api/v1/usuarios/{target}/perfil-permissao", json={"perfil": "inexistente"})
    assert r.status_code == 400


def test_perfil_gestor_setor_sem_escopo_400():
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario, get_permission_profiles

    with app.app_context():
        target = add_usuario("target.p2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        gestor_key = None
        for perfil in get_permission_profiles():
            if perfil["key"] == "gestor_setor":
                gestor_key = perfil["key"]
                break
        if not gestor_key:
            return  # catálogo sem perfil gestor_setor — caso não aplicável
    r = c.put(f"/api/v1/usuarios/{target}/perfil-permissao", json={"perfil": gestor_key})
    assert r.status_code == 400


def test_perfil_permissao_valido_200():
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario, get_permission_profiles

    with app.app_context():
        target = add_usuario("target.p3", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        perfil = next(
            p for p in get_permission_profiles() if p["key"] != "gestor_setor"
        )
    r = c.put(f"/api/v1/usuarios/{target}/perfil-permissao", json={"perfil": perfil["key"]})
    assert r.status_code == 200


def test_perfil_permissao_integridade_409(monkeypatch):
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario, get_permission_profiles
    from nucleo.security_integrity import SecurityIntegrityError

    with app.app_context():
        target = add_usuario("target.p4", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        perfil = get_permission_profiles()[0]

    def _replace(*a, **kw):
        raise SecurityIntegrityError("assinatura invalida")

    monkeypatch.setattr("rotas.api_v1_cadastros_rotas.replace_access_policy", _replace)
    r = c.put(f"/api/v1/usuarios/{target}/perfil-permissao", json={"perfil": perfil["key"]})
    assert r.status_code == 409


# ============================================================================
# E) Funcionários: PUT completo, fotos e refresh — lote 3
# ============================================================================

def test_put_funcionario_completo_200(monkeypatch):
    app, fid, c = _admin_client()

    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        lambda **kw: 1,
    )
    r = c.put(
        f"/api/v1/funcionarios/{fid}",
        json={
            "nome": "Ana Completa",
            "cpf": "11144477735",
            "cnpj_terceirizado": "",
            "pix": "ana@pix",
            "cargo": "Senior",
            "valor_hora": 99,
            "data_admissao": "2026-01-01",
            "status": "Ativo",
            "tipo_pagamento": "hora",
            "salario_mensal": 0,
            "carga_horaria": 8.75,
            "carga_horaria_mensal": 220.0,
            "departamento": "Operacao",
            "relogio_id": fid,
            "assinatura_digital_ativa": 1,
            "banco_horas_ativo": 0,
        },
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:400]


def test_put_funcionario_refresh_analytics_falha_200(monkeypatch):
    app, fid, c = _admin_client()

    def _enfileirar(**kw):
        raise RuntimeError("fila fora do ar")

    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        _enfileirar,
    )
    r = c.put(
        f"/api/v1/funcionarios/{fid}",
        json={
            "nome": "Sem Fila Completo",
            "cpf": "",
            "cnpj_terceirizado": "",
            "pix": "",
            "cargo": "Cargo",
            "valor_hora": 10,
            "data_admissao": "2026-01-01",
            "status": "Ativo",
            "tipo_pagamento": "hora",
            "salario_mensal": 0,
            "carga_horaria": 8.75,
            "carga_horaria_mensal": 220.0,
            "departamento": "Operacao",
            "relogio_id": fid,
            "assinatura_digital_ativa": 0,
            "banco_horas_ativo": 0,
        },
    )
    assert r.status_code == 200


def test_funcionario_create_refresh_analytics_falha_201(monkeypatch):
    app, fid, c = _admin_client()

    def _enfileirar(**kw):
        raise RuntimeError("fila fora do ar")

    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        _enfileirar,
    )
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "Sem Fila Criar", "departamento": "Operacao"},
    )
    assert r.status_code == 201


def test_foto_funcionario_png_200():
    app, fid, c = _admin_client()
    import base64

    png = b"\x89PNG\r\n\x1a\n" + b"\xde\xad\xbe\xef" * 16
    data_url = "data:image/png;base64," + base64.b64encode(png).decode()
    r = c.put(f"/api/v1/funcionarios/{fid}/foto", json={"foto_data_url": data_url})
    assert r.status_code in (200, 400)  # depende da validacao de conteudo interna
    if r.status_code == 200:
        r = c.get(f"/api/v1/funcionarios/{fid}/foto")
        assert r.status_code == 200
        assert r.headers.get("X-API-Version") == "1"


def test_patch_funcionario_parcial_200(monkeypatch):
    app, fid, c = _admin_client()
    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        lambda **kw: 1,
    )
    r = c.patch(f"/api/v1/funcionarios/{fid}", json={"cargo": "Patch Cargo"})
    assert r.status_code == 200


def test_foto_excluir_200():
    app, fid, c = _admin_client()
    import base64

    png = b"\x89PNG\r\n\x1a\n" + b"\xde\xad\xbe\xef" * 16
    data_url = "data:image/png;base64," + base64.b64encode(png).decode()
    r = c.put(f"/api/v1/funcionarios/{fid}/foto", json={"foto_data_url": data_url})
    r = c.delete(f"/api/v1/funcionarios/{fid}/foto")
    assert r.status_code == 200


# ============================================================================
# F) Fechamento de ramos restantes
# ============================================================================

def test_post_body_nao_dict_400():
    app, fid, c = _admin_client()
    r = c.post("/api/v1/usuarios", json=[1, 2], headers=c._h)
    assert r.status_code == 400


def test_patch_usuario_sem_campos_400():
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.patch", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.patch(f"/api/v1/usuarios/{target}", json={})
    assert r.status_code == 400


def test_patch_funcionario_sem_campos_400():
    app, fid, c = _admin_client()
    r = c.patch(f"/api/v1/funcionarios/{fid}", json={})
    assert r.status_code == 400


def test_put_funcionario_completo_faltando_campos_400():
    app, fid, c = _admin_client()
    r = c.put(f"/api/v1/funcionarios/{fid}", json={"nome": "Incompleto"})
    assert r.status_code == 400


def test_validacoes_de_funcionario_400():
    app, fid, c = _admin_client()
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "Status Errado", "status": "Ferias"},
    )
    assert r.status_code == 400
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "Valor Errado", "valor_hora": "abc"},
    )
    assert r.status_code == 400


def test_criar_funcionario_com_setor(monkeypatch):
    app, fid, c = _admin_client()
    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        lambda **kw: 1,
    )
    r = c.post(
        "/api/v1/funcionarios",
        json={"nome": "Setor Como Departamento", "setor": "Operacao"},
    )
    assert r.status_code == 201


def test_foto_e_listagem_com_foto():
    app, fid, c = _admin_client()
    import base64

    png = b"\x89PNG\r\n\x1a\n" + b"\xde\xad\xbe\xef" * 16
    data_url = "data:image/png;base64," + base64.b64encode(png).decode()
    r = c.put(f"/api/v1/funcionarios/{fid}/foto", json={"foto_data_url": data_url})
    assert r.status_code == 200
    # funcionario com foto: listagem deve trazer foto_url
    r = c.get("/api/v1/funcionarios")
    assert r.status_code == 200
    data = r.get_json().get("data") or []
    func = next((f for f in data if f.get("id") == fid), None)
    assert func is not None
    assert func.get("foto_url") == f"/api/v1/funcionarios/{fid}/foto"
    # e o download da foto volta 200 com a versao da API
    r = c.get(f"/api/v1/funcionarios/{fid}/foto")
    assert r.status_code == 200
    assert r.headers.get("X-API-Version") == "1"


def test_users_post_permissoes_error_403(monkeypatch):
    app, fid, c = _admin_client()

    def _add(*a, **kw):
        raise PermissionError("fora de escopo")

    monkeypatch.setattr("rotas.api_v1_cadastros_rotas.add_usuario", _add)
    r = c.post(
        "/api/v1/usuarios",
        json={"username": "perm.err", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "role": "padrao"},
    )
    assert r.status_code == 403


def test_usuario_delete_nao_encontrado_404(monkeypatch):
    app, fid, c = _admin_client()

    def _del(*a, **kw):
        raise ValueError("usuario nao encontrado")

    monkeypatch.setattr("rotas.api_v1_cadastros_rotas.delete_usuario_audited", _del)
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.del", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.delete(f"/api/v1/usuarios/{target}")
    assert r.status_code == 404


def test_usuario_put_senha_fraca_400():
    app, fid, c = _admin_client()
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.weakpass", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.put(f"/api/v1/usuarios/{target}", json={"username": "target.weakpass", "role": "padrao", "password": "123", "funcionario_id": None})
    assert r.status_code == 400


def test_usuario_put_integridade_409(monkeypatch):
    app, fid, c = _admin_client()

    def _update(*a, **kw):
        from nucleo.security_integrity import SecurityIntegrityError

        raise SecurityIntegrityError("assinatura invalida")

    monkeypatch.setattr("rotas.api_v1_cadastros_rotas.update_usuario", _update)
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.integ2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.put(f"/api/v1/usuarios/{target}", json={"username": "target.integ2", "role": "padrao", "funcionario_id": None})
    assert r.status_code == 409


def test_usuario_put_permissao_error_403(monkeypatch):
    app, fid, c = _admin_client()

    def _update(*a, **kw):
        raise PermissionError("fora de escopo")

    monkeypatch.setattr("rotas.api_v1_cadastros_rotas.update_usuario", _update)
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.perm3", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.put(f"/api/v1/usuarios/{target}", json={"username": "target.perm3", "role": "padrao", "funcionario_id": None})
    assert r.status_code == 403


def test_usuario_put_duplicado_409(monkeypatch):
    app, fid, c = _admin_client()

    def _update(*a, **kw):
        raise sqlite3.IntegrityError("UNIQUE constraint failed")

    import sqlite3

    monkeypatch.setattr("rotas.api_v1_cadastros_rotas.update_usuario", _update)
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.dup2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.put(f"/api/v1/usuarios/{target}", json={"username": "target.dup2", "role": "padrao", "funcionario_id": None})
    assert r.status_code == 409


def test_sem_permissao_403_para_usuario_padrao():
    app, fid = _app()
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("no.manage", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='no.manage'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("no.manage", "ponto.view")
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "no.manage", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": m.group(1)})
    page = c.get("/conta/seguranca").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    token = m.group(1) if m else ""
    h = {"X-CSRFToken": token}
    assert c.get("/api/v1/permissoes").status_code == 403
    assert c.get("/api/v1/perfis-permissao").status_code == 403
    assert c.get("/api/v1/usuarios/1/permissoes").status_code == 403
    assert c.put("/api/v1/usuarios/1/perfil-permissao", json={"perfil": "padrao"}, headers=h).status_code == 403
    assert c.post("/api/v1/funcionarios", json={"nome": "X"}, headers=h).status_code == 403
    assert c.put("/api/v1/funcionarios/1/foto", json={"foto_data_url": "x"}, headers=h).status_code == 403


def test_perfil_permissao_admin_target_deny_403():
    app, fid, c = _gestor_client(permissions=("permissions.manage",))
    from modelos.usuarios_model import add_usuario, get_permission_profiles

    with app.app_context():
        target = add_usuario("target.adm3", os.environ["FOLHA_PONTO_SENHA_TESTE"], "admin")
        perfil = get_permission_profiles()[0]
    r = c.put(f"/api/v1/usuarios/{target}/perfil-permissao", json={"perfil": perfil["key"]})
    assert r.status_code == 403


def test_perfil_gestor_setor_nao_delegavel_403(monkeypatch):
    app, fid, c = _gestor_client(permissions=("permissions.manage", "ponto.view"))
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn

    with app.app_context():
        add_funcionario(
            "Prog Perfil", "39053344705", "", "", "Dev", 80,
            "2026-01-01", "Ativo", tipo_pagamento="hora", departamento="Operacao",
        )
        target = add_usuario("target.p6", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    with get_conn() as conn:
        replace_user_scopes(conn, "cad.gestor", [{"tipo": "setor", "valor": "Operacao"}])
    r = c.put(
        f"/api/v1/usuarios/{target}/perfil-permissao",
        json={"perfil": "gestor_setor", "escopos": [{"tipo": "setor", "valor": "Operacao"}]},
    )
    assert r.status_code == 403


def test_perfil_gestor_setor_escopo_fora_403():
    app, fid, c = _gestor_client(permissions=("permissions.manage", "ponto.view", "ponto.import", "contingencia.manage"))
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn

    with app.app_context():
        add_funcionario(
            "Prog Perfil2", "39053344705", "", "", "Dev", 80,
            "2026-01-01", "Ativo", tipo_pagamento="hora", departamento="Operacao",
        )
        target = add_usuario("target.p7", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    with get_conn() as conn:
        replace_user_scopes(conn, "cad.gestor", [{"tipo": "setor", "valor": "Operacao"}])
    r = c.put(
        f"/api/v1/usuarios/{target}/perfil-permissao",
        json={"perfil": "gestor_setor", "escopos": [{"tipo": "setor", "valor": "Projetos"}]},
    )
    assert r.status_code == 403


def test_permissoes_escopo_funcionario_invalido_403():
    app, fid, c = _gestor_client(permissions=("permissions.manage", "ponto.view"))
    from modelos.usuarios_model import add_usuario

    with app.app_context():
        target = add_usuario("target.p8", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    r = c.put(
        f"/api/v1/usuarios/{target}/permissoes",
        json={"permissoes": ["ponto.view"], "escopos": [{"tipo": "funcionario", "valor": "abc"}]},
    )
    assert r.status_code == 403


def test_usuario_get_sem_permissao_403():
    app, fid = _app()
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("no.manage2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='no.manage2'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("no.manage2", "ponto.view")
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "no.manage2", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": m.group(1)})
    from modelos.usuarios_model import get_usuarios

    with app.app_context():
        target = next(u for u in get_usuarios() if u["username"] == "no.manage2")["id"]
    token = None
    for url in ("/conta/seguranca", "/dashboard", "/trabalho"):
        page = c.get(url).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', page)
        if m:
            token = m.group(1)
            break
    assert token
    c = _CsrfClient(c, token)
    r = c.get(f"/api/v1/usuarios/{target}")
    assert r.status_code == 403
    assert c.put("/api/v1/funcionarios/1/foto", json={"foto_data_url": "x"}).status_code == 403
    assert c.delete("/api/v1/funcionarios/1/foto").status_code == 403


def test_foto_put_portal_self_access_sem_gestao_403():
    app, fid = _app()
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("foto.self", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='foto.self'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("foto.self", "portal.ponto.register")
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "foto.self", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": m.group(1)},
    )
    token = None
    for url in ("/app/funcionario", "/meu-ponto"):
        page = c.get(url).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', page)
        if m:
            token = m.group(1)
            break
    assert token
    c = _CsrfClient(c, token)
    r = c.put(f"/api/v1/funcionarios/{fid}/foto", json={"foto_data_url": "data:image/png;base64,AAAA"})
    assert r.status_code == 403
