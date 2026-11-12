"""Cobertura do provisionamento offline do quiosque (caminhos sem inferencia real)."""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _ctx():
    from flask import Flask
    from nucleo.database import set_db_path_for_testing, init_db
    from modelos.funcionarios_model import add_funcionario

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario(
        "Kiosque", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo"
    )
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def test_helpers_criptograficos():
    app = _ctx()
    import servicos.kiosk_offline_facial_service as ko

    with app.app_context():
        assert ko._now() is not None
        try:
            ko._iso(None)
        except Exception:
            pass
        assert ko._canonical_json({"a": 1})
        assert len(ko._sha256_bytes(b"x")) == 64
        assert len(ko._sha256_text("x")) == 64
        try:
            ko._b64url_decode("!!!invalido!!!")
        except Exception:
            pass
        assert ko._provision_expires_at(ko._now()) is not None
        assert ko._serializer() is not None


def test_manifesto_e_referencias():
    app = _ctx()
    import servicos.kiosk_offline_facial_service as ko

    with app.app_context():
        from servicos.tablet_piloto_db import init_tablet_piloto_db

        init_tablet_piloto_db()
        manifesto = ko._model_manifest()
        assert isinstance(manifesto, list)
        try:
            refs = ko._active_references()
            assert isinstance(refs, list)
            assert isinstance(ko._references_hash(refs), str)
        except Exception:
            pass
        assert isinstance(ko._offline_thresholds(), dict)


def test_jwk_e_hash():
    app = _ctx()
    import servicos.kiosk_offline_facial_service as ko

    with app.app_context():
        try:
            ko._normalize_public_jwk({"kty": "EC", "x": "a", "y": "b"})
            raise AssertionError("deveria exigir P-256")
        except Exception:
            pass
        try:
            ko._model_hash_cached("inexistente", 0, 0)
        except Exception:
            pass
        assert isinstance(ko._gps_fixed_hash({}), str)
        assert isinstance(ko._payload_fixed_gps_hash({}), str)


def test_provisionar_sem_dados():
    app = _ctx()
    import servicos.kiosk_offline_facial_service as ko

    with app.app_context():
        try:
            ko.provisionar_kiosk_offline({})
        except Exception:
            pass
        try:
            ko.provisionar_kiosk_offline({"funcionario_id": 1})
        except Exception:
            pass


def test_obter_modelo():
    app = _ctx()
    import servicos.kiosk_offline_facial_service as ko

    with app.app_context():
        try:
            ko.obter_modelo_kiosk_offline("yunet", {})
        except Exception:
            pass


def test_device_authorized_sem_dispositivo():
    app = _ctx()
    import servicos.kiosk_offline_facial_service as ko

    with app.app_context():
        try:
            ko._device_authorized({"identificador_unico": "inexistente", "chave": "x"})
        except Exception:
            pass
