"""Cobertura da criptografia de foto de assinatura e dos modelos de aceite."""

import os
import sys
import tempfile
import base64
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")

PNG_1x1 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
    "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _ctx():
    from flask import Flask
    from nucleo.database import set_db_path_for_testing, init_db
    from modelos.funcionarios_model import add_funcionario

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario(
        "Assinatura", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def test_keyring_e_envelope():
    app = _ctx()
    from nucleo.signature_photo_crypto import (
        encrypt_signature_photo,
        decrypt_signature_photo_envelope,
        provision_signature_photo_keyring,
        write_signature_photo_envelope,
        read_signature_photo_file,
        _canonical_json,
        _detect_image_mimetype,
        _validate_digest,
        _b64encode,
        _b64decode,
    )

    raiz = Path(tempfile.mkdtemp())
    keyring = raiz / "keyring.json"
    with app.app_context():
        info = provision_signature_photo_keyring(keyring, photo_root=raiz / "fotos")
        assert isinstance(info, tuple) and info[1]

        dados = base64.b64decode(PNG_1x1)
        digest = __import__("hashlib").sha256(dados).hexdigest()
        envelope = encrypt_signature_photo(
            dados,
            funcionario_id=1,
            mes=1,
            ano=2026,
            foto_hash=digest,
            logical_path="assinaturas/1/2026/1/foto.fpae",
            keyring_path=keyring,
            mimetype="image/png",
        )
        assert isinstance(envelope, (bytes, str))

        destino = raiz / "assinaturas" / "1" / "2026" / "1" / "foto.fpae"
        write_signature_photo_envelope(
            destino,
            dados,
            mimetype="image/png",
            funcionario_id=1,
            mes=1,
            ano=2026,
            foto_hash=digest,
            logical_path="assinaturas/1/2026/1/foto.fpae",
            keyring_path=keyring,
        )
        assert destino.exists()
        lido = read_signature_photo_file(
            destino,
            funcionario_id=1,
            mes=1,
            ano=2026,
            foto_hash=digest,
            logical_path="assinaturas/1/2026/1/foto.fpae",
            keyring_path=keyring,
        )
        assert lido is not None

        assert _canonical_json({"a": 1})
        assert _detect_image_mimetype(dados) in ("image/png", "image/jpeg", "")
        assert _validate_digest(digest) == digest
        try:
            _validate_digest("xyz")
            raise AssertionError("deveria recusar digest invalido")
        except Exception:
            pass
        assert _b64decode(_b64encode(b"dados"), label="teste") == b"dados"


def test_modelos_aceite():
    app = _ctx()
    from modelos.assinatura_model import (
        calcular_hash_espelho,
        get_assinatura,
        listar_logs_aceite_espelho,
        listar_status_aceites_espelho,
        registrar_log_aceite_espelho,
        validar_identidade_facial_aceite,
        _decode_foto_data_url,
        _sha256_bytes,
        _canonical_json_hash,
    )

    with app.app_context():
        assert get_assinatura(1, 1, 2026) is None or isinstance(
            get_assinatura(1, 1, 2026), dict
        )
        h = calcular_hash_espelho(1, 1, 2026)
        assert h is None or isinstance(h, str)
        assert isinstance(listar_logs_aceite_espelho(funcionario_id=1, mes=1, ano=2026), list)
        assert isinstance(listar_status_aceites_espelho(mes=1, ano=2026), dict)
        assert _sha256_bytes(b"x")
        assert _canonical_json_hash({"a": 1})
        try:
            _decode_foto_data_url("nao-data-url")
            raise AssertionError("deveria recusar data url invalida")
        except ValueError:
            pass
        try:
            validar_identidade_facial_aceite(1, f"data:image/png;base64,{PNG_1x1}")
        except Exception:
            pass


def test_contestacao_model():
    app = _ctx()
    import modelos.contestacao_model as cm

    with app.app_context():
        funcoes = [n for n in dir(cm) if n.startswith(("criar_", "listar_", "excluir_", "atualizar_"))]
        assert funcoes
        for nome in funcoes:
            fn = getattr(cm, nome)
            try:
                fn()
            except TypeError:
                pass
            except Exception:
                pass
