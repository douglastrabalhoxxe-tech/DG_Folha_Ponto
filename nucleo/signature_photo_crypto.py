"""Envelope cifrado e versionado para fotos de aceite do espelho.

O modulo nao migra arquivos legados. Novas fotos usam AES-256-GCM; arquivos
JPEG/PNG antigos continuam legiveis somente depois de validar assinatura e
SHA-256 contra o registro esperado no banco.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_KEYRING_PATH = BASE_DIR / "config" / "segredos" / "fotos_faciais.keys.json"
DEFAULT_PHOTO_ROOT = BASE_DIR / "dados" / "assinaturas_espelho"
LOGICAL_PHOTO_PREFIX = "dados/assinaturas_espelho"

ENVELOPE_MAGIC = b"FPAE\x00\x01"
ENVELOPE_VERSION = 1
KEYRING_VERSION = 1
MAX_PLAINTEXT_BYTES = 2_500_000
MAX_ENVELOPE_BYTES = 3_000_000
_MAX_HEADER_BYTES = 4096
_KEY_CHECK_CONTEXT = b"folha-ponto:signature-photo-key-check:v1"
_PURPOSE = "assinatura_espelho_foto"


class SignaturePhotoError(RuntimeError):
    """Falha segura ao persistir ou ler uma foto de aceite."""


class SignaturePhotoKeyError(SignaturePhotoError):
    """Keyring ausente, invalido ou sem a versao solicitada."""


class SignaturePhotoIntegrityError(SignaturePhotoError):
    """Envelope, contexto ou arquivo legado nao passou na integridade."""


@dataclass(frozen=True)
class SignaturePhotoContent:
    data: bytes
    mimetype: str
    encrypted: bool
    envelope_version: int | None = None


@dataclass(frozen=True)
class _Keyring:
    active_key_id: str
    keys: dict[str, bytes]


def signature_photo_keyring_path() -> Path:
    configured = str(os.getenv("FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE") or "").strip()
    return Path(configured).expanduser().resolve() if configured else DEFAULT_KEYRING_PATH


def signature_photo_storage_root() -> Path:
    configured = str(os.getenv("FOLHA_PONTO_SIGNATURE_PHOTO_DIR") or "").strip()
    return Path(configured).expanduser().resolve() if configured else DEFAULT_PHOTO_ROOT


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64decode(value: object, *, label: str) -> bytes:
    text = str(value or "").strip()
    try:
        return base64.b64decode(
            text + ("=" * (-len(text) % 4)),
            altchars=b"-_",
            validate=True,
        )
    except (binascii.Error, ValueError, TypeError) as exc:
        raise SignaturePhotoKeyError(f"Campo invalido no keyring: {label}.") from exc


def _key_check(key: bytes) -> bytes:
    return hmac.new(key, _KEY_CHECK_CONTEXT, hashlib.sha256).digest()


def _load_keyring(path: Path | None = None) -> _Keyring:
    keyring_path = (path or signature_photo_keyring_path()).resolve()
    try:
        raw_text = keyring_path.read_text(encoding="utf-8")
        parsed: object = json.loads(raw_text)
    except FileNotFoundError as exc:
        raise SignaturePhotoKeyError(
            "Chave das fotos faciais nao provisionada."
        ) from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SignaturePhotoKeyError(
            "Nao foi possivel carregar a chave das fotos faciais."
        ) from exc

    if not isinstance(parsed, dict):
        raise SignaturePhotoKeyError("Formato invalido do keyring facial.")
    payload = cast(dict[str, object], parsed)
    try:
        keyring_version = int(str(payload.get("version") or 0))
    except (TypeError, ValueError) as exc:
        raise SignaturePhotoKeyError("Versao do keyring facial invalida.") from exc
    if keyring_version != KEYRING_VERSION:
        raise SignaturePhotoKeyError("Versao do keyring facial nao suportada.")

    active_key_id = str(payload.get("active_key_id") or "").strip()
    raw_keys = payload.get("keys")
    if not active_key_id or not isinstance(raw_keys, dict):
        raise SignaturePhotoKeyError("Keyring facial incompleto.")

    keys: dict[str, bytes] = {}
    for raw_key_id, raw_entry in cast(dict[object, object], raw_keys).items():
        key_id = str(raw_key_id or "").strip()
        if not key_id or not isinstance(raw_entry, dict):
            raise SignaturePhotoKeyError("Entrada invalida no keyring facial.")
        entry = cast(dict[str, object], raw_entry)
        key = _b64decode(entry.get("material"), label="material")
        check = _b64decode(entry.get("check"), label="check")
        if len(key) != 32 or not hmac.compare_digest(_key_check(key), check):
            raise SignaturePhotoKeyError("Verificacao do keyring facial falhou.")
        keys[key_id] = key

    if active_key_id not in keys:
        raise SignaturePhotoKeyError("Chave facial ativa nao encontrada.")
    return _Keyring(active_key_id=active_key_id, keys=keys)


def provision_signature_photo_keyring(
    path: Path | None = None,
    *,
    photo_root: Path | None = None,
) -> tuple[Path, str]:
    """Cria uma unica vez o keyring; nunca substitui chave existente/perdida."""
    keyring_path = (path or signature_photo_keyring_path()).resolve()
    if keyring_path.exists():
        loaded = _load_keyring(keyring_path)
        return keyring_path, loaded.active_key_id

    storage_root = (photo_root or signature_photo_storage_root()).resolve()
    if storage_root.exists() and any(storage_root.rglob("*.fpae")):
        raise SignaturePhotoKeyError(
            "Existem fotos cifradas, mas o keyring facial esta ausente. "
            "Restaure a chave pelo backup; uma chave nova nao sera criada."
        )

    key = secrets.token_bytes(32)
    key_id = (
        "foto-"
        + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + secrets.token_hex(4)
    )
    payload: dict[str, object] = {
        "format": "folha-ponto-signature-photo-keyring",
        "version": KEYRING_VERSION,
        "active_key_id": key_id,
        "keys": {
            key_id: {
                "algorithm": "AES-256-GCM",
                "material": _b64encode(key),
                "check": _b64encode(_key_check(key)),
            }
        },
    }
    keyring_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor: int | None = None
    created_by_this_call = False
    try:
        descriptor = os.open(
            str(keyring_path),
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
        created_by_this_call = True
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            descriptor = None
            json.dump(payload, handle, ensure_ascii=True, sort_keys=True, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(keyring_path, 0o600)
        loaded = _load_keyring(keyring_path)
        return keyring_path, loaded.active_key_id
    except FileExistsError:
        loaded = _load_keyring(keyring_path)
        return keyring_path, loaded.active_key_id
    except Exception:
        if descriptor is not None:
            os.close(descriptor)
        if created_by_this_call:
            try:
                keyring_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def _canonical_json(payload: dict[str, object]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _validate_digest(expected_hash: object) -> str:
    digest = str(expected_hash or "").strip().lower()
    if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        raise SignaturePhotoIntegrityError("Hash esperado da foto e invalido.")
    return digest


def _external_context(
    *,
    key_id: str,
    mimetype: str,
    funcionario_id: int,
    mes: int,
    ano: int,
    foto_hash: str,
    logical_path: str,
) -> bytes:
    return _canonical_json(
        {
            "purpose": _PURPOSE,
            "envelope_version": ENVELOPE_VERSION,
            "key_id": key_id,
            "mimetype": mimetype,
            "funcionario_id": int(funcionario_id),
            "mes": int(mes),
            "ano": int(ano),
            "foto_hash": foto_hash,
            "logical_path": logical_path,
        }
    )


def _authenticated_data(header: bytes, context: bytes) -> bytes:
    return ENVELOPE_MAGIC + len(header).to_bytes(4, "big") + header + b"\x00" + context


def _detect_image_mimetype(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    raise SignaturePhotoIntegrityError("Conteudo da foto nao e JPEG nem PNG valido.")


def encrypt_signature_photo(
    data: bytes,
    *,
    mimetype: str,
    funcionario_id: int,
    mes: int,
    ano: int,
    foto_hash: object,
    logical_path: str,
    keyring_path: Path | None = None,
) -> bytes:
    if not data or len(data) > MAX_PLAINTEXT_BYTES:
        raise SignaturePhotoIntegrityError("Tamanho da foto fora do limite permitido.")
    digest = _validate_digest(foto_hash)
    actual_digest = hashlib.sha256(data).hexdigest()
    if not hmac.compare_digest(actual_digest, digest):
        raise SignaturePhotoIntegrityError("Hash da foto nao confere antes da cifra.")
    detected_mimetype = _detect_image_mimetype(data)
    if detected_mimetype != mimetype:
        raise SignaturePhotoIntegrityError("Tipo declarado da foto nao confere.")

    keyring = _load_keyring(keyring_path)
    nonce = secrets.token_bytes(12)
    header = _canonical_json(
        {
            "algorithm": "AES-256-GCM",
            "key_id": keyring.active_key_id,
            "mimetype": mimetype,
            "nonce": _b64encode(nonce),
            "plaintext_size": len(data),
            "version": ENVELOPE_VERSION,
        }
    )
    context = _external_context(
        key_id=keyring.active_key_id,
        mimetype=mimetype,
        funcionario_id=funcionario_id,
        mes=mes,
        ano=ano,
        foto_hash=digest,
        logical_path=logical_path,
    )
    ciphertext = AESGCM(keyring.keys[keyring.active_key_id]).encrypt(
        nonce,
        data,
        _authenticated_data(header, context),
    )
    envelope = ENVELOPE_MAGIC + len(header).to_bytes(4, "big") + header + ciphertext
    if len(envelope) > MAX_ENVELOPE_BYTES:
        raise SignaturePhotoIntegrityError("Envelope facial excedeu o limite seguro.")
    return envelope


def decrypt_signature_photo_envelope(
    envelope: bytes,
    *,
    funcionario_id: int,
    mes: int,
    ano: int,
    foto_hash: object,
    logical_path: str,
    keyring_path: Path | None = None,
) -> SignaturePhotoContent:
    if len(envelope) > MAX_ENVELOPE_BYTES or not envelope.startswith(ENVELOPE_MAGIC):
        raise SignaturePhotoIntegrityError("Envelope facial invalido.")
    prefix_size = len(ENVELOPE_MAGIC)
    if len(envelope) < prefix_size + 4:
        raise SignaturePhotoIntegrityError("Envelope facial truncado.")
    header_size = int.from_bytes(envelope[prefix_size : prefix_size + 4], "big")
    header_start = prefix_size + 4
    header_end = header_start + header_size
    if header_size <= 0 or header_size > _MAX_HEADER_BYTES or header_end >= len(envelope):
        raise SignaturePhotoIntegrityError("Cabecalho do envelope facial invalido.")
    header_bytes = envelope[header_start:header_end]
    ciphertext = envelope[header_end:]
    try:
        parsed: object = json.loads(header_bytes.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise SignaturePhotoIntegrityError("Cabecalho do envelope facial corrompido.") from exc
    if not isinstance(parsed, dict):
        raise SignaturePhotoIntegrityError("Cabecalho do envelope facial invalido.")
    header = cast(dict[str, object], parsed)

    try:
        envelope_version = int(str(header.get("version") or 0))
    except (TypeError, ValueError) as exc:
        raise SignaturePhotoIntegrityError(
            "Versao do envelope facial invalida."
        ) from exc
    if (
        envelope_version != ENVELOPE_VERSION
        or str(header.get("algorithm") or "") != "AES-256-GCM"
    ):
        raise SignaturePhotoIntegrityError("Versao ou algoritmo facial nao suportado.")
    key_id = str(header.get("key_id") or "").strip()
    mimetype = str(header.get("mimetype") or "").strip()
    if mimetype not in {"image/jpeg", "image/png"}:
        raise SignaturePhotoIntegrityError("Tipo facial do envelope invalido.")
    try:
        plaintext_size = int(str(header.get("plaintext_size") or 0))
    except (TypeError, ValueError) as exc:
        raise SignaturePhotoIntegrityError("Tamanho facial do envelope invalido.") from exc
    if plaintext_size <= 0 or plaintext_size > MAX_PLAINTEXT_BYTES:
        raise SignaturePhotoIntegrityError("Tamanho facial do envelope invalido.")

    try:
        nonce = _b64decode(header.get("nonce"), label="nonce")
    except SignaturePhotoKeyError as exc:
        raise SignaturePhotoIntegrityError("Nonce facial invalido.") from exc
    if len(nonce) != 12:
        raise SignaturePhotoIntegrityError("Nonce facial invalido.")
    digest = _validate_digest(foto_hash)
    keyring = _load_keyring(keyring_path)
    key = keyring.keys.get(key_id)
    if key is None:
        raise SignaturePhotoKeyError("Versao da chave facial nao esta disponivel.")
    context = _external_context(
        key_id=key_id,
        mimetype=mimetype,
        funcionario_id=funcionario_id,
        mes=mes,
        ano=ano,
        foto_hash=digest,
        logical_path=logical_path,
    )
    try:
        plaintext = AESGCM(key).decrypt(
            nonce,
            ciphertext,
            _authenticated_data(header_bytes, context),
        )
    except InvalidTag as exc:
        raise SignaturePhotoIntegrityError(
            "Integridade do envelope facial nao confere."
        ) from exc
    if len(plaintext) != plaintext_size:
        raise SignaturePhotoIntegrityError("Tamanho decifrado da foto nao confere.")
    if _detect_image_mimetype(plaintext) != mimetype:
        raise SignaturePhotoIntegrityError("Tipo decifrado da foto nao confere.")
    if not hmac.compare_digest(hashlib.sha256(plaintext).hexdigest(), digest):
        raise SignaturePhotoIntegrityError("Hash decifrado da foto nao confere.")
    return SignaturePhotoContent(
        data=plaintext,
        mimetype=mimetype,
        encrypted=True,
        envelope_version=ENVELOPE_VERSION,
    )


def write_signature_photo_envelope(
    target: Path,
    data: bytes,
    *,
    mimetype: str,
    funcionario_id: int,
    mes: int,
    ano: int,
    foto_hash: object,
    logical_path: str,
    keyring_path: Path | None = None,
) -> None:
    target = target.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise SignaturePhotoIntegrityError("Destino facial novo ja existe.")
    envelope = encrypt_signature_photo(
        data,
        mimetype=mimetype,
        funcionario_id=funcionario_id,
        mes=mes,
        ano=ano,
        foto_hash=foto_hash,
        logical_path=logical_path,
        keyring_path=keyring_path,
    )
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{target.name}.",
            suffix=".tmp",
            dir=target.parent,
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(envelope)
            handle.flush()
            os.fsync(handle.fileno())
        readback = temporary_path.read_bytes()
        decrypted = decrypt_signature_photo_envelope(
            readback,
            funcionario_id=funcionario_id,
            mes=mes,
            ano=ano,
            foto_hash=foto_hash,
            logical_path=logical_path,
            keyring_path=keyring_path,
        )
        if not hmac.compare_digest(decrypted.data, data):
            raise SignaturePhotoIntegrityError("Readback da foto cifrada falhou.")
        os.rename(temporary_path, target)
        temporary_path = None
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass


def read_signature_photo_file(
    path: Path,
    *,
    funcionario_id: int,
    mes: int,
    ano: int,
    foto_hash: object,
    logical_path: str,
    keyring_path: Path | None = None,
) -> SignaturePhotoContent:
    suffix = path.suffix.lower()
    max_size = MAX_ENVELOPE_BYTES if suffix == ".fpae" else MAX_PLAINTEXT_BYTES
    try:
        with path.open("rb") as handle:
            file_size = os.fstat(handle.fileno()).st_size
            if file_size <= 0 or file_size > max_size:
                raise SignaturePhotoIntegrityError(
                    "Arquivo facial fora do limite seguro."
                )
            content = handle.read(max_size + 1)
    except OSError as exc:
        raise SignaturePhotoError("Nao foi possivel ler a foto do aceite.") from exc
    if len(content) != file_size or len(content) > max_size:
        raise SignaturePhotoIntegrityError("Arquivo facial mudou durante a leitura.")

    if suffix == ".fpae":
        return decrypt_signature_photo_envelope(
            content,
            funcionario_id=funcionario_id,
            mes=mes,
            ano=ano,
            foto_hash=foto_hash,
            logical_path=logical_path,
            keyring_path=keyring_path,
        )
    if content.startswith(ENVELOPE_MAGIC) or suffix not in {".jpg", ".jpeg", ".png"}:
        raise SignaturePhotoIntegrityError("Formato do arquivo facial nao e permitido.")
    if not content or len(content) > MAX_PLAINTEXT_BYTES:
        raise SignaturePhotoIntegrityError("Arquivo facial legado fora do limite.")
    digest = _validate_digest(foto_hash)
    if not hmac.compare_digest(hashlib.sha256(content).hexdigest(), digest):
        raise SignaturePhotoIntegrityError("Integridade da foto facial legada falhou.")
    mimetype = _detect_image_mimetype(content)
    expected_suffix = ".png" if mimetype == "image/png" else ".jpg"
    if suffix == ".png" and expected_suffix != ".png":
        raise SignaturePhotoIntegrityError("Extensao da foto facial legada diverge.")
    if suffix in {".jpg", ".jpeg"} and expected_suffix != ".jpg":
        raise SignaturePhotoIntegrityError("Extensao da foto facial legada diverge.")
    return SignaturePhotoContent(data=content, mimetype=mimetype, encrypted=False)


def read_unreferenced_legacy_signature_photo(
    path: Path,
) -> tuple[SignaturePhotoContent, str]:
    """Lê órfão legado com limites, sem depender de metadado ausente no banco."""
    suffix = path.suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png"}:
        raise SignaturePhotoIntegrityError("Formato facial órfão não suportado.")
    try:
        with path.open("rb") as handle:
            file_size = os.fstat(handle.fileno()).st_size
            if file_size <= 0 or file_size > MAX_PLAINTEXT_BYTES:
                raise SignaturePhotoIntegrityError(
                    "Arquivo facial órfão fora do limite seguro."
                )
            content = handle.read(MAX_PLAINTEXT_BYTES + 1)
    except OSError as exc:
        raise SignaturePhotoError("Não foi possível ler o arquivo facial órfão.") from exc
    if len(content) != file_size or len(content) > MAX_PLAINTEXT_BYTES:
        raise SignaturePhotoIntegrityError(
            "Arquivo facial órfão mudou durante a leitura."
        )
    if content.startswith(ENVELOPE_MAGIC):
        raise SignaturePhotoIntegrityError(
            "Envelope facial órfão usa extensão legada."
        )
    mimetype = _detect_image_mimetype(content)
    expected_suffix = ".png" if mimetype == "image/png" else ".jpg"
    if suffix == ".png" and expected_suffix != ".png":
        raise SignaturePhotoIntegrityError("Extensão do órfão facial diverge.")
    if suffix in {".jpg", ".jpeg"} and expected_suffix != ".jpg":
        raise SignaturePhotoIntegrityError("Extensão do órfão facial diverge.")
    digest = hashlib.sha256(content).hexdigest()
    return (
        SignaturePhotoContent(data=content, mimetype=mimetype, encrypted=False),
        digest,
    )
