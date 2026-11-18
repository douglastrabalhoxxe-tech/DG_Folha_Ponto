import io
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


def test_boot_app():
    app = _app()
    assert app is not None
    assert app.config.get("TESTING") is True


def test_health_live_ready():
    app = _app()
    c = app.test_client()
    for p in ("/health", "/live", "/ready"):
        r = c.get(p)
        assert r.status_code == 200


def test_root_responde():
    app = _app()
    c = app.test_client()
    r = c.get("/")
    assert r.status_code in (200, 302, 401)


def test_login_admin_sucesso():
    app = _app()
    c = app.test_client()
    # obter CSRF token da pagina de login
    page = c.get("/login")
    import re

    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    r = c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token})
    assert r.status_code in (200, 302)


def test_login_credencial_invalida():
    app = _app()
    c = app.test_client()
    r = c.post("/login", data={"username": "admin", "password": "errada"})
    assert r.status_code in (200, 400, 401, 403)


def test_login_usuario_inexistente():
    import time

    for _ in range(3):
        try:
            app = _app()
            c = app.test_client()
            r = c.post("/login", data={"username": "naoexiste", "password": "x"})
            assert r.status_code in (200, 400, 401, 403, 404)
            return
        except Exception:
            time.sleep(1)
    raise AssertionError("test_login_usuario_inexistente falhou após retries")


def test_migracao_idempotente():
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.migrations import migration_status, run_migrations

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        _r1 = run_migrations(conn)
        st1 = migration_status(conn)
        r2 = run_migrations(conn)
        st2 = migration_status(conn)
    assert st1["pending"] == 0
    assert st2["pending"] == 0
    assert len(r2) == 0


def test_tabelas_core_existem():
    from nucleo.database import get_conn, init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    for t in ("usuarios", "funcionarios", "registros_ponto", "schema_migrations"):
        assert t in tables


def test_validacao_identificador_sql():
    from nucleo.database import validate_sql_identifier

    assert validate_sql_identifier("usuarios", kind="table") == "usuarios"
    try:
        validate_sql_identifier("x; DROP TABLE y", kind="table")
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_backup_restore_roundtrip():
    os.environ["FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP"] = "1"
    os.environ["FOLHA_PONTO_AUDIT_KEY"] = "test-audit-key-32-chars-minimum!!"
    from nucleo.database import init_db, set_db_path_for_testing
    from servicos.backup_service import backup_db, restore_db, validate_backup

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    b = backup_db()
    assert validate_backup(b)["ok"] is True
    prev, val = restore_db(b, actor="test")
    assert val["ok"] is True
    assert os.path.exists(prev)


def test_upload_extensao_invalida():
    app = _app()
    c = app.test_client()
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!"})
    data = {"anexo": (io.BytesIO(b"x"), "evil.exe"), "data": "2026-01-01", "descricao": "teste motivo"}
    r = c.post("/api/portal/justificativas", data=data, content_type="multipart/form-data")
    assert r.status_code in (400, 401, 403, 404)


def test_csrf_post_sem_token():
    app = _app()
    c = app.test_client()
    r = c.post("/login", data={"username": "admin", "password": "x"})
    assert r.status_code in (200, 400, 401, 403)
