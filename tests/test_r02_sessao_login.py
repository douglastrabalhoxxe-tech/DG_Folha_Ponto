"""R-02 — login so conclui quando a sessao persistida e criada.

Testes sinteticos: falha de criacao de sessao, autenticacao normal,
revogacao e cookie sem ``sid``.
"""

import os
import sys
import re
import tempfile
import unittest.mock as mock

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from nucleo.database import set_db_path_for_testing, init_db, get_conn
    from nucleo.security_integrity import sign_user
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def _csrf(c):
    for path in ("/login", "/funcionarios"):
        body = c.get(path).get_data(as_text=True)
        m = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m:
            return m.group(1)
    return ""


def test_falha_ao_criar_sessao_nao_gera_cookie_autenticado():
    """R-02: falha sintetica do repositorio de sessoes nao autentica."""
    app = _app()
    c = app.test_client()
    csrf = _csrf(c)

    with mock.patch(
        "modelos.sessoes_model.create_session",
        side_effect=RuntimeError("falha sintetica do repositorio de sessoes"),
    ):
        r = c.post(
            "/login",
            data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf},
        )
    assert r.status_code in (302, 400, 401, 403, 503), r.status_code

    with c.session_transaction() as sess:
        assert not sess.get("logged_in"), "cookie nao pode ficar autenticado"
        assert not sess.get("sid")


def test_login_normal_cria_sessao_persistida():
    app = _app()
    c = app.test_client()
    csrf = _csrf(c)
    r = c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf},
    )
    assert r.status_code in (200, 302), r.status_code
    with c.session_transaction() as sess:
        assert sess.get("logged_in") is True
        assert sess.get("sid"), "login valido deve registrar a sessao no servidor"


def test_sessao_registrada_e_bloqueada_apos_revogacao():
    app = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf},
    )
    with c.session_transaction() as sess:
        sid = sess.get("sid")
    assert sid

    from modelos.sessoes_model import revoke_session

    revoke_session(sid, reason="teste")

    r = c.get("/funcionarios", follow_redirects=False)
    assert r.status_code in (302, 401, 403), r.status_code


def test_cookie_sem_sid_e_recusado():
    """R-02: cookie autenticado sem sessao persistida nao e aceito."""
    app = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf},
    )
    # remove o sid, simulando cookie legado ou forjado
    with c.session_transaction() as sess:
        sess.pop("sid", None)
        sess["logged_in"] = True
        sess["username"] = "admin"

    r = c.get("/funcionarios", follow_redirects=False)
    assert r.status_code in (302, 401, 403), r.status_code

    with c.session_transaction() as sess:
        assert not sess.get("logged_in"), "sessao sem sid deve ser descartada"


def test_api_sem_sid_responde_401():
    app = _app()
    c = app.test_client()
    csrf = _csrf(c)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": csrf},
    )
    with c.session_transaction() as sess:
        sess.pop("sid", None)
        sess["logged_in"] = True

    r = c.get("/api/v1/funcionarios")
    assert r.status_code in (401, 403), r.status_code


def test_login_do_portal_falha_sem_sessao_persistida():
    """R-02: o login do Portal tambem falha de forma segura."""
    from nucleo.database import set_db_path_for_testing, init_db, get_conn
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.security_integrity import sign_user
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Portal R02", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    add_usuario("portal.r02", "SenhaForte1", "padrao", fid)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()

    app = create_app({"TESTING": True})
    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    csrf = m.group(1) if m else ""

    with mock.patch(
        "modelos.sessoes_model.create_session",
        side_effect=RuntimeError("falha sintetica do repositorio de sessoes"),
    ):
        r = c.post(
            "/app/funcionario/login",
            data={"username": "portal.r02", "password": "SenhaForte1", "csrf_token": csrf},
        )
    assert r.status_code in (200, 302, 400, 401, 403, 503), r.status_code
    with c.session_transaction() as sess:
        assert not sess.get("logged_in"), "Portal nao pode autenticar sem sessao persistida"
        assert not sess.get("sid")


def test_login_do_portal_cria_sessao_persistida():
    from nucleo.database import set_db_path_for_testing, init_db, get_conn
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.security_integrity import sign_user
    from app import create_app

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Portal R02b", "22233344455", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    add_usuario("portal.r02b", "SenhaForte1", "padrao", fid)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()

    app = create_app({"TESTING": True})
    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    csrf = m.group(1) if m else ""

    r = c.post(
        "/app/funcionario/login",
        data={"username": "portal.r02b", "password": "SenhaForte1", "csrf_token": csrf},
    )
    assert r.status_code in (200, 302), r.status_code
    with c.session_transaction() as sess:
        assert sess.get("sid"), "login do Portal deve registrar a sessao no servidor"
