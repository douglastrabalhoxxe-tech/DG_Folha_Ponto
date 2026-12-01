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
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Ana", "11111111111", "", "", "Analista", 50, "2026-01-01", "Ativo")
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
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
    # /api/ponto e /api/ponto/registros sao legadas aposentadas (404);
    # /api/v1/ponto/registros tambem NAO existe nesse caminho (404).
    for path in ("/api/ponto", "/api/ponto/registros", "/api/v1/ponto/registros"):
        r = c.get(path)
        assert r.status_code == 404, f"{path}: esperado 404, obtido {r.status_code}"


def test_api_analytics_dashboard():
    app = _app()
    c = app.test_client()
    _login(c)
    # /api/analytics/dashboard e /api/dashboard sao legadas aposentadas (404);
    # /api/v1/analytics/dashboard tambem NAO existe nesse caminho (404).
    for path in ("/api/analytics/dashboard", "/api/v1/analytics/dashboard", "/api/dashboard"):
        r = c.get(path)
        assert r.status_code == 404, f"{path}: esperado 404, obtido {r.status_code}"


def test_api_relatorios():
    app = _app()
    c = app.test_client()
    _login(c)
    # /api/relatorios e /api/v1/relatorios sao legadas aposentadas (404);
    # /relatorios (HTML) renderiza 200.
    for path in ("/api/relatorios", "/api/v1/relatorios"):
        r = c.get(path)
        assert r.status_code == 404, f"{path}: esperado 404 (aposentada), obtido {r.status_code}"
    r = c.get("/relatorios")
    assert r.status_code == 200, f"/relatorios (HTML): esperado 200, obtido {r.status_code}"


def test_api_config():
    app = _app()
    c = app.test_client()
    _login(c)
    # /api/config e /api/v1/config sao legadas aposentadas (404 intencional).
    for path in ("/api/config", "/api/v1/config"):
        r = c.get(path)
        assert r.status_code == 404, f"{path}: esperado 404 (aposentada), obtido {r.status_code}"


def test_api_v1_cadastros():
    app = _app()
    c = app.test_client()
    _login(c)
    # /api/v1/cadastros e /cadastros/perfis NAO existem nesse caminho (404).
    for path in ("/api/v1/cadastros", "/api/v1/cadastros/perfis"):
        r = c.get(path)
        assert r.status_code == 404, f"{path}: esperado 404 (rota inexistente), obtido {r.status_code}"


def test_api_v1_relatorios():
    app = _app()
    c = app.test_client()
    _login(c)
    # /api/v1/relatorios e /relatorios/espelho NAO existem nesse caminho (404).
    for path in ("/api/v1/relatorios", "/api/v1/relatorios/espelho"):
        r = c.get(path)
        assert r.status_code == 404, f"{path}: esperado 404 (rota inexistente), obtido {r.status_code}"


def test_api_dashboard_rotas():
    app = _app()
    c = app.test_client()
    _login(c)
    # /api/v1/dashboard existe e responde 200; /dashboard (HTML) tambem 200.
    for path in ("/api/v1/dashboard", "/dashboard"):
        r = c.get(path)
        assert r.status_code == 200, f"{path}: esperado 200, obtido {r.status_code}"


def test_api_logs_e_auditoria():
    app = _app()
    c = app.test_client()
    _login(c)
    # /api/logs e /api/auditoria sao legadas aposentadas (404); /logs (HTML) 200.
    for path in ("/api/logs", "/api/auditoria"):
        r = c.get(path)
        assert r.status_code == 404, f"{path}: esperado 404 (aposentada), obtido {r.status_code}"
    r = c.get("/logs")
    assert r.status_code == 200, f"/logs (HTML): esperado 200, obtido {r.status_code}"


def test_api_vales():
    app = _app()
    c = app.test_client()
    _login(c)
    # /api/vales e' legada aposentada (404); /vales (HTML) renderiza 200.
    for path in ("/api/vales",):
        r = c.get(path)
        assert r.status_code == 404, f"{path}: esperado 404 (aposentada), obtido {r.status_code}"
    r = c.get("/vales")
    assert r.status_code == 200, f"/vales (HTML): esperado 200, obtido {r.status_code}"


def test_api_trabalho():
    app = _app()
    c = app.test_client()
    _login(c)
    # /api/trabalho e /api/feriados sao legadas aposentadas (404 intencional).
    for path in ("/api/trabalho", "/api/feriados"):
        r = c.get(path)
        assert r.status_code == 404, f"{path}: esperado 404 (aposentada), obtido {r.status_code}"
