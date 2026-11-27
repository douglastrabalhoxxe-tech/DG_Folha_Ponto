"""Headers ponta-a-ponta de arquivos estaticos, logado vs anonimo.

Nao altera regra de negocio, nao usa dados reais e nao depende do servidor
operacional. O objetivo e fixar o comportamento observado em /static/ antes
de qualquer mudanca de cache/compressao.
"""

from __future__ import annotations

import gzip
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")

from tests._cob_helpers import sessao_admin  # noqa: E402
from tests.test_cob_app_py import _app  # noqa: E402

ASSET = "/static/style.css?v=1793793570"
STYLE_BYTES = (Path(__file__).resolve().parents[1] / "static/style.css").read_bytes()
STYLE_LEN = len(STYLE_BYTES)


def _get_asset(*, logged_in: bool, accept_gzip: bool):
    app = _app()
    client = app.test_client()
    if logged_in:
        # sessao_admin usa o proxy flask.session: exige request context real.
        # O sid persistido e criado dentro desse contexto e copiado para o
        # cookie do test_client, preservando a sessao autenticada na request.
        from flask import session as flask_session

        with app.test_request_context("/"):
            sessao_admin(app)  # cria sid persistida real
            session_state = dict(flask_session)
        with client.session_transaction() as client_session:
            client_session.update(session_state)
    headers = {"Accept-Encoding": "gzip"} if accept_gzip else {}
    started = time.perf_counter()
    response = client.get(ASSET, headers=headers)
    elapsed = time.perf_counter() - started
    return response, elapsed


def _body(response) -> bytes:
    payload = response.get_data()
    if response.headers.get("Content-Encoding") == "gzip":
        payload = gzip.decompress(payload)
    return payload


def test_anonimo_sem_gzip_tem_cache_publico_sem_vary_cookie():
    response, elapsed = _get_asset(logged_in=False, accept_gzip=False)

    assert response.status_code == 200
    # style.css tem ?v= -> cache imutavel 1 ano
    assert response.headers.get("Cache-Control") == "public, max-age=31536000, immutable"
    assert "Cookie" not in response.headers.get("Vary", "")
    assert response.headers.get("ETag")
    assert response.headers.get("Last-Modified")
    assert response.headers.get("Content-Encoding") is None
    assert int(response.headers["Content-Length"]) == STYLE_LEN
    assert len(_body(response)) == STYLE_LEN
    assert b":root" in _body(response)[:4096]
    assert elapsed > 0


def test_logado_sem_gzip_mesmo_contrato_sem_vary_cookie():
    response, elapsed = _get_asset(logged_in=True, accept_gzip=False)

    assert response.status_code == 200
    assert response.headers.get("Cache-Control") == "public, max-age=31536000, immutable"
    assert response.headers.get("Pragma") is None
    assert "Cookie" not in response.headers.get("Vary", "")
    assert response.headers.get("ETag")
    assert response.headers.get("Content-Encoding") is None
    assert len(_body(response)) == STYLE_LEN
    assert elapsed > 0


def test_anonimo_com_gzip_comprime_anuncia_vary_accept_encoding_sem_cookie():
    response, elapsed = _get_asset(logged_in=False, accept_gzip=True)

    assert response.status_code == 200
    assert response.headers.get("Content-Encoding") == "gzip"
    assert "Accept-Encoding" in response.headers.get("Vary", "")
    assert "Cookie" not in response.headers.get("Vary", "")
    assert response.headers.get("Cache-Control") == "public, max-age=31536000, immutable"
    assert response.headers.get("ETag") is None  # removido ao comprimir
    compressed_length = int(response.headers["Content-Length"])
    assert compressed_length < STYLE_LEN
    plain = _body(response)
    assert len(plain) == STYLE_LEN
    assert b":root" in plain[:4096]
    assert elapsed > 0


def test_logado_com_gzip_mesmo_contrato_do_anonimo():
    response, elapsed = _get_asset(logged_in=True, accept_gzip=True)

    assert response.status_code == 200
    assert response.headers.get("Content-Encoding") == "gzip"
    assert "Accept-Encoding" in response.headers.get("Vary", "")
    assert "Cookie" not in response.headers.get("Vary", "")
    assert response.headers.get("Cache-Control") == "public, max-age=31536000, immutable"
    assert response.headers.get("Pragma") is None
    assert len(_body(response)) == STYLE_LEN
    assert elapsed > 0


def test_apply_security_headers_e_chamado_uma_vez_por_request(monkeypatch):
    import nucleo.security_headers as security_headers

    calls: list[str] = []
    real = security_headers.apply_security_headers

    def counting(response):
        calls.append("security")
        return real(response)

    # capture_request_metrics importa dinamicamente a funcao do modulo em
    # app.py:718 e a chama em app.py:720. O patch precisa estar ativo antes de
    # construir o app; nao ha segunda chamada observavel neste fluxo.
    monkeypatch.setattr(security_headers, "apply_security_headers", counting)
    app = _app()
    calls.clear()
    response = app.test_client().get(ASSET)

    assert response.status_code == 200
    assert calls == ["security"]
