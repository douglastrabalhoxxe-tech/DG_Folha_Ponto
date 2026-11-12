import os
import sys
import re
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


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


def test_todas_rotas_html_sem_500():
    app = _app()
    c = app.test_client()
    _login(c)
    rotas = sorted(
        {
            str(r.rule)
            for r in app.url_map.iter_rules()
            if "GET" in r.methods
            and not str(r.rule).startswith("/api/")
            and not str(r.rule).startswith("/static/")
            and "<" not in str(r.rule)
            and not str(r.rule).startswith("/__test__")
        }
    )
    falhas = []
    for rule in rotas:
        try:
            r = c.get(rule, follow_redirects=False)
            if r.status_code == 500:
                falhas.append(rule)
        except Exception as e:
            falhas.append(f"{rule}: {type(e).__name__}")
    assert not falhas, f"Rotas HTML com 500: {falhas}"


def test_rotas_html_com_parametros_sem_500():
    app = _app()
    c = app.test_client()
    _login(c)
    rotas = sorted(
        {
            str(r.rule)
            for r in app.url_map.iter_rules()
            if "GET" in r.methods
            and not str(r.rule).startswith("/api/")
            and not str(r.rule).startswith("/static/")
            and "<" in str(r.rule)
            and not str(r.rule).startswith("/__test__")
        }
    )
    falhas = []
    for rule in rotas:
        path = re.sub(r"<[^>]+>", "1", rule)
        try:
            r = c.get(path, follow_redirects=False)
            if r.status_code == 500:
                falhas.append(path)
        except Exception as e:
            falhas.append(f"{path}: {type(e).__name__}")
    assert not falhas, f"Rotas HTML (params) com 500: {falhas}"


def test_mutacoes_rotas_html_sem_500():
    app = _app()
    c = app.test_client()
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    csrf = m.group(1) if m else ""
    _login(c)
    falhas = []
    for metodo in ("POST", "PUT", "DELETE"):
        rotas = sorted(
            {
                str(r.rule)
                for r in app.url_map.iter_rules()
                if metodo in r.methods
                and not str(r.rule).startswith("/api/")
                and not str(r.rule).startswith("/static/")
                and "<" not in str(r.rule)
                and not str(r.rule).startswith("/__test__")
            }
        )
        for rule in rotas:
            try:
                r = c.open(
                    rule,
                    method=metodo,
                    data={"csrf_token": csrf, "mes": 1, "ano": 2026},
                    headers={"X-CSRFToken": csrf},
                    follow_redirects=False,
                )
                if r.status_code == 500:
                    falhas.append(f"{metodo} {rule}")
            except Exception as e:
                falhas.append(f"{metodo} {rule}: {type(e).__name__}")
    assert not falhas, f"Mutacoes HTML com 500: {falhas}"
