import os
import re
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


def _login(c):
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token})


def test_todas_rotas_get_sem_500():
    app = _app()
    c = app.test_client()
    _login(c)
    rotas = sorted({str(r.rule) for r in app.url_map.iter_rules() if "GET" in r.methods})
    falhas = []
    for rule in rotas:
        if "<" in rule:
            continue
        if rule == "/__test__/raise-error":
            continue
        try:
            r = c.get(rule, follow_redirects=False)
            if r.status_code == 500:
                falhas.append(rule)
        except Exception as e:
            falhas.append(f"{rule}: {e}")
    assert not falhas, f"Rotas com 500: {falhas}"


def test_todas_rotas_post_sem_500():
    app = _app()
    c = app.test_client()
    _login(c)
    # obter csrf token
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    rotas = sorted({str(r.rule) for r in app.url_map.iter_rules() if "POST" in r.methods})
    falhas = []
    for rule in rotas:
        if "<" in rule:
            continue
        if rule == "/__test__/raise-error":
            continue
        try:
            r = c.post(rule, data={"csrf_token": token}, follow_redirects=False)
            if r.status_code == 500:
                falhas.append(rule)
        except Exception as e:
            falhas.append(f"{rule}: {e}")
    assert not falhas, f"Rotas POST com 500: {falhas}"
