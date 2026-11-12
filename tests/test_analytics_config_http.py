import os
import sys
import re
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _app():
    from nucleo.database import set_db_path_for_testing, init_db
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    return create_app({"TESTING": True})


def _login(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token})
    return token


def _csrf(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    return m.group(1) if m else ""


def test_analytics_html_e_api():
    app = _app()
    c = app.test_client()
    _login(c)
    paths = [
        "/analytics/principal", "/analytics/rh", "/analytics/financeiro",
        "/analytics/operacional", "/analytics/executivo", "/analytics/gestao",
        "/analytics/impactos", "/analytics/gestao-avancada", "/analytics/resumo-sistema",
        "/analytics/onboarding", "/analytics/estrategico",
    ]
    for p in paths:
        r = c.get(p)
        assert r.status_code != 500, p


def test_configuracao_empresa():
    app = _app()
    c = app.test_client()
    token = _login(c)
    csrf = _csrf(c)
    r = c.get("/api/v1/configuracao/empresa")
    assert r.status_code in (200, 403, 404, 428)
    ru = c.put(
        "/api/v1/configuracao/empresa",
        json={"nome": "Empresa Teste", "cnpj": "", "telefone": "", "email": ""},
        headers={"X-CSRFToken": csrf},
    )
    assert ru.status_code != 500


def test_configuracao_feriados():
    app = _app()
    c = app.test_client()
    token = _login(c)
    csrf = _csrf(c)
    r = c.get("/api/v1/configuracao/feriados/2026")
    assert r.status_code != 500
    rp = c.post(
        "/api/v1/configuracao/feriados",
        json={"data": "2026-12-25", "descricao": "Natal"},
        headers={"X-CSRFToken": csrf},
    )
    assert rp.status_code != 500
    rd = c.delete("/api/v1/configuracao/feriados/2026-12-25", headers={"X-CSRFToken": csrf})
    assert rd.status_code != 500


def test_configuracao_geral_e_jornada():
    app = _app()
    c = app.test_client()
    token = _login(c)
    csrf = _csrf(c)
    r = c.get("/api/v1/configuracao")
    assert r.status_code != 500
    rj = c.get("/api/v1/configuracao/jornada")
    assert rj.status_code != 500


def test_configuracao_backups():
    app = _app()
    c = app.test_client()
    token = _login(c)
    csrf = _csrf(c)
    r = c.get("/api/v1/configuracao/backups")
    assert r.status_code != 500
    rb = c.post("/api/v1/configuracao/backups", json={}, headers={"X-CSRFToken": csrf})
    assert rb.status_code != 500


def test_configuracao_atalhos():
    app = _app()
    c = app.test_client()
    token = _login(c)
    csrf = _csrf(c)
    r = c.post(
        "/api/v1/configuracao/atalhos",
        json={"atalhos": []},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code != 500


def test_analytics_alertas():
    app = _app()
    c = app.test_client()
    token = _login(c)
    csrf = _csrf(c)
    r = c.get("/api/v1/analytics/alerts")
    assert r.status_code != 500
    rp = c.post(
        "/api/v1/analytics/alerts/1/resolver",
        json={"comentario": "ok"},
        headers={"X-CSRFToken": csrf},
    )
    assert rp.status_code != 500
