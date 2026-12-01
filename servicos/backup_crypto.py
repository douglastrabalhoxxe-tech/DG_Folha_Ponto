"""Criptografia de backups com KDF (scrypt) e leitura retrocompatível.

DB-06 / S-09 do plano de auditoria: antes, uma frase do operador virava
`urlsafe_b64encode(sha256(chave))` — sem salt e sem custo, quebrável por força
bruta offline. Agora:

- Chave Fernet válida (44 caracteres base64): usada direto (já é aleatória).
- Frase: **scrypt** (n=2¹⁵, r=8, p=1) com **salt aleatório de 16 bytes por
  arquivo**, no cabeçalho `FPB2` + salt + token Fernet.
- **Leitura retrocompatível**: blob sem o cabeçalho `FPB2` é tratado como o
  formato antigo (SHA-256).
- **Falha fechado**: frase com menos de 16 caracteres é recusada ao configurar.
"""
from __future__ import annotations

import base64
import hashlib
import os

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"FPB2"            # formato novo: MAGIC + salt(16) + token Fernet
SALT_LEN = 16
_SCRYPT = dict(n=2**15, r=8, p=1, length=32)
MIN_PASSPHRASE_LEN = 16


def _is_fernet_key(value: str) -> bool:
    try:
        return len(base64.urlsafe_b64decode(value.encode())) == 32 and len(value) == 44
    except Exception:  # noqa: BLE001 - qualquer formato inválido cai para frase
        return False


def _legacy_key(secret: str) -> bytes:
    """Comportamento ATUAL (somente para ler backups antigos)."""
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())


def _scrypt_key(secret: str, salt: bytes) -> bytes:
    return base64.urlsafe_b64encode(Scrypt(salt=salt, **_SCRYPT).derive(secret.encode()))


def validar_chave_backup(secret: str) -> None:
    """Falha fechado: chave Fernet válida OU frase longa."""
    if _is_fernet_key(secret):
        return
    if len(secret) < MIN_PASSPHRASE_LEN:
        raise ValueError(
            "FOLHA_PONTO_BACKUP_KEY fraca: use chave Fernet "
            "(Fernet.generate_key()) ou frase com >= "
            f"{MIN_PASSPHRASE_LEN} caracteres"
        )


def encrypt_backup(data: bytes, secret: str) -> bytes:
    validar_chave_backup(secret)
    if _is_fernet_key(secret):
        return Fernet(secret.encode()).encrypt(data)        # chave aleatória: sem KDF
    salt = os.urandom(SALT_LEN)
    return MAGIC + salt + Fernet(_scrypt_key(secret, salt)).encrypt(data)


def decrypt_backup(blob: bytes, secret: str) -> bytes:
    if _is_fernet_key(secret):
        return Fernet(secret.encode()).decrypt(blob)
    if blob.startswith(MAGIC):
        salt, token = blob[4:4 + SALT_LEN], blob[4 + SALT_LEN:]
        return Fernet(_scrypt_key(secret, salt)).decrypt(token)
    return Fernet(_legacy_key(secret)).decrypt(blob)         # backup antigo (somente leitura)
