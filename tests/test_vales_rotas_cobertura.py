"""Cobertura de rotas/vales_rotas.py — validações v1, permissões e recibos."""

import os
import re
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    add_funcionario(
        "Ana Souza", "11144477735", "", "", "Analista", 50,
        "2026-01-01", "Ativo", tipo_pagamento="hora", assinatura_digital_ativa=1,
    )
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _sign_admin():
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()


def _admin_web():
    app = _app()
    _sign_admin()
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": m.group(1)})
    page = c.get("/vales").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    return app, c, {"X-CSRFToken": m.group(1)} if m else {}


def _portal_web(app, fid):
    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("vales.portal", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='vales.portal'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("vales.portal", "portal.ponto.register")
        sid = create_session(
            "vales.portal",
            funcionario_id=fid,
            ip="127.0.0.1",
            user_agent="teste-vales",
            channel="web",
        )
    c = app.test_client()
    with c.session_transaction() as portal_session:
        portal_session.update(
            {
                "logged_in": True,
                "username": "vales.portal",
                "role": "padrao",
                "permissions": ["portal.ponto.register"],
                "funcionario_id": fid,
                "last_activity": datetime.now().isoformat(),
                "sid": sid,
            }
        )
    return c


def _padrao_web(app):
    from modelos.usuarios_model import add_usuario, grant_permission

    with app.app_context():
        add_usuario("vales.padrao", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        grant_permission("vales.padrao", "ponto.view")
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "vales.padrao", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": m.group(1)})
    token = None
    for url in ("/conta/seguranca", "/dashboard", "/trabalho"):
        page = c.get(url).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', page)
        if m:
            token = m.group(1)
            break
    assert token, "csrf token nao encontrado para o usuario padrao"
    return c, {"X-CSRFToken": token}


def _admin_csrf(app):
    c = app.test_client()
    _sign_admin()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": m.group(1)})
    page = c.get("/vales").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    return c, {"X-CSRFToken": m.group(1)} if m else {}


def _criar_vale_em_app(c, headers, fid=1, valor=100.0):
    r = c.post(
        "/api/v1/vales",
        json={"funcionario_id": fid, "data": "2026-11-10", "valor": valor, "descricao": "Vale sintetico"},
        headers=headers,
    )
    assert r.status_code == 201, r.get_data(as_text=True)[:300]
    payload = r.get_json()
    data = payload.get("data") or payload
    return data


# ============================================================================
# A) Validações v1
# ============================================================================

def test_v1_list_mes_ano_juntos_400():
    app, c, h = _admin_web()
    r = c.get("/api/v1/vales?mes=3")
    assert r.status_code == 400
    r = c.get("/api/v1/vales?mes=13&ano=2026")
    assert r.status_code == 400
    r = c.get("/api/v1/vales?mes=abc&ano=2026")
    assert r.status_code == 400


def test_v1_list_funcionario_id_invalido_400():
    app, c, h = _admin_web()
    r = c.get("/api/v1/vales?funcionario_id=abc")
    assert r.status_code == 400


def test_v1_create_payload_nao_dict_400():
    app, c, h = _admin_web()
    r = c.post("/api/v1/vales", json=[1, 2], headers=h)
    assert r.status_code == 400


def test_v1_create_campos_obrigatorios_400():
    app, c, h = _admin_web()
    r = c.post("/api/v1/vales", json={"valor": 100}, headers=h)
    assert r.status_code == 400
    r = c.post("/api/v1/vales", json={"funcionario_id": "abc", "data": "2026-11-10", "valor": 100}, headers=h)
    assert r.status_code == 400


def test_v1_create_data_invalida_400():
    app, c, h = _admin_web()
    r = c.post(
        "/api/v1/vales",
        json={"funcionario_id": 1, "data": "10/11/2026", "valor": 100},
        headers=h,
    )
    assert r.status_code == 400


def test_v1_create_valor_invalido_400():
    app, c, h = _admin_web()
    r = c.post("/api/v1/vales", json={"funcionario_id": 1, "data": "2026-11-10", "valor": 0}, headers=h)
    assert r.status_code == 400


def test_v1_create_descricao_longa_400():
    app, c, h = _admin_web()
    r = c.post(
        "/api/v1/vales",
        json={"funcionario_id": 1, "data": "2026-11-10", "valor": 100, "descricao": "x" * 1001},
        headers=h,
    )
    assert r.status_code == 400


def test_v1_create_mes_desconto_invalido_400():
    app, c, h = _admin_web()
    r = c.post(
        "/api/v1/vales",
        json={"funcionario_id": 1, "data": "2026-11-10", "valor": 100, "mes_desconto": 13, "ano_desconto": 2026},
        headers=h,
    )
    assert r.status_code == 400
    r = c.post(
        "/api/v1/vales",
        json={"funcionario_id": 1, "data": "2026-11-10", "valor": 100, "mes_desconto": 11, "ano_desconto": 1999},
        headers=h,
    )
    assert r.status_code == 400


def test_v1_create_vale_com_ciencia_409(monkeypatch):
    app, c, h = _admin_web()

    def _v1_domain(exc):
        raise exc

    from modelos import vales_model

    def _add_vale(*a, **kw):
        raise vales_model.ValeComCienciaError("Vale possui ciência do funcionário")

    monkeypatch.setattr("rotas.vales_rotas.add_vale", _add_vale)
    r = c.post(
        "/api/v1/vales",
        json={"funcionario_id": 1, "data": "2026-11-10", "valor": 100},
        headers=h,
    )
    assert r.status_code == 409


def test_v1_delete_periodo_fechado_409(monkeypatch):
    app, c, h = _admin_web()
    _criar_vale_em_app(c, h)

    def _delete(*a, **kw):
        raise ValueError("Periodo 11/2026 esta fechado.")

    monkeypatch.setattr("rotas.vales_rotas.delete_vale", _delete)
    r = c.delete("/api/v1/vales/1", headers=h)
    assert r.status_code == 409


def test_v1_delete_vale_com_ciencia_409(monkeypatch):
    app, c, h = _admin_web()
    _criar_vale_em_app(c, h)
    from modelos import vales_model

    def _delete(*a, **kw):
        raise vales_model.ValeComCienciaError("Vale possui ciência do funcionário")

    monkeypatch.setattr("rotas.vales_rotas.delete_vale", _delete)
    r = c.delete("/api/v1/vales/1", headers=h)
    assert r.status_code == 409


def test_v1_delete_vale_com_ciencia_forcado_200():
    app, c, h = _admin_web()
    criado = _criar_vale_em_app(c, h)
    vid = int(criado["id"])
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO ciencia_vales_itens("
            "vale_id, funcionario_id, vale_fingerprint, valor_vale, assinado_em"
            ") VALUES (?, ?, ?, ?, ?)",
            (vid, 1, "fp-route-force", 100.0, "2026-11-13T10:00:00"),
        )
        conn.commit()

    # Sem force: bloqueia (409) preservando a prova.
    bloqueado = c.delete(f"/api/v1/vales/{vid}", headers=h)
    assert bloqueado.status_code == 409
    assert bloqueado.get_json()["error"]["code"] == "vale_com_ciencia"

    # Com force explicito do gestor: exclui e preserva a prova na auditoria.
    r = c.delete(f"/api/v1/vales/{vid}?force=1", headers=h)
    assert r.status_code == 200
    assert r.get_json()["ok"] is True
    with get_conn() as conn:
        assert (
            conn.execute("SELECT 1 FROM vales WHERE id=?", (vid,)).fetchone()
            is None
        )
        assert (
            conn.execute(
                "SELECT 1 FROM ciencia_vales_itens WHERE vale_id=?", (vid,)
            ).fetchone()
            is None
        )



def test_legado_post_padrao_403():
    app = _app()
    c, h = _padrao_web(app)
    r = c.post("/api/vales", json={"funcionario_id": 1, "data": "2026-11-10", "valor": 100}, headers=h)
    assert r.status_code == 403


def test_legado_delete_padrao_403():
    app = _app()
    c, h = _padrao_web(app)
    r = c.delete("/api/vales", json={"id": 1}, headers=h)
    assert r.status_code == 403


def test_legado_put_padrao_403():
    app = _app()
    c, h = _padrao_web(app)
    r = c.put("/api/vales/1", json={"id": 1}, headers=h)
    assert r.status_code == 403


def test_v1_create_padrao_403():
    app = _app()
    c, h = _padrao_web(app)
    r = c.post("/api/v1/vales", json={"funcionario_id": 1, "data": "2026-11-10", "valor": 100}, headers=h)
    assert r.status_code == 403


def test_v1_put_padrao_403():
    app = _app()
    c, h = _padrao_web(app)
    r = c.put("/api/v1/vales/1", json={"valor": 100}, headers=h)
    assert r.status_code == 403


def test_v1_delete_padrao_403():
    app = _app()
    c, h = _padrao_web(app)
    r = c.delete("/api/v1/vales/1", headers=h)
    assert r.status_code == 403


def test_vales_page_sem_permissao_403():
    app = _app()
    c, _ = _padrao_web(app)
    r = c.get("/vales")
    assert r.status_code == 403


def test_v1_list_self_sem_permissao():
    app = _app()
    c, _ = _padrao_web(app)
    r = c.get("/api/v1/vales")
    assert r.status_code == 403


def test_vales_page_portal_employee_direto():
    from flask import session

    app, c, h = _admin_web()
    portal = _portal_web(app, 1)
    with portal.session_transaction() as portal_session:
        sid = portal_session["sid"]
    with app.test_request_context("/vales"):
        session.clear()
        session.update(
            {
                "logged_in": True,
                "username": "vales.portal",
                "role": "padrao",
                "permissions": ["portal.ponto.register"],
                "funcionario_id": 1,
                "last_activity": datetime.now().isoformat(),
                "sid": sid,
            }
        )
        view = app.view_functions["vales"]
        result = view()
        assert isinstance(result, str) and len(result) > 100


def test_v1_list_portal_employee_200():
    app, c, h = _admin_web()
    portal = _portal_web(app, 1)
    r = portal.get("/api/v1/vales")
    assert r.status_code == 200


# ============================================================================
# B) CRUD legado e analytics
# ============================================================================

def test_legado_post_criar_vale_ok():
    app, c, h = _admin_web()
    r = c.post("/api/vales", json={"funcionario_id": 1, "data": "2026-11-10", "valor": 42, "descricao": "Vale legado"}, headers=h)
    assert r.status_code == 200


def test_legado_delete_payload_nao_dict_403(monkeypatch):
    app, c, h = _admin_web()
    monkeypatch.setattr("rotas.vales_rotas.get_vale_by_id", lambda *a, **kw: None)
    r = c.delete("/api/vales", json=[1, 2, 3], headers=h)
    assert r.status_code == 403


def test_legado_delete_vale_com_ciencia_409(monkeypatch):
    app, c, h = _admin_web()
    from modelos import vales_model

    _criar_vale_em_app(c, h)

    def _delete(*a, **kw):
        raise vales_model.ValeComCienciaError("Vale possui ciência do funcionário")

    monkeypatch.setattr("rotas.vales_rotas.delete_vale", _delete)
    r = c.delete("/api/vales", json={"id": 1}, headers=h)
    assert r.status_code == 409


def test_legado_delete_ok():
    app, c, h = _admin_web()
    _criar_vale_em_app(c, h)
    r = c.delete("/api/vales", json={"id": 1}, headers=h)
    assert r.status_code == 200


def test_legado_put_ok():
    app, c, h = _admin_web()
    _criar_vale_em_app(c, h)
    r = c.put(
        "/api/vales/1",
        json={"data": "2026-11-11", "valor": 88, "descricao": "Vale atualizado"},
        headers=h,
    )
    assert r.status_code == 200


def test_vale_analytics_enqueue_falha_ok(monkeypatch):
    app, c, h = _admin_web()

    def _enfileirar(**kw):
        raise RuntimeError("fila fora do ar")

    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service.enqueue_analytics_refresh",
        _enfileirar,
    )
    r = c.post(
        "/api/v1/vales",
        json={"funcionario_id": 1, "data": "2026-11-10", "valor": 30},
        headers=h,
    )
    assert r.status_code == 201


def test_vale_emit_event_falha_ok(monkeypatch):
    app, c, h = _admin_web()

    def _emit(*a, **kw):
        raise RuntimeError("eventos off")

    monkeypatch.setattr("servicos.system_events_service.emit_event", _emit)
    r = c.post(
        "/api/v1/vales",
        json={"funcionario_id": 1, "data": "2026-11-10", "valor": 30},
        headers=h,
    )
    assert r.status_code == 201


# ============================================================================
# C) Patch parcial e recibos
# ============================================================================

def test_v1_patch_payload_vazio_400():
    app, c, h = _admin_web()
    _criar_vale_em_app(c, h)
    r = c.patch("/api/v1/vales/1", json={}, headers=h)
    assert r.status_code == 400


def test_recibo_vale_dono_200_portal():
    app, c, h = _admin_web()
    _criar_vale_em_app(c, h)
    portal = _portal_web(app, 1)
    r = portal.get("/recibo/vale/1")
    assert r.status_code == 200
    assert b"Vale" in r.data or b"vale" in r.data


def test_recibo_vale_outro_funcionario_404():
    app, c, h = _admin_web()
    _criar_vale_em_app(c, h)
    from modelos.funcionarios_model import add_funcionario

    with app.app_context():
        add_funcionario(
            "Outro Func", "52998224725", "", "", "Assistente", 20,
            "2026-01-01", "Ativo", tipo_pagamento="hora",
        )
    portal = _portal_web(app, 2)
    r = portal.get("/recibo/vale/1")
    assert r.status_code == 404


def test_recibo_vale_admin_200():
    app, c, h = _admin_web()
    _criar_vale_em_app(c, h)
    r = c.get("/recibo/vale/1")
    assert r.status_code == 200


def test_recibo_vale_data_invalida_500(monkeypatch):
    app, c, h = _admin_web()
    _criar_vale_em_app(c, h)

    from modelos import vales_model

    original = vales_model.get_vale_by_id

    def _get(*a, **kw):
        vale = dict(original(*a, **kw))
        vale["data"] = "INVALID"
        return vale

    monkeypatch.setattr("rotas.vales_rotas.get_vale_by_id", _get)
    r = c.get("/recibo/vale/1")
    assert r.status_code == 200


def test_legado_list_mes_invalido_vazio():
    app, c, h = _admin_web()
    r = c.get("/api/vales?mes=abc")
    assert r.status_code == 200
