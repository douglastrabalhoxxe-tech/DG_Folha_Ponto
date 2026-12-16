"""R-03 — cabecalhos de proxy so sao consumidos com origem validada.

Testes sinteticos: proxy confiavel e nao confiavel, cabecalhos isolados,
HTTPS publico e excecao LAN legitima.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app(**extra):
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
    config = {"TESTING": True}
    config.update(extra)
    return create_app(config)


def test_cf_visitor_isolado_nao_e_confiavel(monkeypatch):
    """R-03: CF-Visitor sozinho nao torna a requisicao HTTPS."""
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "1")
    app = _app(
        TRUSTED_PROXY_IPS=[],
        LOCAL_NETWORK_HOSTS=set(),
        FORCE_HTTPS=False,
    )
    with app.test_request_context(
        "/",
        base_url="http://localhost/",
        headers={"CF-Visitor": '{"scheme":"https"}'},
        environ_base={"REMOTE_ADDR": "203.0.113.9"},
    ):
        from nucleo.security_headers import request_is_secure

        assert request_is_secure() is False, (
            "CF-Visitor sem origem validada nao pode indicar HTTPS"
        )


def test_cf_visitor_com_origem_validada_e_confiavel(monkeypatch):
    """R-03: com a origem do proxy validada, CF-Visitor e aceito."""
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "1")
    app = _app(TRUSTED_PROXY_IPS=[], FORCE_HTTPS=False)
    with app.test_request_context(
        "/",
        base_url="http://localhost/",
        headers={"CF-Visitor": '{"scheme":"https"}'},
    ):
        from flask import g

        from nucleo.security_headers import request_is_secure

        g.proxy_origin_trusted = True
        assert request_is_secure() is True


def test_cf_visitor_dispara_verificacao_de_origem(monkeypatch):
    """R-03: CF-Visitor isolado aciona a verificacao de proxy."""

    class _Req:
        def __init__(self, headers):
            self.headers = headers

    import app as app_module

    monkeypatch.setattr(
        app_module, "request", _Req({"CF-Visitor": '{"scheme":"https"}'})
    )
    assert app_module._request_has_forwarded_headers() is True
    monkeypatch.setattr(app_module, "request", _Req({"X-Forwarded-Proto": "https"}))
    assert app_module._request_has_forwarded_headers() is True
    monkeypatch.setattr(app_module, "request", _Req({"User-Agent": "x"}))
    assert app_module._request_has_forwarded_headers() is False


def test_requisicao_com_proxy_nao_confiavel_e_recusada(monkeypatch):
    """R-03: origem nao confiavel com CF-Visitor e recusada pelo servidor."""
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "1")
    app = _app(
        TESTING=False,
        TRUSTED_PROXY_IPS=["10.0.0.1"],
        FORCE_HTTPS=False,
        LOCAL_NETWORK_HOSTS=set(),
    )
    c = app.test_client()
    r = c.get(
        "/health",
        headers={"CF-Visitor": '{"scheme":"https"}'},
        environ_base={"REMOTE_ADDR": "203.0.113.9"},
    )
    # A requisicao nao pode ser tratada como vinda de proxy confiavel.
    assert r.status_code == 400, r.status_code
    assert b"Proxy nao confiavel" in r.data


def test_https_direto_continua_seguro(monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "1")
    app = _app(FORCE_HTTPS=False)
    with app.test_request_context("/", base_url="https://localhost/"):
        from nucleo.security_headers import request_is_secure

        assert request_is_secure() is True


def test_sem_trust_proxy_cf_visitor_e_ignorado(monkeypatch):
    monkeypatch.delenv("FOLHA_PONTO_TRUST_PROXY", raising=False)
    app = _app(FORCE_HTTPS=False)
    with app.test_request_context(
        "/",
        base_url="http://localhost/",
        headers={"CF-Visitor": '{"scheme":"https"}'},
    ):
        from nucleo.security_headers import request_is_secure

        assert request_is_secure() is False
