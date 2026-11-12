"""Helpers do motor facial sem uso de rosto real."""

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def test_helpers_environment_and_slots(monkeypatch):
    import servicos.reconhecimento_facial_service as svc

    for name, value, fallback in (
        ("FOLHA_PONTO_FACE_MAX_CONCURRENT", "0", 1),
        ("FOLHA_PONTO_FACE_QUEUE_TIMEOUT", "abc", 8.0),
        ("FOLHA_PONTO_OPENCV_THREADS", "0", 1),
        ("FOLHA_PONTO_FACE_STATUS_CACHE_SECONDS", "abc", 10.0),
    ):
        monkeypatch.setenv(name, value)
        assert getattr(svc, {
            "FOLHA_PONTO_FACE_MAX_CONCURRENT": "_face_max_concurrent",
            "FOLHA_PONTO_FACE_QUEUE_TIMEOUT": "_face_queue_timeout_seconds",
            "FOLHA_PONTO_OPENCV_THREADS": "_opencv_threads",
            "FOLHA_PONTO_FACE_STATUS_CACHE_SECONDS": "_status_cache_ttl_seconds",
        }[name])() == fallback

    monkeypatch.setenv("FOLHA_PONTO_FACE_MAX_CONCURRENT", "2")
    monkeypatch.setenv("FOLHA_PONTO_FACE_QUEUE_TIMEOUT", "0.1")
    monkeypatch.setenv("FOLHA_PONTO_OPENCV_THREADS", "4")
    monkeypatch.setenv("FOLHA_PONTO_FACE_STATUS_CACHE_SECONDS", "0")
    assert svc._face_max_concurrent() == 2
    assert svc._face_queue_timeout_seconds() == 0.5
    assert svc._opencv_threads() == 4
    assert svc._status_cache_ttl_seconds() == 0.0

    svc._release_face_slot()


def test_image_dimensions_validation_and_status(monkeypatch):
    import servicos.reconhecimento_facial_service as svc

    png = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 4) + b"IHDR" + (800).to_bytes(4, "big") + (600).to_bytes(4, "big")
    assert svc._encoded_image_dimensions(png) == (800, 600)

    try:
        svc._encoded_image_dimensions(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
        raise AssertionError("png invalido")
    except ValueError:
        pass

    jpeg = b"\xff\xd8" + b"\xff\xe0\x00\x04\x0a\x0b" + b"\xff\xc0\x00\x07\x08"
    jpeg += (600).to_bytes(2, "big") + (800).to_bytes(2, "big")
    assert svc._encoded_image_dimensions(jpeg) == (800, 600)

    assert svc._encoded_image_dimensions(b"") is None
    try:
        svc.validate_face_image_bytes(b"")
        raise AssertionError("imagem vazia invalida")
    except ValueError:
        pass

    # Modelos ausentes produzem status indisponivel e caminhos reais/caminhos sinteticos.
    monkeypatch.setattr(svc, "DETECTOR_MODEL", Path("/tmp/modelos-inexistentes-yunet.onnx"))
    monkeypatch.setattr(svc, "RECOGNIZER_MODEL", Path("/tmp/modelos-inexistentes-sface.onnx"))
    status = svc._status_motor_facial_uncached()
    assert status["disponivel"] is False
    assert status["faltantes"]

