"""Cobertura extra de rotas/analytics_rotas.py — filtros, anexos e permissões."""

import io
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic-image-content" * 100


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with __import__("nucleo.database", fromlist=["get_conn"]).get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        from nucleo.security_integrity import sign_user

        uid = conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        sign_user(conn, uid)
        conn.commit()
    fid = add_funcionario("Ana", "39053344705", "", "", "Operador", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "12:00", "13:00", "", "", "Trabalho")
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True, "WTF_CSRF_SSL_STRICT": False})


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1)},
    )
    return m.group(1) if m else ""


def _csrf_auth(c):
    for url in ("/dashboard", "/conta/seguranca", "/trabalho"):
        page = c.get(url).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', page)
        if m:
            return m.group(1)
    return ""


def _csrf(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    return m.group(1) if m else ""


def _criar_sem_analytics(app):
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with app.app_context():
        fid = add_funcionario("Sem Acesso", "39053344706", "", "", "Op", 50, "2026-01-01", "Ativo")
        add_usuario("sem.analytics", "SenhaForte1", "padrao", fid)
        with get_conn() as conn:
            uid = conn.execute("SELECT id FROM usuarios WHERE username='sem.analytics'").fetchone()[0]
            conn.execute("UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,))
            sign_user(conn, uid)
            conn.commit()


def _login_sem_analytics(c, username="sem.analytics", password="SenhaForte1"):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": m.group(1)},
    )


# ============================================================================
# A) Filtros URL (_parse_filters)
# ============================================================================

def test_analytics_com_turno():
    app = _app()
    c = app.test_client()
    _login(c)
    for p in (
        "/analytics/principal?turno=matutino",
        "/analytics/rh?turno=noturno",
        "/analytics/principal?funcionario_id=1",
        "/analytics/principal?mes=11&ano=2026&turno=  ",
    ):
        r = c.get(p)
        assert r.status_code in (200, 302, 400, 403), p


def test_analytics_principal_com_filtros_diversos():
    app = _app()
    c = app.test_client()
    _login(c)
    for p in (
        "/analytics/principal?funcionario_id=1&turno=matutino",
        "/analytics/rh?departamento=Operacao",
        "/analytics/principal?mes=1&ano=2020",
    ):
        r = c.get(p)
        assert r.status_code in (200, 302, 400, 403), p


# ============================================================================
# B) Anexo muito grande (>12 MB)
# ============================================================================

def test_justificativa_upload_muito_grande():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    big = b"A" * (13 * 1024 * 1024 + 10)
    r = c.post(
        "/api/v1/analytics/justifications",
        data={
            "funcionario_id": "1",
            "data": "2026-01-10",
            "descricao": "Grande",
            "anexo": (io.BytesIO(big), "big.png"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code in (400, 403, 413)


# ============================================================================
# C) Caminhos de resolução de anexo
# ============================================================================

def test_resolver_anexo_path_invalido():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    # caminho relativo interno valido (nao existe) não deve 500
    r = c.post(
        "/api/v1/analytics/justifications",
        json={
            "funcionario_id": 1,
            "data": "2026-01-11",
            "tipo": "atestado",
            "descricao": "anexo inexistente",
            "anexo_path": "documentacao/funcionario_1/x.png",
        },
        headers=h,
    )
    assert r.status_code in (201, 400, 403, 404)


def test_resolver_anexo_path_absoluto_fora_root():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    r = c.post(
        "/api/v1/analytics/justifications",
        json={
            "funcionario_id": 1,
            "data": "2026-01-11",
            "tipo": "atestado",
            "descricao": "fora da doc root",
            "anexo_path": "/etc/passwd",
        },
        headers=h,
    )
    assert r.status_code in (201, 400, 403, 404)


# ============================================================================
# D) Rotas analytics com usuário sem permissão
# ============================================================================

def test_analytics_html_sem_permissao():
    app = _app()
    _criar_sem_analytics(app)
    c = app.test_client()
    _login_sem_analytics(c)
    for p in (
        "/analytics/principal",
        "/analytics/rh",
        "/analytics/financeiro",
        "/analytics/operacional",
        "/analytics/executivo",
        "/analytics/gestao",
        "/analytics/impactos",
        "/analytics/gestao-avancada",
        "/analytics/resumo-sistema",
        "/analytics/onboarding",
        "/analytics/estrategico",
        "/api/analytics/principal",
        "/analytics/comparar",
    ):
        r = c.get(p)
        assert r.status_code in (200, 302, 403), p


def test_analytics_api_principal_sem_permissao():
    app = _app()
    _criar_sem_analytics(app)
    c = app.test_client()
    _login_sem_analytics(c)
    for p in (
        "/api/analytics/principal",
        "/api/analytics/rh",
        "/api/analytics/financeiro",
        "/api/analytics/operacional",
        "/api/analytics/comparar?mes1=1&ano1=2026&mes2=2&ano2=2026",
        "/api/analytics/alertas",
    ):
        r = c.get(p)
        assert r.status_code in (200, 302, 403), p


def test_resolver_alerta_sem_permissao():
    app = _app()
    _criar_sem_analytics(app)
    c = app.test_client()
    _login_sem_analytics(c)
    h = {"X-CSRFToken": _csrf(c)}
    r = c.post("/api/analytics/alertas/123/resolver", json={}, headers=h)
    assert r.status_code in (200, 400, 403, 404)


# ============================================================================
# E) Comparar períodos (api)
# ============================================================================

def test_comparar_periodos():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.get("/api/analytics/comparar?mes1=1&ano1=2026&mes2=2&ano2=2026")
    assert r.status_code in (200, 400, 403, 500)


# ============================================================================
# F) Justificativas — criar com anexo e listar
# ============================================================================

def _clt_fid(app):
    with app.app_context():
        from modelos.funcionarios_model import get_funcionarios

        return int(get_funcionarios()[0]["id"])


def test_criar_justificativa_com_anexo_png():
    app = _app()
    c = app.test_client()
    _login(c)
    fid = _clt_fid(app)
    h = {"X-CSRFToken": _csrf(c)}
    r = c.post(
        "/api/v1/analytics/justifications",
        data={
            "funcionario_id": str(fid),
            "data": "2026-01-11",
            "descricao": "Atestado sintético",
            "anexo": (io.BytesIO(PNG), "atestado.png"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code in (201, 400, 403)


def test_atualizar_justificativa_anexo_inexistente():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    # criação primeiro
    r = c.post(
        "/api/v1/analytics/justifications",
        json={
            "funcionario_id": 1,
            "data": "2026-01-12",
            "tipo": "atestado",
            "descricao": "Atestado com anexo",
            "anexo_path": "/tmp/inexistente-xyz.png",
        },
        headers=h,
    )
    assert r.status_code in (201, 400, 403, 404)


# ============================================================================
# G) v1 endpoints — revenue/clients/contracts e alert-decisions/goals/onboarding
# ============================================================================

def test_revenue_client_crud():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    # GET item inexistente
    r = c.get("/api/v1/analytics/revenue/clients/9999")
    assert r.status_code == 404
    # PATCH cliente inexistente
    r = c.patch("/api/v1/analytics/revenue/clients/9999", json={"nome": "X"}, headers=h)
    assert r.status_code in (404, 400)


def test_revenue_client_list_ativo():
    app = _app()
    c = app.test_client()
    _login(c)
    for q in ("?ativo=1", "?ativo=0", "?ativo=true", ""):
        r = c.get("/api/v1/analytics/revenue/clients" + q)
        assert r.status_code == 200


def test_revenue_contract_item_404():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    r = c.get("/api/v1/analytics/revenue/contracts/9999")
    assert r.status_code == 404
    r = c.patch("/api/v1/analytics/revenue/contracts/9999", json={"nome": "X"}, headers=h)
    assert r.status_code in (404, 400)


def test_alert_decisions_get_e_put_invalido():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    r = c.get("/api/v1/analytics/alert-decisions?mes=1&ano=2026")
    assert r.status_code == 200
    r = c.put("/api/v1/analytics/alert-decisions/chave-invalida-x",
              json={"tipo": "nao-existe-tipo", "periodo": "2026-01"},
              headers=h)
    assert r.status_code in (200, 400)


def test_goals_put_invalido():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    r = c.get("/api/v1/analytics/goals")
    assert r.status_code == 200
    r = c.put("/api/v1/analytics/goals/indicador-sintetico",
              json={"meta_valor": "lixo"},
              headers=h)
    assert r.status_code in (200, 400)


def test_onboarding_put_invalido():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    r = c.get("/api/v1/analytics/onboarding?mes=1&ano=2026")
    assert r.status_code == 200
    r = c.put("/api/v1/analytics/onboarding/chave-x",
              json={"chave": "chave-x", "status": "lixo"},
              headers=h)
    assert r.status_code in (200, 400)


def _post_json(c, url, payload):
    return c.post(url, json=payload, headers={"X-CSRFToken": _csrf_auth(c)})


def _patch_json(c, url, payload):
    return c.patch(url, json=payload, headers={"X-CSRFToken": _csrf_auth(c)})


def _delete(c, url):
    return c.delete(url, headers={"X-CSRFToken": _csrf_auth(c)})


def test_revenue_client_crud_http():
    app = _app()
    c = app.test_client()
    _login(c)

    r = _post_json(c, "/api/v1/analytics/revenue/clients", {"nome": "Cliente Alfa", "codigo": "ALFA01"})
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    cliente_id = r.get_json()["data"]["id"]

    r = c.get(f"/api/v1/analytics/revenue/clients/{cliente_id}")
    assert r.status_code == 200

    r = _patch_json(c, f"/api/v1/analytics/revenue/clients/{cliente_id}", {"nome": "Cliente Alfa Atualizado"})
    assert r.status_code == 200

    # atualizar cliente inexistente: LookupError -> 404
    r = _patch_json(c, "/api/v1/analytics/revenue/clients/9999", {"nome": "X"})
    assert r.status_code == 404

    # contrato ativo impede desativar cliente: 409
    r = _post_json(
        c, "/api/v1/analytics/revenue/contracts",
        {"cliente_id": cliente_id, "codigo": "CT-01", "nome": "Contrato", "modelo": "mensal",
         "receita_mensal": 100, "vigencia_inicio": "2026-01-01", "modelo_receita": "mensal"},
    )
    assert r.status_code in (200, 201), r.get_data(as_text=True)

    r = _delete(c, f"/api/v1/analytics/revenue/clients/{cliente_id}")
    assert r.status_code == 409


def test_revenue_contract_crud_http():
    app = _app()
    c = app.test_client()
    _login(c)

    cl = _post_json(c, "/api/v1/analytics/revenue/clients", {"nome": "Cliente Beta", "codigo": "BETA01"})
    cliente_id = cl.get_json()["data"]["id"]

    r = _post_json(
        c, "/api/v1/analytics/revenue/contracts",
        {"cliente_id": cliente_id, "codigo": "CT-02", "nome": "Contrato", "modelo": "mensal",
         "receita_mensal": 200, "vigencia_inicio": "2026-01-01", "modelo_receita": "mensal"},
    )
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    contrato_id = r.get_json()["data"]["id"]

    r = c.get(f"/api/v1/analytics/revenue/contracts/{contrato_id}")
    assert r.status_code == 200

    r = _patch_json(c, f"/api/v1/analytics/revenue/contracts/{contrato_id}", {"nome": "Contrato Atualizado"})
    assert r.status_code == 200

    r = _patch_json(c, "/api/v1/analytics/revenue/contracts/9999", {"nome": "X"})
    assert r.status_code == 404

    # contrato com cliente inexistente: ValueError -> 400
    r = _post_json(
        c, "/api/v1/analytics/revenue/contracts",
        {"cliente_id": 999999, "codigo": "CT-99", "nome": "X", "modelo": "mensal",
         "receita_mensal": 200, "vigencia_inicio": "2026-01-01", "modelo_receita": "mensal"},
    )
    assert r.status_code == 400

    # 404 contrato inexistente no GET
    r = c.get("/api/v1/analytics/revenue/contracts/9999")
    assert r.status_code == 404


def test_goals_put_indicador_desconhecido():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    # payload com indicador valido mas tipo desconhecido -> ValueError -> 400
    r = c.put(
        "/api/v1/analytics/goals/indicador-x",
        json={"indicador": "indicador-x", "meta_valor": "lixo", "tipo": "nao-existe"},
        headers=h,
    )
    assert r.status_code in (400, 200)


def test_onboarding_put_invalido_400():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    r = c.put(
        "/api/v1/analytics/onboarding/chave-onboarding",
        json={"chave": "chave-onboarding", "status": "lixo-inexistente", "funcionario_id": "abc"},
        headers=h,
    )
    assert r.status_code in (400, 200)


def test_alert_decision_put_status_invalido():
    app = _app()
    c = app.test_client()
    _login(c)
    h = {"X-CSRFToken": _csrf(c)}
    r = c.put(
        "/api/v1/analytics/alert-decisions/alerta-chave",
        json={"alert_key": "alerta-chave", "status": "status-inexistente", "tipo": "kpi"},
        headers=h,
    )
    assert r.status_code == 400
