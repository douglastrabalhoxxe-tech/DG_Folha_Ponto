"""Snapshots imutáveis, modelos e vínculo de chave: testes sintéticos reais."""

import base64
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from functools import lru_cache
from pathlib import Path

import pytest

from nucleo.field_crypto import encrypt_json
from servicos import kiosk_offline_facial_service as offline
from servicos.tablet_piloto_db import get_tablet_conn
from tests.test_cob_offline_validacao import _dispositivo_dict, _jwk_e_privada
from tests.test_kiosk_offline_autoridade import add_next_provision
from tests.test_kiosk_offline_autoridade import provisionado as provisionado


def stored_provision(provision_id):
    with get_tablet_conn() as conn:
        return dict(conn.execute("SELECT * FROM tablet_offline_provisionamentos WHERE provision_id=?", (provision_id,)).fetchone())


def auth_payload(state):
    _app, provision, _private, credential, _emitted, _clock = state
    row = stored_provision(provision["provision_id"])
    return {"identificador_unico": "dev-off", "chave": credential, "chave_publica_jwk": json.loads(row["chave_publica_jwk"])}


def test_biometrias_invalidas_nao_sao_provisionadas(provisionado):
    with get_tablet_conn() as conn:
        original = dict(conn.execute("SELECT embedding_criptografado, foto_cadastro_hash FROM tablet_biometrias WHERE funcionario_id_sistema=1").fetchone())
    cases = [([], "a" * 64), ({"valores": []}, "a" * 64),
             ({"valores": ["invalido"] * 128}, "a" * 64),
             ({"valores": [float("nan")] * 128}, "a" * 64),
             ({"valores": [0.1] * 128}, "")]
    for payload, reference_hash in cases:
        with get_tablet_conn() as conn:
            conn.execute("UPDATE tablet_biometrias SET embedding_criptografado=?, foto_cadastro_hash=? WHERE funcionario_id_sistema=1", (encrypt_json(payload), reference_hash))
        with pytest.raises(ValueError, match="Nenhuma biometria facial valida"):
            offline._active_references()
    with get_tablet_conn() as conn:
        conn.execute("UPDATE tablet_biometrias SET embedding_criptografado=?, foto_cadastro_hash=? WHERE funcionario_id_sistema=1", (original["embedding_criptografado"], original["foto_cadastro_hash"]))
    assert len(offline._active_references()) == 1


def test_snapshot_legado_so_e_criado_quando_reproduzivel(provisionado):
    _app, provision, _private, _credential, emitted, _clock = provisionado
    original = stored_provision(provision["provision_id"])
    new_row = add_next_provision(provision, emitted.isoformat(), fingerprint=original["chave_publica_fingerprint"])
    references = offline._reference_snapshot_for_validation(new_row)
    assert len(references) == 1
    assert references[0]["referencia_hash"] == "a" * 64
    assert offline._reference_snapshot_for_validation(new_row) == references
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT count(*) FROM tablet_offline_referencias_snapshot WHERE provision_id=?", (new_row["provision_id"],)).fetchone()[0] == 1
        with pytest.raises(RuntimeError, match="Snapshot facial offline divergente"):
            offline._persist_reference_snapshot(conn, new_row["provision_id"], references, "b" * 64)
    with pytest.raises(PermissionError, match="Snapshot facial offline divergente"):
        offline._reference_snapshot_for_validation({**new_row, "referencias_hash": "b" * 64})

    unavailable = add_next_provision(provision, emitted.isoformat(), fingerprint=original["chave_publica_fingerprint"])
    unavailable["referencias_hash"] = "c" * 64
    with pytest.raises(PermissionError, match="historico indisponivel"):
        offline._reference_snapshot_for_validation(unavailable)
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT count(*) FROM tablet_offline_referencias_snapshot WHERE provision_id=?", (unavailable["provision_id"],)).fetchone()[0] == 0


def test_falha_de_confirmacao_do_snapshot_desfaz_insercao(provisionado):
    _app, provision, _private, _credential, emitted, _clock = provisionado
    original = stored_provision(provision["provision_id"])
    new_row = add_next_provision(provision, emitted.isoformat(), fingerprint=original["chave_publica_fingerprint"])
    references = offline._active_references()
    with pytest.raises(RuntimeError, match="nao foi confirmado"), get_tablet_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        offline._persist_reference_snapshot(conn, new_row["provision_id"], references, "b" * 64)
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT count(*) FROM tablet_offline_referencias_snapshot WHERE provision_id=?", (new_row["provision_id"],)).fetchone()[0] == 0


def test_snapshot_com_valores_nao_numericos_e_recusado():
    row = {"modelo_versao": "sface-2021dec-v1", "embedding_criptografado": encrypt_json({"valores": ["nao-numerico"] * 128})}
    with pytest.raises(RuntimeError, match="Snapshot facial offline corrompido") as error:
        offline._decode_reference_snapshot_rows([row])
    assert isinstance(error.value.__cause__, ValueError)


def test_reuso_de_provisionamento_nao_duplica_snapshots_e_autoridade(provisionado):
    _app, provision, _private, _credential, _emitted, _clock = provisionado
    with get_tablet_conn() as conn:
        before = tuple(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                       for table in ("tablet_offline_provisionamentos", "tablet_offline_referencias_snapshot", "tablet_auditoria"))
    reused = offline.provisionar_kiosk_offline(auth_payload(provisionado))
    assert reused["provision_id"] == provision["provision_id"]
    assert reused["manifesto_hash"] == provision["manifesto_hash"]
    assert reused["referencias_hash"] == provision["referencias_hash"]
    with get_tablet_conn() as conn:
        after = tuple(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                      for table in ("tablet_offline_provisionamentos", "tablet_offline_referencias_snapshot", "tablet_auditoria"))
    assert after == before
    jwk, _new_private = _jwk_e_privada()
    with pytest.raises(PermissionError, match="Chave forte.*divergente"):
        offline.provisionar_kiosk_offline({**auth_payload(provisionado), "chave_publica_jwk": jwk})


def test_autorizacao_reidrata_gps_cifrado_com_chave_sintetica(provisionado, tmp_path, monkeypatch):
    from nucleo.database import set_db_path_for_testing
    from nucleo.tablet_data_crypto import provision_tablet_data_keyring
    from servicos.tablet_data_migration_service import migrate_tablet_data_schema15
    from servicos.tablet_piloto_db import tablet_db_path

    app = provisionado[0]
    device = _dispositivo_dict(app)
    keyring = tmp_path / "tablet-test.keys.json"
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(keyring))
    provision_tablet_data_keyring(keyring)
    # A proteção schema15 é uma migração explícita, não faz parte do bootstrap.
    # Confirma identidade/caminho da fixture e migra cópia fora da base ativa.
    source = tablet_db_path().resolve()
    assert source.is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert source.name == "t.db"
    target = tmp_path / "tablet-schema15-synthetic.db"
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dest:
        src.backup(dest)
    result = migrate_tablet_data_schema15(target, keyring_path=keyring,
                                         approval_reference="TEST-ONLY-SYNTHETIC", retention_policy="fixture-ephemeral")
    assert result["schema_version"] == 15
    set_db_path_for_testing(str(target))
    with get_tablet_conn() as conn:
        protected = conn.execute("SELECT gps_latitude_fixa, dados_sensiveis_criptografados FROM tablet_dispositivos WHERE id=?", (device["id"],)).fetchone()
        assert protected["gps_latitude_fixa"] is None
        assert protected["dados_sensiveis_criptografados"]
    authorized = offline._device_authorized(auth_payload(provisionado))
    assert authorized["gps_latitude_fixa"] == -23.5
    assert authorized["gps_longitude_fixa"] == -46.6
    assert offline._gps_fixed_hash(authorized) == provisionado[1]["gps_fixo_hash"]
    with pytest.raises(PermissionError, match="Dispositivo nao autorizado"):
        offline._device_authorized({"identificador_unico": "dev-off", "chave": "x" * 64})


def test_corrida_de_vinculo_nao_sobrescreve_nova_chave(provisionado, monkeypatch):
    original_authorize = offline._device_authorized
    payload = auth_payload(provisionado)

    def concurrent_change(request):
        device = original_authorize(request)
        with get_tablet_conn() as conn:
            conn.execute("UPDATE tablet_dispositivos SET offline_chave_publica_fingerprint=? WHERE id=?", ("f" * 64, device["id"]))
        return device

    monkeypatch.setattr(offline, "_device_authorized", concurrent_change)
    with pytest.raises(PermissionError, match="Chave forte.*nao autorizada"):
        offline.provisionar_kiosk_offline(payload)
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT offline_chave_publica_fingerprint FROM tablet_dispositivos WHERE identificador_unico='dev-off'").fetchone()[0] == "f" * 64
        assert conn.execute("SELECT count(*) FROM tablet_offline_provisionamentos").fetchone()[0] == 1


def test_download_modelo_autenticado_e_erros_de_integridade(provisionado, tmp_path, monkeypatch):
    auth = auth_payload(provisionado)
    path, manifest = offline.obter_modelo_kiosk_offline(auth, "YUNET")
    assert path.name == "face_detection_yunet_2023mar.onnx"
    assert manifest["id"] == "yunet" and manifest["size"] > 0
    with pytest.raises(ValueError, match="Modelo facial offline invalido"):
        offline.obter_modelo_kiosk_offline(auth, "desconhecido")
    monkeypatch.setattr(offline, "status_motor_facial", lambda **_kw: {"disponivel": False, "erro": "motor sintetico indisponivel"})
    with pytest.raises(RuntimeError, match="motor sintetico"):
        offline._model_manifest()
    monkeypatch.setattr(offline, "status_motor_facial", lambda **_kw: {"disponivel": True})
    missing = tmp_path / "synthetic-model.onnx"
    spec = {"filename": missing.name, "path": missing, "sha256": "a" * 64}
    monkeypatch.setattr(offline, "EXPECTED_MODELS", {"synthetic": spec})
    monkeypatch.setattr(offline, "_model_hash_cached", lru_cache(maxsize=8)(offline._model_hash_cached.__wrapped__))
    with pytest.raises(RuntimeError, match="Modelo facial ausente"):
        offline._model_manifest()
    missing.write_bytes(b"synthetic-not-a-real-onnx")
    with pytest.raises(RuntimeError, match="Integridade invalida do modelo"):
        offline._model_manifest()
    spec["sha256"] = hashlib.sha256(missing.read_bytes()).hexdigest()
    assert offline._model_manifest()[0]["sha256"] == spec["sha256"]


def test_chaves_invalidas_foto_vazia_e_erro_sql_nao_viram_replay(provisionado):
    from tests.test_kiosk_offline_autoridade import signed_payload

    for jwk in (None, {"kty": "EC", "crv": "P-256", "x": "YQ", "y": "YQ"},
                {"kty": "EC", "crv": "P-256", "x": base64.urlsafe_b64encode(b"\0" * 32).rstrip(b"=").decode(),
                 "y": base64.urlsafe_b64encode(b"\0" * 32).rstrip(b"=").decode()}):
        with pytest.raises(ValueError, match="Chave publica offline"):
            offline._public_key_from_jwk(jwk)
    with pytest.raises(ValueError, match="Foto facial offline vazia"):
        offline._parse_photo_data_url("data:image/jpeg;base64,")
    payload = signed_payload(provisionado)
    device = _dispositivo_dict(provisionado[0])
    validation = offline.validar_batida_kiosk_offline(payload, device)
    with get_tablet_conn() as conn:
        conn.execute("PRAGMA query_only=ON")
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            offline.reservar_nonce_offline(conn, device["id"], payload["uuid_batida"], validation)


def test_provisionamento_exige_identidade_quiosque_e_gps_fixo(provisionado):
    auth = auth_payload(provisionado)
    with pytest.raises(ValueError, match="Dispositivo nao informado"):
        offline._device_authorized({})
    with get_tablet_conn() as conn:
        conn.execute("UPDATE tablet_dispositivos SET modo_kiosk=0 WHERE identificador_unico='dev-off'")
    with pytest.raises(PermissionError, match="somente no quiosque fixo"):
        offline._device_authorized(auth)
    with get_tablet_conn() as conn:
        conn.execute("UPDATE tablet_dispositivos SET modo_kiosk=1, gps_modo='sempre' WHERE identificador_unico='dev-off'")
    assert offline._gps_fixed_hash({"gps_modo": "sempre"}) == ""
    with pytest.raises(PermissionError, match="localizacao fixa.*provisionamento"):
        offline.provisionar_kiosk_offline(auth)
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT count(*) FROM tablet_offline_provisionamentos").fetchone()[0] == 1


def test_gps_alterado_sem_revogacao_e_auditoria_nao_tem_recuperacao(provisionado):
    from tests.test_kiosk_offline_autoridade import signed_payload

    app = provisionado[0]
    with get_tablet_conn() as conn:
        conn.execute("UPDATE tablet_dispositivos SET gps_latitude_fixa=-22.0 WHERE identificador_unico='dev-off'")
    with pytest.raises(PermissionError, match="Localizacao fixa do quiosque mudou"):
        offline.validar_batida_kiosk_offline(signed_payload(provisionado), _dispositivo_dict(app))
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT count(*) FROM tablet_batidas").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM tablet_offline_nonces").fetchone()[0] == 0


def test_gps_historico_continua_valido_apos_migrar_auditoria_cifrada(provisionado, tmp_path, monkeypatch):
    from datetime import timedelta

    from nucleo.database import set_db_path_for_testing
    from nucleo.tablet_data_crypto import TabletDataIntegrityError, provision_tablet_data_keyring
    from servicos.tablet_data_migration_service import migrate_tablet_data_schema15
    from servicos.tablet_piloto_db import tablet_db_path
    from tests.test_kiosk_offline_autoridade import audit, signed_payload

    app, provision, _private, _credential, emitted, clock = provisionado
    old = _dispositivo_dict(app)
    cut = emitted + timedelta(hours=1)
    clock[0] = emitted + timedelta(hours=2)
    with get_tablet_conn() as conn:
        conn.execute("UPDATE tablet_dispositivos SET gps_latitude_fixa=-22.0, gps_localizacao_fixa_em=? WHERE id=?", (cut.isoformat(), old["id"]))
        conn.execute("UPDATE tablet_offline_provisionamentos SET status='revogado' WHERE provision_id=?", (provision["provision_id"],))
    audit(old, "configurar_gps", cut, {"localizacao_redefinida": True, "gps_modo": "fixo"})
    payload = signed_payload(provisionado, capture=cut - timedelta(minutes=1),
                             localizacao_status="obtida", latitude=old["gps_latitude_fixa"],
                             longitude=old["gps_longitude_fixa"], localizacao_capturada_em=old["gps_localizacao_fixa_em"])
    before = offline.validar_batida_kiosk_offline(payload, _dispositivo_dict(app))
    assert before["gps_provisionamento_historico"] is True

    source = tablet_db_path().resolve()
    assert source.is_relative_to(Path(tempfile.gettempdir()).resolve()) and source.name == "t.db"
    target = tmp_path / "historical-gps-schema15-synthetic.db"
    keyring = tmp_path / "historical-gps.keys.json"
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(keyring))
    provision_tablet_data_keyring(keyring)
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dest:
        src.backup(dest)
    migrate_tablet_data_schema15(target, keyring_path=keyring,
                                 approval_reference="TEST-ONLY-SYNTHETIC", retention_policy="fixture-ephemeral")
    set_db_path_for_testing(str(target))
    device = offline._device_authorized(auth_payload(provisionado))
    assert device["gps_latitude_fixa"] == -22.0
    after = offline.validar_batida_kiosk_offline(payload, device)
    assert after["gps_provisionamento_historico"] is True
    assert after["gps_redefinido_em"] == before["gps_redefinido_em"]
    with get_tablet_conn() as conn:
        audit_row = conn.execute("SELECT id, detalhes_json, detalhes_criptografados FROM tablet_auditoria WHERE acao='configurar_gps' ORDER BY id DESC LIMIT 1").fetchone()
        other_cipher = conn.execute("SELECT detalhes_criptografados FROM tablet_auditoria WHERE id<>? AND detalhes_criptografados<>'' LIMIT 1", (audit_row["id"],)).fetchone()[0]
    assert audit_row["detalhes_json"] == "{}"
    for invalid_cipher in ("tablet:enc:v1:corrompido", other_cipher):
        with get_tablet_conn() as conn:
            conn.execute("UPDATE tablet_auditoria SET detalhes_criptografados=?, detalhes_json=? WHERE id=?",
                         (invalid_cipher, json.dumps({"localizacao_redefinida": True, "gps_modo": "fixo"}), audit_row["id"]))
        with pytest.raises(TabletDataIntegrityError):
            offline.validar_batida_kiosk_offline(payload, device)
    with get_tablet_conn() as conn:
        conn.execute("UPDATE tablet_auditoria SET detalhes_criptografados=?, detalhes_json='{}' WHERE id=?", (audit_row["detalhes_criptografados"], audit_row["id"]))
    assert offline.validar_batida_kiosk_offline(payload, device)["gps_provisionamento_historico"] is True
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT count(*) FROM tablet_offline_nonces").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM tablet_batidas").fetchone()[0] == 0
