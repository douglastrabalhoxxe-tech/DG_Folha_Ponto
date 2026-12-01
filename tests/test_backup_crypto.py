"""Testes da KDF de backup (scrypt + salt por arquivo, retrocompatível)."""
from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from servicos.backup_crypto import (
    MAGIC,
    MIN_PASSPHRASE_LEN,
    _legacy_key,
    decrypt_backup,
    encrypt_backup,
    validar_chave_backup,
)

SENHA = "frase-bem-longa-do-operador"
DADOS = b"conteudo do backup sqlite"


def test_roundtrip_com_frase_usa_formato_novo_com_salt():
    blob = encrypt_backup(DADOS, SENHA)
    assert blob.startswith(MAGIC)
    assert decrypt_backup(blob, SENHA) == DADOS


def test_dois_backups_da_mesma_frase_tem_salt_diferente():
    assert encrypt_backup(DADOS, SENHA)[4:20] != encrypt_backup(DADOS, SENHA)[4:20]


def test_chave_fernet_aleatoria_funciona_sem_kdf():
    k = Fernet.generate_key().decode()
    assert decrypt_backup(encrypt_backup(DADOS, k), k) == DADOS


def test_leitura_retrocompativel_do_formato_antigo_sha256():
    # Blob no formato antigo (SHA-256 sem salt): deve continuar abrindo.
    blob_antigo = Fernet(_legacy_key(SENHA)).encrypt(DADOS)
    assert not blob_antigo.startswith(MAGIC)
    assert decrypt_backup(blob_antigo, SENHA) == DADOS


def test_frase_curta_e_recusada_falha_fechado():
    with pytest.raises(ValueError, match="fraca"):
        validar_chave_backup("curta")
    with pytest.raises(ValueError, match="fraca"):
        encrypt_backup(DADOS, "curta")


def test_frase_no_limite_minimo_e_aceita():
    segredo = "x" * MIN_PASSPHRASE_LEN
    blob = encrypt_backup(DADOS, segredo)
    assert decrypt_backup(blob, segredo) == DADOS
