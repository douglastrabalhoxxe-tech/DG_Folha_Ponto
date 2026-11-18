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
    return token


def _fill(rule):
    # substituir <...> por valor padrão
    return re.sub(r"<[^>]+>", "1", rule)


def test_rotas_com_parametros_get():
    app = _app()
    c = app.test_client()
    _login(c)
    rotas = sorted({str(r.rule) for r in app.url_map.iter_rules() if "GET" in r.methods and "<" in str(r.rule)})
    falhas = []
    for rule in rotas:
        path = _fill(rule)
        try:
            r = c.get(path, follow_redirects=False)
            if r.status_code == 500:
                falhas.append(path)
        except Exception as e:
            falhas.append(f"{path}: {e}")
    assert not falhas, f"GET 500: {falhas}"


def test_rotas_com_parametros_post():
    app = _app()
    c = app.test_client()
    token = _login(c)
    rotas = sorted({str(r.rule) for r in app.url_map.iter_rules() if "POST" in r.methods and "<" in str(r.rule)})
    falhas = []
    for rule in rotas:
        path = _fill(rule)
        try:
            r = c.post(path, data={"csrf_token": token}, follow_redirects=False)
            if r.status_code == 500:
                falhas.append(path)
        except Exception as e:
            falhas.append(f"{path}: {e}")
    assert not falhas, f"POST 500: {falhas}"
