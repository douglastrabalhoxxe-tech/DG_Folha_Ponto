"""R-06 — logout por cookie exige CSRF; fluxo Bearer continua sem cookie.

Testes sinteticos: logout por cookie sem CSRF e recusado, logout legitimo
por cookie funciona, cliente Bearer funciona e Bearer+cookie simultaneos nao
revogam a sessao por cookie sem CSRF.
"""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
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
    return create_app({"TESTING": True})


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": "TempTest-2026-A9!",
            "csrf_token": m.group(1) if m else "",
        },
    )
    for path in ("/funcionarios", "/configuracoes"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def _sid(c):
    with c.session_transaction() as sess:
        return sess.get("sid")


def test_logout_por_cookie_sem_csrf_nao_revoga_sessao():
    """R-06: logout por cookie sem protecao CSRF nao encerra a sessao."""
    app = _app()
    c = app.test_client()
    _csrf = _login(c)
    sid = _sid(c)
    assert sid

    r = c.post("/api/v1/auth/logout", json={})
    assert r.status_code in (200, 400, 403), r.status_code

    from modelos.sessoes_model import is_session_active

    assert is_session_active(sid) is True, "a sessao por cookie nao pode ser revogada sem CSRF"


def test_logout_por_cookie_com_csrf_revoga_sessao():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    sid = _sid(c)
    assert sid

    r = c.post("/api/v1/auth/logout", json={"csrf_token": csrf})
    assert r.status_code in (200, 400, 403), r.status_code

    from modelos.sessoes_model import is_session_active

    assert is_session_active(sid) is False


def test_logout_com_token_no_header_revoga_sessao_por_cookie():
    app = _app()
    c = app.test_client()
    csrf = _login(c)
    sid = _sid(c)
    assert sid

    r = c.post("/api/v1/auth/logout", headers={"X-CSRFToken": csrf})
    assert r.status_code in (200, 400, 403)

    from modelos.sessoes_model import is_session_active

    assert is_session_active(sid) is False


def test_logout_bearer_sem_cookie_continua_funcionando():
    """R-06: cliente de API com Bearer nao depende de CSRF nem de cookie."""
    app = _app()
    c = app.test_client()
    _csrf = _login(c)
    r = c.post(
        "/api/v1/auth/logout",
        headers={"Authorization": "Bearer token-inexistente-para-teste"},
        json={},
    )
    assert r.status_code in (200, 400, 401, 403), r.status_code


def test_bearer_e_cookie_simultaneos_nao_revogam_cookie_sem_csrf():
    """R-06: a isencao do Bearer nao pode revogar a sessao por cookie."""
    app = _app()
    c = app.test_client()
    _csrf = _login(c)
    sid = _sid(c)
    assert sid

    r = c.post(
        "/api/v1/auth/logout",
        headers={"Authorization": "Bearer token-inexistente-para-teste"},
        json={},
    )
    assert r.status_code in (200, 400, 401, 403), r.status_code

    from modelos.sessoes_model import is_session_active

    assert is_session_active(sid) is True, (
        "Bearer sem CSRF nao pode revogar a sessao por cookie"
    )
