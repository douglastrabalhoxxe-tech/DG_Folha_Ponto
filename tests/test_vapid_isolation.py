"""VAPID padrão da suíte nunca consulta o destino/chaves operacionais."""

import base64
import os
import stat

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from servicos import push_notification_service as push

_collection_path = push._VAPID_PATH
_collection_keys = (os.getenv("FOLHA_PONTO_VAPID_PUBLIC"), os.getenv("FOLHA_PONTO_VAPID_PRIVATE"))


def test_pinagem_pre_coleta_e_por_teste_usa_chaveiro_sintetico(tmp_path):
    assert _collection_path.parent.name.startswith("folha-pytest-")
    assert _collection_keys == ("", "")
    assert tmp_path / "vapid-keys.json" == push._VAPID_PATH
    assert not push._VAPID_PATH.exists()
    keys = push.ensure_vapid_keys()
    assert push._VAPID_PATH.is_file()
    assert push.ensure_vapid_keys() == keys
    assert keys["contact"] == "mailto:synthetic@example.invalid"
    modo = stat.S_IMODE(push._VAPID_PATH.stat().st_mode)
    if os.name == "nt":
        # Windows nao implementa permissoes POSIX (chmod 0o600 vira 0o666).
        assert modo & 0o111 == 0
    else:
        assert modo == 0o600
    public = base64.urlsafe_b64decode(keys["public_key"] + "==")
    private = base64.urlsafe_b64decode(keys["private_key"] + "==")
    assert len(public) == 65 and len(private) == 32
    expected = ec.derive_private_key(int.from_bytes(private, "big"), ec.SECP256R1()).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint,
    )
    assert public == expected
