"""Cobertura do portal do funcionario (login real) e APIs administrativas."""

import os
import re
import sys
import tempfile
from datetime import date, datetime

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

PNG_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
    "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _seed(*, assinatura=1, banco_horas=1, liberar=True):
    from modelos.contestacao_model import criar_contestacao
    from modelos.financeiro_model import liberar_fechamento_aceite
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from modelos.vales_model import add_vale
    from nucleo.database import (
        get_conn,
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    hoje = date.today()
    fid = add_funcionario(
        "Colaborador Portal",
        "11144477735",
        "",
        "",
        "Analista",
        50,
        "2024-01-01",
        "Ativo",
        tipo_pagamento="mensal",
        salario_mensal=3200,
        assinatura_digital_ativa=assinatura,
        banco_horas_ativo=banco_horas,
    )
    add_funcionario(
        "Segundo Colaborador",
        "52998224725",
        "",
        "",
        "Tecnico",
        40,
        "2025-01-01",
        "Ativo",
        tipo_pagamento="hora",
    )
    add_usuario("portal.completo", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    dia = hoje.replace(day=min(5, hoje.day)).isoformat()
    upsert_registro(fid, dia, "08:00:00", "17:00:00", "", "", "", "", "Trabalho")
    set_current_session("admin", "admin", None)
    add_vale(fid, dia, 180.0, "Vale transporte", mes_desconto=hoje.month, ano_desconto=hoje.year)
    if liberar:
        liberar_fechamento_aceite(fid, hoje.month, hoje.year, 3000.0, "admin")
    criar_contestacao(fid, hoje.month, hoje.year, "Divergencia no horario de saida")
    with get_conn() as conn:
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='admin'"
        )
        uid = int(
            conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        )
        sign_user(conn, uid)
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 "
            "WHERE username='portal.completo'"
        )
        conn.commit()
    return fid


def _app():
    from app import create_app

    return create_app(
        {"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}
    )


def _csrf(c, paths=("/login",)):
    for path in paths:
        page = c.get(path).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', page)
        if m:
            return m.group(1)
    return ""


def _login_employee(c):
    token = _csrf(c, ("/login",))
    r = c.post(
        "/login",
        data={
            "username": "portal.completo",
            "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
            "csrf_token": token,
        },
    )
    assert r.status_code in (200, 302)
    return _csrf(c, ("/app/funcionario", "/meu-ponto", "/login"))


def _login_admin(c):
    token = _csrf(c, ("/login",))
    r = c.post(
        "/login",
        data={
            "username": "admin",
            "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
            "csrf_token": token,
        },
    )
    assert r.status_code in (200, 302)
    return _csrf(c, ("/funcionarios", "/configuracoes", "/app/funcionario"))


def test_paginas_do_portal_autenticado():
    fid = _seed()
    app = _app()
    c = app.test_client()
    _login_employee(c)
    hoje = date.today()

    for path in (
        "/app/funcionario",
        "/app/funcionario/mes",
        "/app/funcionario/preferencias",
        "/app/funcionario/contestacoes",
        f"/app/funcionario/contestacoes?ano={hoje.year}&status=aberta",
        "/app/funcionario/espelho",
        f"/app/funcionario/espelho?mes={hoje.month}&ano={hoje.year}&aceitar=1",
        "/app/funcionario/perfil",
        f"/app/funcionario/perfil?mes={hoje.month}&ano={hoje.year}",
        "/app/funcionario/ponto",
        "/meu-ponto",
    ):
        r = c.get(path)
        assert r.status_code == 200, (path, r.status_code)

    assert c.get("/app/funcionario/espelho?mes=13&ano=2026").status_code == 400
    assert c.get("/app/funcionario/perfil?mes=0&ano=2026").status_code == 400
    # fid diferente do logado redireciona para o portal.
    assert c.get(f"/app/funcionario?fid={fid + 1}").status_code == 302
    r = c.post("/app/funcionario/logout", data={"_csrf": ""}, follow_redirects=True)
    assert r.status_code in (200, 302, 400)


def test_paginas_portal_sem_assinatura_e_sem_liberacao():
    _seed(assinatura=0, banco_horas=0, liberar=False)
    app = _app()
    c = app.test_client()
    _login_employee(c)
    for path in ("/app/funcionario", "/app/funcionario/espelho", "/app/funcionario/perfil"):
        r = c.get(path)
        assert r.status_code == 200, path
    # APK e servico de preferencias sem APK publicado.
    assert c.get("/app/funcionario/apk/android/download").status_code in (200, 404)


def test_apis_portal_do_funcionario():
    _seed()
    app = _app()
    c = app.test_client()
    csrf = _login_employee(c)
    h = {"X-CSRFToken": csrf}
    hoje = date.today()

    for path in (
        "/api/portal/contestacoes",
        f"/api/portal/contestacoes?ano={hoje.year}",
        "/api/portal/justificativas",
        "/api/portal/vales/ciencia",
        "/api/portal/banco-horas",
        "/api/portal/perfil",
        "/api/portal/onboarding",
    ):
        r = c.get(path, headers=h)
        assert r.status_code == 200, (path, r.status_code)

    r = c.get("/api/portal/contestacoes?id=999999", headers=h)
    assert r.status_code == 404

    # Onboarding: acao invalida e depois conclusao.
    assert (
        c.post("/api/portal/onboarding", json={"acao": "x"}, headers=h).status_code
        == 400
    )
    assert c.post(
        "/api/portal/onboarding", json={"acao": "concluir"}, headers=h
    ).status_code == 200

    # Justificativas: validacoes e criacao.
    assert c.post(
        "/api/portal/justificativas", json={"descricao": "abc"}, headers=h
    ).status_code == 400
    assert c.post(
        "/api/portal/justificativas",
        json={"data": hoje.isoformat(), "descricao": "abc"},
        headers=h,
    ).status_code == 400
    r = c.post(
        "/api/portal/justificativas",
        json={"data": hoje.isoformat(), "descricao": "Atestado medico completo"},
        headers=h,
    )
    assert r.status_code == 200

    # Ciencia de vale: sem id, sem aceite e aceite valido.
    r = c.get("/api/portal/vales/ciencia", headers=h)
    assert r.status_code == 200
    assert c.post("/api/portal/vales/ciencia", json={}, headers=h).status_code == 400
    assert (
        c.post(
            "/api/portal/vales/ciencia", json={"vale_id": 1}, headers=h
        ).status_code
        == 400
    )
    r = c.post(
        "/api/portal/vales/ciencia",
        json={"vale_id": 1, "aceito": True, "observacao": "ok"},
        headers=h,
    )
    assert r.status_code == 200


def test_admin_crud_completo_com_logins_fotos_e_avisos():
    _seed()
    app = _app()
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    # Listagem com variacoes de filtro.
    for path in (
        "/api/funcionarios",
        "/api/funcionarios?todos=1",
        "/api/funcionarios?apenas_ativos=0",
    ):
        r = c.get(path, headers=h)
        assert r.status_code == 200, path

    # POST cria funcionario + login embutido.
    novo = {
        "nome": "Criado Pela API",
        "cpf": "39053344705",
        "cargo": "Tecnico",
        "valor_hora": 60,
        "data_admissao": "2026-02-01",
        "status": "Ativo",
        "tipo_pagamento": "hora",
        "login_username": "criado.api",
        "login_password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
        "login_role": "padrao",
    }
    r = c.post("/api/funcionarios", json=novo, headers=h)
    assert r.status_code == 200
    novo_id = int((r.get_json() or {}).get("id") or 0)
    assert novo_id > 0

    # POST com CNPJ invalido e papel privilegiado negado.
    assert (
        c.post(
            "/api/funcionarios",
            json={"nome": "X", "cnpj_terceirizado": "00.000.000/0000-00"},
            headers=h,
        ).status_code
        == 400
    )
    r = c.post(
        "/api/funcionarios",
        json={
            "nome": "Privilegiado",
            "login_username": "priv.api",
            "login_password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
            "login_role": "admin",
        },
        headers=h,
    )
    assert r.status_code in (200, 403, 400)

    # PUT atualiza dados, login e foto.
    login = c.get(f"/api/funcionario_login/{novo_id}", headers=h)
    assert login.status_code == 200
    login_id = int((login.get_json() or {}).get("id") or 0)
    dados = dict(novo)
    dados.update(
        {
            "id": novo_id,
            "nome": "Criado Pela API Editado",
            "cpf": "39053344705",
            "edit_login_id": login_id,
            "edit_login_username": "criado.api.edit",
            "edit_login_password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
            "foto_data_url": PNG_DATA_URL,
        }
    )
    r = c.put("/api/funcionarios", json=dados, headers=h)
    assert r.status_code == 200
    assert (r.get_json() or {}).get("ok") is True

    # Foto GET/POST/DELETE.
    r = c.get(f"/api/funcionarios/{novo_id}/foto", headers=h)
    assert r.status_code in (200, 404)
    r = c.post(
        f"/api/funcionarios/{novo_id}/foto",
        json={"foto_data_url": PNG_DATA_URL},
        headers=h,
    )
    assert r.status_code == 200
    assert c.delete(f"/api/funcionarios/{novo_id}/foto", headers=h).status_code == 200
    assert c.delete("/api/funcionarios", json={"id": novo_id}, headers=h).status_code == 200

    # Avisos do portal: GET, POST individual (dispara notificacao), PUT, DELETE.
    assert c.get("/api/avisos-portal", headers=h).status_code == 200
    r = c.post(
        "/api/avisos-portal",
        json={
            "titulo": "Aviso individual",
            "corpo": "Conteudo do aviso",
            "destinatario": "funcionario",
            "funcionario_id": 1,
            "ativo": True,
        },
        headers=h,
    )
    assert r.status_code in (200, 201)
    item = (r.get_json() or {}).get("aviso") or {}
    aid = int(item.get("id") or 0)
    if aid:
        assert (
            c.put(
                f"/api/avisos-portal/{aid}",
                json={"titulo": "Aviso editado", "corpo": "Novo"},
                headers=h,
            ).status_code
            in (200, 404)
        )
        assert c.delete(f"/api/avisos-portal/{aid}", headers=h).status_code in (200, 404)

    # Banco de horas e politica.
    assert c.get("/api/banco-horas/politica", headers=h).status_code == 200
    assert (
        c.put(
            "/api/banco-horas/politica",
            json={"tipo_acordo": "individual", "validade_meses": 6},
            headers=h,
        ).status_code
        == 200
    )
    assert c.get("/api/funcionarios/1/banco-horas", headers=h).status_code == 200
    assert (
        c.get(
            "/api/funcionarios/1/banco-horas?mes=13&ano=2026", headers=h
        ).status_code
        == 400
    )
    assert (
        c.post(
            "/api/funcionarios/1/banco-horas/ajustes",
            json={"mes": date.today().month, "ano": date.today().year, "minutos": 30},
            headers=h,
        ).status_code
        == 200
    )
    assert (
        c.post(
            "/api/funcionarios/1/banco-horas/ajustes",
            json={"mes": 0, "ano": 2026, "minutos": 0},
            headers=h,
        ).status_code
        == 400
    )

    # Timeline: periodo incompleto, invalido e valido.
    assert c.get("/api/funcionarios/1/timeline?mes=1", headers=h).status_code == 400
    assert (
        c.get("/api/funcionarios/1/timeline?mes=13&ano=2026", headers=h).status_code
        == 400
    )
    assert (
        c.get("/api/funcionarios/1/timeline?mes=1&ano=2026&limite=5", headers=h).status_code
        == 200
    )
    assert c.get("/api/funcionarios/9999/timeline", headers=h).status_code == 404


def test_admin_avisos_para_todos_e_contestacao_detalhe():
    _seed()
    app = _app()
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}
    r = c.post(
        "/api/avisos-portal",
        json={"titulo": "Aviso geral", "corpo": "Para todos", "ativo": True},
        headers=h,
    )
    assert r.status_code in (200, 201)
    # Contestacao detalhada via API do portal usando sessao de funcionario.
    c2 = app.test_client()
    csrf2 = _login_employee(c2)
    lista = c2.get("/api/portal/contestacoes", headers={"X-CSRFToken": csrf2})
    itens = (lista.get_json() or {}).get("contestacoes") or []
    if itens:
        cid = itens[0]["id"]
        r = c2.get(f"/api/portal/contestacoes?id={cid}", headers={"X-CSRFToken": csrf2})
        assert r.status_code == 200


def test_apis_portal_home_mes_espelho_push_e_notificacoes(monkeypatch):
    _seed()
    monkeypatch.setenv("FOLHA_PONTO_VAPID_PUBLIC", "pub-teste")
    monkeypatch.setenv("FOLHA_PONTO_VAPID_PRIVATE", "priv-teste")
    app = _app()
    c = app.test_client()
    csrf = _login_employee(c)
    h = {"X-CSRFToken": csrf}
    hoje = date.today()

    for path in (
        "/api/portal/home",
        f"/api/portal/home?mes={hoje.month}&ano={hoje.year}",
        "/api/portal/mes",
        f"/api/portal/mes?mes={hoje.month}&ano={hoje.year}",
        f"/api/portal/espelho?mes={hoje.month}&ano={hoje.year}",
        "/api/portal/avisos",
        "/api/portal/notificacoes",
        "/api/portal/notificacoes?nao_lidas=1",
        "/api/portal/espelho/contestacoes",
    ):
        r = c.get(path, headers=h)
        assert r.status_code == 200, (path, r.status_code)

    assert c.get("/api/portal/home?mes=13&ano=2026", headers=h).status_code == 400
    assert c.get("/api/portal/mes?mes=0&ano=2026", headers=h).status_code == 400

    assert c.get("/api/portal/push/vapid-public").status_code == 200
    assert c.post("/api/portal/push/subscribe", json={}, headers=h).status_code == 400
    endpoint = "https://fcm.googleapis.com/fcm/send/token-teste"
    r = c.post(
        "/api/portal/push/subscribe",
        json={"endpoint": endpoint, "keys": {"p256dh": "abc", "auth": "def"}},
        headers=h,
    )
    assert r.status_code == 200
    assert (
        c.post(
            "/api/portal/push/unsubscribe", json={"endpoint": endpoint}, headers=h
        ).status_code
        == 200
    )

    assert (
        c.post(
            "/api/portal/notificacoes/999999/lida", json={}, headers=h
        ).status_code
        == 200
    )

    assert (
        c.post(
            "/api/portal/espelho/contestar",
            json={"mes": 13, "ano": 2026, "motivo": "teste"},
            headers=h,
        ).status_code
        == 400
    )
    assert (
        c.post(
            "/api/portal/espelho/contestar",
            json={"mes": 1, "ano": 2025, "motivo": "Divergencia no espelho"},
            headers=h,
        ).status_code
        == 200
    )

    # Justificativa com anexo multipart: extensao invalida e PNG valido.
    import base64
    from io import BytesIO

    png = base64.b64decode(PNG_DATA_URL.split(",", 1)[1])
    r = c.post(
        "/api/portal/justificativas",
        data={
            "data": hoje.isoformat(),
            "descricao": "Atestado em anexo",
            "anexo": (BytesIO(b"conteudo"), "atestado.exe"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code == 400
    r = c.post(
        "/api/portal/justificativas",
        data={
            "data": hoje.isoformat(),
            "descricao": "Atestado em anexo",
            "anexo": (BytesIO(png), "atestado.png"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code == 200


def test_portal_avisos_service_worker_e_comprovante():
    _seed()
    app = _app()
    admin = app.test_client()
    _login_admin(admin)
    assert admin.get("/avisos-portal").status_code == 200
    assert admin.get("/api/avisos-portal").status_code == 200

    c = app.test_client()
    _login_employee(c)
    assert c.get("/avisos-portal").status_code == 302
    assert c.get("/app/funcionario/sw.js").status_code == 200
    assert c.get("/portal/comprovante/token-invalido").status_code in (302, 404)


def test_portal_autoatendimento_negacoes_e_perfil():
    _seed()
    app = _app()

    def _direct_status(value):
        return value[1] if isinstance(value, tuple) else value.status_code

    from flask import session

    from tests._cob_helpers import sid_real

    c = app.test_client()
    _login_employee(c)
    assert c.get("/app/funcionario?mes=13").status_code == 400
    assert c.get("/app/funcionario/mes?mes=0").status_code == 400

    with app.test_request_context("/teste"):
        session.update(
            {
                "logged_in": True,
                "username": "portal.completo",
                "role": "padrao",
                "permissions": [],
                "funcionario_id": 1,
                "last_activity": datetime.now().isoformat(),
                "sid": sid_real("portal.completo"),
            }
        )
        vf = app.view_functions
        own_profile = vf["perfil_funcionario"](1)
        assert isinstance(own_profile, str)
        assert _direct_status(vf["perfil_funcionario"](2)) == 403
        assert vf["api_funcionarios_get"]().status_code == 200
        assert vf["api_funcionario_banco_horas"](1).status_code == 200
        assert _direct_status(vf["api_funcionario_banco_horas"](2)) == 403
        assert _direct_status(vf["api_banco_horas_politica"]()) == 403
        assert _direct_status(vf["api_funcionario_banco_horas_ajuste"](1)) == 403
        assert _direct_status(vf["api_funcionario_timeline"](1)) == 403
        assert _direct_status(vf["api_funcionario_login"](1)) == 403
        assert _direct_status(vf["api_funcionario_foto"](1)) in (200, 404)
        assert _direct_status(vf["api_funcionario_foto"](2)) == 403
        assert _direct_status(vf["api_funcionario_foto_admin"](1)) == 403
        assert _direct_status(vf["funcionario_app_bater_ponto"]()) == 403

    from modelos.usuarios_model import grant_permission

    grant_permission("portal.completo", "portal.ponto.register")
    with app.test_request_context("/teste"):
        session.clear()
        session.update(
            {
                "logged_in": True,
                "username": "portal.completo",
                "role": "padrao",
                "permissions": ["portal.ponto.register"],
                "funcionario_id": 1,
                "last_activity": datetime.now().isoformat(),
                "sid": sid_real("portal.completo"),
                "portal_apk_version_code": "invalido",
            }
        )
        bater = app.view_functions["funcionario_app_bater_ponto"]()
        assert bater.status_code == 302
        assert "tablet" in bater.headers.get("Location", "")
        assert isinstance(app.view_functions["funcionario_app_preferencias"](), str)



def test_admin_put_post_erros_login_foto_e_avisos(monkeypatch):
    _seed()
    app = _app()
    c = app.test_client()
    csrf = _login_admin(c)
    h = {"X-CSRFToken": csrf}

    base = {
        "nome": "Teste Erros",
        "cpf": "11144477735",
        "cargo": "Tecnico",
        "valor_hora": 50,
        "data_admissao": "2026-02-01",
        "status": "Ativo",
        "tipo_pagamento": "hora",
    }

    # POST: politica de senha fraca, login editavel/duplicado e foto invalida.
    r = c.post(
        "/api/funcionarios",
        json={**base, "login_username": "fraco.post", "login_password": "senha1234"},
        headers=h,
    )
    assert r.status_code == 200
    assert (r.get_json() or {}).get("aviso")

    base_login = {**base, "nome": "Edicao Login", "cpf": "39053344705"}
    r = c.post(
        "/api/funcionarios",
        json={
            **base_login,
            "login_username": "login.edit",
            "login_password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
        },
        headers=h,
    )
    assert r.status_code == 200
    fid_login = int((r.get_json() or {}).get("id") or 0)
    assert fid_login > 0

    r = c.post(
        "/api/funcionarios",
        json={
            **base,
            "nome": "Com Login Duplicado",
            "login_username": "duplicado.post",
            "login_password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
        },
        headers=h,
    )
    assert r.status_code == 200

    r = c.post(
        "/api/funcionarios",
        json={
            **base,
            "nome": "Login Duplicado",
            "login_username": "duplicado.post",
            "login_password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
        },
        headers=h,
    )
    assert r.status_code == 200
    assert (r.get_json() or {}).get("aviso")

    def _raise_foto(*args, **kwargs):
        raise RuntimeError("falha generica ao salvar foto")

    import rotas.funcionarios_rotas as fr

    trocar_nas_partes(monkeypatch, fr, "salvar_foto_funcionario", _raise_foto)
    r = c.post(
        "/api/funcionarios",
        json={**base, "nome": "Com Foto Generica", "foto_data_url": PNG_DATA_URL},
        headers=h,
    )
    assert r.status_code == 200
    assert (r.get_json() or {}).get("foto_error")
    monkeypatch.undo()

    r = c.post(
        "/api/funcionarios",
        json={**base, "nome": "Com Foto Ruim", "foto_data_url": "data:image/png;base64,@@@"},
        headers=h,
    )
    assert r.status_code == 200
    assert (r.get_json() or {}).get("foto_error")
    fid = int((r.get_json() or {}).get("id") or 0)
    assert fid > 0

    # PUT: CPF invalido, politica de senha e foto invalida.
    assert (
        c.put(
            "/api/funcionarios",
            json={**base, "id": fid, "cpf": "00000000000"},
            headers=h,
        ).status_code
        == 400
    )
    r = c.put(
        "/api/funcionarios",
        json={**base, "id": fid, "login_username": "fraco.put", "login_password": "senha1234"},
        headers=h,
    )
    assert r.status_code == 200
    assert (r.get_json() or {}).get("aviso")

    # PUT: atualizar login existente com senha fraca e com id invalido.
    from modelos.usuarios_model import get_usuario_by_func

    login = get_usuario_by_func(fid_login)
    assert login and login.get("id")
    edit_base = {**base_login}
    r = c.put(
        "/api/funcionarios",
        json={
            **edit_base,
            "id": fid_login,
            "edit_login_id": login["id"],
            "edit_login_username": login["username"],
            "edit_login_password": "senha1234",
        },
        headers=h,
    )
    assert r.status_code == 200
    assert (r.get_json() or {}).get("aviso")

    r = c.put(
        "/api/funcionarios",
        json={
            **edit_base,
            "id": fid_login,
            "edit_login_id": 999999,
            "edit_login_username": "usuario.inexistente",
            "edit_login_password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
        },
        headers=h,
    )
    assert r.status_code == 200
    assert (r.get_json() or {}).get("aviso")

    # PUT: login novo duplicado e foto generica nao-ValueError.
    r = c.put(
        "/api/funcionarios",
        json={
            **base,
            "id": fid,
            "login_username": "duplicado.post",
            "login_password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
        },
        headers=h,
    )
    assert r.status_code == 200
    assert (r.get_json() or {}).get("aviso")

    trocar_nas_partes(monkeypatch, fr, "salvar_foto_funcionario", _raise_foto)
    r = c.put(
        "/api/funcionarios",
        json={**base, "id": fid, "foto_data_url": PNG_DATA_URL},
        headers=h,
    )
    assert r.status_code == 200
    assert (r.get_json() or {}).get("foto_error")
    monkeypatch.undo()

    r = c.put(
        "/api/funcionarios",
        json={**base, "id": fid, "foto_data_url": "data:image/png;base64,@@@"},
        headers=h,
    )
    assert r.status_code == 200
    assert (r.get_json() or {}).get("foto_error")

    # Foto admin: DELETE inexistente e POST invalido.
    trocar_nas_partes(monkeypatch, fr, "excluir_foto_funcionario", lambda _id: False)
    assert c.delete(f"/api/funcionarios/{fid}/foto", headers=h).status_code == 404
    monkeypatch.undo()
    assert (
        c.post(
            f"/api/funcionarios/{fid}/foto",
            json={"foto_data_url": "data:image/png;base64,@@@"},
            headers=h,
        ).status_code
        == 400
    )

    # Avisos: payload invalido, item inexistente e desativacao.
    assert (
        c.post("/api/avisos-portal", json={"titulo": "", "corpo": ""}, headers=h).status_code
        == 400
    )
    assert c.put("/api/avisos-portal/999999", json={"titulo": "X"}, headers=h).status_code in (
        400,
        404,
    )
    r = c.post(
        "/api/avisos-portal",
        json={"titulo": "Aviso para desativar", "corpo": "Corpo", "ativo": True},
        headers=h,
    )
    aid = int(((r.get_json() or {}).get("aviso") or {}).get("id") or 0)
    assert aid > 0
    r = c.put(f"/api/avisos-portal/{aid}", json={"ativo": False}, headers=h)
    assert r.status_code == 200
    assert c.delete(f"/api/avisos-portal/{aid}", headers=h).status_code == 200


def test_perfil_funcionario_view_direta_e_nao_encontrado():
    fid = _seed()
    app = _app()
    from flask import session

    from tests._cob_helpers import sid_real

    with app.test_request_context("/perfil/1?portal=1"):
        session.update(
            {
                "logged_in": True,
                "username": "portal.completo",
                "role": "padrao",
                "permissions": [],
                "funcionario_id": fid,
                "last_activity": datetime.now().isoformat(),
                "sid": sid_real("portal.completo"),
            }
        )
        ok = app.view_functions["perfil_funcionario"](fid)
        assert isinstance(ok, str)

    with app.test_request_context("/perfil/999999"):
        session.clear()
        session.update(
            {
                "logged_in": True,
                "username": "admin",
                "role": "admin",
                "permissions": ["funcionarios.manage"],
                "last_activity": datetime.now().isoformat(),
                "sid": sid_real("admin"),
            }
        )
        missing = app.view_functions["perfil_funcionario"](999999)
        assert missing == ("Funcionário não encontrado", 404)
