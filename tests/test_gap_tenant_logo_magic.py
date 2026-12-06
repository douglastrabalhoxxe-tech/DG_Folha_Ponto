"""Testes focados para lacunas de rotas/tenant_provisioning_rotas.py (magic bytes)."""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def test_tenant_logo_magic_bytes_png(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _logo_magic_valido
    assert _logo_magic_valido(b"\x89PNG\r\n\x1a\n" + b"x" * 100, "png") is True
    assert _logo_magic_valido(b"not png", "png") is False


def test_tenant_logo_magic_bytes_jpg(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _logo_magic_valido
    assert _logo_magic_valido(b"\xff\xd8\xff" + b"x" * 100, "jpg") is True
    assert _logo_magic_valido(b"not jpg", "jpg") is False


def test_tenant_logo_magic_bytes_gif(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _logo_magic_valido
    assert _logo_magic_valido(b"GIF87a" + b"x" * 100, "gif") is True
    assert _logo_magic_valido(b"GIF89a" + b"x" * 100, "gif") is True
    assert _logo_magic_valido(b"not gif", "gif") is False


def test_tenant_logo_magic_bytes_webp(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _logo_magic_valido
    assert _logo_magic_valido(b"RIFF" + b"x" * 4 + b"WEBP" + b"x" * 100, "webp") is True
    assert _logo_magic_valido(b"RIFF" + b"x" * 4 + b"XXXX" + b"x" * 100, "webp") is False
    assert _logo_magic_valido(b"not webp", "webp") is False


def test_tenant_logo_extension_invalida(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _save_logo, _LOGO_INVALIDA

    class BadExt:
        filename = "logo.exe"
        stream = MagicMock()
        stream.read.return_value = b"\x89PNG\r\n\x1a\n" + b"x" * 10

    with pytest.raises(ValueError, match=_LOGO_INVALIDA):
        _save_logo("tenant1", BadExt())


def test_tenant_logo_stream_none(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _save_logo, _LOGO_INVALIDA

    class NoStream:
        filename = "logo.png"
        stream = None

    with pytest.raises(ValueError, match=_LOGO_INVALIDA):
        _save_logo("tenant1", NoStream())


def test_tenant_logo_read_error(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _save_logo, _LOGO_INVALIDA

    class ReadError:
        filename = "logo.png"
        stream = MagicMock()
        stream.read.side_effect = OSError("falha leitura")

    with pytest.raises(ValueError, match=_LOGO_INVALIDA):
        _save_logo("tenant1", ReadError())


def test_tenant_logo_excede_limite(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _save_logo, MAX_LOGO_BYTES

    class TooBig:
        filename = "logo.png"
        stream = MagicMock()
        stream.read.return_value = b"\x89PNG\r\n\x1a\n" + b"x" * (MAX_LOGO_BYTES + 100)

    with pytest.raises(ValueError, match="excede o limite"):
        _save_logo("tenant1", TooBig())


def test_tenant_logo_magic_invalido(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _save_logo, _LOGO_INVALIDA

    class BadMagic:
        filename = "logo.png"
        stream = MagicMock()
        stream.read.return_value = b"not a png at all"

    with pytest.raises(ValueError, match=_LOGO_INVALIDA):
        _save_logo("tenant1", BadMagic())


def test_tenant_logo_magic_unknown_extension(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _logo_magic_valido
    # Extensao desconhecida -> return False na linha 74
    assert _logo_magic_valido(b"anything", "bmp") is False
    assert _logo_magic_valido(b"anything", "tiff") is False
    assert _logo_magic_valido(b"anything", "") is False


def test_tenant_logo_save_success(tmp_path):
    _db(tmp_path)
    from rotas.tenant_provisioning_rotas import _save_logo

    # Clean up existing files from previous tests
    from rotas.tenant_provisioning_rotas import UPLOAD_ROOT
    if (UPLOAD_ROOT / "tenant1").exists():
        for f in (UPLOAD_ROOT / "tenant1").glob("*"):
            f.unlink()
        (UPLOAD_ROOT / "tenant1").rmdir()

    class ValidUpload:
        filename = "logo.png"
        stream = MagicMock()
        stream.read.return_value = b"\x89PNG\r\n\x1a\n" + b"x" * 100
        def save(self, path):
            Path(path).write_bytes(b"saved")

    stored = _save_logo("tenant1", ValidUpload())
    assert stored.endswith("_logo.png")
    # Verifica que arquivo foi salvo
    from rotas.tenant_provisioning_rotas import UPLOAD_ROOT
    saved_files = list((UPLOAD_ROOT / "tenant1").glob("*_logo.png"))
    assert len(saved_files) == 1
