"""Testes focados para fechar gaps de nucleo/security_headers.py.

Cobertura alvo: controller + workers combinados (union_gaps.py).
"""

import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "A" * 32)
os.environ.setdefault("FOLHA_PONTO_HMAC_KEY", "B" * 32)


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


# ============================================================================
# nucleo/security_headers.py  L[51,53,59,79,80,88,143,144,145,147] B[(142,143),(144,145),(144,147)]
# ============================================================================

def test_csp_nonce_runtimeerror_retorna_nonce(tmp_path):
    _db(tmp_path)
    from nucleo.security_headers import csp_nonce

    # Fora de request context, RuntimeError e captura
    nonce = csp_nonce()
    assert isinstance(nonce, str)
    assert len(nonce) >= 16


def test_trusted_types_shim_retorna_html_com_nonce(tmp_path):
    _db(tmp_path)
    from nucleo.security_headers import trusted_types_shim

    html = trusted_types_shim("test-nonce-123")
    assert 'nonce="test-nonce-123"' in html
    assert "trustedTypes.createPolicy" in html
    assert "<style" in html
    assert "<script" in html


def test_apply_security_headers_static_vary_cookie_removido(tmp_path):
    _db(tmp_path)
    from nucleo.security_headers import apply_security_headers
    from flask import Flask, Response

    app = Flask(__name__)

    with app.test_request_context("/static/app.js"):
        resp = Response("OK")
        resp.headers["Vary"] = "Cookie, Accept-Encoding"
        result = apply_security_headers(resp)
        vary = result.headers.get("Vary", "")
        assert "Cookie" not in vary
        assert "Accept-Encoding" in vary or "accept-encoding" in vary.lower()


def test_apply_security_headers_static_sem_vary(tmp_path):
    _db(tmp_path)
    from nucleo.security_headers import apply_security_headers
    from flask import Flask, Response

    app = Flask(__name__)

    with app.test_request_context("/static/app.js"):
        resp = Response("OK")
        result = apply_security_headers(resp)
        assert result is resp
