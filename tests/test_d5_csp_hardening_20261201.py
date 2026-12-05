"""S-02 / S-04: endurecimento da CSP (style-src-attr e frame-src).

Medido no Chromium real (Playwright) antes e depois:

- ``style-src-attr 'none'`` **não** bloqueia escritas CSSOM (``el.style.x``,
  ``cssText``, ``setProperty``); bloqueia apenas o atributo ``style="..."`` do
  HTML. Por isso a remoção do ``'unsafe-inline'`` é segura depois de trocar o
  único atributo inline da aplicação por uma classe.
- ``frame-src`` com caminho: ``https://maps.google.com/maps`` libera o embed
  usado por ``meu_ponto_mobile.js``/``tablet_ponto`` e bloqueia
  ``https://www.google.com/search``.

Além disso o ``<style>`` injetado por ``aceite-camera-capture.js`` era bloqueado
por ``style-src-elem`` (overlay sem layout). A folha virou arquivo estático.
"""

from __future__ import annotations

import re
from pathlib import Path

from flask import Flask, Response

from nucleo.security_headers import apply_security_headers, register_security_headers

RAIZ = Path(__file__).resolve().parents[1]


def _csp(path: str = "/login") -> str:
    app = Flask(__name__)
    app.secret_key = "sintetico"
    with app.test_request_context(path, base_url="http://localhost"):
        response = Response("<html><body>ok</body></html>", mimetype="text/html")
        apply_security_headers(response)
        return response.headers["Content-Security-Policy"]


# --- S-02: style-src-attr ----------------------------------------------------


def test_style_src_attr_sem_unsafe_inline():
    csp = _csp()
    assert "style-src-attr 'none'" in csp
    assert "'unsafe-inline'" not in csp.split("style-src-attr", 1)[1].split(";", 1)[0]


def test_style_src_continua_por_nonce():
    csp = _csp()
    assert "style-src 'self' 'nonce-" in csp
    assert "style-src 'unsafe-inline'" not in csp


def test_apidocs_tambem_sem_unsafe_inline_no_script():
    """S-01 (2026-12-03): /apidocs não serve conteúdo e perdeu a exceção de CSP.

    A UI real do Flasgger fica em /api/docs; os templates customizados
    ``templates/flasgger/{head,swagger}.html`` usam ``{{ csp_nonce() }}``.
    A cobertura de integração (rotas reais e sessão admin) está em
    ``tests/test_s01_docs_csp_20261203.py``.
    """
    csp = _csp("/apidocs")
    script = csp.split("script-src", 1)[1].split(";", 1)[0]
    assert "'unsafe-inline'" not in script
    attr = csp.split("style-src-attr", 1)[1].split(";", 1)[0]
    assert "'unsafe-inline'" not in attr


# --- S-04: frame-src restrito ao caminho do embed ----------------------------


def test_frame_src_so_libera_o_caminho_do_maps():
    csp = _csp()
    frame = csp.split("frame-src", 1)[1].split(";", 1)[0]
    assert "'self'" in frame
    assert "https://maps.google.com/maps" in frame
    assert "https://www.google.com/maps" in frame
    # Nada de host solto: outras rotas do Google ficam de fora.
    assert "https://maps.google.com " not in frame
    assert "https://maps.google.com;" not in frame
    assert "https://www.google.com " not in frame
    assert "https://www.google.com;" not in frame


def test_frame_src_nao_libera_outros_hosts():
    frame = _csp().split("frame-src", 1)[1].split(";", 1)[0]
    for proibido in (
        "https://example.com",
        "https://youtube.com",
        "https://www.youtube.com",
        "*",
        "data:",
    ):
        assert proibido not in frame


# --- nenhum atributo style= no HTML servido --------------------------------


def _templates_com_style_inline() -> dict[str, list[int]]:
    achados: dict[str, list[int]] = {}
    for arquivo in sorted((RAIZ / "templates").rglob("*.html")):
        for numero, linha in enumerate(
            arquivo.read_text(encoding="utf-8").splitlines(), start=1
        ):
            # <style nonce> é permitido; links de folha de estilo também.
            if re.search(r"\sstyle\s*=", linha):
                achados.setdefault(
                    arquivo.relative_to(RAIZ).as_posix(), []
                ).append(numero)
    return achados


def test_templates_nao_usam_atributo_style():
    assert _templates_com_style_inline() == {}


def _js_com_style_injetado() -> dict[str, list[int]]:
    padrao = re.compile(
        r"""createElement\(\s*['"]style['"]\s*\)|setAttribute\(\s*['"]style['"]"""
    )
    achados: dict[str, list[int]] = {}
    for arquivo in sorted((RAIZ / "static" / "js").rglob("*.js")):
        for numero, linha in enumerate(
            arquivo.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if padrao.search(linha):
                achados.setdefault(
                    arquivo.relative_to(RAIZ).as_posix(), []
                ).append(numero)
    return achados


def test_nenhum_js_injeta_style_element_ou_atributo_style():
    """`<style>` por JS é bloqueado por style-src-elem; atributo por style-src-attr.

    Ratchet: se um overlay novo precisar de estilo, ele vem de arquivo estático.
    """
    assert _js_com_style_injetado() == {}


def test_aceite_camera_usa_classe_e_nao_atributo_style():
    js = (RAIZ / "static" / "js" / "aceite-camera-capture.js").read_text(
        encoding="utf-8"
    )
    assert "aceite-cam-icon-static" in js
    assert 'style="' not in js
    assert "ensureStyles" not in js


def test_css_do_aceite_existe_e_tem_as_regras_que_sairam_do_js():
    css = (RAIZ / "static" / "css" / "pages" / "aceite_camera.css").read_text(
        encoding="utf-8"
    )
    for seletor in (
        ".aceite-cam-shell",
        ".aceite-cam-top",
        ".aceite-cam-icon-btn",
        ".aceite-cam-icon-static",
        ".aceite-cam-preview",
        ".aceite-cam-guide",
        ".aceite-cam-btn-capture",
        "@media (min-width: 720px)",
    ):
        assert seletor in css
    # A regra que substituiu o atributo inline mantém as duas declarações.
    bloco = css.split(".aceite-cam-icon-static", 1)[1].split("}", 1)[0]
    assert "background: transparent" in bloco
    assert "pointer-events: none" in bloco


def test_template_do_espelho_linka_a_folha_do_aceite():
    html = (RAIZ / "templates" / "funcionario_app_espelho.html").read_text(
        encoding="utf-8"
    )
    assert "css/pages/aceite_camera.css" in html
    # A folha é servida por 'self', como a CSP exige.
    assert "url_for('static'" in html


# --- integração: o header chega numa resposta real ---------------------------


def test_header_chega_na_resposta_pelo_register_security_headers():
    app = Flask(__name__)
    app.secret_key = "sintetico"
    register_security_headers(app)

    @app.get("/pagina")
    def pagina():
        return Response("<html><body>ok</body></html>", mimetype="text/html")

    with app.test_client() as client:
        resposta = client.get("/pagina")

    csp = resposta.headers["Content-Security-Policy"]
    assert "style-src-attr 'none'" in csp
    assert "frame-src 'self' https://maps.google.com/maps" in csp
    assert "https://www.google.com/maps" in csp
