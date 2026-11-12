from typing import Any, cast
import hashlib
import json
import os
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ANDROID_ASSETLINKS_PATH = BASE_DIR / "config" / "android_assetlinks.json"
ANDROID_SHA256_PATTERN = re.compile(
    r"^(?:[0-9A-F]{2}:){31}[0-9A-F]{2}$",
    re.IGNORECASE,
)
PORTAL_APK_FILENAME_PATTERN = re.compile(
    r"^Portal-do-Funcionario-(\d+)\.(\d+)\.(\d+)-interno\.(\d+)\.apk$",
    re.IGNORECASE,
)
DEFAULT_MAX_APK_BYTES = 128 * 1024 * 1024


def _max_apk_bytes() -> int:
    try:
        return max(1, int(os.getenv("FOLHA_PONTO_MAX_APK_BYTES", str(DEFAULT_MAX_APK_BYTES))))
    except (TypeError, ValueError):
        return DEFAULT_MAX_APK_BYTES


def _apk_mime_is_valid(path: Path) -> bool:
    """APK é um ZIP; confere a assinatura antes de disponibilizar o arquivo."""
    try:
        with path.open("rb") as apk_file:
            return apk_file.read(4) in {b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"}
    except OSError:
        return False


@lru_cache(maxsize=8)
def _cached_apk_sha256(
    path_text: str,
    _size_bytes: int,
    _modified_ns: int,
    strict_mime: bool,
) -> tuple[str, str]:
    """Calcula o hash uma vez por versao fisica do APK no disco."""
    path = Path(path_text)
    if strict_mime and not _apk_mime_is_valid(path):
        return "", "mime_apk_invalido"

    digest = hashlib.sha256()
    with path.open("rb") as apk_file:
        for chunk in iter(lambda: apk_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper(), ""

ANDROID_APK_DEFINITIONS: dict[str, dict[str, Any]] = {
    "portal": {
        "label": "Portal do Funcionario",
        "env_path": "FOLHA_PONTO_ANDROID_APK_PATH",
        "env_version": "FOLHA_PONTO_ANDROID_APK_VERSION",
        "env_version_code": "FOLHA_PONTO_ANDROID_APK_VERSION_CODE",
        "env_package": "FOLHA_PONTO_ANDROID_APK_PACKAGE_ID",
        "env_responsavel": "FOLHA_PONTO_ANDROID_APK_RESPONSAVEL",
        "fallback": BASE_DIR / "runtime" / "apk" / "Portal-do-Funcionario-1.0.0-interno.8.apk",
        "version": "1.0.0-interno.8",
        "version_code": 8,
        "package_id": "com.example.folhaponto",
    },
    "ponto": {
        "label": "Kiosque Fixo",
        "env_path": "FOLHA_PONTO_ANDROID_APK_PATH_PONTO",
        "env_version": "FOLHA_PONTO_ANDROID_APK_VERSION_PONTO",
        "env_version_code": "FOLHA_PONTO_ANDROID_APK_VERSION_CODE_PONTO",
        "env_package": "FOLHA_PONTO_ANDROID_APK_PACKAGE_ID_PONTO",
        "env_responsavel": "FOLHA_PONTO_ANDROID_APK_RESPONSAVEL_PONTO",
        "fallback": BASE_DIR
        / "runtime"
        / "apk"
        / "Kiosque-Fixo-1.0.0-interno.31.apk",
        "version": "1.0.0-interno.31",
        "version_code": 31,
        "package_id": "com.example.folhaponto.ponto",
    },
}


def _resolve_project_path(configured: Any, fallback: Any) -> Path:
    path = Path(configured) if configured else Path(fallback)
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


def _latest_portal_apk_path(configured: Path, fallback: Path) -> Path:
    """Escolhe a maior versão do Portal entre o catálogo e os APKs publicados."""
    candidates: list[tuple[tuple[int, int, int, int], Path]] = []
    paths = list((BASE_DIR / "runtime" / "apk").glob("Portal-do-Funcionario-*.apk"))
    if configured not in paths:
        paths.append(configured)
    for path in paths:
        match = PORTAL_APK_FILENAME_PATTERN.fullmatch(path.name)
        if match and path.is_file():
            candidates.append((tuple(int(part) for part in match.groups()), path))
    if candidates:
        return max(candidates, key=lambda item: item[0])[1]
    return configured if configured.is_file() else fallback


def carregar_android_assetlinks() -> list[dict[str, Any]]:
    configured_path = os.getenv("FOLHA_PONTO_ANDROID_ASSETLINKS_FILE", "").strip()
    path = _resolve_project_path(configured_path, DEFAULT_ANDROID_ASSETLINKS_PATH)

    with path.open("r", encoding="utf-8") as assetlinks_file:
        payload = json.load(assetlinks_file)

    if not isinstance(payload, list) or not payload:
        raise ValueError("O arquivo assetlinks deve conter uma lista nao vazia.")

    statements = cast(list[dict[str, Any]], payload)
    for statement in statements:
        target = cast(dict[str, Any], statement.get("target") or {})
        raw_fingerprints = target.get("sha256_cert_fingerprints")
        if not isinstance(raw_fingerprints, list):
            raise ValueError("Configuracao Android Asset Links invalida.")
        fingerprints = cast(list[Any], raw_fingerprints)
        if (
            target.get("namespace") != "android_app"
            or not target.get("package_name")
            or not fingerprints
            or any(
                not isinstance(value, str)
                or not ANDROID_SHA256_PATTERN.fullmatch(value)
                for value in fingerprints
            )
        ):
            raise ValueError("Configuracao Android Asset Links invalida.")
    return statements


def android_apk_info(apk_type: str = "portal") -> dict[str, object]:
    apk_type = str(apk_type or "portal").strip().lower()
    if apk_type not in ANDROID_APK_DEFINITIONS:
        raise ValueError("Tipo de APK invalido.")

    definition = ANDROID_APK_DEFINITIONS[apk_type]
    configured_path = os.getenv(definition["env_path"], "").strip()
    fallback_path = cast(Path, definition["fallback"])
    path = _resolve_project_path(configured_path, fallback_path)
    if apk_type == "portal":
        path = _latest_portal_apk_path(path, fallback_path)
    portal_match = (
        PORTAL_APK_FILENAME_PATTERN.fullmatch(path.name) if apk_type == "portal" else None
    )
    detected_version = (
        f"{portal_match[1]}.{portal_match[2]}.{portal_match[3]}-interno.{portal_match[4]}"
        if portal_match else str(definition["version"])
    )
    version = (
        detected_version if portal_match
        else os.getenv(definition["env_version"], detected_version).strip()
    )
    try:
        version_code = int(
            portal_match[4] if portal_match else os.getenv(
                definition["env_version_code"], str(definition["version_code"])
            )
        )
    except (TypeError, ValueError):
        version_code = int(definition["version_code"])
    package_id = os.getenv(definition["env_package"], definition["package_id"]).strip()
    responsavel = os.getenv(definition["env_responsavel"], "sistema interno").strip()

    info: dict[str, object] = {
        "id": apk_type,
        "label": definition["label"],
        "available": False,
        "exists": False,
        "is_file": False,
        "filename": path.name,
        "path": path,
        "path_text": str(path),
        "version": version,
        "version_code": version_code,
        "package_id": package_id,
        "responsavel": responsavel or "sistema interno",
        "publicado_em": "",
        "modified_at": "",
        "size_bytes": 0,
        "size_mb": "0,00",
        "sha256": "",
    }
    if not path.is_file():
        return info

    try:
        stat = path.stat()
    except OSError:
        return info
    if stat.st_size > _max_apk_bytes():
        info["error"] = "apk_excede_limite"
        info["size_bytes"] = stat.st_size
        return info
    strict_mime = str(os.getenv("FOLHA_PONTO_STRICT_APK_MIME", "")).lower() in {
        "1", "true", "yes", "on"
    } or str(os.getenv("FLASK_ENV", "")).lower() == "production"
    try:
        digest, validation_error = _cached_apk_sha256(
            str(path.resolve()),
            stat.st_size,
            stat.st_mtime_ns,
            strict_mime,
        )
    except OSError:
        return info
    if validation_error:
        info["error"] = validation_error
        info["size_bytes"] = stat.st_size
        return info

    modified_at = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")
    info.update(
        available=True,
        exists=True,
        is_file=True,
        size_bytes=stat.st_size,
        size_mb=f"{stat.st_size / (1024 * 1024):.2f}".replace(".", ","),
        sha256=digest,
        publicado_em=modified_at,
        modified_at=modified_at,
    )
    return info


def android_apk_publicados() -> dict[str, dict[str, object]]:
    return {
        apk_type: android_apk_info(apk_type)
        for apk_type in sorted(ANDROID_APK_DEFINITIONS)
    }


def serializar_android_apk_info(info: Any) -> dict[str, Any]:
    data = cast(dict[str, Any], dict(info or {}))
    data.pop("path", None)
    return data
