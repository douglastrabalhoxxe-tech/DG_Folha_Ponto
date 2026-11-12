import os
import sys
import re
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from nucleo.database import set_db_path_for_testing, init_db
    from modelos.funcionarios_model import add_funcionario
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Ana", "11111111111", "", "", "Analista", 50, "2026-01-01", "Ativo")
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


def test_api_funcionarios_listagem():
    app = _app()
    c = app.test_client()
    _login(c)
    r = c.get("/api/funcionarios")
    assert r.status_code in (200, 404)
    if r.status_code == 200 and r.is_json:
        assert r.get_json() is not None


def test_api_ponto_registros():
    app = _app()
    c = app.test_client()
    _login(c)
    for path in ("/api/ponto", "/api/ponto/registros", "/api/v1/ponto/registros"):
        r = c.get(path)
        assert r.status_code != 500, path


def test_api_analytics_dashboard():
    app = _app()
    c = app.test_client()
    _login(c)
    for path in ("/api/analytics/dashboard", "/api/v1/analytics/dashboard", "/api/dashboard"):
        r = c.get(path)
        assert r.status_code != 500, path


def test_api_relatorios():
    app = _app()
    c = app.test_client()
    _login(c)
    for path in ("/api/relatorios", "/api/v1/relatorios", "/relatorios"):
        r = c.get(path)
        assert r.status_code != 500, path


def test_api_config():
    app = _app()
    c = app.test_client()
    _login(c)
    for path in ("/api/config", "/api/v1/config"):
        r = c.get(path)
        assert r.status_code != 500, path


def test_api_v1_cadastros():
    app = _app()
    c = app.test_client()
    _login(c)
    for path in ("/api/v1/cadastros", "/api/v1/cadastros/perfis"):
        r = c.get(path)
        assert r.status_code != 500, path


def test_api_v1_relatorios():
    app = _app()
    c = app.test_client()
    _login(c)
    for path in ("/api/v1/relatorios", "/api/v1/relatorios/espelho"):
        r = c.get(path)
        assert r.status_code != 500, path


def test_api_dashboard_rotas():
    app = _app()
    c = app.test_client()
    _login(c)
    for path in ("/api/v1/dashboard", "/dashboard"):
        r = c.get(path)
        assert r.status_code != 500, path


def test_api_logs_e_auditoria():
    app = _app()
    c = app.test_client()
    _login(c)
    for path in ("/api/logs", "/api/auditoria", "/logs"):
        r = c.get(path)
        assert r.status_code != 500, path


def test_api_vales():
    app = _app()
    c = app.test_client()
    _login(c)
    for path in ("/api/vales", "/vales"):
        r = c.get(path)
        assert r.status_code != 500, path


def test_api_trabalho():
    app = _app()
    c = app.test_client()
    _login(c)
    for path in ("/api/trabalho", "/api/feriados"):
        r = c.get(path)
        assert r.status_code != 500, path
