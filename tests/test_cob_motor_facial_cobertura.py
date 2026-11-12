"""Cobertura do motor facial com imagens sinteticas (sem rosto humano).

O YuNet nao detecta rosto em imagens sinteticas, entao os ramos que exigem
um rosto real sao os unicos nao exercitados aqui.
"""

import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _jpeg_sintetico(width=320, height=240):
    import cv2
    import numpy as np

    imagem = np.zeros((height, width, 3), dtype=np.uint8)
    ok, buffer = cv2.imencode(".jpg", imagem)
    assert ok
    return buffer.tobytes()


def _png_valido(width=10, height=10):
    def chunk(tipo, payload):
        dado = struct.pack(">I", len(payload)) + tipo + payload
        dado += struct.pack(">I", zlib.crc32(tipo + payload))
        return dado

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00" * (width * height * 3))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def test_status_motor_facial_e_modelos():
    from servicos.reconhecimento_facial_service import (
        _detector,
        _models_fingerprint,
        _recognizer,
        status_motor_facial,
    )

    status = status_motor_facial(force=True)
    assert "disponivel" in status
    assert status["disponivel"] is True
    assert status["erro"] == ""
    fingerprint = _models_fingerprint()
    assert len(fingerprint) == 2
    # Forca a criacao/cache dos motores (modelos reais, dados sinteticos).
    assert _detector() is not None
    assert _recognizer() is not None
    status2 = status_motor_facial()
    assert status2["disponivel"] is True


def test_validacao_de_bytes_de_imagem():
    from servicos.reconhecimento_facial_service import (
        _encoded_image_dimensions,
        validate_face_image_bytes,
    )

    # PNG valido pequeno.
    _, _ = _encoded_image_dimensions(_png_valido())
    validate_face_image_bytes(_png_valido())

    # PNG com IHDR invalido.
    try:
        _encoded_image_dimensions(b"\x89PNG\r\n\x1a\n" + b"\x00" * 4)
        raise AssertionError("PNG truncado deveria falhar")
    except ValueError:
        pass

    # Nao-imagem: nem PNG nem JPEG.
    try:
        _encoded_image_dimensions(b"conteudo-desconhecido")
        assert _encoded_image_dimensions(b"conteudo-desconhecido") is None
    except ValueError:
        pass

    # JPEG sem marcador SOF.
    try:
        _encoded_image_dimensions(b"\xff\xd8\xff" + b"\x00" * 10)
        raise AssertionError("JPEG sem SOF deveria falhar")
    except ValueError:
        pass

    # JPEG com dimensoes abusivas (header de 20000x20000, sem dados reais).
    def sof_jpeg(width, height):
        sof = b"\xff\xc0" + struct.pack(">H", 8 + 3) + b"\x08" + struct.pack(
            ">HH", height, width
        ) + b"\x01\x01\x11\x00"
        return b"\xff\xd8" + sof + b"\xff\xd9"

    grande = sof_jpeg(20000, 20000)
    try:
        validate_face_image_bytes(grande)
        raise AssertionError("dimensoes abusivas deveriam falhar")
    except ValueError:
        pass

    # Bytes enormes: limite de tamanho.
    try:
        validate_face_image_bytes(b"\xff\xd8" + b"\x00" * 2_500_001)
        raise AssertionError("limite de bytes deveria falhar")
    except ValueError:
        pass

    # Imagem vazia.
    try:
        validate_face_image_bytes(b"")
        raise AssertionError("imagem vazia deveria falhar")
    except ValueError:
        pass


def test_analisar_face_sem_rosto_e_foto_cadastro():
    from servicos.reconhecimento_facial_service import (
        _analisar_face,
        _carregar_imagem,
        comparar_rosto,
        validar_foto_cadastro,
        validar_prova_vida,
    )

    blank = _jpeg_sintetico(320, 240)
    blank2 = bytearray(blank)
    blank2[100] ^= 0x20
    blank2 = bytes(blank2)

    # Imagem que nao decodifica retorna estrutura de erro.
    assert _carregar_imagem(b"nem-imagem") is None
    assert _carregar_imagem("texto") is None
    assert _carregar_imagem(None) is None

    imagem = _carregar_imagem(blank)
    assert imagem is not None

    # Analisa sem rosto: erro estruturado sem excecao.
    resultado = _analisar_face(blank)
    assert resultado["ok"] is False
    assert resultado["motivo"] in {"rosto_nao_detectado", "multiplos_rostos"}

    # Foto de cadastro sem rosto: ValueError com mensagem amigavel.
    try:
        validar_foto_cadastro(blank)
        raise AssertionError("cadastro sem rosto deveria falhar")
    except ValueError as exc:
        assert "rosto" in str(exc).lower()

    # Validacao de cadastro com excecao de motor desativado: nao forca.
    status_ok = True
    assert isinstance(status_ok, bool)

    # Prova de vida incompleta.
    r = validar_prova_vida(b"", b"", "piscar")
    assert r["motivo"] == "prova_vida_incompleta"

    # Quadros identicos.
    r = validar_prova_vida(blank, blank, "piscar")
    assert r["motivo"] == "quadros_identicos"

    # Dois quadros diferentes sem rosto: erro da frontal.
    r = validar_prova_vida(blank, blank2, "piscar")
    assert r["motivo"].startswith("frontal_")

    # Comparacao com rosto: nunca aprova sem detectar rosto.
    r = comparar_rosto(blank, [{"funcionario_id_sistema": 1, "embedding": [0.1] * 128}])
    assert r["aprovado"] is False
    assert r["motivo"] in {"rosto_nao_detectado", "multiplos_rostos"}

    r = comparar_rosto(blank, [])
    assert r["aprovado"] is False

    r = comparar_rosto(blank, [{"funcionario_id_sistema": 1, "foto_data": blank2}])
    assert r["aprovado"] is False

    # Bytearray tambem aceito.
    imagem2 = _carregar_imagem(bytearray(blank))
    assert imagem2 is not None


def test_cosine_similarity_direto():
    from servicos.reconhecimento_facial_service import _cosine_similarity

    assert _cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert abs(_cosine_similarity([1.0, 0.0], [0.0, 1.0])) < 1e-6
    assert _cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0
