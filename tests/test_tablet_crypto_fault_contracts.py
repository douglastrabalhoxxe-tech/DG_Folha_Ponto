"""Keyring e envelope reais: negativos, limites e falhas exclusivamente de I/O."""

import base64
import errno
import json
import os
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from nucleo import tablet_data_crypto as crypto


def b64(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def envelope(payload):
    return crypto.TOKEN_PREFIX + b64(json.dumps(payload).encode())


@pytest.fixture
def keyring(tmp_path, monkeypatch):
    path = tmp_path / "synthetic-crypto.keys.json"
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(path))
    crypto.provision_tablet_data_keyring(path)
    return path


@pytest.mark.parametrize("kind", ["root", "version_text", "version", "active_empty", "keys_list", "entry_empty_id",
                                  "entry_list", "material_b64", "material_length", "check", "active_missing", "keys_empty"])
def test_keyring_corrompido_recusado_sem_sobrescrever(keyring, kind):
    data = json.loads(keyring.read_text())
    kid = data["active_key_id"]
    if kind == "root":
        data = []
    elif kind == "version_text":
        data["version"] = "invalid"
    elif kind == "version":
        data["version"] = 99
    elif kind == "active_empty":
        data["active_key_id"] = ""
    elif kind == "keys_list":
        data["keys"] = []
    elif kind == "entry_empty_id":
        data["keys"] = {"": data["keys"][kid]}
    elif kind == "entry_list":
        data["keys"][kid] = []
    elif kind == "material_b64":
        data["keys"][kid]["material"] = "%%%"
    elif kind == "material_length":
        data["keys"][kid]["material"] = b64(b"short")
    elif kind == "check":
        data["keys"][kid]["check"] = b64(b"\x00" * 32)
    elif kind == "active_missing":
        data["active_key_id"] = "not-present"
    else:
        data["keys"] = {}
    keyring.write_text(json.dumps(data), encoding="utf-8")
    before = keyring.read_bytes()
    with pytest.raises(crypto.TabletDataKeyError):
        crypto.provision_tablet_data_keyring(keyring)
    assert keyring.read_bytes() == before


@pytest.mark.parametrize("content", [b"\xff", b"{invalid"])
def test_keyring_nao_legivel_ou_json_invalido_nao_regenera(tmp_path, content):
    path = tmp_path / "invalid-synthetic.keys.json"
    path.write_bytes(content)
    with pytest.raises(crypto.TabletDataKeyError, match="carregar"):
        crypto.provision_tablet_data_keyring(path)
    assert path.read_bytes() == content


def test_keyring_ausente_ou_diretorio_nao_e_aceito(tmp_path):
    absent = tmp_path / "absent.keys.json"
    with pytest.raises(crypto.TabletDataKeyError, match="nao provisionado"):
        crypto.encrypt_tablet_json({}, table="t", record=1, field="f", keyring_path=absent)
    assert not absent.exists()
    directory = tmp_path / "not-a-file"
    directory.mkdir()
    with pytest.raises(crypto.TabletDataKeyError, match="carregar"):
        crypto.provision_tablet_data_keyring(directory)
    assert directory.is_dir() and list(directory.iterdir()) == []


def test_criacao_concorrente_simulada_no_limite_os_preserva_vencedor(tmp_path, monkeypatch):
    winner = tmp_path / "winner.keys.json"
    crypto.provision_tablet_data_keyring(winner)
    expected = winner.read_bytes()
    expected_kid = json.loads(expected)["active_key_id"]
    target = tmp_path / "target.keys.json"
    real_open = os.open

    def raced_open(path, flags, mode=0o777):
        if Path(path) != target:
            return real_open(path, flags, mode)
        fd = real_open(path, flags, mode)
        try:
            os.write(fd, expected)
        finally:
            os.close(fd)
        raise FileExistsError(errno.EEXIST, "synthetic concurrent creation", path)

    monkeypatch.setattr(crypto.os, "open", raced_open)
    assert crypto.provision_tablet_data_keyring(target) == (target, expected_kid)
    # Windows pode reescrever quebras em arquivos de texto; compara o conteudo
    # canonico apos normalizar CRLF.
    def normalize(blob):
        return blob.replace(b"\r\n", b"\n")
    assert normalize(target.read_bytes()) == normalize(expected)
    assert normalize(winner.read_bytes()) == normalize(expected)


def test_abertura_recusada_nao_cria_arquivo(tmp_path, monkeypatch):
    target = tmp_path / "unavailable.keys.json"
    real_open = os.open

    def unavailable(path, flags, mode=0o777):
        if Path(path) == target:
            raise PermissionError("synthetic open refusal")
        return real_open(path, flags, mode)

    monkeypatch.setattr(crypto.os, "open", unavailable)
    with pytest.raises(PermissionError, match="synthetic open refusal"):
        crypto.provision_tablet_data_keyring(target)
    assert not target.exists()


@pytest.mark.parametrize("cleanup_refused", [False, True])
def test_fdopen_falha_fecha_descritor_e_tenta_limpeza(tmp_path, monkeypatch, cleanup_refused):
    target = tmp_path / "fdopen-failure.keys.json"
    descriptors = []
    real_fdopen, real_unlink = os.fdopen, Path.unlink

    def unavailable(fd, *args, **kwargs):
        if target.exists() and os.fstat(fd).st_ino == target.stat().st_ino:
            descriptors.append(fd)
            raise OSError("synthetic fdopen failure")
        return real_fdopen(fd, *args, **kwargs)

    def maybe_unlink(path, *args, **kwargs):
        if path == target and cleanup_refused:
            raise PermissionError("synthetic cleanup refusal")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(crypto.os, "fdopen", unavailable)
    monkeypatch.setattr(Path, "unlink", maybe_unlink)
    with pytest.raises(OSError, match="synthetic fdopen failure"):
        crypto.provision_tablet_data_keyring(target)
    assert len(descriptors) == 1
    with pytest.raises(OSError) as error:
        os.fstat(descriptors[0])
    assert error.value.errno == errno.EBADF
    assert target.exists() is cleanup_refused
    # Se o próprio SO recusa unlink, o arquivo residual não é um keyring válido.
    if cleanup_refused:
        assert target.read_bytes() == b""


def test_fsync_falha_fecha_handle_e_remove_parcial(tmp_path, monkeypatch):
    target = tmp_path / "fsync-failure.keys.json"
    descriptors = []

    def unavailable(fd):
        descriptors.append(fd)
        raise OSError("synthetic fsync failure")

    monkeypatch.setattr(crypto.os, "fsync", unavailable)
    with pytest.raises(OSError, match="synthetic fsync failure"):
        crypto.provision_tablet_data_keyring(target)
    assert not target.exists()
    with pytest.raises(OSError) as error:
        os.fstat(descriptors[0])
    assert error.value.errno == errno.EBADF


@pytest.mark.parametrize("context", [{"table": "", "record": 1, "field": "f"},
                                     {"table": "t", "record": 0, "field": "f"},
                                     {"table": "t", "record": 1, "field": ""}])
def test_contexto_incompleto_recusado_sem_alterar_keyring(keyring, context):
    before = keyring.read_bytes()
    with pytest.raises(crypto.TabletDataIntegrityError, match="Contexto"):
        crypto.encrypt_tablet_json({}, **context)
    assert keyring.read_bytes() == before


def test_limite_de_plaintext_e_inclusivo_e_dominio_mac_nao_pode_ser_vazio(keyring):
    overhead = len(json.dumps({"x": ""}, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode())
    payload = {"x": "a" * (crypto.MAX_PLAINTEXT_BYTES - overhead)}
    token = crypto.encrypt_tablet_json(payload, table="t", record=1, field="f")
    assert crypto.decrypt_tablet_json(token, table="t", record=1, field="f") == payload
    with pytest.raises(crypto.TabletDataIntegrityError, match="limite"):
        crypto.encrypt_tablet_json({"x": payload["x"] + "a"}, table="t", record=1, field="f")
    with pytest.raises(crypto.TabletDataIntegrityError, match="Dominio"):
        crypto.tablet_data_mac("synthetic", domain=" ")


@pytest.mark.parametrize("kind", ["root", "version_text", "version", "missing_key", "nonce", "non_object"])
def test_envelope_incompativel_recusado_com_cripto_real(keyring, kind):
    original = keyring.read_bytes()
    keys = json.loads(original)
    kid = keys["active_key_id"]
    token = crypto.encrypt_tablet_json({"sintetico": True}, table="t", record=1, field="f")
    parsed = json.loads(base64.urlsafe_b64decode(token.removeprefix(crypto.TOKEN_PREFIX) + "=="))
    expected = crypto.TabletDataIntegrityError
    if kind == "root":
        parsed = []
    elif kind == "version_text":
        parsed["v"] = "invalid"
    elif kind == "version":
        parsed["v"] = 99
    elif kind == "missing_key":
        parsed["kid"] = "unavailable-synthetic-key"
        expected = crypto.TabletDataKeyError
    elif kind == "nonce":
        parsed["n"] = b64(b"short")
    else:
        key = base64.urlsafe_b64decode(keys["keys"][kid]["material"] + "==")
        nonce = os.urandom(12)
        aad = json.dumps({"purpose": "folha-ponto:tablet-sensitive-data", "version": 1,
                          "key_id": kid, "table": "t", "record": "1", "field": "f"},
                         ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
        parsed["n"] = b64(nonce)
        parsed["ct"] = b64(AESGCM(key).encrypt(nonce, b"[]", aad))
    with pytest.raises(expected):
        crypto.decrypt_tablet_json(envelope(parsed), table="t", record=1, field="f")
    assert keyring.read_bytes() == original
