"""Testes focados para fechar gaps de nucleo/field_crypto.py.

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
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()


# ============================================================================
# nucleo/field_crypto.py  L[111,112,113,117] B[(110,111),(112,113),(112,117)]
# ============================================================================

def test_hmac_key_bytes_dedicated_material_invalido(tmp_path, monkeypatch):
    _db(tmp_path)
    from nucleo.field_crypto import _hmac_key_bytes, _hmac_key_cache

    # Clear cache to ensure fresh validation
    import nucleo.field_crypto as fc
    fc._hmac_key_cache = None

    monkeypatch.setenv("FOLHA_PONTO_HMAC_KEY", "curto")
    try:
        with pytest.raises(RuntimeError, match="invalida"):
            _hmac_key_bytes()
    finally:
        monkeypatch.delenv("FOLHA_PONTO_HMAC_KEY", raising=False)
        fc._hmac_key_cache = None


def test_hmac_key_bytes_dedicated_material_valido(tmp_path, monkeypatch):
    _db(tmp_path)
    from nucleo.field_crypto import _hmac_key_bytes

    monkeypatch.setenv("FOLHA_PONTO_HMAC_KEY", "C" * 32)
    try:
        key = _hmac_key_bytes()
        assert isinstance(key, bytes)
        assert len(key) == 32
    finally:
        monkeypatch.delenv("FOLHA_PONTO_HMAC_KEY", raising=False)


def test_hmac_key_bytes_cache_reutilizado(tmp_path, monkeypatch):
    _db(tmp_path)
    from nucleo.field_crypto import _hmac_key_bytes, _hmac_key_cache

    monkeypatch.setenv("FOLHA_PONTO_HMAC_KEY", "D" * 32)
    try:
        key1 = _hmac_key_bytes()
        assert _hmac_key_cache is not None
        key2 = _hmac_key_bytes()
        assert key1 is key2
    finally:
        monkeypatch.delenv("FOLHA_PONTO_HMAC_KEY", raising=False)
