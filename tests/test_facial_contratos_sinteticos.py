"""Decisões faciais com vetores sintéticos; não mede acurácia de modelos ONNX.

Os doubles ficam na fronteira de inferência. NumPy, decodificação, similaridade,
limiares, recuperação, semáforo e validação de imagens continuam reais.
"""

import builtins
import threading
from functools import lru_cache
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from servicos import reconhecimento_facial_service as face


@pytest.fixture(autouse=True)
def motor_isolado(monkeypatch, tmp_path):
    for name in ("DETECTOR_MODEL", "RECOGNIZER_MODEL"):
        path = tmp_path / f"{name}.onnx"
        path.write_bytes(b"synthetic-model-metadata-not-an-onnx-model")
        monkeypatch.setattr(face, name, path)
    monkeypatch.setattr(face, "_engine_runtime", {"fingerprint": None, "last_error": "", "recoveries": 0})
    monkeypatch.setattr(face, "_status_cache", {"expires_at": 0.0, "value": None})
    monkeypatch.setattr(face, "_ENGINE_LOCK", threading.RLock())
    monkeypatch.setattr(face, "_FACE_SLOTS", threading.BoundedSemaphore(1))
    monkeypatch.setattr(face, "_detector_cached", lru_cache(maxsize=1)(face._detector_cached.__wrapped__))
    monkeypatch.setattr(face, "_recognizer_cached", lru_cache(maxsize=1)(face._recognizer_cached.__wrapped__))


def analysis(**updates):
    return {"ok": True, "motivo": "ok", "embedding": np.array([1.0, 0.0]),
            "yaw_proxy": 0.0, "face_scale": 0.4, "sharpness": 30.0, "brightness": 120.0, **updates}


@pytest.mark.parametrize(
    "front,movement,action,expected,score",
    [
        ({}, {"face_scale": 0.5}, "aproximar_rosto", "prova_vida_aprovada", 1.25),
        ({}, {"face_scale": 0.46}, "aproximar_rosto", "prova_vida_aprovada", 1.15),
        ({}, {"face_scale": 0.459}, "aproximar_rosto", "movimento_nao_confirmado", 1.1475),
        ({}, {"yaw_proxy": 0.16}, "virar_rosto", "prova_vida_aprovada", 0.16),
        ({}, {"yaw_proxy": -0.1599}, "virar_rosto", "movimento_nao_confirmado", 0.1599),
        ({}, {}, "inexistente", "desafio_invalido", None),
        ({"ok": False, "motivo": "multiplos_rostos"}, {}, "virar_rosto", "frontal_multiplos_rostos", None),
        ({}, {"ok": False, "motivo": "rosto_nao_detectado"}, "virar_rosto", "movimento_rosto_nao_detectado", None),
        ({}, {"embedding": np.array([-1.0, 0.0])}, "virar_rosto", "pessoas_diferentes_na_prova_vida", None),
        ({"yaw_proxy": 0.4501}, {}, "virar_rosto", "posicao_frontal_invalida", None),
        ({"sharpness": 14.999}, {}, "virar_rosto", "imagem_desfocada", None),
        ({}, {"brightness": 24.999}, "virar_rosto", "iluminacao_inadequada", None),
        ({"brightness": 235.001}, {}, "virar_rosto", "iluminacao_inadequada", None),
        ({"sharpness": 15, "brightness": 25}, {"yaw_proxy": 0.16, "brightness": 235}, "virar_rosto", "prova_vida_aprovada", 0.16),
    ],
)
def test_prova_vida_limites_e_rejeicoes(monkeypatch, front, movement, action, expected, score):
    frontal = analysis(**front)
    movimento = analysis(**movement)
    monkeypatch.setattr(face, "_analisar_face", lambda data: frontal if data == b"frontal" else movimento)
    result = face.validar_prova_vida(b"frontal", b"movimento", action)
    assert result["motivo"] == expected
    assert result["ok"] is (expected == "prova_vida_aprovada")
    assert 0 <= result["confianca"] <= 1
    if score is not None:
        assert result["movimento"] == score
    if result["ok"]:
        np.testing.assert_array_equal(result["foto_frontal_embedding"], frontal["embedding"])
    else:
        assert "foto_frontal_embedding" not in result
    assert face._FACE_SLOTS.acquire(blocking=False)  # Todos os retornos liberam o slot.
    face._FACE_SLOTS.release()


@pytest.mark.parametrize("operation", ["prova_vida", "comparar", "cadastro"])
def test_motor_ocupado_nao_inicia_inferencia(monkeypatch, operation):
    monkeypatch.setattr(face, "_face_queue_timeout_seconds", lambda: 0)
    assert face._FACE_SLOTS.acquire(blocking=False)

    def unexpected(_data):
        pytest.fail("Inferência não deve começar sem slot")

    monkeypatch.setattr(face, "_analisar_face", unexpected)
    if operation == "cadastro":
        with pytest.raises(face.MotorFacialOcupado):
            face.validar_foto_cadastro(b"foto")
    elif operation == "comparar":
        assert face.comparar_rosto(b"foto", [])["motivo"] == "motor_ocupado"
    else:
        assert face.validar_prova_vida(b"a", b"b", "virar_rosto")["motivo"] == "motor_ocupado"
    assert not face._FACE_SLOTS.acquire(blocking=False)
    face._FACE_SLOTS.release()


def test_motor_indisponivel_libera_slot_em_todos_os_fluxos(monkeypatch):
    def unavailable(_data):
        raise face.MotorFacialIndisponivel("indisponibilidade sintetica")

    monkeypatch.setattr(face, "_analisar_face", unavailable)
    with pytest.raises(face.MotorFacialIndisponivel, match="sintetica"):
        face.validar_foto_cadastro(b"foto")
    for result in (face.validar_prova_vida(b"a", b"b", "virar_rosto"), face.comparar_rosto(b"foto", [])):
        assert result["motivo"] == "motor_indisponivel"
        assert result["erro"] == "indisponibilidade sintetica"
    assert face._FACE_SLOTS.acquire(blocking=False)
    face._FACE_SLOTS.release()


@pytest.mark.parametrize(
    "vectors,expected,chosen",
    [
        ([], "sem_foto_de_cadastro", None),
        ([(1.0, 0.0)], "reconhecido_sface", 1),
        ([(-1.0, 0.0)], "identidade_divergente", None),
        ([(0.0, 0.0)], "identidade_divergente", None),
        ([(1.0, 0.0), (0.99, 0.01)], "reconhecimento_ambiguo", None),
        ([(0.0, 1.0), (1.0, 0.0)], "reconhecido_sface", 2),
    ],
)
def test_comparacao_decide_com_similaridade_real(monkeypatch, vectors, expected, chosen):
    monkeypatch.setattr(face, "_extrair_embedding", lambda _data: analysis())
    references = [{"funcionario_id_sistema": idx, "embedding": vector} for idx, vector in enumerate(vectors, 1)]
    result = face.comparar_rosto(b"foto-sintetica", references)
    assert result["motivo"] == expected
    assert result["funcionario_id_sistema"] == chosen
    assert result["aprovado"] is (chosen is not None)
    assert result["confianca"] == (1.0 if expected in {"reconhecido_sface", "reconhecimento_ambiguo"} else 0.0)


def test_referencias_por_foto_invalidas_e_falha_do_motor(monkeypatch):
    def extract(data):
        if data == b"engine-error":
            raise face.MotorFacialIndisponivel("modelo indisponivel")
        return analysis() if data in {b"capturada", b"valida"} else analysis(ok=False, motivo="foto_invalida")

    monkeypatch.setattr(face, "_extrair_embedding", extract)
    reference = {"funcionario_id_sistema": "7", "foto_data": b"valida"}
    assert face.comparar_rosto(b"capturada", [reference])["funcionario_id_sistema"] == 7
    reference["foto_data"] = b"invalida"
    assert face.comparar_rosto(b"capturada", [reference])["motivo"] == "cadastro_facial_invalido"
    reference["foto_data"] = b"engine-error"
    result = face.comparar_rosto(b"capturada", [reference])
    assert result["motivo"] == "motor_indisponivel"
    assert result["funcionario_id_sistema"] is None
    # A interface aceita iteráveis: iterador esgotado não é uma referência inválida.
    assert face.comparar_rosto(b"capturada", iter(()))["motivo"] == "sem_foto_de_cadastro"


def test_limites_explicitos_da_comparacao(monkeypatch):
    monkeypatch.setattr(face, "_extrair_embedding", lambda _data: analysis())
    refs = [{"funcionario_id_sistema": 3, "embedding": [1, 0]}, {"funcionario_id_sistema": 4, "embedding": [0, 1]}]
    assert face.comparar_rosto(b"a", refs, threshold=1, ambiguity_margin=1)["aprovado"] is True
    assert face.comparar_rosto(b"a", refs, threshold=1.0001)["motivo"] == "identidade_divergente"
    assert face.comparar_rosto(b"a", refs, ambiguity_margin=1.0001)["motivo"] == "reconhecimento_ambiguo"


def test_recuperacao_do_motor_retry_limitado_e_encadeamento():
    calls = []

    def transient():
        calls.append(True)
        if len(calls) == 1:
            raise RuntimeError("falha transitoria")
        return "resultado"

    assert face._run_engine_operation(transient) == "resultado"
    assert len(calls) == 2
    assert face._engine_runtime == {"fingerprint": face._models_fingerprint(), "last_error": "", "recoveries": 1}

    def permanent():
        calls.append(False)
        raise ValueError("x" * 400)

    with pytest.raises(face.MotorFacialIndisponivel) as error:
        face._run_engine_operation(permanent)
    assert isinstance(error.value.__cause__, ValueError)
    assert calls.count(False) == 2
    assert face._engine_runtime["recoveries"] == 3
    assert len(face._engine_runtime["last_error"]) == 300
    assert face._engine_runtime["fingerprint"] is None

    def unavailable():
        raise face.MotorFacialIndisponivel("sem dependencias")

    with pytest.raises(face.MotorFacialIndisponivel, match="sem dependencias"):
        face._run_engine_operation(unavailable)
    assert face._engine_runtime["recoveries"] == 3


def png_image():
    pixels = ((np.indices((200, 200)).sum(axis=0) % 2) * 255).astype(np.uint8)
    image = np.repeat(pixels[:, :, None], 3, axis=2)
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    return image, encoded.tobytes()


def synthetic_face(width=100):
    return np.array([40, 40, width, 100, 65, 80, 115, 80, 90, 105, 70, 125, 110, 125, 0.99], dtype=np.float32)


@pytest.mark.parametrize("kind,expected", [("valid", "ok"), ("multiple", "multiplos_rostos"), ("small", "rosto_muito_distante"), ("empty", "rosto_invalido")])
def test_pipeline_com_imagem_sintetica_e_inferencia_controlada(monkeypatch, kind, expected):
    image, encoded = png_image()
    faces = np.array([synthetic_face(79 if kind == "small" else 100)])
    if kind == "multiple":
        faces = np.vstack([faces, faces])
    input_sizes = []
    recognizer_calls = []
    detector = SimpleNamespace(setInputSize=input_sizes.append, detect=lambda _image: (1, faces))

    def align(img, detected):
        recognizer_calls.append((img, detected))
        return img

    recognizer = SimpleNamespace(alignCrop=align, feature=lambda _image: np.array([]) if kind == "empty" else np.array([[1, 0, 0]], dtype=np.float32))
    monkeypatch.setattr(face, "_detector", lambda: detector)
    monkeypatch.setattr(face, "_recognizer", lambda: recognizer)
    result = face._analisar_face(encoded)
    assert result["motivo"] == expected
    assert input_sizes == [(200, 200)]
    if kind == "valid":
        np.testing.assert_array_equal(result["embedding"], [1, 0, 0])
        assert result["yaw_proxy"] == 0
        assert result["face_scale"] == 0.5
        assert result["sharpness"] > 15
        assert 25 < result["brightness"] < 235
        assert face.validar_foto_cadastro(encoded) == [1.0, 0.0, 0.0]
    elif kind in {"multiple", "small"}:
        assert recognizer_calls == []
    else:
        assert result["embedding"] is None
    np.testing.assert_array_equal(image, png_image()[0])


def test_fallback_detector_padding_e_imagem_quadrada(monkeypatch):
    calls = []

    def detect(img):
        calls.append(img.copy())
        return 0, None

    detector = SimpleNamespace(setInputSize=lambda _size: None, detect=detect)
    monkeypatch.setattr(face, "_detector", lambda: detector)
    image = np.ones((100, 200, 3), dtype=np.uint8)
    faces, padded = face._detectar_faces(image, np)
    assert faces is None
    assert len(calls) == 2
    assert padded.shape == (640, 640, 3)
    np.testing.assert_array_equal(padded[:100, :200], image)
    assert not padded[100:].any()
    calls.clear()
    square = np.zeros((640, 640, 3), dtype=np.uint8)
    assert face._detectar_faces(square, np)[1] is square
    assert len(calls) == 1


def test_imagem_invalida_redimensionamento_e_modelo_indisponivel(monkeypatch):
    image, encoded = png_image()
    monkeypatch.setenv("FOLHA_PONTO_FACE_MAX_DETECTION_DIMENSION", "100")
    assert face._carregar_imagem(encoded).shape == (100, 100, 3)
    monkeypatch.setenv("FOLHA_PONTO_FACE_MAX_DETECTION_DIMENSION", "0")
    assert face._carregar_imagem(encoded).shape == image.shape
    # Cabeçalho válido mas PNG sem pixels: decoder real recusa o payload.
    incomplete = encoded[:24]
    assert face._carregar_imagem(incomplete) is None
    assert face._analisar_face(b"not-an-image")["motivo"] == "foto_invalida"
    monkeypatch.setattr(face, "status_motor_facial", lambda: {"disponivel": False, "erro": "offline"})
    with pytest.raises(face.MotorFacialIndisponivel, match="offline"):
        face._analisar_face(encoded)


@pytest.mark.parametrize("payload", [b"\xff\xd8", b"\xff\xd8\xff\xff", b"\xff\xd8\xff\xe0\x00", b"\xff\xd8\xff\xc0\x00\x02", b"\xff\xd8a\xff\xd8\xff\xd9z"])
def test_jpeg_truncado_rejeitado_antes_de_decodificar(payload):
    with pytest.raises(ValueError, match="Cabeçalho JPEG"):
        face.validate_face_image_bytes(payload)


def test_opencv_import_ausente(monkeypatch):
    original_import = builtins.__import__

    def import_without_cv(name, *args, **kwargs):
        if name == "cv2":
            raise ImportError("cv2 sintetico indisponivel")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_cv)
    with pytest.raises(face.MotorFacialIndisponivel, match="Motor facial nao instalado"):
        face._opencv()


def test_status_dependencias_versoes_e_cache_desligado(monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_FACE_STATUS_CACHE_SECONDS", "0")

    def missing_version(_name):
        raise face.importlib.metadata.PackageNotFoundError

    monkeypatch.setattr(face.importlib.metadata, "version", missing_version)
    result = face.status_motor_facial()
    assert result["disponivel"] is True
    assert result["opencv_versao"] == ""
    assert result["estado"] == "configurado"
    face._engine_runtime["fingerprint"] = face._models_fingerprint()
    assert face.status_motor_facial()["estado"] == "pronto"

    def missing_spec(_name):
        raise ValueError("spec ausente")

    monkeypatch.setattr(face.importlib.util, "find_spec", missing_spec)
    assert face.status_motor_facial()["disponivel"] is False
    assert face._status_cache["value"] is None


def test_configuracao_opencv_defensiva_e_env_invalidos(monkeypatch):
    for key, function, expected in [
        ("FOLHA_PONTO_FACE_MAX_CONCURRENT", face._face_max_concurrent, 1),
        ("FOLHA_PONTO_OPENCV_THREADS", face._opencv_threads, 1),
    ]:
        monkeypatch.setenv(key, "invalido")
        assert function() == expected
    monkeypatch.setattr(face, "_opencv_runtime_configured", False)
    face._configure_opencv_runtime(SimpleNamespace())
    assert face._opencv_runtime_configured is True
    # Outro thread já configurou entre a checagem externa e a aquisição do lock.
    entered = threading.Event()
    done = []
    lock = threading.RLock()

    class ObservedLock:
        def __enter__(self):
            entered.set()
            lock.acquire()

        def __exit__(self, *_exc):
            lock.release()

    def configure():
        face._configure_opencv_runtime(SimpleNamespace())
        done.append(True)

    monkeypatch.setattr(face, "_opencv_runtime_configured", False)
    monkeypatch.setattr(face, "_ENGINE_LOCK", ObservedLock())
    with lock:
        worker = threading.Thread(target=configure)
        worker.start()
        assert entered.wait(1)
        face._opencv_runtime_configured = True
    worker.join(timeout=2)
    assert not worker.is_alive()
    assert done == [True]
