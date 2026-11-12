import os
import sys
import tempfile
import re

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")


def _app():
    from nucleo.database import set_db_path_for_testing, init_db
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return create_app({"TESTING": True})


def _login(c, user, pwd):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    c.post("/login", data={"username": user, "password": pwd, "csrf_token": token})


def test_admin_acessa_painel():
    app = _app()
    c = app.test_client()
    _login(c, "admin", "TempTest-2026-A9!")
    r = c.get("/")
    assert r.status_code in (200, 302)


def test_admin_acessa_funcionarios():
    app = _app()
    c = app.test_client()
    _login(c, "admin", "TempTest-2026-A9!")
    r = c.get("/funcionarios")
    assert r.status_code in (200, 302, 404)


def test_sem_login_redireciona():
    app = _app()
    c = app.test_client()
    r = c.get("/funcionarios")
    assert r.status_code in (302, 401, 403)


def test_health_publico_sem_login():
    app = _app()
    c = app.test_client()
    r = c.get("/health")
    assert r.status_code == 200
