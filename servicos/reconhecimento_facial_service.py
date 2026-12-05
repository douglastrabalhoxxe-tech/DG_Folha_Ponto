import contextlib
import copy
import hashlib
import importlib.metadata
import importlib.util
import os
import threading
import time
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

from nucleo import paths

BASE_DIR = Path(__file__).resolve().parent.parent
MODELOS_DIR = Path(
    os.getenv("FOLHA_PONTO_FACE_MODELS_DIR", str(paths.data_path("modelos_face")))
).resolve()
DETECTOR_MODEL = MODELOS_DIR / "face_detection_yunet_2023mar.onnx"
RECOGNIZER_MODEL = MODELOS_DIR / "face_recognition_sface_2021dec.onnx"

# O limiar oficial do SFace para LFW e 0.363. O ponto usa um valor mais
# conservador para reduzir falso positivo em um fluxo trabalhista.
DEFAULT_COSINE_THRESHOLD = 0.45
DEFAULT_AMBIGUITY_MARGIN = 0.08
DEFAULT_MAX_DETECTION_DIMENSION = 640
MAX_FACE_IMAGE_BYTES = 2_500_000
MAX_FACE_IMAGE_DIMENSION = 8_000
MAX_FACE_IMAGE_PIXELS = 16_000_000
_ENGINE_LOCK = threading.RLock()
_status_cache: dict[str, Any] = {"expires_at": 0.0, "value": None}
_opencv_runtime_configured = False
_engine_runtime: dict[str, Any] = {
    "fingerprint": None,
    "last_error": "",
    "recoveries": 0,
}


def _face_max_concurrent():
    try:
        return max(1, int(os.getenv("FOLHA_PONTO_FACE_MAX_CONCURRENT", "1")))
    except ValueError:
        return 1


def _face_queue_timeout_seconds():
    try:
        return max(0.5, float(os.getenv("FOLHA_PONTO_FACE_QUEUE_TIMEOUT", "8")))
    except ValueError:
        return 8.0


# Limita quantas requisicoes faciais ocupam threads Waitress ao mesmo tempo.
_FACE_SLOTS = threading.BoundedSemaphore(_face_max_concurrent())


class MotorFacialIndisponivel(RuntimeError):
    pass


class MotorFacialOcupado(RuntimeError):
    pass


def _acquire_face_slot():
    if not _FACE_SLOTS.acquire(timeout=_face_queue_timeout_seconds()):
        raise MotorFacialOcupado(
            "Reconhecimento facial ocupado. Tente novamente em instantes."
        )


def _release_face_slot():
    # release extra nao deve derrubar o processo
    with contextlib.suppress(ValueError):
        _FACE_SLOTS.release()


def _opencv_threads():
    try:
        return max(1, int(os.getenv("FOLHA_PONTO_OPENCV_THREADS", "1")))
    except ValueError:
        return 1


def _configure_opencv_runtime(cv2: Any):
    global _opencv_runtime_configured
    if _opencv_runtime_configured:
        return
    with _ENGINE_LOCK:
        if _opencv_runtime_configured:
            return
        with contextlib.suppress(AttributeError, TypeError, ValueError):
            cv2.setNumThreads(_opencv_threads())
        with contextlib.suppress(AttributeError, TypeError):
            cv2.ocl.setUseOpenCL(False)
        _opencv_runtime_configured = True


def _opencv():
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise MotorFacialIndisponivel(
            "Motor facial nao instalado. Execute o instalador do reconhecimento facial."
        ) from exc
    _configure_opencv_runtime(cv2)
    return cv2, np


def _status_cache_ttl_seconds():
    try:
        return max(0.0, float(os.getenv("FOLHA_PONTO_FACE_STATUS_CACHE_SECONDS", "10")))
    except ValueError:
        return 10.0


def _status_motor_facial_uncached() -> dict[str, Any]:
    faltantes = [
        str(path) for path in (DETECTOR_MODEL, RECOGNIZER_MODEL) if not path.is_file()
    ]
    try:
        cv2_instalado = importlib.util.find_spec("cv2") is not None
        numpy_instalado = importlib.util.find_spec("numpy") is not None
    except (ImportError, ValueError):
        cv2_instalado = False
        numpy_instalado = False
    if not cv2_instalado or not numpy_instalado:
        return {
            "disponivel": False,
            "erro": "Motor facial nao instalado. Execute o instalador do reconhecimento facial.",
            "faltantes": faltantes,
        }
    versao = ""
    for package_name in (
        "opencv-contrib-python-headless",
        "opencv-contrib-python",
        "opencv-python-headless",
        "opencv-python",
    ):
        try:
            versao = importlib.metadata.version(package_name)
            break
        except importlib.metadata.PackageNotFoundError:
            continue
    if faltantes:
        return {
            "disponivel": False,
            "erro": "Modelos do reconhecimento facial nao encontrados.",
            "faltantes": faltantes,
            "opencv_versao": versao,
        }
    return {
        "disponivel": True,
        "erro": "",
        "faltantes": [],
        "opencv_versao": versao,
        "estado": (
            "pronto"
            if _engine_runtime["fingerprint"] == _models_fingerprint()
            else "configurado"
        ),
        "recuperacoes": int(_engine_runtime["recoveries"]),
    }


def status_motor_facial(force: Any = False) -> dict[str, Any]:
    ttl_seconds = _status_cache_ttl_seconds()
    now = time.monotonic()
    if not force and ttl_seconds > 0:
        with _ENGINE_LOCK:
            cached = _status_cache["value"]
            if cached is not None and _status_cache["expires_at"] > now:
                return copy.deepcopy(cached)

    status = _status_motor_facial_uncached()
    if ttl_seconds > 0:
        with _ENGINE_LOCK:
            _status_cache["value"] = copy.deepcopy(status)
            _status_cache["expires_at"] = now + ttl_seconds
    return status


def _encoded_image_dimensions(data: bytes) -> tuple[int, int] | None:
    """Lê dimensões do cabeçalho sem descomprimir a imagem."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        if len(data) < 24 or data[12:16] != b"IHDR":
            raise ValueError("Cabeçalho PNG inválido.")
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        return width, height

    if not data.startswith(b"\xff\xd8"):
        return None

    sof_markers = {
        *range(0xC0, 0xC4),
        *range(0xC5, 0xC8),
        *range(0xC9, 0xCC),
        *range(0xCD, 0xD0),
    }
    offset = 2
    while offset + 1 < len(data):
        if data[offset] != 0xFF:
            offset += 1
            continue
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset >= len(data):
            break
        marker = data[offset]
        offset += 1
        if marker in {0xD8, 0xD9}:
            continue
        if offset + 2 > len(data):
            break
        segment_length = int.from_bytes(data[offset : offset + 2], "big")
        if segment_length < 2 or offset + segment_length > len(data):
            raise ValueError("Cabeçalho JPEG inválido.")
        if marker in sof_markers:
            if segment_length < 7:
                raise ValueError("Cabeçalho JPEG inválido.")
            height = int.from_bytes(data[offset + 3 : offset + 5], "big")
            width = int.from_bytes(data[offset + 5 : offset + 7], "big")
            return width, height
        offset += segment_length
    raise ValueError("Cabeçalho JPEG sem dimensões.")


def validate_face_image_bytes(data: bytes | bytearray) -> None:
    """Rejeita payloads grandes ou dimensões abusivas antes do imdecode."""
    if not data:
        raise ValueError("Imagem vazia.")
    if len(data) > MAX_FACE_IMAGE_BYTES:
        raise ValueError("Imagem muito grande.")
    dimensions = _encoded_image_dimensions(bytes(data))
    if dimensions is None:
        raise ValueError("Formato de imagem não suportado.")
    width, height = dimensions
    if (
        width <= 0
        or height <= 0
        or width > MAX_FACE_IMAGE_DIMENSION
        or height > MAX_FACE_IMAGE_DIMENSION
        or width * height > MAX_FACE_IMAGE_PIXELS
    ):
        raise ValueError("Dimensões de imagem não permitidas.")


def _carregar_imagem(data: Any):
    if not isinstance(data, (bytes, bytearray)) or not data:
        return None
    try:
        validate_face_image_bytes(data)
    except ValueError:
        return None
    cv2, np = _opencv()
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        return None
    height, width = image.shape[:2]
    max_dimension = max(height, width)
    target_dimension = int(
        os.getenv(
            "FOLHA_PONTO_FACE_MAX_DETECTION_DIMENSION",
            DEFAULT_MAX_DETECTION_DIMENSION,
        )
    )
    if target_dimension > 0 and max_dimension > target_dimension:
        scale = target_dimension / float(max_dimension)
        image = cv2.resize(
            image,
            (max(1, int(width * scale)), max(1, int(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    return image


def _model_fingerprint(path: Path) -> tuple[str, int, int]:
    stat = path.stat()
    return str(path.resolve()), int(stat.st_size), int(stat.st_mtime_ns)


def _models_fingerprint() -> tuple[tuple[str, int, int], tuple[str, int, int]]:
    return _model_fingerprint(DETECTOR_MODEL), _model_fingerprint(RECOGNIZER_MODEL)


@lru_cache(maxsize=1)
def _detector_cached(
    fingerprint: tuple[tuple[str, int, int], tuple[str, int, int]],
):
    del fingerprint
    cv2, _np = _opencv()
    return cv2.FaceDetectorYN.create(
        str(DETECTOR_MODEL),
        "",
        (320, 320),
        score_threshold=0.90,
        nms_threshold=0.30,
        top_k=5000,
    )


@lru_cache(maxsize=1)
def _recognizer_cached(
    fingerprint: tuple[tuple[str, int, int], tuple[str, int, int]],
):
    del fingerprint
    cv2, _np = _opencv()
    return cv2.FaceRecognizerSF.create(str(RECOGNIZER_MODEL), "")


def _detector():
    return _detector_cached(_models_fingerprint())


def _recognizer():
    return _recognizer_cached(_models_fingerprint())


def _reset_engine_unlocked(error: BaseException | None = None) -> None:
    _detector_cached.cache_clear()
    _recognizer_cached.cache_clear()
    _engine_runtime["fingerprint"] = None
    if error is not None:
        _engine_runtime["last_error"] = str(error)[:300]
        _engine_runtime["recoveries"] = int(_engine_runtime["recoveries"]) + 1


def _run_engine_operation(operation: Callable[[], Any]) -> Any:
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            with _ENGINE_LOCK:
                result = operation()
                _engine_runtime["fingerprint"] = _models_fingerprint()
                _engine_runtime["last_error"] = ""
                return result
        except MotorFacialIndisponivel:
            raise
        except Exception as exc:
            last_error = exc
            with _ENGINE_LOCK:
                _reset_engine_unlocked(exc)
            if attempt == 0:
                continue
    raise MotorFacialIndisponivel(
        "Motor facial reinicializado, mas ainda indisponivel. Tente novamente."
    ) from last_error


def _detectar_faces(image: Any, np: Any) -> tuple[Any, Any]:
    height, width = image.shape[:2]

    def operation() -> tuple[Any, Any]:
        detection_image = image
        detector = _detector()
        detector.setInputSize((width, height))
        _retval, faces = detector.detect(image)
        # O runtime Web do quiosque executa o YuNet em uma entrada quadrada
        # 640x640. Repetimos esse enquadramento quando a imagem original nao
        # produz deteccao, mantendo os dois runtimes coerentes.
        if faces is None or len(faces) == 0:
            input_size = max(DEFAULT_MAX_DETECTION_DIMENSION, width, height)
            if input_size > 0 and (width != input_size or height != input_size):
                detection_image = np.zeros(
                    (input_size, input_size, image.shape[2]),
                    dtype=image.dtype,
                )
                detection_image[:height, :width] = image
                detector.setInputSize((input_size, input_size))
                _retval, faces = detector.detect(detection_image)
        return faces, detection_image

    return _run_engine_operation(operation)


def _extrair_feature(detection_image: Any, face: Any) -> tuple[Any, Any]:
    def operation() -> tuple[Any, Any]:
        recognizer = _recognizer()
        aligned = recognizer.alignCrop(detection_image, face)
        return aligned, recognizer.feature(aligned)

    return _run_engine_operation(operation)


def _analisar_face(data: Any) -> dict[str, Any]:
    status = status_motor_facial()
    if not status["disponivel"]:
        raise MotorFacialIndisponivel(status["erro"])

    cv2, _np = _opencv()
    image = _carregar_imagem(data)
    if image is None:
        return {"ok": False, "motivo": "foto_invalida", "embedding": None}

    faces, detection_image = _detectar_faces(image, _np)
    if faces is None or len(faces) == 0:
        return {"ok": False, "motivo": "rosto_nao_detectado", "embedding": None}
    total_faces = len(faces)
    if total_faces != 1:
        return {"ok": False, "motivo": "multiplos_rostos", "embedding": None}

    face = faces[0]
    face_width = float(face[2])
    face_height = float(face[3])
    if min(face_width, face_height) < 80:
        return {"ok": False, "motivo": "rosto_muito_distante", "embedding": None}

    aligned, embedding = _extrair_feature(detection_image, face)
    if embedding is None or embedding.size == 0:
        return {"ok": False, "motivo": "rosto_invalido", "embedding": None}
    first_eye_x = float(face[4])
    second_eye_x = float(face[6])
    eye_distance = max(abs(second_eye_x - first_eye_x), 1.0)
    eye_center_x = (first_eye_x + second_eye_x) / 2.0
    nose_x = float(face[8])
    yaw_proxy = (nose_x - eye_center_x) / eye_distance
    detection_height, detection_width = detection_image.shape[:2]
    face_scale = (
        (face_width * face_height) / float(detection_width * detection_height)
    ) ** 0.5
    gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())
    return {
        "ok": True,
        "motivo": "ok",
        "embedding": embedding.flatten(),
        "yaw_proxy": yaw_proxy,
        "face_scale": face_scale,
        "sharpness": sharpness,
        "brightness": brightness,
    }


def _extrair_embedding(data: Any) -> dict[str, Any]:
    result = _analisar_face(data)
    return {
        "ok": result["ok"],
        "motivo": result["motivo"],
        "embedding": result.get("embedding"),
    }


def _cosine_similarity(first: Any, second: Any) -> float:
    _cv2, np = _opencv()
    first = np.asarray(first, dtype=np.float32).reshape(-1)
    second = np.asarray(second, dtype=np.float32).reshape(-1)
    denominator = float(np.linalg.norm(first) * np.linalg.norm(second))
    if denominator <= 0:
        return 0.0
    return float(np.dot(first, second) / denominator)


def validar_foto_cadastro(data: Any) -> list[float]:
    _acquire_face_slot()
    try:
        try:
            result = _extrair_embedding(data)
        except MotorFacialIndisponivel:
            raise
        if not result["ok"]:
            mensagens = {
                "foto_invalida": "A foto de cadastro e invalida.",
                "rosto_nao_detectado": "Nenhum rosto foi detectado na foto de cadastro.",
                "multiplos_rostos": "A foto de cadastro deve conter somente um rosto.",
                "rosto_muito_distante": "Aproxime o rosto para fazer o cadastro facial.",
                "rosto_invalido": "Nao foi possivel processar o rosto da foto de cadastro.",
            }
            raise ValueError(
                mensagens.get(result["motivo"], "Foto de cadastro facial invalida.")
            )
        return [float(value) for value in result["embedding"]]
    finally:
        _release_face_slot()


def validar_prova_vida(
    foto_frontal: Any, foto_movimento: Any, acao: Any
) -> dict[str, Any]:
    if not foto_frontal or not foto_movimento:
        return {"ok": False, "motivo": "prova_vida_incompleta", "confianca": 0.0}
    if hashlib.sha256(foto_frontal).digest() == hashlib.sha256(foto_movimento).digest():
        return {"ok": False, "motivo": "quadros_identicos", "confianca": 0.0}

    try:
        _acquire_face_slot()
    except MotorFacialOcupado as exc:
        return {
            "ok": False,
            "motivo": "motor_ocupado",
            "confianca": 0.0,
            "erro": str(exc),
        }

    try:
        try:
            frontal = _analisar_face(foto_frontal)
            movimento = _analisar_face(foto_movimento)
        except MotorFacialIndisponivel as exc:
            return {
                "ok": False,
                "motivo": "motor_indisponivel",
                "confianca": 0.0,
                "erro": str(exc),
            }
        if not frontal["ok"]:
            return {
                "ok": False,
                "motivo": f"frontal_{frontal['motivo']}",
                "confianca": 0.0,
            }
        if not movimento["ok"]:
            return {
                "ok": False,
                "motivo": f"movimento_{movimento['motivo']}",
                "confianca": 0.0,
            }

        mesma_pessoa = _cosine_similarity(
            frontal["embedding"],
            movimento["embedding"],
        )
        if mesma_pessoa < DEFAULT_COSINE_THRESHOLD:
            return {
                "ok": False,
                "motivo": "pessoas_diferentes_na_prova_vida",
                "confianca": round(max(0.0, mesma_pessoa), 4),
            }
        if abs(float(frontal["yaw_proxy"])) > 0.45:
            return {
                "ok": False,
                "motivo": "posicao_frontal_invalida",
                "confianca": round(mesma_pessoa, 4),
            }
        if min(float(frontal["sharpness"]), float(movimento["sharpness"])) < 15.0:
            return {
                "ok": False,
                "motivo": "imagem_desfocada",
                "confianca": round(mesma_pessoa, 4),
            }
        brightness_values = (
            float(frontal["brightness"]),
            float(movimento["brightness"]),
        )
        if min(brightness_values) < 25.0 or max(brightness_values) > 235.0:
            return {
                "ok": False,
                "motivo": "iluminacao_inadequada",
                "confianca": round(mesma_pessoa, 4),
            }

        if acao == "aproximar_rosto":
            movement_score = float(movimento["face_scale"]) / max(
                float(frontal["face_scale"]), 0.0001
            )
            passed = movement_score >= 1.15
        elif acao == "virar_rosto":
            movement_score = abs(
                float(movimento["yaw_proxy"]) - float(frontal["yaw_proxy"])
            )
            passed = movement_score >= 0.16
        else:
            return {
                "ok": False,
                "motivo": "desafio_invalido",
                "confianca": round(mesma_pessoa, 4),
            }

        if not passed:
            return {
                "ok": False,
                "motivo": "movimento_nao_confirmado",
                "confianca": round(mesma_pessoa, 4),
                "movimento": round(movement_score, 4),
            }
        return {
            "ok": True,
            "motivo": "prova_vida_aprovada",
            "confianca": round(min(1.0, max(0.0, mesma_pessoa)), 4),
            "movimento": round(movement_score, 4),
            "foto_frontal_embedding": frontal["embedding"],
        }
    finally:
        _release_face_slot()


def comparar_rosto(
    foto_capturada: Any,
    referencias: Any,
    threshold: Any = None,
    ambiguity_margin: Any = None,
) -> dict[str, Any]:
    threshold = float(
        threshold
        if threshold is not None
        else os.getenv("FOLHA_PONTO_FACE_COSINE_THRESHOLD", DEFAULT_COSINE_THRESHOLD)
    )
    ambiguity_margin = float(
        ambiguity_margin
        if ambiguity_margin is not None
        else os.getenv("FOLHA_PONTO_FACE_AMBIGUITY_MARGIN", DEFAULT_AMBIGUITY_MARGIN)
    )
    try:
        _acquire_face_slot()
    except MotorFacialOcupado as exc:
        return {
            "aprovado": False,
            "motivo": "motor_ocupado",
            "confianca": 0.0,
            "funcionario_id_sistema": None,
            "erro": str(exc),
        }

    try:
        return _comparar_rosto_locked(
            foto_capturada,
            referencias,
            threshold=threshold,
            ambiguity_margin=ambiguity_margin,
        )
    finally:
        _release_face_slot()


def _comparar_rosto_locked(
    foto_capturada: Any,
    referencias: Any,
    threshold: Any,
    ambiguity_margin: Any,
) -> dict[str, Any]:
    try:
        captured = _extrair_embedding(foto_capturada)
    except MotorFacialIndisponivel as exc:
        return {
            "aprovado": False,
            "motivo": "motor_indisponivel",
            "confianca": 0.0,
            "funcionario_id_sistema": None,
            "erro": str(exc),
        }
    if not captured["ok"]:
        return {
            "aprovado": False,
            "motivo": captured["motivo"],
            "confianca": 0.0,
            "funcionario_id_sistema": None,
        }
    if not referencias:
        return {
            "aprovado": False,
            "motivo": "sem_foto_de_cadastro",
            "confianca": 0.0,
            "funcionario_id_sistema": None,
        }

    scores: list[tuple[float, int]] = []
    invalid_references = 0
    for referencia in referencias:
        reference_embedding = referencia.get("embedding")
        if reference_embedding is None:
            try:
                reference = _extrair_embedding(referencia.get("foto_data"))
            except MotorFacialIndisponivel as exc:
                return {
                    "aprovado": False,
                    "motivo": "motor_indisponivel",
                    "confianca": 0.0,
                    "funcionario_id_sistema": None,
                    "erro": str(exc),
                }
            if not reference["ok"]:
                invalid_references += 1
                continue
            reference_embedding = reference["embedding"]
        score = _cosine_similarity(captured["embedding"], reference_embedding)
        scores.append((score, int(referencia["funcionario_id_sistema"])))

    if not scores:
        motivo = (
            "cadastro_facial_invalido" if invalid_references else "sem_foto_de_cadastro"
        )
        return {
            "aprovado": False,
            "motivo": motivo,
            "confianca": 0.0,
            "funcionario_id_sistema": None,
        }

    scores.sort(reverse=True)
    best_score, best_funcionario_id = scores[0]
    second_score = scores[1][0] if len(scores) > 1 else None
    if best_score < threshold:
        return {
            "aprovado": False,
            "motivo": "identidade_divergente",
            "confianca": round(max(0.0, best_score), 4),
            "funcionario_id_sistema": None,
        }
    if second_score is not None and best_score - second_score < ambiguity_margin:
        return {
            "aprovado": False,
            "motivo": "reconhecimento_ambiguo",
            "confianca": round(max(0.0, best_score), 4),
            "funcionario_id_sistema": None,
        }
    return {
        "aprovado": True,
        "motivo": "reconhecido_sface",
        "confianca": round(min(1.0, max(0.0, best_score)), 4),
        "funcionario_id_sistema": best_funcionario_id,
    }
