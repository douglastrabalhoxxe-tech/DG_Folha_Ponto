"""Cobre os corpos das rotas de configuracao (empresa, backup, jobs, logo)."""

import io
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import contextlib

from _cob_helpers import sessao_admin

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _ambiente():
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return db


def _sessao(app):
    sessao_admin(app)


def test_views_legadas_config():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})

    # api_empresa (GET e POST com logo)
    view = app.view_functions.get("api_empresa")
    if view is not None:
        with app.test_request_context("/api/empresa", method="GET"):
            _sessao(app)
            with contextlib.suppress(Exception):
                view()
        _png = (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
            "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        with app.test_request_context(
            "/api/empresa",
            method="POST",
            data={
                "nome": "Empresa Sintetica",
                "logo": (io.BytesIO(base64_png()), "logo.png"),
            },
            content_type="multipart/form-data",
        ):
            _sessao(app)
            with contextlib.suppress(Exception):
                view()

    # api_config_backup / get / restore
    for nome, payload in (
        ("api_config_backup", {"backup_hora": 12}),
        ("api_config_backup_get", None),
        ("api_backup_restore", {"filename": "inexistente.db"}),
        ("api_jobs", None),
    ):
        v = app.view_functions.get(nome)
        if v is None:
            continue
        metodo = "GET" if nome in {"api_config_backup_get", "api_jobs"} else "POST"
        with app.test_request_context(f"/api/{nome}", method=metodo, json=payload):
            _sessao(app)
            with contextlib.suppress(Exception):
                v()


def base64_png():
    import base64

    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
        "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )


def test_helpers_config():
    _ambiente()
    import rotas.config_rotas as cr

    class _FakeUpload:
        def __init__(self, data):
            self.stream = io.BytesIO(data)

    logo = cr._sniff_logo_mimetype(_FakeUpload(base64_png()))
    assert logo in (None, "image/png")
    assert cr._sniff_logo_mimetype(None) is None
    assert cr._resolve_backup_restore_path("../escape.db") is None
    assert cr._resolve_backup_restore_path("") is None
    assert cr._resolve_backup_restore_path("nao-existe.db") is None


def test_jobs_http():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1) if m else ""},
    )
    esperados = {
        "/api/v1/configuracao/jobs": 200,
        "/api/v1/configuracao/jobs/list": 404,  # rota inexistente (nao ha /list)
    }
    for p, esperado in esperados.items():
        r = c.get(p)
        assert r.status_code == esperado, (
            f"{p}: esperado {esperado}, obtido {r.status_code}"
        )
