"""Contratos da unidade 7 (§4.10–12): CSP, Trusted Types, COOP/CORP, HSTS."""

from __future__ import annotations

from flask import Flask, Response

from nucleo.security_headers import apply_security_headers, csp_nonce


def _app():
    app = Flask(__name__)
    app.secret_key = "sintetico"
    return app


def _header(path="/login", *, https=False):
    app = _app()
    with app.test_request_context(path, base_url="https://localhost" if https else "http://localhost"):
        response = Response("<html><head><style>a{}</style></head><body>ok</body></html>", mimetype="text/html")
        apply_security_headers(response)
        return response


def test_csp_sem_style_unsafe_inline_e_com_nonce():
    response = _header()
    csp = response.headers["Content-Security-Policy"]
    assert "style-src 'unsafe-inline'" not in csp
    assert "style-src 'self' 'nonce-" in csp
    assert "script-src 'self'" in csp
    assert "style-src-attr" in csp


def test_csp_nao_exige_trusted_types_e_maps_no_frame_src():
    """Trusted Types NAO deve ser exigido: a diretiva quebrava a UI real.

    Em 2026-11-30, com "require-trusted-types-for 'script'; trusted-types
    'default'" (herdado da main no merge), o Chromium reportou a politica como
    invalida e bloqueou todos os `innerHTML` da aplicacao — Configuracoes,
    Auditoria e Logs ficaram sem nenhuma linha renderizada. A aplicacao usa
    innerHTML extensivamente e nao existe uma policy de Trusted Types
    implementada no frontend. O CSP continua estrito por nonce por requisicao.
    """
    response = _header()
    csp = response.headers["Content-Security-Policy"]
    assert "require-trusted-types-for" not in csp
    assert "trusted-types" not in csp
    # S-04: só o caminho do embed, nunca o host inteiro do google.com.
    assert "https://maps.google.com/maps" in csp
    assert "https://www.google.com/maps" in csp
    assert "frame-ancestors 'self'" in csp
    # As protecoes principais permanecem ativas.
    assert "default-src 'self'" in csp
    assert "script-src 'self' 'nonce-" in csp


def test_coop_corp_e_frame_options():
    response = _header()
    assert response.headers["Cross-Origin-Opener-Policy"] == "same-origin"
    assert response.headers["Cross-Origin-Resource-Policy"] == "same-origin"
    assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_nonce_por_requisicao():
    app = _app()
    with app.test_request_context("/login"):
        primeiro = csp_nonce()
        segundo = csp_nonce()
    assert primeiro and primeiro == segundo
    with app.test_request_context("/login"):
        terceiro = csp_nonce()
    assert terceiro != primeiro


def test_clear_site_data_apenas_no_logout():
    logout = _header("/logout")
    assert "Clear-Site-Data" in logout.headers
    login = _header("/login")
    assert "Clear-Site-Data" not in login.headers


def test_hsts_so_com_https_e_flag(monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_FORCE_HSTS", "1")
    app = _app()
    with app.test_request_context("/login", base_url="https://localhost"):
        response = Response("ok", mimetype="text/html")
        apply_security_headers(response)
    assert "max-age=31536000" in response.headers["Strict-Transport-Security"]
    monkeypatch.delenv("FOLHA_PONTO_FORCE_HSTS")
    response = _header()
    assert "Strict-Transport-Security" not in response.headers
