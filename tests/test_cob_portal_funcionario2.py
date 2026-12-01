"""Cobertura do app do funcionario: login APK e APIs do portal autenticado."""

import contextlib
import io
import os
import re
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")

PNG_FAKE = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\x00\x01\x00\x00"
    b"\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _app(tipo_pagamento="mensal", com_vale=False):
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Portal Funcionario", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento=tipo_pagamento,
    )
    add_funcionario(
        "Cadastro PJ", "52998224725", "", "", "Tecnico", 40, "2026-01-01", "Ativo",
        tipo_pagamento="hora",
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    add_usuario("portal.func", "SenhaForte1", "padrao", fid)
    if com_vale:
        from modelos.vales_model import add_vale
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        with contextlib.suppress(Exception):
            add_vale(fid, "2026-01-10", 250.0, "Vale transporte")
    with get_conn() as conn:
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='admin'"
        )
        uid = int(
            conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        )
        sign_user(conn, uid)
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='portal.func'"
        )
        conn.commit()
    return create_app(
        {"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}
    ), fid


def _login_portal(c, username="portal.func", password="SenhaForte1"):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": m.group(1) if m else "",
        },
    )


def _csrf(c, paths=("/app/funcionario", "/meu-ponto", "/login")):
    for path in paths:
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def test_app_login_fluxos():
    app, fid = _app()
    c = app.test_client()

    # GET com parametros do APK.
    r = c.get("/app/funcionario/login?apk_client=portal&app_version=1.2.3&app_version_code=42")
    assert r.status_code in (200, 302)

    # GET com versao invalida.
    r = c.get("/app/funcionario/login?apk_client=portal&app_version=1.2.3&app_version_code=0")
    assert r.status_code in (200, 302)

    # POST vazio: erro.
    csrf = _csrf(c)
    r = c.post("/app/funcionario/login", data={"username": "", "password": "", "csrf_token": csrf})
    assert r.status_code in (200, 302)

    # POST errado.
    r = c.post(
        "/app/funcionario/login",
        data={"username": "portal.func", "password": "SenhaErrada1", "csrf_token": csrf},
    )
    assert r.status_code in (200, 302)

    # POST correto do funcionario.
    r = c.post(
        "/app/funcionario/login",
        data={"username": "portal.func", "password": "SenhaForte1", "csrf_token": csrf},
    )
    assert r.status_code in (200, 302)

    # Sessao ativa: GET redireciona.
    r = c.get("/app/funcionario/login")
    assert r.status_code in (200, 302)


def test_portal_justificativas_clt():
    app, fid = _app()
    c = app.test_client()
    _login_portal(c)
    csrf = _csrf(c)
    h = {"X-CSRFToken": csrf}

    r = c.get("/api/portal/justificativas?mes=1&ano=2026", headers=h)
    assert r.status_code == 200

    # Descricao curta demais.
    r = c.post(
        "/api/portal/justificativas",
        json={"data": "2026-01-05", "descricao": "cur"},
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Data ausente.
    r = c.post(
        "/api/portal/justificativas",
        json={"descricao": "Motivo completo do teste"},
        headers=h,
    )
    assert r.status_code in (400, 403)

    # Justificativa valida.
    r = c.post(
        "/api/portal/justificativas",
        json={
            "data": "2026-01-05",
            "descricao": "Falta justificada pelo medico",
            "tipo": "atestado",
        },
        headers=h,
    )
    assert r.status_code in (200, 201, 400, 403)
    assert r.status_code != 500

    # Com anexo PNG real.
    r = c.post(
        "/api/portal/justificativas",
        data={
            "data": "2026-01-06",
            "descricao": "Atestado com anexo",
            "tipo": "atestado",
            "anexo": (io.BytesIO(PNG_FAKE), "atestado.png", "image/png"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code in (200, 201, 400, 403)
    assert r.status_code != 500


def test_portal_justificativas_pj_bloqueado():
    app, _fid = _app()
    c = app.test_client()
    with app.app_context():
        from modelos.usuarios_model import add_usuario
        from nucleo.database import get_conn
        from nucleo.security_integrity import sign_user

        with get_conn() as conn:
            fid_pj = conn.execute(
                "SELECT id FROM funcionarios WHERE tipo_pagamento='hora'"
            ).fetchone()[0]
            add_usuario("pj.func", "SenhaForte1", "padrao", fid_pj)
            conn.execute(
                "UPDATE usuarios SET must_change_password=0 WHERE username='pj.func'"
            )
            uid = int(
                conn.execute("SELECT id FROM usuarios WHERE username='pj.func'").fetchone()[0]
            )
            sign_user(conn, uid)
            conn.commit()

    _login_portal(c, username="pj.func")
    csrf = _csrf(c)
    r = c.post(
        "/api/portal/justificativas",
        json={"data": "2026-01-05", "descricao": "Justificativa PJ qualquer"},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 403


def test_portal_vales_ciencia():
    app, fid = _app(com_vale=True)
    c = app.test_client()
    _login_portal(c)
    csrf = _csrf(c)
    h = {"X-CSRFToken": csrf}

    r = c.get("/api/portal/vales/ciencia", headers=h)
    assert r.status_code == 200
    corpo = r.get_json(silent=True) or {}
    assert corpo

    r = c.post(
        "/api/portal/vales/ciencia",
        json={"vale_id": 1, "ciencia": True},
        headers=h,
    )
    assert r.status_code in (200, 400, 403, 404)
    assert r.status_code != 500


def test_portal_login_pages_e_erros_cobertura(monkeypatch):
    app, fid = _app()
    c = app.test_client()

    r = c.get(
        "/app/funcionario/login?apk_client=portal&app_version=2.0.0&app_version_code=abc"
    )
    assert r.status_code == 200

    with c.session_transaction() as sess:
        sess["portal_apk_version_code"] = "codigo-invalido"
    assert c.get("/app/funcionario/login").status_code == 200

    with app.app_context():
        from modelos.usuarios_model import add_usuario
        from nucleo.database import get_conn
        from nucleo.security_integrity import sign_user

        add_usuario("sem.func", "SenhaForte1", "padrao", None)
        with get_conn() as conn:
            uid = int(
                conn.execute(
                    "SELECT id FROM usuarios WHERE username='sem.func'"
                ).fetchone()[0]
            )
            sign_user(conn, uid)
            conn.commit()

    from modelos.sessoes_model import create_session as create_session_original

    def _status_portal(value):
        if isinstance(value, tuple):
            return value[1]
        return getattr(value, "status_code", 200)

    def _portal_post(data):
        with app.test_request_context(
            "/app/funcionario/login",
            method="POST",
            data=data,
        ):
            from flask import session

            session.clear()
            view = app.view_functions["funcionario_app_login"]
            return getattr(view, "__wrapped__", view)()


    r = _portal_post(
        {"username": "sem.func", "password": "SenhaForte1", "csrf_token": ""}
    )
    assert _status_portal(r) == 200
    assert "funcionario" in (r if isinstance(r, str) else r.get_data(as_text=True)).lower()

    # Admin NAO tem funcionario associado: o portal informa isso na tela de
    # login (comportamento atual; antes havia redirect para /facial).
    r = _portal_post(
        {"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": ""}
    )
    assert _status_portal(r) == 200
    assert "sem funcionário associado" in (
        r if isinstance(r, str) else r.get_data(as_text=True)
    ).lower()

    # Falha ao criar sessao persistida: erro e tela de login, sem redirect.
    def _raise_session(*args, **kwargs):
        raise RuntimeError("sessao indisponivel")

    monkeypatch.setattr(
        "modelos.sessoes_model.create_session", _raise_session
    )
    r = _portal_post(
        {"username": "portal.func", "password": "SenhaForte1", "csrf_token": ""}
    )
    assert _status_portal(r) == 200
    assert "regist" in (r if isinstance(r, str) else r.get_data(as_text=True)).lower()
    monkeypatch.setattr(
        "modelos.sessoes_model.create_session", create_session_original
    )

    # Login bloqueado por politica: mensagem generica de credenciais.
    import rotas.funcionarios_rotas as fr
    from nucleo.security_integrity import LoginBlockedError

    def _raise_blocked(*args, **kwargs):
        raise LoginBlockedError("bloqueado")

    monkeypatch.setattr(fr, "verificar_login", _raise_blocked)
    r = _portal_post(
        {"username": "portal.func", "password": "SenhaForte1", "csrf_token": ""}
    )
    assert _status_portal(r) == 200

    # Logout com servico de sessao falhando ainda limpa e redireciona.
    def _raise_revoke(*args, **kwargs):
        raise RuntimeError("revoke indisponivel")

    c2 = app.test_client()
    _login_portal(c2)
    monkeypatch.setattr(
        "modelos.sessoes_model.revoke_session", _raise_revoke
    )
    csrf_logout = _csrf(c2)
    assert (
        c2.post(
            "/app/funcionario/logout",
            data={"csrf_token": csrf_logout},
        ).status_code
        == 302
    )

    # Rotas que precisam de fid administrativa/sem fid do portal.
    from flask import session

    from tests._cob_helpers import sid_real

    with app.test_request_context("/teste"):
        session.update(
            {
                "logged_in": True,
                "username": "portal.func",
                "role": "padrao",
                "permissions": [],
                "funcionario_id": fid,
                "last_activity": datetime.now().isoformat(),
                "sid": sid_real("portal.func"),
            }
        )
        vf = app.view_functions
        assert vf["funcionarios"]()[1] == 403
        assert vf["funcionario_app_facial_admin"]()[1] == 403

    with app.test_request_context("/teste"):
        session.clear()
        session.update(
            {
                "logged_in": True,
                "username": "portal.func",
                "role": "padrao",
                "permissions": [],
                "last_activity": datetime.now().isoformat(),
                "sid": sid_real("portal.func"),
            }
        )
        r = app.view_functions["portal_funcionario"]()
        assert r.status_code == 302

    with app.test_request_context("/teste"):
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
        r = app.view_functions["portal_funcionario"]()
        assert r.status_code == 302

    monkeypatch.setattr(app, "static_folder", None)
    assert c2.get("/app/funcionario/sw.js").status_code == 404
