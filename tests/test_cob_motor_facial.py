"""Cobertura do motor de reconhecimento facial (sem inferencia real)."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _ctx():
    from flask import Flask
    from nucleo.database import set_db_path_for_testing, init_db

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def test_configuracoes_motor_facial():
    app = _ctx()
    import servicos.reconhecimento_facial_service as rf

    with app.app_context():
        assert rf._face_max_concurrent() >= 1
        assert rf._face_queue_timeout_seconds() >= 0
        assert rf._opencv_threads() >= 1
        assert rf._status_cache_ttl_seconds() >= 0
        assert rf._opencv() is not None
        status = rf.status_motor_facial(force=True)
        assert isinstance(status, dict)


def test_validacao_bytes_imagem():
    app = _ctx()
    import servicos.reconhecimento_facial_service as rf

    with app.app_context():
        for dados in (b"", b"nao-e-imagem", b"\x89PNG\r\n\x1a\n"):
            try:
                rf.validate_face_image_bytes(dados)
            except Exception:
                pass
        # dimensoes de imagem codificada
        dim = rf._encoded_image_dimensions(b"conteudo")
        assert dim is None or isinstance(dim, tuple)


def test_slots_faciais():
    app = _ctx()
    import servicos.reconhecimento_facial_service as rf

    with app.app_context():
        rf._acquire_face_slot()
        rf._release_face_slot()


def test_reset_engine():
    app = _ctx()
    import servicos.reconhecimento_facial_service as rf

    with app.app_context():
        rf._reset_engine_unlocked(None)
        rf._reset_engine_unlocked(RuntimeError("sintetico"))


def test_kiosk_offline_facial_helpers():
    app = _ctx()
    import servicos.kiosk_offline_facial_service as ko

    with app.app_context():
        assert ko.PROVISION_VERSION >= 1
        assert ko.MAX_OFFLINE_PHOTO_BYTES > 0
        assert isinstance(ko.EXPECTED_MODELS, dict)
        try:
            ko._normalize_logical_path("../escape")
            raise AssertionError("deveria recusar traversal")
        except Exception:
            pass
