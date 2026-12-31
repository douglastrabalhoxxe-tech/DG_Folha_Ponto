"""Lote 10 pós-v21 — rotas admin/portal residuais.

Cobre os residuais alcançáveis dos 7 arquivos do lote 10:
- rotas/ponto_rotas.py           (arco 691→689; 120/509/516/593 inalcançáveis — ver evidência)
- rotas/auth_rotas.py            (logout_api refresh, portal employee redirecionado, permission-profile próprio 1008→1011)
- rotas/trabalho_rotas.py        (portal employee, sem permissão, PATCH, solicitações)
- rotas/api_v1_relatorios_rotas.py (transform=versionar_urls_aceite, via publish_handler_result real)
- rotas/auditoria_rotas.py       (filtros, limites/pagina, logs sem fid)
- rotas/logs_rotas.py            (caminhos de erro 500, CSV vazio/não-dict)
- rotas/portal_ponto_rotas.py    (wrapper _portal_authorized + handlers com boundary injection)

Nenhum arquivo de aplicação/configuração é alterado. Serviços de negócio das
rotas portal_ponto_rotas / api_v1_relatorios_rotas são injetados em fronteira
(serviços testados em outros lotes); publish_handler_result permanece REAL e o
transform é exercitado de verdade.
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_CENTRAL_START_DATE", "2020-01-01")
os.environ.setdefault("FOLHA_PONTO_LOGIN_RATE", "100000 per minute")
os.environ.setdefault("FOLHA_PONTO_PORTAL_LOGIN_RATE", "100000 per minute")


def _db():
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0")
        for row in conn.execute("SELECT id FROM usuarios").fetchall():
            sign_user(conn, int(row["id"]))
        conn.commit()
    return d, db


def _add_funcionario(**kwargs):
    from modelos.funcionarios_model import add_funcionario

    base = dict(
        nome="Ana Lote10",
        cpf="52998224725",
        cnpj_terc="",
        pix="",
        cargo="Analista",
        valor_hora=50,
        data_admissao="2025-01-01",
        status="Ativo",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
        carga_horaria=8,
        departamento="Operacao",
    )
    base.update(kwargs)
    return add_funcionario(**base)


def _portal_usuario(username, fid, grant=True):
    from modelos.usuarios_model import add_usuario, grant_permission

    add_usuario(username, os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    if grant:
        grant_permission(username, "portal.ponto.register")


def _login_admin(c):
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    r = c.post(
        "/login",
        data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": token},
    )
    assert r.status_code in (200, 302)


def _login_portal(c, username="portal.lt10"):
    from datetime import datetime

    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import get_usuario_by_username

    user = get_usuario_by_username(username)
    assert user, f"usuario portal sintetico nao encontrado: {username}"
    fid = user.get("funcionario_id")
    sid = create_session(username, funcionario_id=fid, channel="web")
    with c.session_transaction() as sess:
        sess["logged_in"] = True
        sess["username"] = username
        sess["funcionario_id"] = fid
        sess["sid"] = sid
        sess["last_activity"] = datetime.now().isoformat()

    r = c.get("/app/funcionario")
    assert r.status_code == 200, r.status_code
    import re

    m2 = re.search(
        r'name="csrf_token" value="([^"]+)"',
        r.get_data(as_text=True),
    )
    return m2.group(1) if m2 else ""


def _csrf_admin(c):
    import re

    for path in ("/funcionarios", "/configuracoes", "/login"):
        body = c.get(path).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


# ------------------------- ponto_rotas -------------------------


def test_api_ponto_exclusao_ajuste_so_status_cobre_arco_691():
    d, db = _db()
    from modelos.ponto_model import upsert_registro

    fid = _add_funcionario(nome="Ana Exclusiva")
    upsert_registro(fid, "2026-01-05", "", "", "", "", "", "", "Falta")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_admin(c)
    csrf = _csrf_admin(c)
    from nucleo.database import get_conn

    with get_conn() as conn:
        version = str(
            conn.execute(
                "SELECT integridade_hash FROM registros_ponto WHERE funcionario_id=? AND data='2026-01-05'",
                (fid,),
            ).fetchone()["integridade_hash"]
            or ""
        )

    h = {"X-CSRFToken": csrf}
    r = c.post(
        "/api/ponto",
        json={
            "funcionario_id": fid,
            "data": "2026-01-05",
            "status_dia": "Trabalho",
            "versao_esperada": version,
            "justificativa_alteracao": "Correção documentada pelo RH",
        },
        headers=h,
    )
    assert r.status_code == 200
    j = r.get_json()
    assert j["alterado"] is True
    assert j["removido"] is True
    from nucleo.database import get_conn as _gc

    with _gc() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM registros_ponto WHERE funcionario_id=? AND data='2026-01-05'",
            (fid,),
        ).fetchone()[0] == 0


# ------------------------- auth_rotas -------------------------


def test_logout_sem_sessao_redireciona():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re as _re

    token = _re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    r = c.post("/logout", headers={"X-CSRFToken": token})
    assert r.status_code == 302


def test_usuarios_portal_employee_redireciona():
    d, db = _db()
    fid = _add_funcionario(nome="Portal Users")
    _portal_usuario("portal.lt10a", fid)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_portal(c, "portal.lt10a")
    r = c.get("/usuarios")
    assert r.status_code == 302


def test_conta_sessoes_portal_employee_redireciona():
    d, db = _db()
    fid = _add_funcionario(nome="Portal Sessoes")
    _portal_usuario("portal.lt10b", fid)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_portal(c, "portal.lt10b")
    r = c.get("/conta/sessoes")
    assert r.status_code == 302


def test_api_auth_logout_refresh_inexistente_nao_revoga():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    r = c.post("/api/v1/auth/logout", json={"refresh_token": "nao-existe-xyz"})
    assert r.status_code == 200
    assert r.get_json()["ok"] is True


def test_api_auth_logout_refresh_sessao_inexistente():
    d, db = _db()
    import hashlib

    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            """INSERT INTO sessoes_refresh
               (session_id, token_hash, created_at, expires_at)
               VALUES (999999, ?, '2026-01-01T00:00:00', '2030-01-01T00:00:00')""",
            (hashlib.sha256(b"token-rf-5588").hexdigest(),),
        )
        conn.commit()

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    r = c.post("/api/v1/auth/logout", json={"refresh_token": "token-rf-5588"})
    assert r.status_code == 200
    assert r.get_json()["ok"] is True


def _usuario_com_manage(username="sdk.manager", cpf="11144477735"):
    from nucleo.database import get_conn

    _add_funcionario(nome=f"Func {username}", cpf=cpf)
    from modelos.usuarios_model import add_usuario, grant_permission

    add_usuario(username, os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username=?", (username,)).fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='auditoria' WHERE id=?", (uid,))
        conn.commit()
    with get_conn() as conn:
        import nucleo.security_integrity as security_integrity

        security_integrity.sign_user(conn, uid)
    grant_permission(username, "permissions.manage")
    grant_permission(username, "logs.view")
    for perm in ("ponto.view", "ponto.import", "contingencia.manage"):
        grant_permission(username, perm)
    return username


def test_permission_profile_outro_usuario_e_proprio():
    d, db = _db()
    manager = _usuario_com_manage()
    target = _usuario_com_manage("sdk.target", "39053344705")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()

    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": manager, "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )

    from nucleo.database import get_conn

    with get_conn() as conn:
        target_id = int(conn.execute("SELECT id FROM usuarios WHERE username=?", (target,)).fetchone()[0])
        manager_id = int(conn.execute("SELECT id FROM usuarios WHERE username=?", (manager,)).fetchone()[0])

    csrf = _csrf_admin(c)
    profile = {"profile_key": "gestor_setor"}

    r1 = c.put(f"/api/usuarios/{target_id}/permission-profile", json=profile, headers={"X-CSRFToken": csrf})
    assert r1.status_code == 200

    r2 = c.put(f"/api/usuarios/{manager_id}/permission-profile", json=profile, headers={"X-CSRFToken": csrf})
    assert r2.status_code == 200


# ------------------------- trabalho_rotas -------------------------


def _seed_item(conn, chave, setor="Operacao", fid=None, status="aberta", prioridade="media"):
    from datetime import datetime

    now = datetime.now().isoformat()
    conn.execute(
        """INSERT INTO central_trabalho_itens
           (chave, origem, tipo, titulo, prioridade, status, setor, funcionario_id,
            detectado_em, atualizado_em, ultima_ocorrencia_em, ativo_na_origem)
           VALUES (?, 'ponto', 'checklist', 'Item LT10', ?, ?, ?, ?, ?, ?, ?, 0)""",
        (chave, prioridade, status, setor, fid, now, now, now),
    )


def _usuario_setor(username, setor):
    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn

    add_usuario(username, os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username=?", (username,)).fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='gestor_setor' WHERE id=?", (uid,))
        conn.execute(
            "INSERT OR IGNORE INTO usuario_escopos (username, escopo_tipo, escopo_valor) VALUES (?, 'setor', ?)",
            (username, setor),
        )
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)
    grant_permission(username, "portal.ponto.view")


def test_trabalho_home_portal_employee_redireciona():
    d, db = _db()
    fid = _add_funcionario(nome="Portal Trabalho")
    _portal_usuario("portal.lt10c", fid)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_portal(c, "portal.lt10c")
    r = c.get("/trabalho")
    assert r.status_code == 302


def test_trabalho_home_sem_perfil_negado():
    d, db = _db()
    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    add_usuario("sem.perfil", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    from modelos.usuarios_model import grant_permission as _gp

    _gp("sem.perfil", "ponto.view")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='sem.perfil'").fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='nao_existe_perfil' WHERE id=?", (uid,))
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": "sem.perfil", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )
    r = c.get("/trabalho")
    assert r.status_code == 403


def test_trabalho_api_status_todas():
    d, db = _db()
    _usuario_setor("gestor.lt10", "Operacao")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": "gestor.lt10", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )
    r = c.get("/api/v1/trabalho?status=todas")
    assert r.status_code == 200
    j = r.get_json()
    assert j["ok"] is True
    assert "itens" in j["data"]


def test_trabalho_patch_item_sucesso_e_fora_de_escopo():
    d, db = _db()
    fid = _add_funcionario(nome="Ana PATCH TR", departamento="Operacao")
    fid_fin = _add_funcionario(nome="Ana PATCH FIN", cpf="11144477735", departamento="Financeiro")
    _usuario_setor("gestor.pat", "Operacao")

    from nucleo.database import get_conn

    with get_conn() as conn:
        _seed_item(conn, "chave-pat-1", setor="Operacao", fid=fid)
        _seed_item(conn, "chave-pat-2", setor="Financeiro", fid=fid_fin)
        conn.commit()

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": "gestor.pat", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )

    with get_conn() as conn:
        id_op = int(conn.execute("SELECT id FROM central_trabalho_itens WHERE chave='chave-pat-1'").fetchone()[0])
        id_fin = int(conn.execute("SELECT id FROM central_trabalho_itens WHERE chave='chave-pat-2'").fetchone()[0])

    csrf = _csrf_admin(c)
    r = c.patch(f"/api/v1/trabalho/{id_op}", json={"status": "em_andamento"}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 200
    assert r.get_json()["ok"] is True

    r2 = c.patch(f"/api/v1/trabalho/{id_fin}", json={"status": "resolvida"}, headers={"X-CSRFToken": csrf})
    assert r2.status_code == 403
    assert r2.get_json()["error"]["code"] == "fora_do_escopo"


def test_trabalho_patch_portal_employee():
    d, db = _db()
    fid = _add_funcionario(nome="Portal Patch")
    _portal_usuario("portal.lt10d", fid)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10d")
    r = c.patch("/api/v1/trabalho/1", json={"status": "em_andamento"}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 403
    assert r.get_json()["error"]["code"] == "portal_isolado"


def test_trabalho_patch_sem_perfil():
    d, db = _db()
    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    add_usuario("sem.perfil2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    from modelos.usuarios_model import grant_permission as _gp2

    _gp2("sem.perfil2", "ponto.view")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='sem.perfil2'").fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='nao_existe_perfil2' WHERE id=?", (uid,))
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": "sem.perfil2", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )
    csrf = _csrf_admin(c)
    r = c.patch("/api/v1/trabalho/1", json={"status": "em_andamento"}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 403


def _seed_solicitacao(funcionario_id, protocolo="PROT-LT10-1", status="pendente"):
    from nucleo.database import get_conn

    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO portal_solicitacoes_cadastrais
               (protocolo, funcionario_id, campo, valor_solicitado, status,
                criado_em, atualizado_em)
               VALUES (?, ?, 'email', 'sintetico@example.com', ?,
                       '2026-01-05T08:00:00', '2026-01-05T08:00:00')""",
            (protocolo, funcionario_id, status),
        )
        conn.commit()
        return int(cur.lastrowid)


def test_trabalho_solicitacoes_get_e_patch():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Sol LT10", departamento="Operacao")
    rid = _seed_solicitacao(fid)
    _usuario_setor("gestor.lt10x", "Operacao")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": "gestor.lt10x", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )
    r = c.get(f"/api/v1/trabalho/solicitacoes-cadastrais/{rid}")
    assert r.status_code == 200

    csrf = _csrf_admin(c)
    r2 = c.patch(
        f"/api/v1/trabalho/solicitacoes-cadastrais/{rid}",
        json={"status": "em_analise"},
        headers={"X-CSRFToken": csrf},
    )
    assert r2.status_code == 200
    assert r2.get_json()["ok"] is True


def test_trabalho_solicitacoes_fora_de_escopo():
    d, db = _db()
    fid_fin = _add_funcionario(nome="Ana Sol FIN", cpf="11144477735", departamento="Financeiro")
    rid = _seed_solicitacao(fid_fin, protocolo="PROT-LT10-2")
    _usuario_setor("gestor.lt10y", "Operacao")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": "gestor.lt10y", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )
    csrf = _csrf_admin(c)
    r = c.patch(
        f"/api/v1/trabalho/solicitacoes-cadastrais/{rid}",
        json={"status": "em_analise"},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 403
    assert r.get_json()["error"]["code"] == "fora_do_escopo"


def test_trabalho_solicitacoes_portal_e_sem_perfil():
    d, db = _db()
    fid = _add_funcionario(nome="Portal Solic")
    _portal_usuario("portal.lt10e", fid)
    rid = _seed_solicitacao(fid, protocolo="PROT-LT10-3")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_portal(c, "portal.lt10e")
    r = c.get(f"/api/v1/trabalho/solicitacoes-cadastrais/{rid}")
    assert r.status_code == 403


# ------------------------- api_v1_relatorios_rotas -------------------------


def test_aceites_eletronicos_versionar_url_foto(monkeypatch):
    d, db = _db()
    from flask import Response

    itens = [
        {"url_foto": "/api/relatorio/assinatura/123/1/2026/foto.jpg"},
        {"url_foto": "/api/v1/relatorios/123/1/2026/assinatura/foto"},
        {"url_foto": "/api/relatorio/assinatura/123/1/foto.jpg"},
        "not-a-dict",
        {},
    ]

    def fake_application_handler(app, name):
        def handler(*args, **kwargs):
            return Response(
                json.dumps({
                    "ok": True,
                    "data": {"itens": [dict(item) if isinstance(item, dict) else item for item in itens]},
                    "meta": {"api_version": "v1"},
                }),
                mimetype="application/json",
                status=200,
            )
        return handler

    monkeypatch.setattr(
        "rotas.api_v1_relatorios_rotas.application_handler", fake_application_handler
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/v1/relatorios/aceites-eletronicos?mes=1&ano=2026")
    assert r.status_code == 200
    body = r.get_json()
    received = body["data"]["itens"]
    assert received[0]["url_foto"] == "/api/v1/relatorios/123/1/2026/assinatura/foto"
    assert received[1]["url_foto"] == "/api/v1/relatorios/123/1/2026/assinatura/foto"
    assert received[2]["url_foto"] == "/api/relatorio/assinatura/123/1/foto.jpg"
    assert isinstance(received[3], str)
    assert "url_foto" not in received[4]


def test_aceites_eletronicos_data_nao_dict(monkeypatch):
    d, db = _db()
    from flask import Response

    def fake_application_handler(app, name):
        def handler(*args, **kwargs):
            return Response(
                json.dumps(
                    {"ok": True, "data": ["a", "b"], "meta": {"api_version": "v1"}}
                ),
                mimetype="application/json",
                status=200,
            )
        return handler

    monkeypatch.setattr(
        "rotas.api_v1_relatorios_rotas.application_handler", fake_application_handler
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/v1/relatorios/aceites-eletronicos?mes=1&ano=2026")
    assert r.status_code == 200
    assert r.get_json()["data"] == ["a", "b"]


# ------------------------- auditoria_rotas -------------------------


def _seed_auditoria(rows):
    from nucleo.database import get_conn

    with get_conn() as conn:
        for row in rows:
            conn.execute(
                """INSERT INTO auditoria_log (usuario, acao, tabela, registro_id, detalhes, data_hora)
                   VALUES (?, ?, ?, ?, ?, '2026-01-10T10:00:00')""",
                row,
            )
        conn.commit()


def test_auditoria_filtros_limites_e_logs():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Audit")
    _seed_auditoria([
        ("admin", "EDITAR", "funcionarios", "1", json.dumps({"antes": {"funcionario_id": fid}, "depois": {"nada": 1}})),
        ("admin", "EDITAR_PONTO", "registros_ponto", f"{fid}_2026-01-05", ""),
        ("admin", "EDITAR", "funcionarios", "2", "not-json{"),
        ("admin", "EDITAR", "vales", "3", "123"),
    ])

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_admin(c)

    r = c.get("/api/auditoria?limite=999999&pagina=-5")
    assert r.status_code == 200
    j = r.get_json()
    assert j["pagina"] == 1
    logs = j["logs"]
    achei_ponto = any(
        log.get("tabela") == "registros_ponto" and f"{fid}_2026-01-05" in (log.get("registro_id") or "")
        for log in logs
    )
    assert achei_ponto
    # linhas com detalhes JSON válido devem vir com funcionario_nome
    found_nome = None
    for log in logs:
        try:
            detalhes = json.loads(log.get("detalhes") or "")
        except ValueError:
            continue
        if isinstance(detalhes, dict) and detalhes.get("funcionario_nome"):
            found_nome = detalhes["funcionario_nome"]
    assert found_nome is not None

    # limite/página inválidos tipo texto
    r = c.get("/api/auditoria?limite=abc")
    assert r.status_code == 200
    assert r.get_json()["pagina"] == 1

    # filtro sem fid
    r = c.get("/api/auditoria?usuario=zzz-ninguem-zzz")
    assert r.status_code == 200
    assert r.get_json()["logs"] == []


def test_auditoria_sem_permissao():
    d, db = _db()
    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    add_usuario("sem.logs", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    from modelos.usuarios_model import grant_permission as _gp3

    _gp3("sem.logs", "ponto.view")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='sem.logs'").fetchone()[0])
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": "sem.logs", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )
    r = c.get("/auditoria")
    assert r.status_code == 403
    r = c.get("/api/auditoria")
    assert r.status_code == 403


# ------------------------- logs_rotas -------------------------


def _seed_logs(rows):
    from nucleo.database import get_conn

    for _idx, (details, status) in enumerate(rows):
        with get_conn() as conn:
            conn.execute(
                """INSERT INTO logs_auditoria
                   (username, event_type, resource, action, details, status, timestamp)
                   VALUES ('admin', 'TEST_EVENT', 'recurso', 'acao', ?, ?, '2026-01-10T10:00:00')""",
                (details, status),
            )
            conn.commit()


def test_logs_export_vazio_e_com_nao_dict():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_admin(c)

    # CSV vazio (sem logs) — pula geração mas executa log_event
    r = c.get("/api/logs/export")
    assert r.status_code == 200
    assert r.data == b""

    _seed_logs([('{"a": 1}', "success"), ('"hello"', "failure")])
    r = c.get("/api/logs/export")
    assert r.status_code == 200
    body = r.data.decode("utf-8")
    assert "username" in body
    assert "TEST_EVENT" in body


def test_logs_api_erro_500_v1_e_legado(monkeypatch):
    d, db = _db()
    fromotherwise = RuntimeError("falha sintetica")

    monkeypatch.setattr(
        "rotas.logs_rotas.get_logs_recent",
        lambda **kwargs: (_ for _ in ()).throw(fromotherwise),
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_admin(c)

    r = c.get("/api/logs")
    assert r.status_code == 500

    r = c.get("/api/v1/logs")
    assert r.status_code == 500
    assert r.get_json()["error"]["code"] == "erro_ao_recuperar_logs"

    r = c.get("/api/logs/export")
    assert r.status_code == 500

    r = c.get("/api/v1/logs/exportacao.csv")
    assert r.status_code == 500
    assert r.get_json()["error"]["code"] == "erro_ao_exportar_logs"


def test_logs_stats_erro_500_v1_e_legado(monkeypatch):
    d, db = _db()

    def _boom(**kwargs):
        raise RuntimeError("falha sintetica")

    monkeypatch.setattr("rotas.logs_rotas.get_logs_count", _boom)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    _login_admin(c)

    r = c.get("/api/logs/stats")
    assert r.status_code == 500

    r = c.get("/api/v1/logs/estatisticas")
    assert r.status_code == 500
    assert r.get_json()["error"]["code"] == "erro_ao_gerar_estatisticas"


# ------------------------- portal_ponto_rotas -------------------------


def _portal_app():
    from app import create_app

    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _fake_preparar_payload(payload):
    return {"identificador_unico": "dev:test", "chave": "tok", "origem": "portal", "modo_kiosk": False}


def _receipt():
    return {
        "uuid_batida": "u-1",
        "funcionario_id_sistema": 1,
        "data_hora_local": "2026-01-05T08:00:00",
        "data_hora_servidor": "2026-01-05T08:00:00",
        "status_revisao": "pendente",
        "origem": "portal",
        "horario_suspeito": False,
        "status_aplicacao": "pendente",
        "registro_ponto_id": None,
        "campo_ponto": None,
    }


def test_portal_contexto_ok(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Portal Ctx")
    _portal_usuario("portal.lt10f", fid)

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.criar_contexto_portal",
        lambda payload, funcionario_id: {"ok_contexto": funcionario_id == fid},
    )

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10f")
    r = c.post("/api/v1/portal/ponto/contexto", json={"qualquer": "x"}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 200
    assert r.get_json()["ok_contexto"] is True


def test_portal_reconhecimento_ok(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Portal Rec")
    _portal_usuario("portal.lt10g", fid)

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.reconhecer_rosto_piloto", lambda payload: {"raw": 1}
    )
    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.resultado_reconhecimento_portal",
        lambda result, funcionario_id: {"status": "ok" if funcionario_id == fid else "outro"},
    )

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10g")
    r = c.post("/api/v1/portal/ponto/reconhecimento", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 200
    assert r.get_json()["resultado"] == {"status": "ok"}


def test_portal_batida_ok_e_receipt(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Portal Bat")
    _portal_usuario("portal.lt10h", fid)

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.registrar_batida", lambda payload, origem_confiavel: _receipt()
    )

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10h")
    r = c.post("/api/v1/portal/ponto/batidas", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 200
    assert r.get_json()["batida"]["uuid_batida"] == "u-1"


def test_portal_batida_unique_retenta(monkeypatch):
    import sqlite3

    d, db = _db()
    fid = _add_funcionario(nome="Portal Retry")
    _portal_usuario("portal.lt10i", fid)

    calls = {"n": 0}

    def _fake_registrar(payload, origem_confiavel):
        calls["n"] += 1
        if calls["n"] == 1:
            raise sqlite3.IntegrityError("UNIQUE constraint failed: tablet_batidas.uuid")
        return _receipt()

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    monkeypatch.setattr("rotas.portal_ponto_rotas.registrar_batida", _fake_registrar)

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10i")
    r = c.post("/api/v1/portal/ponto/batidas", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 200
    assert calls["n"] == 2


def test_portal_batida_integridade_nao_unique_propaga(monkeypatch):
    import sqlite3

    d, db = _db()
    fid = _add_funcionario(nome="Portal Integ")
    _portal_usuario("portal.lt10j", fid)

    def _fake_registrar(payload, origem_confiavel):
        raise sqlite3.IntegrityError("CHECK constraint failed")

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    monkeypatch.setattr("rotas.portal_ponto_rotas.registrar_batida", _fake_registrar)

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10j")
    r = c.post("/api/v1/portal/ponto/batidas", json={}, headers={"X-CSRFToken": csrf})
    # Integridade não-UNIQUE não é convertida pelo wrapper → 500 do handler global
    assert r.status_code == 500


def test_portal_lote_tamanho_excedido():
    d, db = _db()
    fid = _add_funcionario(nome="Portal Lote")
    _portal_usuario("portal.lt10k", fid)

    app = _portal_app()
    app.config["TABLET_BATCH_MAX_CONTENT_LENGTH"] = 1
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10k")
    r = c.post("/api/v1/portal/ponto/batidas/lote", json={"batidas": []}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 413


def test_portal_lote_retry_after_header(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Portal Lote2")
    _portal_usuario("portal.lt10l", fid)

    resultado = {
        "resultados": [
            {"status": 503, "batida": _receipt()},
            {"status": 200, "batida": None},
        ]
    }

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.registrar_lote_batidas",
        lambda payload, origem_confiavel: resultado,
    )

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10l")
    r = c.post("/api/v1/portal/ponto/batidas/lote", json={"batidas": [{}]}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 200
    assert r.headers.get("Retry-After") == "3"


def test_portal_recibo_nao_encontrado_e_encontrado(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Portal Recibo")
    _portal_usuario("portal.lt10m", fid)

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    state = {"saida": None}

    def _fake_recibo(payload):
        return state["saida"]

    monkeypatch.setattr("rotas.portal_ponto_rotas.obter_recibo_batida", _fake_recibo)

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10m")

    state["saida"] = None
    r = c.post("/api/v1/portal/ponto/batidas/recibos", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 404

    state["saida"] = _receipt()
    r = c.post("/api/v1/portal/ponto/batidas/recibos", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 200
    assert r.get_json()["batida"]["uuid_batida"] == "u-1"


def test_portal_foto_ok_e_sem_autorizar(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Portal Foto")
    _portal_usuario("portal.lt10n", fid)

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.funcionario_autorizado_piloto", lambda fid: True
    )
    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.ler_foto_funcionario",
        lambda fid: {"data": b"\xff\xd8fake-jpeg", "mimetype": "image/jpeg"},
    )

    app = _portal_app()
    c = app.test_client()
    _login_portal(c, "portal.lt10n")
    r = c.get(f"/api/v1/portal/ponto/foto/{fid}")
    assert r.status_code == 200
    assert r.data.startswith(b"\xff\xd8")

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.funcionario_autorizado_piloto", lambda fid: False
    )
    r = c.get(f"/api/v1/portal/ponto/foto/{fid}")
    assert r.status_code == 403
    assert r.get_json()["code"] == "portal_contexto_invalido"


def test_portal_foto_ausente_e_fallback_biometria(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Portal Foto FB")
    _portal_usuario("portal.lt10o", fid)

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.funcionario_autorizado_piloto", lambda fid: True
    )
    monkeypatch.setattr("rotas.portal_ponto_rotas.ler_foto_funcionario", lambda fid: None)
    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.ler_foto_biometria",
        lambda fid: {"data": b"\xff\xd8biometria", "mimetype": "image/jpeg"},
    )

    app = _portal_app()
    c = app.test_client()
    _login_portal(c, "portal.lt10o")
    r = c.get(f"/api/v1/portal/ponto/foto/{fid}")
    assert r.status_code == 200
    assert r.data.startswith(b"\xff\xd8")

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.ler_foto_biometria", lambda fid: None
    )
    r = c.get(f"/api/v1/portal/ponto/foto/{fid}")
    assert r.status_code == 404
    assert r.get_json()["code"] == "nao_encontrada"


def test_portal_wrapper_mapeia_batida_recente_e_fila_bloqueada(monkeypatch):
    from servicos.tablet_piloto_service import (
        BatidaFilaBloqueadaError,
        BatidaRecenteError,
        ConfirmarSaidaError,
    )

    d, db = _db()
    fid = _add_funcionario(nome="Portal Mapa")
    _portal_usuario("portal.lt10p", fid)

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    state = {"exc": None}

    def _fake_registrar(payload, origem_confiavel):
        raise state["exc"]

    monkeypatch.setattr("rotas.portal_ponto_rotas.registrar_batida", _fake_registrar)

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10p")

    state["exc"] = BatidaRecenteError("batida recente")
    r = c.post("/api/v1/portal/ponto/batidas", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 409
    assert r.get_json()["code"] == "batida_recente"

    state["exc"] = ConfirmarSaidaError("confirma a saída?")
    r = c.post("/api/v1/portal/ponto/batidas", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 409
    assert (r.get_json()["code"], r.get_json()["error"]) == ("confirmar_saida", "confirma a saída?")

    state["exc"] = BatidaFilaBloqueadaError("fila travada")
    r = c.post("/api/v1/portal/ponto/batidas", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 409
    assert r.get_json()["intervencao_requerida"] is True


def test_portal_wrapper_mapeia_503_e_operational_error(monkeypatch):
    import sqlite3

    from servicos.tablet_piloto_service import AplicacaoPontoPrincipalError

    d, db = _db()
    fid = _add_funcionario(nome="Portal 503")
    _portal_usuario("portal.lt10q", fid)

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    state = {"exc": None}

    def _fake_registrar(payload, origem_confiavel):
        raise state["exc"]

    monkeypatch.setattr("rotas.portal_ponto_rotas.registrar_batida", _fake_registrar)

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10q")

    state["exc"] = AplicacaoPontoPrincipalError("indisponivel")
    r = c.post("/api/v1/portal/ponto/batidas", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 503
    assert r.headers.get("Retry-After") == "3"

    state["exc"] = sqlite3.OperationalError("database is locked")
    r = c.post("/api/v1/portal/ponto/batidas", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 503
    assert r.get_json()["code"] == "persistencia_temporariamente_ocupada"

    state["exc"] = sqlite3.OperationalError("disk I/O error")
    r = c.post("/api/v1/portal/ponto/batidas", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 500


def test_portal_sem_permissao():
    d, db = _db()
    fid = _add_funcionario(nome="Portal SPerm")
    _portal_usuario("portal.lt10r", fid, grant=False)

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10r")
    r = c.post("/api/v1/portal/ponto/contexto", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 403
    assert r.get_json()["code"] == "portal_ponto_nao_habilitado"


def test_portal_payload_nao_dict_400():
    d, db = _db()
    fid = _add_funcionario(nome="Portal 400")
    _portal_usuario("portal.lt10s", fid)

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10s")
    r = c.post("/api/v1/portal/ponto/contexto", json=[1, 2], headers={"X-CSRFToken": csrf})
    assert r.status_code == 400
    assert r.get_json()["code"] == "payload_invalido"


# ------------------------- residuais do recorte (revisão pós-recorte) -------------------------


def test_portal_contexto_sessao_revogada_401():
    d, db = _db()
    fid = _add_funcionario(nome="Portal Rev")
    _portal_usuario("portal.lt10t", fid)

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10t")

    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute("DELETE FROM sessoes_ativas")
        conn.commit()
    r = c.post("/api/v1/portal/ponto/contexto", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 401
    assert r.get_json()["code"] == "sessao_portal_invalida"


def test_portal_wrapper_mapeia_sincronizacao_503(monkeypatch):
    from servicos.tablet_piloto_service import SincronizacaoTemporariamenteIndisponivelError

    d, db = _db()
    fid = _add_funcionario(nome="Portal Sync")
    _portal_usuario("portal.lt10u", fid)

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )

    def _fake_registrar(payload, origem_confiavel):
        raise SincronizacaoTemporariamenteIndisponivelError("ocupado")

    monkeypatch.setattr("rotas.portal_ponto_rotas.registrar_batida", _fake_registrar)

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10u")
    r = c.post("/api/v1/portal/ponto/batidas", json={}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 503
    assert r.get_json()["code"] == "persistencia_temporariamente_ocupada"


def test_portal_lote_sem_503_sem_retry_after(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Portal LoteOk")
    _portal_usuario("portal.lt10v", fid)

    resultado = {
        "resultados": [
            {"status": 200, "batida": _receipt()},
            {"status": 200, "batida": None},
        ]
    }

    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.preparar_payload_portal", _fake_preparar_payload
    )
    monkeypatch.setattr(
        "rotas.portal_ponto_rotas.registrar_lote_batidas",
        lambda payload, origem_confiavel: resultado,
    )

    app = _portal_app()
    c = app.test_client()
    csrf = _login_portal(c, "portal.lt10v")
    r = c.post("/api/v1/portal/ponto/batidas/lote", json={"batidas": [{}]}, headers={"X-CSRFToken": csrf})
    assert r.status_code == 200
    assert r.headers.get("Retry-After") is None


def test_trabalho_home_render_gestor():
    d, db = _db()
    _usuario_setor("gestor.rend", "Operacao")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": "gestor.rend", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )
    r = c.get("/trabalho")
    assert r.status_code == 200
    assert b"gestor_setor" in r.data or b"Gest" in r.data


def test_trabalho_api_filtro_aberta():
    d, db = _db()
    _usuario_setor("gestor.abr", "Operacao")

    from nucleo.database import get_conn

    with get_conn() as conn:
        _seed_item(conn, "chave-abr-1", setor="Operacao", status="aberta")
        _seed_item(conn, "chave-abr-2", setor="Operacao", status="em_andamento")
        conn.commit()

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": "gestor.abr", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )
    r = c.get("/api/v1/trabalho?status=aberta")
    assert r.status_code == 200
    j = r.get_json()
    itens = j["data"]["itens"]
    assert all(item["status"] == "aberta" for item in itens)
    assert any(item["chave"] == "chave-abr-1" for item in itens)
    assert not any(item["chave"] == "chave-abr-2" for item in itens)


def test_trabalho_api_get_sem_perfil():
    d, db = _db()
    _usuario_setor("gestor.gn", "Operacao")
    # mantém o usuário sem perfil de work-center com apenas ponto.view
    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    add_usuario("sem.perfil3", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    from modelos.usuarios_model import grant_permission

    grant_permission("sem.perfil3", "ponto.view")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='sem.perfil3'").fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='nao_existe_perfil3' WHERE id=?", (uid,))
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    import re

    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        c.get("/login").get_data(as_text=True),
    ).group(1)
    c.post(
        "/login",
        data={"username": "sem.perfil3", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": token},
    )
    r = c.get("/api/v1/trabalho")
    assert r.status_code == 403


def test_trabalho_views_direct_portal_employee():
    """O guard before_request preempta portal de novo → as views só são
    alcançadas por chamada direta com sessão portal ativa."""
    d, db = _db()
    fid = _add_funcionario(nome="Portal Direct")
    _portal_usuario("portal.lt10w", fid)

    from datetime import datetime

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})

    def _status(value):
        if isinstance(value, tuple):
            return value[1]
        return getattr(value, "status_code", 200)

    def _wrapped(name):
        view = app.view_functions[name]
        return getattr(view, "__wrapped__", view)

    with app.test_request_context("/trabalho"):
        from flask import session

        session.update(
            logged_in=True,
            username="portal.lt10w",
            role="padrao",
            funcionario_id=fid,
            permissions=["portal.ponto.register"],
            profile_key="",
            sid="",
            must_change_password=False,
            last_activity=datetime.now().isoformat(),
            auth_via="web",
            auth_channel="web",
        )
        r = _wrapped("trabalho_home")()
        assert _status(r) == 302

    with app.test_request_context("/api/v1/trabalho"):
        from flask import session

        session.update(
            logged_in=True,
            username="portal.lt10w",
            role="padrao",
            funcionario_id=fid,
            permissions=["portal.ponto.register"],
            profile_key="",
            sid="",
            must_change_password=False,
            last_activity=datetime.now().isoformat(),
            auth_via="web",
            auth_channel="web",
        )
        r = _wrapped("api_v1_work_center")()
        body = r.get_json()
        assert body["error"]["code"] == "portal_isolado"

    with app.test_request_context("/api/v1/trabalho/1", method="PATCH"):
        from flask import session

        session.update(
            logged_in=True,
            username="portal.lt10w",
            role="padrao",
            funcionario_id=fid,
            permissions=["portal.ponto.register"],
            profile_key="",
            sid="",
            must_change_password=False,
            last_activity=datetime.now().isoformat(),
            auth_via="web",
            auth_channel="web",
        )
        r = _wrapped("api_v1_work_item")(1)
        body = r.get_json()
        assert body["error"]["code"] == "portal_isolado"

    with app.test_request_context("/api/v1/trabalho/solicitacoes-cadastrais/1"):
        from flask import session

        session.update(
            logged_in=True,
            username="portal.lt10w",
            role="padrao",
            funcionario_id=fid,
            permissions=["portal.ponto.register"],
            profile_key="",
            sid="",
            must_change_password=False,
            last_activity=datetime.now().isoformat(),
            auth_via="web",
            auth_channel="web",
        )
        r = _wrapped("api_v1_work_profile_request")(1)
        assert _status(r) == 403


def test_auth_redirect_portal_employee_direct():
    d, db = _db()
    fid = _add_funcionario(nome="Portal Auth Direct")
    _portal_usuario("portal.lt10x", fid)

    from datetime import datetime

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})

    def _wrapped(name):
        view = app.view_functions[name]
        return getattr(view, "__wrapped__", view)

    def _status(value):
        if isinstance(value, tuple):
            return value[1]
        return getattr(value, "status_code", 200)

    with app.test_request_context("/usuarios"):
        from flask import session

        session.update(
            logged_in=True,
            username="portal.lt10x",
            role="padrao",
            funcionario_id=fid,
            permissions=["portal.ponto.register"],
            profile_key="",
            sid="",
            must_change_password=False,
            last_activity=datetime.now().isoformat(),
            auth_via="web",
            auth_channel="web",
        )
        r = _wrapped("usuarios")()
        assert _status(r) == 302

    with app.test_request_context("/conta/sessoes"):
        from flask import session

        session.update(
            logged_in=True,
            username="portal.lt10x",
            role="padrao",
            funcionario_id=fid,
            permissions=["portal.ponto.register"],
            profile_key="",
            sid="",
            must_change_password=False,
            last_activity=datetime.now().isoformat(),
            auth_via="web",
            auth_channel="web",
        )
        r = _wrapped("conta_sessoes")()
        assert _status(r) == 302
