"""Cobertura de erros e helpers do servico facial offline."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
FOTO = b"\xff\xd8\xff" + b"\x00" * 64


def test_helpers_offline_e_modelos(monkeypatch):
    import servicos.kiosk_offline_facial_service as kio

    try:
        kio._parse_photo_data_url("data:image/png;base64,AA==")
        raise AssertionError("prefix invalido deveria falhar")
    except ValueError:
        pass

    try:
        kio._parse_photo_data_url("data:image/jpeg;base64,***")
        raise AssertionError("base64 invalido deveria falhar")
    except ValueError:
        pass

    try:
        kio._parse_photo_data_url("data:image/jpeg;base64," + "A" * (200 * 1024))
        raise AssertionError("foto grande deveria falhar")
    except ValueError:
        pass

    try:
        kio._parse_photo_data_url("data:image/jpeg;base64,AAAA")
        raise AssertionError("foto nao JPEG deveria falhar")
    except ValueError:
        pass

    parsed = kio._parse_photo_data_url(
        "data:image/jpeg;base64," + __import__("base64").b64encode(FOTO).decode()
    )
    assert parsed == FOTO

    try:
        kio._parse_local_datetime("invalida")
        raise AssertionError("datetime invalido deveria falhar")
    except ValueError:
        pass
    assert kio._parse_local_datetime("2026-01-05T08:00:00Z").tzinfo is None

    try:
        kio._parse_sqlite_utc_datetime("invalida")
        raise AssertionError("auditoria invalida deveria falhar")
    except ValueError:
        pass

    manifest = kio._model_manifest()
    assert isinstance(manifest, list)
    for bad in ("", "***", "AAAA!" * 20):
        try:
            kio._b64url_decode(bad)
            raise AssertionError("base64 invalido deveria falhar")
        except ValueError:
            pass

    from flask import Flask
    app = Flask(__name__)
    app.config["SECRET_KEY"] = ""
    with app.app_context():
        try:
            kio._serializer()
            raise AssertionError("secret vazio deveria falhar")
        except RuntimeError:
            pass
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        assert kio._serializer().dumps({"a": 1})

    from datetime import date
    assert kio._provision_expires_at(date(2026, 2, 28)) == date(2027, 2, 28)
    assert kio._provision_expires_at(date(2024, 2, 29)) == date(2025, 2, 28)

    for lat, lon in (
        (None, -46.0), ("x", -46.0), (91.0, -46.0), (0.0, 181.0), (float("nan"), -46.0),
    ):
        assert kio._gps_fixed_hash_values(lat, lon, "2026-01-05T08:00:00") == ""
    assert kio._gps_fixed_hash_values(-23.0, -46.0, "2026-01-05T08:00:00")

    assert kio._payload_fixed_gps_hash({"localizacao_status": "nao_informada"}) == ""
    assert kio._payload_fixed_gps_hash({"localizacao_status": "obtida", "latitude": -23.0, "longitude": -46.0, "localizacao_capturada_em": "2026-01-05T08:00:00"})

    monkeypatch.setenv("FOLHA_PONTO_FACE_COSINE_THRESHOLD", "invalido")
    try:
        kio._offline_thresholds()
        raise AssertionError("limiar invalido deveria falhar")
    except RuntimeError:
        pass
    monkeypatch.setenv("FOLHA_PONTO_FACE_COSINE_THRESHOLD", "1.5")
    try:
        kio._offline_thresholds()
        raise AssertionError("cosseno acima de 1 deveria falhar")
    except RuntimeError:
        pass
    monkeypatch.setenv("FOLHA_PONTO_FACE_COSINE_THRESHOLD", "0.6")
    monkeypatch.setenv("FOLHA_PONTO_FACE_AMBIGUITY_MARGIN", "1.5")
    try:
        kio._offline_thresholds()
        raise AssertionError("margem acima de 1 deveria falhar")
    except RuntimeError:
        pass
    monkeypatch.setenv("FOLHA_PONTO_FACE_AMBIGUITY_MARGIN", "0.2")
    assert kio._offline_thresholds()["cosseno"] == 0.6

    monkeypatch.setenv("FOLHA_PONTO_FACE_COSINE_THRESHOLD", "0.6")
    import base64

    from cryptography.hazmat.primitives.asymmetric import ec
    chave = ec.generate_private_key(ec.SECP256R1())
    numeros = chave.public_key().public_numbers()

    def b64u(n):
        return base64.urlsafe_b64encode(n.to_bytes(32, "big")).rstrip(b"=").decode("ascii")

    jwk = {"kty": "EC", "crv": "P-256", "x": b64u(numeros.x), "y": b64u(numeros.y)}
    assert kio._public_key_from_jwk(jwk).public_numbers().x == numeros.x

    for bad in ({}, {"kty": "RSA"}, {"kty": "EC", "crv": "P-256", "x": "***", "y": b64u(numeros.y)}):
        try:
            kio._public_key_from_jwk(bad)
            raise AssertionError("jwk invalido deveria falhar")
        except Exception:
            pass

    from nucleo.field_crypto import encrypt_json
    embedding = [0.01 * i for i in range(128)]
    embedding_hash = kio._sha256_text(kio._canonical_json(embedding))
    valid = {
        "modelo_versao": "sface-2021dec-v1",
        "embedding_criptografado": encrypt_json({"valores": embedding}),
        "embedding_hash": embedding_hash,
        "funcionario_id_sistema": 1,
        "referencia_hash": "a" * 64,
    }
    assert len(kio._decode_reference_snapshot_rows([valid])) == 1
    bad_rows = [
        {**valid, "modelo_versao": "x"},
        {**valid, "embedding_criptografado": "x"},
        {**valid, "embedding_criptografado": encrypt_json({"valores": [1.0] * 127})},
        {**valid, "embedding_criptografado": encrypt_json({"valores": [float("inf")] * 128})},
        {**valid, "embedding_hash": "b" * 64},
    ]
    for row in bad_rows:
        try:
            kio._decode_reference_snapshot_rows([row])
            raise AssertionError("snapshot invalido deveria falhar")
        except RuntimeError:
            pass


    # Quiosque precisa ser autenticado antes de obter modelo.
    try:
        kio.obter_modelo_kiosk_offline({"identificador_unico": "x", "chave": "y"}, "yunet")
        raise AssertionError("dispositivo invalido deveria falhar")
    except Exception:
        pass
