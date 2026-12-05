"""Envelope AEAD versionado para dados sensiveis do dominio tablet.

O keyring deste modulo e deliberadamente separado das fotos faciais e da chave
generica de campos. O contexto externo vincula cada ciphertext a
tabela/registro/campo para impedir troca entre linhas ou finalidades.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import hmac
import json
import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from nucleo import paths

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_KEYRING_PATH = paths.config_path("segredos", "tablet_dados.keys.json")
TOKEN_PREFIX = "tablet:enc:v1:"
KEYRING_VERSION = 1
ENVELOPE_VERSION = 1
MAX_PLAINTEXT_BYTES = 64 * 1024
_PURPOSE = "folha-ponto:tablet-sensitive-data"
_KEY_CHECK_CONTEXT = b"folha-ponto:tablet-data-key-check:v1"


class TabletDataError(RuntimeError):
    """Falha segura ao proteger ou ler dados do tablet."""


class TabletDataKeyError(TabletDataError):
    """Keyring ausente, invalido ou inconsistente."""


class TabletDataIntegrityError(TabletDataError):
    """Ciphertext ou contexto externo nao passou na autenticacao."""


@dataclass(frozen=True)
class _Keyring:
    active_key_id: str
    keys: dict[str, bytes]


def tablet_data_keyring_path() -> Path:
    configured = str(os.getenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE") or "").strip()
    return Path(configured).expanduser().resolve() if configured else DEFAULT_KEYRING_PATH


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
        raise TabletDataKeyError(f"Campo invalido no keyring tablet: {label}.") from exc


def _key_check(key: bytes) -> bytes:
    return hmac.new(key, _KEY_CHECK_CONTEXT, hashlib.sha256).digest()


def _load_keyring(path: Path | None = None) -> _Keyring:
    keyring_path = (path or tablet_data_keyring_path()).resolve()
    try:
        parsed: object = json.loads(keyring_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise TabletDataKeyError("Keyring dos dados tablet nao provisionado.") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise TabletDataKeyError("Nao foi possivel carregar o keyring dos dados tablet.") from exc
    if not isinstance(parsed, dict):
        raise TabletDataKeyError("Formato invalido do keyring dos dados tablet.")
    payload = cast(dict[str, object], parsed)
    try:
        version = int(str(payload.get("version") or 0))
    except (TypeError, ValueError) as exc:
        raise TabletDataKeyError("Versao invalida do keyring dos dados tablet.") from exc
    if version != KEYRING_VERSION:
        raise TabletDataKeyError("Versao do keyring dos dados tablet nao suportada.")
    active_key_id = str(payload.get("active_key_id") or "").strip()
    raw_keys = payload.get("keys")
    if not active_key_id or not isinstance(raw_keys, dict):
        raise TabletDataKeyError("Keyring dos dados tablet incompleto.")
    keys: dict[str, bytes] = {}
    for raw_key_id, raw_entry in cast(dict[object, object], raw_keys).items():
        key_id = str(raw_key_id or "").strip()
        if not key_id or not isinstance(raw_entry, dict):
            raise TabletDataKeyError("Entrada invalida no keyring dos dados tablet.")
        entry = cast(dict[str, object], raw_entry)
        key = _b64decode(entry.get("material"), label="material")
        check = _b64decode(entry.get("check"), label="check")
        if len(key) != 32 or not hmac.compare_digest(_key_check(key), check):
            raise TabletDataKeyError("Verificacao do keyring dos dados tablet falhou.")
        keys[key_id] = key
    if active_key_id not in keys:
        raise TabletDataKeyError("Chave ativa dos dados tablet nao encontrada.")
    return _Keyring(active_key_id=active_key_id, keys=keys)


def provision_tablet_data_keyring(path: Path | None = None) -> tuple[Path, str]:
    """Cria o keyring uma unica vez; nunca substitui uma chave existente."""
    keyring_path = (path or tablet_data_keyring_path()).resolve()
    if keyring_path.exists():
        loaded = _load_keyring(keyring_path)
        return keyring_path, loaded.active_key_id
    key = secrets.token_bytes(32)
    key_id = (
        "tablet-"
        + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + secrets.token_hex(4)
    )
    payload: dict[str, object] = {
        "format": "folha-ponto-tablet-data-keyring",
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
    created = False
    try:
        descriptor = os.open(
            str(keyring_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
        )
        created = True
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
        if created:
            with contextlib.suppress(OSError):
                keyring_path.unlink(missing_ok=True)
        raise


def is_tablet_data_encrypted(value: object) -> bool:
    return isinstance(value, str) and value.startswith(TOKEN_PREFIX)


def _context(*, table: object, record: object, field: object, key_id: str) -> bytes:
    payload: dict[str, str | int] = {
        "purpose": _PURPOSE,
        "version": ENVELOPE_VERSION,
        "key_id": key_id,
        "table": str(table or "").strip(),
        "record": str(record or "").strip(),
        "field": str(field or "").strip(),
    }
    if not payload["table"] or not payload["record"] or not payload["field"]:
        raise TabletDataIntegrityError("Contexto do dado tablet incompleto.")
    return json.dumps(
        payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def encrypt_tablet_json(
    value: Mapping[str, object],
    *,
    table: object,
    record: object,
    field: object,
    keyring_path: Path | None = None,
) -> str:
    plaintext = json.dumps(
        dict(value), ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    if len(plaintext) > MAX_PLAINTEXT_BYTES:
        raise TabletDataIntegrityError("Dados tablet excedem o limite permitido.")
    keyring = _load_keyring(keyring_path)
    nonce = secrets.token_bytes(12)
    aad = _context(
        table=table, record=record, field=field, key_id=keyring.active_key_id
    )
    ciphertext = AESGCM(keyring.keys[keyring.active_key_id]).encrypt(
        nonce, plaintext, aad
    )
    envelope: dict[str, str | int] = {
        "v": ENVELOPE_VERSION,
        "kid": keyring.active_key_id,
        "n": _b64encode(nonce),
        "ct": _b64encode(ciphertext),
    }
    return TOKEN_PREFIX + _b64encode(
        json.dumps(
            envelope, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    )


def decrypt_tablet_json(
    value: object,
    *,
    table: object,
    record: object,
    field: object,
    keyring_path: Path | None = None,
) -> dict[str, object]:
    token = str(value or "")
    if not is_tablet_data_encrypted(token):
        raise TabletDataIntegrityError("Dado tablet nao possui envelope reconhecido.")
    try:
        envelope_raw = _b64decode(token[len(TOKEN_PREFIX) :], label="envelope")
        parsed: object = json.loads(envelope_raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError, TabletDataKeyError) as exc:
        raise TabletDataIntegrityError("Envelope dos dados tablet invalido.") from exc
    if not isinstance(parsed, dict):
        raise TabletDataIntegrityError("Envelope dos dados tablet invalido.")
    envelope = cast(dict[str, object], parsed)
    try:
        version = int(str(envelope.get("v") or 0))
    except (TypeError, ValueError) as exc:
        raise TabletDataIntegrityError("Versao do envelope tablet invalida.") from exc
    if version != ENVELOPE_VERSION:
        raise TabletDataIntegrityError("Versao do envelope tablet nao suportada.")
    key_id = str(envelope.get("kid") or "").strip()
    keyring = _load_keyring(keyring_path)
    key = keyring.keys.get(key_id)
    if key is None:
        raise TabletDataKeyError("Chave do envelope tablet nao esta disponivel.")
    try:
        nonce = _b64decode(envelope.get("n"), label="nonce")
        ciphertext = _b64decode(envelope.get("ct"), label="ciphertext")
        if len(nonce) != 12:
            raise TabletDataIntegrityError("Nonce do envelope tablet invalido.")
        plaintext = AESGCM(key).decrypt(
            nonce,
            ciphertext,
            _context(table=table, record=record, field=field, key_id=key_id),
        )
        decoded: object = json.loads(plaintext.decode("utf-8"))
    except (InvalidTag, UnicodeError, json.JSONDecodeError, TabletDataKeyError) as exc:
        raise TabletDataIntegrityError(
            "Integridade ou contexto dos dados tablet nao confere."
        ) from exc
    if not isinstance(decoded, dict):
        raise TabletDataIntegrityError("Conteudo protegido do tablet nao e um objeto.")
    return {str(key): value for key, value in cast(dict[object, object], decoded).items()}


def tablet_data_mac(
    value: object,
    *,
    domain: object,
    keyring_path: Path | None = None,
) -> str:
    keyring = _load_keyring(keyring_path)
    domain_text = str(domain or "").strip()
    if not domain_text:
        raise TabletDataIntegrityError("Dominio do MAC tablet nao informado.")
    digest = hmac.new(
        keyring.keys[keyring.active_key_id],
        f"{domain_text}:{value}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"tablet:hmac:v1:{keyring.active_key_id}:{digest}"
