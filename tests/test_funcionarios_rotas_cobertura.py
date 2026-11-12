"""Cobertura de rotas/funcionarios_rotas.py — helpers puros, APIs do portal e negações."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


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


def _csrf_fresco(c, paginas):
    for candidate in paginas:
        body = c.get(candidate).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def _login_web(c, username, password="SenhaForte1"):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": username, "password": password, "csrf_token": m.group(1)})


def _app_com_funcionario():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    fid = add_funcionario(
        "Ana Func", "11144477735", "", "", "Analista", 50,
        "2026-01-01", "Ativo", tipo_pagamento="hora", assinatura_digital_ativa=1,
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    return app, fid


def _admin_web():
    app, fid = _app_com_funcionario()
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    c = app.test_client()
    _login_web(c, "admin", "TempTest-2026-A9!")
    token = _csrf_fresco(c, ("/dashboard", "/funcionarios"))
    return app, fid, _CsrfClient(c, token)


def _padrao_web():
    app, fid = _app_com_funcionario()
    from modelos.usuarios_model import add_usuario, grant_permission

    with app.app_context():
        add_usuario("func.user", "SenhaForte1", "padrao")
        grant_permission("func.user", "ponto.view")
    c = app.test_client()
    _login_web(c, "func.user")
    token = _csrf_fresco(c, ("/conta/seguranca",))
    return app, fid, _CsrfClient(c, token)


def _portal_web(app, fid):
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("func.portal", "SenhaForte1", "padrao", fid)
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='func.portal'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("func.portal", "portal.ponto.register")
    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/app/funcionario/login",
        data={"username": "func.portal", "password": "SenhaForte1", "csrf_token": m.group(1)},
    )
    token = _csrf_fresco(c, ("/app/funcionario",))
    return _CsrfClient(c, token)


# ============================================================================
# A) Helpers puros
# ============================================================================
def test_to_int_to_float_casos():
    from rotas.funcionarios_rotas import _to_float, _to_int

    assert _to_int("42") == 42
    assert _to_int(None) == 0
    assert _to_int("", 7) == 7
    assert _to_float("3.5") == 3.5
    assert _to_float(None) == 0.0
    try:
        _to_int(object())
        raise AssertionError("deveria levantar TypeError")
    except TypeError:
        pass
    try:
        _to_float(object())
        raise AssertionError("deveria levantar TypeError")
    except TypeError:
        pass


def test_record_record_list_decorated():
    import sqlite3 as _sqlite3

    from rotas.funcionarios_rotas import _decorated_days, _record, _record_list

    assert _record(None) == {}
    assert _record({"a": 1}) == {"a": 1}
    assert _record("lixo") == {}

    conn = _sqlite3.connect(":memory:")
    conn.row_factory = _sqlite3.Row
    row = conn.execute("SELECT 1 AS a, 2 AS b").fetchone()
    assert _record(row) == {"a": 1, "b": 2}

    assert _record_list(None) == []
    assert _record_list("lixo") == []
    assert _record_list([{"x": 1}, "lixo"]) == [{"x": 1}, {}]
    assert _decorated_days(None) == []
    assert _decorated_days("lixo") == []


# ============================================================================
# B) APIs do portal — período inválido, admin, contexto
# ============================================================================
def test_portal_home_periodo_invalido_400():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    assert c.get("/api/portal/home?mes=99&ano=2026").status_code == 400
    assert c.get("/api/portal/home?mes=13").status_code == 400
    assert c.get("/api/portal/home?ano=1999").status_code == 400


def test_portal_home_mes_espelho_admin_403():
    app, fid, c = _admin_web()
    assert c.get("/api/portal/home").status_code == 403
    assert c.get("/api/portal/mes").status_code == 403
    assert c.get("/api/portal/espelho").status_code == 403
    assert c.get("/api/portal/banco-horas").status_code == 403
    assert c.get("/api/portal/perfil").status_code == 403
    assert c.get("/api/portal/onboarding").status_code == 403


def test_portal_home_contexto_none_404(monkeypatch):
    import rotas.funcionarios_rotas as modulo

    app, fid = _app_com_funcionario()
    monkeypatch.setattr(modulo, "_build_funcionario_app_context", lambda *a, **kw: None)
    c = _portal_web(app, fid)
    assert c.get("/api/portal/home").status_code == 404
    assert c.get("/api/portal/mes").status_code == 404


def test_portal_home_mes_espelho_portal_200():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    today = __import__("datetime").date.today()
    assert c.get(f"/api/portal/home?mes={today.month}&ano={today.year}").status_code == 200
    assert c.get(f"/api/portal/mes?mes={today.month}&ano={today.year}").status_code == 200
    assert c.get(f"/api/portal/espelho?mes={today.month}&ano={today.year}").status_code == 200
    assert c.get(f"/api/portal/banco-horas?mes={today.month}&ano={today.year}").status_code == 200
    assert c.get("/api/portal/perfil").status_code == 200
    assert c.get("/api/portal/onboarding").status_code == 200


def test_portal_espelho_valor_oculto_com_permissao():
    app, fid = _app_com_funcionario()
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        add_usuario("func.portal", "SenhaForte1", "padrao", fid)
        with get_conn() as conn:
            uid = int(conn.execute("SELECT id FROM usuarios WHERE username='func.portal'").fetchone()[0])
            sign_user(conn, uid)
            conn.commit()
        grant_permission("func.portal", "portal.month_value.hide")
        grant_permission("func.portal", "portal.ponto.register")

    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    import re as _re

    m = _re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/app/funcionario/login",
        data={"username": "func.portal", "password": "SenhaForte1", "csrf_token": m.group(1)},
    )
    today = __import__("datetime").date.today()
    r = c.get(f"/api/portal/espelho?mes={today.month}&ano={today.year}")
    assert r.status_code == 200
    payload = r.get_json() or {}
    resumo = payload.get("resumo") or {}
    # O espelho esconde o valor final para quem tem a permissão de ocultar
    assert "valor_final" not in resumo
    assert "valor_final_num" not in resumo


# ============================================================================
# C) Páginas /app do portal — 302 sem sessão
# ============================================================================
def test_app_pages_sem_sessao_redirecionam_302():
    app, fid = _app_com_funcionario()
    c = app.test_client()
    for path in (
        "/app/funcionario",
        "/app/funcionario/mes",
        "/app/funcionario/preferencias",
        "/app/funcionario/contestacoes",
        "/app/funcionario/espelho",
        "/app/funcionario/perfil",
        "/meu-ponto",
    ):
        r = c.get(path)
        assert r.status_code == 302, f"{path} -> {r.status_code}"


def test_app_home_funcionario_nao_encontrado_404(monkeypatch):
    import rotas.funcionarios_rotas as modulo

    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    monkeypatch.setattr(modulo, "get_funcionario", lambda *a, **kw: None)
    r = c.get("/app/funcionario")
    assert r.status_code == 404
    r = c.get("/app/funcionario/mes")
    assert r.status_code == 404
    r = c.get("/app/funcionario/perfil")
    assert r.status_code == 404
    r = c.get("/app/funcionario/contestacoes")
    assert r.status_code == 404


# ============================================================================
# D) Avisos do portal — negações
# ============================================================================
def test_avisos_portal_padrao_403():
    app, fid, c = _padrao_web()
    assert c.get("/avisos-portal").status_code == 403
    assert c.get("/api/avisos-portal").status_code == 403


def test_avisos_portal_portal_403():
    app, fid = _app_com_funcionario()
    c = _portal_web(app, fid)
    assert c.get("/avisos-portal").status_code == 302  # isolado no portal
    assert c.get("/api/avisos-portal").status_code == 403


def test_avisos_portal_admin_200():
    app, fid, c = _admin_web()
    assert c.get("/avisos-portal").status_code == 200
    r = c.get("/api/avisos-portal")
    assert r.status_code == 200


# ============================================================================
# E) Listagem de funcionários — admin 200
# ============================================================================
def test_api_funcionarios_list_admin_200():
    app, fid, c = _admin_web()
    assert c.get("/api/funcionarios").status_code == 200
    assert c.get("/api/funcionarios_list").status_code == 200
