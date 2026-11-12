"""Integridade de envelopes e fronteiras de imagem sem motor facial falso."""

import base64
import hashlib
import hmac
import json

import pytest

from nucleo import tablet_data_crypto as crypto
from servicos import tablet_piloto_service as tablet
from tests.test_tablet_crypto_fault_contracts import b64
from tests.test_tablet_crypto_fault_contracts import keyring as keyring


@pytest.mark.parametrize("token", [None, "", "not-envelope", "tablet:enc:v2:invalid",
                                  crypto.TOKEN_PREFIX + "%%%%", crypto.TOKEN_PREFIX + b64(b"[invalid"),
                                  crypto.TOKEN_PREFIX + b64(b"\xff"), crypto.TOKEN_PREFIX + b64(b"[]")])
def test_envelope_sem_estrutura_nao_provoca_regeneracao(keyring, token):
    before = keyring.read_bytes()
    with pytest.raises(crypto.TabletDataIntegrityError):
        crypto.decrypt_tablet_json(token, table="t", record=1, field="f")
    assert keyring.read_bytes() == before


def test_provisionamento_idempotente_preserva_material_keyring(keyring):
    before = keyring.read_bytes()
    kid = json.loads(before)["active_key_id"]
    assert crypto.provision_tablet_data_keyring(keyring) == (keyring, kid)
    assert keyring.read_bytes() == before


@pytest.mark.parametrize("wrong", [{"table": "other", "record": 1, "field": "f"},
                                   {"table": "t", "record": 2, "field": "f"},
                                   {"table": "t", "record": 1, "field": "other"}])
def test_aead_recusa_troca_de_contexto_sem_fallback(keyring, wrong):
    before = keyring.read_bytes()
    data = {"sintetico": True}
    token = crypto.encrypt_tablet_json(data, table="t", record=1, field="f")
    with pytest.raises(crypto.TabletDataIntegrityError, match="Integridade ou contexto"):
        crypto.decrypt_tablet_json(token, **wrong)
    assert crypto.decrypt_tablet_json(token, table="t", record=1, field="f") == data
    assert keyring.read_bytes() == before


def test_mac_real_vincula_dominio_e_conteudo(keyring):
    before = keyring.read_bytes()
    parsed = json.loads(before)
    kid = parsed["active_key_id"]
    key = base64.urlsafe_b64decode(parsed["keys"][kid]["material"] + "==")
    digest = hmac.new(key, "dominio:ação sintetica".encode(), hashlib.sha256).hexdigest()
    assert crypto.tablet_data_mac("ação sintetica", domain="dominio") == f"tablet:hmac:v1:{kid}:{digest}"
    assert crypto.tablet_data_mac("ação sintetica", domain="dominio") != crypto.tablet_data_mac("ação sintetica", domain="outro")
    assert crypto.tablet_data_mac("ação sintetica", domain="dominio") != crypto.tablet_data_mac("outra", domain="dominio")
    assert keyring.read_bytes() == before


@pytest.mark.parametrize("kind", ["missing", "bad_b64", "over_encoded"])
def test_imagem_recusa_formato_base64_ou_tamanho_encoded(kind):
    raw = {"missing": "", "bad_b64": "data:image/png;base64,%%%"}.get(kind)
    if raw is None:
        max_encoded = ((2500000 + 2) // 3) * 4
        raw = "data:image/png;base64," + "A" * (max_encoded + 4)
    with pytest.raises(ValueError, match="Imagem de cadastro"):
        tablet._decode_data_url_image(raw)
