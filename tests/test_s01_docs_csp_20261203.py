"""S-01 (2026-12-03): documentação Swagger não é pública e CSP sem 'unsafe-inline'.

Fatos verificados nesta data (url_map real):

- `/api/docs` (endpoint ``flasgger.apidocs``) é a UI do Swagger;
- `/apispec.json` (``flasgger.apispec``) é a especificação;
- `/apidocs/index.html` é um redirect do Flasgger para ``/api/docs``;
- `/apidocs` **não** é rota registrada (404), embora o prefixo seja protegido;
- `/flasgger_static/<path>` serve os assets da UI.

Guards de ``before_request`` (``app.py``):
- ``sync_db_session`` usa ``_is_documentation_path`` e exige ``role == admin``
  (anônimo: 401 em API/spec, redirect em HTML);
- ``_proteger_documentacao`` exige ``has_current_permission("system.docs")``
  para ``/apidocs``, ``/api/docs`` e ``/apispec`` (senão 403).

A UI real usa os templates customizados ``templates/flasgger/head.html`` e
``templates/flasgger/swagger.html`` com ``{{ csp_nonce() }}``; por isso a
exceção de ``'unsafe-inline'`` para ``/apidocs`` foi removida.
"""

from __future__ import annotations

import re

from flask import Flask, Response

from nucleo.security_headers import apply_security_headers

PATHS_CSP = (
    "/login",
    "/",
    "/dashboard",
    "/tablet/ponto",
    "/apidocs",
    "/apidocs/index.html",
    "/api/docs",
    "/apispec.json",
    "/flasgger_static/swagger-ui.css",
)


def _csp(path: str) -> str:
    app = Flask(__name__)
    app.secret_key = "sintetico"
    with app.test_request_context(path, base_url="http://localhost"):
        response = Response("<html><body>ok</body></html>", mimetype="text/html")
        apply_security_headers(response)
        return response.headers["Content-Security-Policy"]


def _script_src(csp: str) -> str:
    return csp.split("script-src", 1)[1].split(";", 1)[0]


def test_nenhum_path_emite_unsafe_inline_no_script_src():
    for path in PATHS_CSP:
        csp = _csp(path)
        script = _script_src(csp)
        assert "'unsafe-inline'" not in script, f"{path}: {script}"
        style = csp.split("style-src", 1)[1].split(";", 1)[0]
        assert "'unsafe-inline'" not in style, f"{path}: {style}"


def _app(tmp_path):
    from app import create_app
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    set_db_path_for_testing(str(tmp_path / "s01_docs.db"))
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(
            conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def _admin_client(app):
    from tests._cob_helpers import sid_real_strict

    client = app.test_client()
    sid = sid_real_strict("admin")
    with client.session_transaction() as sess:
        sess["logged_in"] = True
        sess["username"] = "admin"
        sess["role"] = "admin"
        sess["sid"] = sid
        sess["permissions"] = ["*"]
        sess["must_change_password"] = False
    return client


def test_todas_as_rotas_get_sem_parametros_nao_emitem_unsafe_inline(tmp_path):
    app = _app(tmp_path)
    paths = sorted(
        {
            rule.rule
            for rule in app.url_map.iter_rules()
            if "GET" in (rule.methods or ()) and "<" not in rule.rule
        }
    )
    assert paths, "url_map sem rotas GET estáticas: ajuste o cenário"
    for path in paths:
        assert "'unsafe-inline'" not in _script_src(_csp(path)), path


def test_documentacao_sem_sessao_admin_nao_e_servida(tmp_path):
    app = _app(tmp_path)
    client = app.test_client()
    for path in ("/apidocs", "/apidocs/index.html", "/api/docs", "/apispec.json"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code != 200, (path, response.status_code)
        body = response.get_data(as_text=True)
        assert "SwaggerUIBundle" not in body, path


def test_documentacao_admin_e_servida_por_nonce(tmp_path):
    app = _app(tmp_path)
    client = _admin_client(app)

    docs = client.get("/api/docs")
    assert docs.status_code == 200
    csp = docs.headers["Content-Security-Policy"]
    script = _script_src(csp)
    assert "'unsafe-inline'" not in script
    nonce = re.search(r"'nonce-([^']+)'", script)
    assert nonce, csp

    html = docs.get_data(as_text=True)
    assert "SwaggerUIBundle" in html
    inline_scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html, re.I)
    assert inline_scripts, "UI do Flasgger deveria ter script inline com nonce"
    assert all(nonce.group(1) in tag for tag in inline_scripts), inline_scripts
    styles = re.findall(r"<style[^>]*>", html, re.I)
    assert styles and all(nonce.group(1) in tag for tag in styles), styles

    spec = client.get("/apispec.json")
    assert spec.status_code == 200
    assert "swagger" in spec.get_json()

    redirect = client.get("/apidocs/index.html", follow_redirects=False)
    assert redirect.status_code in (301, 302, 303, 307, 308)
    assert redirect.headers["Location"].endswith("/api/docs")
