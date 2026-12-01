"""Cobertura das rotas do Analytics (GETs, exportacoes e mutacoes)."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1) if m else ""},
    )
    for path in ("/funcionarios", "/configuracoes"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def test_todas_apis_analytics_get_sem_500():
    app = _app()
    c = app.test_client()
    _login(c)
    rotas = sorted(
        {
            str(r.rule)
            for r in app.url_map.iter_rules()
            if "GET" in r.methods
            and str(r.rule).startswith("/api/")
            and ("analytics" in str(r.rule) or "alerts" in str(r.rule))
            and "<" not in str(r.rule)
        }
    )
    falhas = []
    for rule in rotas:
        r = c.get(f"{rule}?mes=1&ano=2026", follow_redirects=False)
        if r.status_code == 500:
            falhas.append(rule)
    assert not falhas, f"Analytics GET com 500: {falhas}"


def test_exportacoes_analytics():
    app = _app()
    c = app.test_client()
    _login(c)
    # Exports legados /api/analytics/export/* estao aposentados (404).
    for p in (
        "/api/analytics/export/csv",
        "/api/analytics/export/inteligencia.csv",
        "/api/analytics/export/inteligencia.xls",
    ):
        r = c.get(f"{p}?mes=1&ano=2026")
        assert r.status_code == 404, f"{p}: esperado 404 (aposentada), obtido {r.status_code}"


def test_mutacoes_analytics():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}
    # /api/analytics/recalcular e /api/analytics/alertas/<id>/resolver sao
    # legadas aposentadas (404 intencional).
    r = c.post("/api/analytics/recalcular", json={}, headers=h)
    assert r.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {r.status_code}"
    )
    ra = c.post("/api/analytics/alertas/1/resolver", json={"comentario": "ok"}, headers=h)
    assert ra.status_code == 404, (
        f"rota legada deveria estar aposentada (404), obteve {ra.status_code}"
    )
    # PATCH /api/v1/analytics/alerts/1: o alerta NAO existe no seed (404).
    rp = c.patch("/api/v1/analytics/alerts/1", json={"status": "visto"}, headers=h)
    assert rp.status_code == 404, (
        f"PATCH alerts inexistente: esperado 404, obtido {rp.status_code}"
    )
    # revenue/clients e revenue/contracts: criados com sucesso (201).
    rc = c.post("/api/v1/analytics/revenue/clients", json={"nome": "Cliente"}, headers=h)
    assert rc.status_code == 201, (
        f"POST clients: esperado 201 (cliente criado), obtido {rc.status_code}"
    )
    # revenue/contracts: payload incompleto para a validacao de contratos (400).
    rct = c.post(
        "/api/v1/analytics/revenue/contracts",
        json={"cliente_id": 1, "descricao": "Contrato", "valor_mensal": 100},
        headers=h,
    )
    assert rct.status_code == 400, (
        f"POST contracts com payload incompleto: esperado 400, obtido {rct.status_code}"
    )


def test_escalas_formais_analytics():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}
    # /api/v1/analytics/schedules NAO existe (404); o caminho real e' /escalas.
    r = c.post(
        "/api/v1/analytics/schedules",
        json={"funcionario_id": 1, "nome": "Escala", "hora_entrada": "08:00", "hora_saida": "17:00"},
        headers=h,
    )
    assert r.status_code == 404, (
        f"rota inexistente: esperado 404, obtido {r.status_code}"
    )
    rg = c.get("/api/v1/analytics/schedules", headers=h)
    assert rg.status_code == 404, (
        f"rota inexistente: esperado 404, obtido {rg.status_code}"
    )
