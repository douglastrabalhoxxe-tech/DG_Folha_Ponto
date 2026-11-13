"""Cobertura direta de nucleo/signature_photo_crypto.py — keyrings e envelopes.

Tudo sintetico: keyrings descartaveis, fotos JPEG/PNG ficticias, sem arquivos reais.
"""

import hashlib
import json
import os
import secrets
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")

from nucleo import signature_photo_crypto as spc

PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic-png-content"
JPEG = b"\xff\xd8\xff\xe0" + b"synthetic-jpeg-content"
JPEG_HASH = hashlib.sha256(JPEG).hexdigest()
PNG_HASH = hashlib.sha256(PNG).hexdigest()


def _keyring(tmp_path):
    keyring_path = tmp_path / "keyring.json"
    fotos = tmp_path / "fotos_vazias"
    fotos.mkdir()
    keyring_path, active = spc.provision_signature_photo_keyring(
        keyring_path,
        photo_root=fotos,
    )
    return keyring_path, active


# ============================================================================
# A) Keyring: carga e validacao
# ============================================================================

def test_keyring_arquivo_inexistente(tmp_path):
    try:
        spc._load_keyring(tmp_path / "nope.json")
        raise AssertionError()
    except spc.SignaturePhotoKeyError as exc:
        assert "nao provisionada" in str(exc)


def test_keyring_json_invalido(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{invalido", encoding="utf-8")
    try:
        spc._load_keyring(path)
        raise AssertionError()
    except spc.SignaturePhotoKeyError:
        pass


def test_keyring_nao_dict(tmp_path):
    path = tmp_path / "list.json"
    path.write_text("[1, 2]", encoding="utf-8")
    try:
        spc._load_keyring(path)
        raise AssertionError()
    except spc.SignaturePhotoKeyError:
        pass


def test_keyring_versao_invalida(tmp_path):
    path = tmp_path / "ver.json"
    path.write_text(json.dumps({"version": 99, "keys": {}}), encoding="utf-8")
    try:
        spc._load_keyring(path)
        raise AssertionError()
    except spc.SignaturePhotoKeyError as exc:
        assert "Versao" in str(exc)


def test_keyring_incompleto(tmp_path):
    path = tmp_path / "incomp.json"
    path.write_text(json.dumps({"version": 1, "keys": {}}), encoding="utf-8")
    try:
        spc._load_keyring(path)
        raise AssertionError()
    except spc.SignaturePhotoKeyError:
        pass


def test_keyring_entrada_invalida(tmp_path):
    path = tmp_path / "entry.json"
    payload = {
        "version": 1,
        "active_key_id": "k1",
        "keys": {"k1": "notadict"},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    try:
        spc._load_keyring(path)
        raise AssertionError()
    except spc.SignaturePhotoKeyError:
        pass


def test_keyring_check_falha(tmp_path):
    path = tmp_path / "badcheck.json"
    key = secrets.token_bytes(32)
    payload = {
        "version": 1,
        "active_key_id": "k1",
        "keys": {
            "k1": {
                "material": spc._b64encode(key),
                "check": spc._b64encode(b"0" * 32),
            }
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    try:
        spc._load_keyring(path)
        raise AssertionError()
    except spc.SignaturePhotoKeyError:
        pass


def test_keyring_chave_ativa_ausente(tmp_path):
    path = tmp_path / "noactive.json"
    key = secrets.token_bytes(32)
    payload = {
        "version": 1,
        "active_key_id": "ausente",
        "keys": {"k1": {"material": spc._b64encode(key), "check": spc._b64encode(spc._key_check(key))}},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    try:
        spc._load_keyring(path)
        raise AssertionError()
    except spc.SignaturePhotoKeyError:
        pass


def test_keyring_material_invalido(tmp_path):
    path = tmp_path / "badmat.json"
    key = secrets.token_bytes(32)
    payload = {
        "version": 1,
        "active_key_id": "k1",
        "keys": {"k1": {"material": "!!invali$$$base64url!!", "check": spc._b64encode(spc._key_check(key))}},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    try:
        spc._load_keyring(path)
        raise AssertionError()
    except spc.SignaturePhotoKeyError:
        pass


def test_provision_keyring_existente_retorna(tmp_path):
    keyring_path, _ = _keyring(tmp_path)
    keyring_path2, active2 = spc.provision_signature_photo_keyring(keyring_path, photo_root=tmp_path / 'fotos_vazias')
    assert keyring_path2 == keyring_path
    assert active2


def test_provision_bloqueado_por_fotos_cifradas(tmp_path):
    storage = tmp_path / "fotos"
    storage.mkdir()
    (storage / "foto.fpae").write_bytes(b"x")
    try:
        spc.provision_signature_photo_keyring(
            tmp_path / "keyring.json",
            photo_root=storage,
        )
        raise AssertionError()
    except spc.SignaturePhotoKeyError as exc:
        assert "keyring" in str(exc)


def test_b64decode_invalido():
    try:
        spc._b64decode("!!!invalid", label="material")
        raise AssertionError()
    except spc.SignaturePhotoKeyError as exc:
        assert "material" in str(exc)


# ============================================================================
# B) Criptografia round-trip e protecoes
# ============================================================================

def test_encrypt_decrypt_roundtrip(tmp_path):
    keyring_path, _ = _keyring(tmp_path)
    envelope = spc.encrypt_signature_photo(
        JPEG,
        mimetype="image/jpeg",
        funcionario_id=1,
        mes=11,
        ano=2026,
        foto_hash=JPEG_HASH,
        logical_path="foto.jpg",
        keyring_path=keyring_path,
    )
    content = spc.decrypt_signature_photo_envelope(
        envelope,
        funcionario_id=1,
        mes=11,
        ano=2026,
        foto_hash=JPEG_HASH,
        logical_path="foto.jpg",
        keyring_path=keyring_path,
    )
    assert content.data == JPEG
    assert content.mimetype == "image/jpeg"
    assert content.encrypted is True


def test_encrypt_hash_incorreto(tmp_path):
    keyring_path, _ = _keyring(tmp_path)
    try:
        spc.encrypt_signature_photo(
            JPEG,
            mimetype="image/jpeg",
            funcionario_id=1,
            mes=11,
            ano=2026,
            foto_hash="0" * 64,
            logical_path="x",
            keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_encrypt_hash_formato_invalido(tmp_path):
    keyring_path, _ = _keyring(tmp_path)
    try:
        spc.encrypt_signature_photo(
            JPEG,
            mimetype="image/jpeg",
            funcionario_id=1,
            mes=11,
            ano=2026,
            foto_hash="curto",
            logical_path="x",
            keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError as exc:
        assert "Hash" in str(exc)


def test_encrypt_mimetype_errado(tmp_path):
    keyring_path, _ = _keyring(tmp_path)
    try:
        spc.encrypt_signature_photo(
            JPEG,
            mimetype="image/png",
            funcionario_id=1,
            mes=11,
            ano=2026,
            foto_hash=JPEG_HASH,
            logical_path="x",
            keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError as exc:
        assert "confere" in str(exc)


def test_encrypt_data_vazia(tmp_path):
    keyring_path, _ = _keyring(tmp_path)
    try:
        spc.encrypt_signature_photo(
            b"",
            mimetype="image/jpeg",
            funcionario_id=1,
            mes=11,
            ano=2026,
            foto_hash=JPEG_HASH,
            logical_path="x",
            keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_encrypt_data_invalida():
    try:
        spc._detect_image_mimetype(b"nada")
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


# ============================================================================
# C) Decrypt: todas as travas
# ============================================================================

def _envelope(tmp_path):
    keyring_path, _ = _keyring(tmp_path)
    return spc.encrypt_signature_photo(
        PNG,
        mimetype="image/png",
        funcionario_id=2,
        mes=11,
        ano=2026,
        foto_hash=PNG_HASH,
        logical_path="foto.png",
        keyring_path=keyring_path,
    ), keyring_path


def test_decrypt_envelope_invalido():
    try:
        spc.decrypt_signature_photo_envelope(
            b"lixo", funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH, logical_path="x",
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_envelope_truncado():
    try:
        spc.decrypt_signature_photo_envelope(
            spc.ENVELOPE_MAGIC + b"\x00\x00",
            funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH, logical_path="x",
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_header_invalido():
    envelope = spc.ENVELOPE_MAGIC + (4097).to_bytes(4, "big") + b"A" * 100
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH, logical_path="x",
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_header_corrompido(tmp_path):
    env, keyring_path = _envelope(tmp_path)
    envelope = bytearray(env)
    header_size = int.from_bytes(envelope[len(spc.ENVELOPE_MAGIC):len(spc.ENVELOPE_MAGIC) + 4], "big")
    for i in range(len(spc.ENVELOPE_MAGIC) + 4, len(spc.ENVELOPE_MAGIC) + 4 + header_size):
        envelope[i] = 0xFF
    try:
        spc.decrypt_signature_photo_envelope(
            bytes(envelope), funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_header_json_valido_nao_dict(tmp_path):
    env, keyring_path = _envelope(tmp_path)
    magic = spc.ENVELOPE_MAGIC
    fake_header = json.dumps([1, 2, 3]).encode()
    envelope = magic + len(fake_header).to_bytes(4, "big") + fake_header + b"cipher"
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def _envelope_modificado(tmp_path, mutate):
    env, keyring_path = _envelope(tmp_path)
    magic = spc.ENVELOPE_MAGIC
    prefix = len(magic)
    header_size = int.from_bytes(env[prefix:prefix + 4], "big")
    header_start = prefix + 4
    header_end = header_start + header_size
    payload = json.loads(env[header_start:header_end].decode("utf-8"))
    mutate(payload)
    new_header = json.dumps(payload, separators=(",", ":")).encode()
    return magic + len(new_header).to_bytes(4, "big") + new_header + env[header_end:], keyring_path


def test_decrypt_versao_invalida(tmp_path):
    envelope, keyring_path = _envelope_modificado(tmp_path, lambda h: h.update({"version": 99}))
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_algoritmo_invalido(tmp_path):
    envelope, keyring_path = _envelope_modificado(tmp_path, lambda h: h.update({"algorithm": "AES-192-GCM"}))
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_mimetype_invalido(tmp_path):
    envelope, keyring_path = _envelope_modificado(tmp_path, lambda h: h.update({"mimetype": "image/gif"}))
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_tamanho_invalido(tmp_path):
    envelope, keyring_path = _envelope_modificado(tmp_path, lambda h: h.update({"plaintext_size": -1}))
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_nonce_invalido(tmp_path):
    envelope, keyring_path = _envelope_modificado(tmp_path, lambda h: h.update({"nonce": "!!"}))
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_chave_ausente(tmp_path):
    envelope, keyring_path = _envelope_modificado(tmp_path, lambda h: h.update({"key_id": "sem-chave"}))
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoKeyError:
        pass


def test_decrypt_keyring_ausente_falha(tmp_path):
    env, keyring_path = _envelope(tmp_path)
    try:
        spc.decrypt_signature_photo_envelope(
            env, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=tmp_path / "ausente.json",
        )
        raise AssertionError()
    except spc.SignaturePhotoKeyError:
        pass


# ============================================================================
# D) Version parse errors e digest mismatch
# ============================================================================

def test_decrypt_versao_string_invalida(tmp_path):
    envelope, keyring_path = _envelope_modificado(tmp_path, lambda h: h.update({"version": "x"}))
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_plaintext_size_string_invalida(tmp_path):
    envelope, keyring_path = _envelope_modificado(tmp_path, lambda h: h.update({"plaintext_size": "x"}))
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_decrypt_hash_valido_mas_diferente(tmp_path):
    envelope, keyring_path = _envelope_modificado(tmp_path, lambda h: None)
    outro_hash = hashlib.sha256(b"outra foto").hexdigest()
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=outro_hash,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_provision_falha_generica_limpa_artefato(tmp_path, monkeypatch):
    keyring_path = tmp_path / "criacao_falha.json"

    def _open(*a, **kw):
        raise PermissionError("sem permissao")

    monkeypatch.setattr(spc.os, "open", _open)
    try:
        spc.provision_signature_photo_keyring(keyring_path, photo_root=tmp_path / 'fotos_vazias')
        raise AssertionError()
    except PermissionError:
        pass
    assert not keyring_path.exists()
    assert not list(tmp_path.glob("*.tmp*"))


def test_provision_race_file_exists_retorna_existente(tmp_path, monkeypatch):
    keyring_path, _ = _keyring(tmp_path)

    def _open(*a, **kw):
        raise FileExistsError("corrida")

    monkeypatch.setattr(spc.os, "open", _open)
    keyring_path2, active2 = spc.provision_signature_photo_keyring(keyring_path, photo_root=tmp_path / 'fotos_vazias')
    assert keyring_path2 == keyring_path
    assert active2


# ============================================================================
# E) read/write de arquivo
# ============================================================================

def test_write_signature_photo_envelope_sucesso(tmp_path):
    keyring_path, _ = _keyring(tmp_path)
    target = tmp_path / "fotos" / "nova.fpae"
    spc.write_signature_photo_envelope(
        target,
        JPEG,
        mimetype="image/jpeg",
        funcionario_id=3,
        mes=11,
        ano=2026,
        foto_hash=JPEG_HASH,
        logical_path="foto.jpg",
        keyring_path=keyring_path,
    )
    assert target.is_file()
    content = spc.read_signature_photo_file(
        target,
        funcionario_id=3,
        mes=11,
        ano=2026,
        foto_hash=JPEG_HASH,
        logical_path="foto.jpg",
        keyring_path=keyring_path,
    )
    assert content.data == JPEG
    assert content.encrypted is True


def test_write_signature_photo_destino_existe(tmp_path):
    keyring_path, _ = _keyring(tmp_path)
    target = tmp_path / "existe.fpae"
    target.write_bytes(b"conteudo previo")
    try:
        spc.write_signature_photo_envelope(
            target,
            JPEG,
            mimetype="image/jpeg",
            funcionario_id=3,
            mes=11,
            ano=2026,
            foto_hash=JPEG_HASH,
            logical_path="foto.jpg",
            keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_arquivo_fpae_valido(tmp_path):
    keyring_path, _ = _keyring(tmp_path)
    envelope = spc.encrypt_signature_photo(
        PNG,
        mimetype="image/png",
        funcionario_id=4,
        mes=11,
        ano=2026,
        foto_hash=PNG_HASH,
        logical_path="foto.png",
        keyring_path=keyring_path,
    )
    target = tmp_path / "foto.fpae"
    target.write_bytes(envelope)
    content = spc.read_signature_photo_file(
        target,
        funcionario_id=4,
        mes=11,
        ano=2026,
        foto_hash=PNG_HASH,
        logical_path="foto.png",
        keyring_path=keyring_path,
    )
    assert content.data == PNG


def test_read_arquivo_legado_jpeg_valido(tmp_path):
    target = tmp_path / "legada.jpg"
    target.write_bytes(JPEG)
    content = spc.read_signature_photo_file(
        target,
        funcionario_id=4,
        mes=11,
        ano=2026,
        foto_hash=JPEG_HASH,
        logical_path="legada.jpg",
    )
    assert content.data == JPEG
    assert content.encrypted is False


def test_read_arquivo_legado_hash_divergente(tmp_path):
    target = tmp_path / "legada.jpg"
    target.write_bytes(JPEG)
    try:
        spc.read_signature_photo_file(
            target,
            funcionario_id=4,
            mes=11,
            ano=2026,
            foto_hash="0" * 64,
            logical_path="legada.jpg",
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_arquivo_legado_extensao_divergente(tmp_path):
    target = tmp_path / "legada.png"
    target.write_bytes(JPEG)
    try:
        spc.read_signature_photo_file(
            target,
            funcionario_id=4,
            mes=11,
            ano=2026,
            foto_hash=JPEG_HASH,
            logical_path="legada.png",
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_arquivo_legado_magic_em_extensao_legada(tmp_path):
    target = tmp_path / "fake.jpg"
    target.write_bytes(spc.ENVELOPE_MAGIC + b"x" * 50)
    try:
        spc.read_signature_photo_file(
            target,
            funcionario_id=4,
            mes=11,
            ano=2026,
            foto_hash=JPEG_HASH,
            logical_path="fake.jpg",
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_arquivo_inexistente(tmp_path):
    try:
        spc.read_signature_photo_file(
            tmp_path / "ausente.fpae",
            funcionario_id=4,
            mes=11,
            ano=2026,
            foto_hash=JPEG_HASH,
            logical_path="x",
        )
        raise AssertionError()
    except spc.SignaturePhotoError:
        pass


def test_read_orphan_jpeg_valido(tmp_path):
    target = tmp_path / "orfa.jpg"
    target.write_bytes(JPEG)
    content, digest = spc.read_unreferenced_legacy_signature_photo(target)
    assert content.data == JPEG
    assert digest == JPEG_HASH


def test_read_orphan_extentsao_nao_suportada(tmp_path):
    target = tmp_path / "orfa.gif"
    target.write_bytes(JPEG)
    try:
        spc.read_unreferenced_legacy_signature_photo(target)
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_orphan_envelope_magic_rejeitado(tmp_path):
    target = tmp_path / "orfa.jpg"
    target.write_bytes(spc.ENVELOPE_MAGIC + b"x" * 50)
    try:
        spc.read_unreferenced_legacy_signature_photo(target)
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_orphan_extensao_divergente(tmp_path):
    target = tmp_path / "orfa.png"
    target.write_bytes(JPEG)
    try:
        spc.read_unreferenced_legacy_signature_photo(target)
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_orphan_inexistente(tmp_path):
    try:
        spc.read_unreferenced_legacy_signature_photo(tmp_path / "nada.jpg")
        raise AssertionError()
    except spc.SignaturePhotoError:
        pass


def test_keyring_versao_string_invalida(tmp_path):
    path = tmp_path / "ver2.json"
    path.write_text(json.dumps({"version": "abc", "keys": {}}), encoding="utf-8")
    try:
        spc._load_keyring(path)
        raise AssertionError()
    except spc.SignaturePhotoKeyError:
        pass


def test_provision_race_cria_arquivo_depois_da_checagem(tmp_path, monkeypatch):
    keyring_path = tmp_path / "corrida.json"
    # primeira checagem: arquivo nao existe; corrida: quem escreve "ganha"
    keyring_path, _ = _keyring(tmp_path)
    keyring_path.unlink()

    key = secrets.token_bytes(32)
    valid_payload = {
        "version": 1,
        "active_key_id": "k1",
        "keys": {
            "k1": {
                "algorithm": "AES-256-GCM",
                "material": spc._b64encode(key),
                "check": spc._b64encode(spc._key_check(key)),
            }
        },
    }

    def _open(*a, **kw):
        keyring_path.write_text(json.dumps(valid_payload), encoding="utf-8")
        raise FileExistsError("corrida")

    monkeypatch.setattr(spc.os, "open", _open)
    keyring_path2, _ = spc.provision_signature_photo_keyring(keyring_path, photo_root=tmp_path / 'fotos_vazias')
    assert keyring_path2 == keyring_path


def test_provision_falha_na_escrita_limpa_artefato(tmp_path, monkeypatch):
    keyring_path = tmp_path / "escrita_falha.json"

    def _fdopen(*a, **kw):
        raise PermissionError("disco cheio")

    monkeypatch.setattr(spc.os, "fdopen", _fdopen)
    try:
        spc.provision_signature_photo_keyring(keyring_path, photo_root=tmp_path / 'fotos_vazias')
        raise AssertionError()
    except PermissionError:
        pass
    assert not keyring_path.exists()


def test_decrypt_nonce_tamanho_errado(tmp_path):
    nonce = secrets.token_bytes(8)
    envelope, keyring_path = _envelope_modificado(tmp_path, lambda h: h.update({"nonce": spc._b64encode(nonce)}))
    try:
        spc.decrypt_signature_photo_envelope(
            envelope, funcionario_id=2, mes=11, ano=2026, foto_hash=PNG_HASH,
            logical_path="x", keyring_path=keyring_path,
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_arquivo_vazio_rejeitado(tmp_path):
    target = tmp_path / "vazio.fpae"
    target.write_bytes(b"")
    try:
        spc.read_signature_photo_file(
            target,
            funcionario_id=4,
            mes=11,
            ano=2026,
            foto_hash=JPEG_HASH,
            logical_path="vazio.fpae",
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_arquivo_grande_demais(tmp_path):
    target = tmp_path / "giga.jpg"
    with target.open("wb") as f:
        f.truncate(spc.MAX_ENVELOPE_BYTES + 1)
    try:
        spc.read_signature_photo_file(
            target,
            funcionario_id=4,
            mes=11,
            ano=2026,
            foto_hash=JPEG_HASH,
            logical_path="giga.jpg",
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_orphan_arquivo_vazio_rejeitado(tmp_path):
    target = tmp_path / "orfa.jpeg"
    target.write_bytes(b"")
    try:
        spc.read_unreferenced_legacy_signature_photo(target)
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_orphan_extension_jpeg_ok(tmp_path):
    target = tmp_path / "orfa.jpeg"
    target.write_bytes(JPEG)
    content, digest = spc.read_unreferenced_legacy_signature_photo(target)
    assert content.data == JPEG
    assert content.mimetype == "image/jpeg"


def test_provision_unlink_falha_na_limpeza(tmp_path, monkeypatch):
    keyring_path = tmp_path / "unlink_falha.json"

    def _fdopen(*a, **kw):
        raise PermissionError("falha na escrita")

    def _unlink(*a, **kw):
        raise OSError("bloqueado")

    monkeypatch.setattr(spc.os, "fdopen", _fdopen)
    monkeypatch.setattr(spc.Path, "unlink", _unlink)
    try:
        spc.provision_signature_photo_keyring(keyring_path, photo_root=tmp_path / 'fotos_vazias')
        raise AssertionError()
    except PermissionError:
        pass


def test_write_envelope_unlink_falha_na_limpeza(tmp_path, monkeypatch):
    keyring_path, _ = _keyring(tmp_path)
    target = tmp_path / "limpeza.fpae"

    def _unlink(*a, **kw):
        raise OSError("bloqueado")

    monkeypatch.setattr(spc, "os", spc.os)
    monkeypatch.setattr(spc.Path, "unlink", _unlink)

    # falha durante o write (encrypt passa, mas a escrita no disco falha)
    import tempfile

    class _BadHandle:
        def __init__(self):
            self.name = str(target) + ".tmpx"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def write(self, b):
            raise PermissionError("disco cheio")

        def flush(self):
            pass

    def _ntf(*a, **kw):
        return _BadHandle()

    monkeypatch.setattr(spc.tempfile, "NamedTemporaryFile", _ntf)
    try:
        spc.write_signature_photo_envelope(
            target,
            JPEG,
            mimetype="image/jpeg",
            funcionario_id=3,
            mes=11,
            ano=2026,
            foto_hash=JPEG_HASH,
            logical_path="foto.jpg",
            keyring_path=keyring_path,
        )
        raise AssertionError()
    except PermissionError:
        pass


def test_read_arquivo_legado_jpeg_png_conteudo_mismatch(tmp_path):
    target = tmp_path / "legada.jpg"
    target.write_bytes(PNG)
    try:
        spc.read_signature_photo_file(
            target,
            funcionario_id=4,
            mes=11,
            ano=2026,
            foto_hash=PNG_HASH,
            logical_path="legada.jpg",
        )
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass


def test_read_orphan_jpeg_com_conteudo_png(tmp_path):
    target = tmp_path / "orfa.jpeg"
    target.write_bytes(PNG)
    try:
        spc.read_unreferenced_legacy_signature_photo(target)
        raise AssertionError()
    except spc.SignaturePhotoIntegrityError:
        pass
