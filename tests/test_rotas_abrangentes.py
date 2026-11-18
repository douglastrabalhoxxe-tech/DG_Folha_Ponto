import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")


def _app():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return create_app({"TESTING": True})


def test_no_500_on_public_gets():
    app = _app()
    c = app.test_client()
    # rotas publicas conhecidas
    paths = ["/", "/health", "/live", "/ready", "/login"]
    for p in paths:
        r = c.get(p)
        assert r.status_code != 500, f"500 em {p}"


def test_no_500_on_authenticated_admin_routes():
    app = _app()
    c = app.test_client()
    page = c.get("/login")
    import re

    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token})
    # rotas tipicas do painel
    paths = ["/", "/funcionarios", "/relatorios", "/dashboard"]
    for p in paths:
        r = c.get(p)
        assert r.status_code != 500, f"500 em {p} (auth)"


def test_static_css_js():
    app = _app()
    c = app.test_client()
    for f in ("style.css",):
        r = c.get(f"/static/{f}")
        assert r.status_code in (200, 304, 404)
