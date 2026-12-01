"""Propriedades de segurança do formato legado ``enc:v1:`` de field_crypto.

Estes testes documentam o que já é garantido (Fernet, IV aleatório e falha
fechada). A ausência de AAD e de identificador de chave é registrada em
``docs/EVIDENCIAS_FIELD_CRYPTO_2026-12-01.md``; não é escondida por estes testes.
"""

from __future__ import annotations

import pytest

import nucleo.field_crypto as field_crypto


def test_roundtrip_e_mesma_entrada_gera_ciphertexts_diferentes() -> None:
    primeiro = field_crypto.encrypt_text("12345678901")
    segundo = field_crypto.encrypt_text("12345678901")

    assert primeiro.startswith(field_crypto.ENC_PREFIX)
    assert segundo.startswith(field_crypto.ENC_PREFIX)
    assert primeiro != segundo
    assert field_crypto.decrypt_text(primeiro) == "12345678901"
    assert field_crypto.decrypt_text(segundo) == "12345678901"


def test_base64url_sem_preenchimento_mantem_autenticacao() -> None:
    encrypted = field_crypto.encrypt_text("valor sintético")
    unpadded = encrypted.rstrip("=")

    assert field_crypto.decrypt_text(unpadded) == "valor sintético"


def test_adulteracao_de_ciphertext_falha_sem_retornar_plaintext() -> None:
    encrypted = field_crypto.encrypt_text("segredo sintético")
    posicao = len(field_crypto.ENC_PREFIX) + 20
    adulterado = (
        encrypted[:posicao]
        + ("A" if encrypted[posicao] != "A" else "B")
        + encrypted[posicao + 1 :]
    )

    with pytest.raises(RuntimeError, match="Nao foi possivel descriptografar"):
        field_crypto.decrypt_text(adulterado)


def test_chave_errada_falha_sem_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    encrypted = field_crypto.encrypt_text("segredo sintético")
    monkeypatch.setenv(
        "FOLHA_PONTO_FIELD_KEY", "outra-chave-sintetica-com-32-caracteres-ok"
    )
    monkeypatch.setattr(field_crypto, "_key_bytes_cache", None)
    monkeypatch.setattr(field_crypto, "_fernet_instance", None)
    monkeypatch.setattr(field_crypto, "_hmac_key_cache", None)

    with pytest.raises(RuntimeError, match="FOLHA_PONTO_FIELD_KEY"):
        field_crypto.decrypt_text(encrypted)


def test_token_autenticado_invalido_nao_e_tratado_como_texto_cru() -> None:
    token_invalido = field_crypto.ENC_PREFIX + "token-invalido"

    assert field_crypto.is_encrypted(token_invalido)
    with pytest.raises(RuntimeError, match="Nao foi possivel descriptografar"):
        field_crypto.decrypt_text(token_invalido)
