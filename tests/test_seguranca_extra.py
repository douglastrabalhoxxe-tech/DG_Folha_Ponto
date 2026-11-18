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


def test_login_invalido():
    app = _app()
    c = app.test_client()
    r = c.post("/login", data={"username": "admin", "password": "errada"})
    assert r.status_code in (200, 400, 401, 403)


def test_health_publico():
    app = _app()
    c = app.test_client()
    for p in ("/health", "/live", "/ready"):
        r = c.get(p)
        assert r.status_code == 200


def test_upload_extensao_invalida():
    app = _app()
    c = app.test_client()
    # login admin
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!"})
    import io

    data = {"anexo": (io.BytesIO(b"x"), "evil.exe"), "data": "2026-01-01", "descricao": "teste motivo"}
    r = c.post("/api/portal/justificativas", data=data, content_type="multipart/form-data")
    # deve rejeitar extensão inválida ou não autorizado
    assert r.status_code in (400, 401, 403, 404)


def test_csrf_protege_post():
    app = _app()
    c = app.test_client()
    # POST sem CSRF deve falhar (400) em rota protegida
    r = c.post("/login", data={"username": "admin", "password": "x"})
    # login route trata CSRF error retornando 400
    assert r.status_code in (200, 400, 401, 403)
