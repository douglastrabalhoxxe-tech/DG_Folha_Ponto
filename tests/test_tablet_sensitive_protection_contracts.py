"""Proteção tablet: AEAD/MAC reais, transação do chamador e bases sintéticas.

Não registra ponto nem altera decisão facial. O seed imutável é clonado por
SQLite.backup; migração schema15 só atua sobre cópia não ativa recém-criada.
"""

import base64
import hashlib
import hmac
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from nucleo.database import init_db, set_db_path_for_testing
from nucleo.tablet_data_crypto import (
    TOKEN_PREFIX,
    TabletDataIntegrityError,
    TabletDataKeyError,
    decrypt_tablet_json,
    encrypt_tablet_json,
    provision_tablet_data_keyring,
)
from servicos import tablet_piloto_service as tablet
from servicos.tablet_data_migration_service import migrate_tablet_data_schema15, tablet_data_schema_ready
from servicos.tablet_piloto_db import init_tablet_piloto_db
from tests._partes import trocar_nas_partes

DEVICE = {"local_instalacao": "Local sintetico", "gps_latitude_fixa": 0.0,
          "gps_longitude_fixa": -46.0, "gps_precisao_fixa": 5.0}
PUNCH = {"obra_local": "Obra sintetica", "geolocalizacao_justificativa": "",
         "latitude": 0.0, "longitude": -46.0, "precisao_metros": 5.0,
         "localizacao_erro": "", "motivo_rejeicao": None,
         "observacao": "Observacao sintetica", "revisado_por": "",
         "erro_aplicacao": "", "mapeamento_observacao": ""}
OFFICIAL = ("registros_ponto", "ponto_integridade_log", "dominio_outbox", "auditoria_log")


def rows(conn, table):
    return [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY id")]


def official(conn):
    return {table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
            for table in OFFICIAL}


@pytest.fixture(scope="module")
def protection_seed(tmp_path_factory, sqlite_test_directory):
    import app as app_module
    import nucleo.database as database
    import nucleo.field_crypto as crypto
    import servicos.tablet_piloto_db as tablet_db

    root = tmp_path_factory.mktemp("tablet-protection-seed")
    sqlite_test_directory(root)
    source = root / "source.db"
    config = root / "synthetic.ini"
    config.write_text("[server]\nsecret_key=synthetic-tablet-protection\n", encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        for module in (app_module, database, crypto):
            patch.setattr(module, "_CONFIG_PATH", str(config))
        patch.setattr(tablet_db, "BASE_DIR", root)
        patch.setattr(tablet_db, "LEGACY_TABLET_DB_PATH", root / "absent-legacy-synthetic.db")
        trocar_nas_partes(patch, tablet, "BIOMETRIA_DIR", root / "synthetic-biometria")
        set_db_path_for_testing(str(source))
        init_db()
        init_tablet_piloto_db()
        app = app_module.create_app({"TESTING": True})
        with closing(sqlite3.connect(source)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            for index in (1, 2):
                conn.execute("INSERT INTO tablet_dispositivos(id,nome,identificador_unico,chave_hash,status,local_instalacao) "
                             "VALUES(?,?,?,?,'ativo',?)", (index, f"Tablet sintetico {index}", f"synthetic-{index}",
                                                         "synthetic-hash", f"Local {index}"))
                conn.execute("INSERT INTO tablet_funcionarios(funcionario_id_sistema,nome) VALUES(?,?)",
                             (index, f"Pessoa sintetica {index}"))
                conn.execute("INSERT INTO tablet_batidas(id,uuid_batida,funcionario_id_sistema,dispositivo_id,data_hora_local,obra_local) "
                             "VALUES(?,?,?,?,?,?)", (index, f"00000000-0000-4000-8000-{index:012d}", index, index,
                                                   "2026-01-05T08:00:00", f"Obra {index}"))
            conn.commit()
            original = (rows(conn, "tablet_dispositivos"), rows(conn, "tablet_batidas"), official(conn))
    return source, app, original


@pytest.fixture
def legacy_db(tmp_path, protection_seed):
    source, app, original = protection_seed
    bootstrap = tmp_path / "bootstrap.db"
    set_db_path_for_testing(str(bootstrap))
    init_db()
    target = tmp_path / "target.db"
    with closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    with closing(sqlite3.connect(target)) as conn, app.app_context():
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        yield SimpleNamespace(conn=conn, path=target, app=app)
    with closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        assert (rows(conn, "tablet_dispositivos"), rows(conn, "tablet_batidas"), official(conn)) == original


@pytest.fixture
def protected_db(legacy_db, tmp_path, monkeypatch):
    key = tmp_path / "synthetic-tablet.keys.json"
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(key))
    provision_tablet_data_keyring(key)
    result = migrate_tablet_data_schema15(legacy_db.path, keyring_path=key,
                                          approval_reference="SYNTHETIC-HELPER-TEST",
                                          retention_policy="synthetic-only")
    assert result["schema_version"] == 15
    assert tablet_data_schema_ready(legacy_db.conn) is True
    legacy_db.key = key
    yield legacy_db


def prepare_device(conn, encrypted):
    payload = {**DEVICE, **({"preservado": "extra sintetico"} if encrypted else {})}
    token = encrypt_tablet_json(payload, table="tablet_dispositivos", record=1, field="dados_sensiveis") if encrypted else ""
    conn.execute("UPDATE tablet_dispositivos SET local_instalacao=?,gps_latitude_fixa=?,gps_longitude_fixa=?,"
                 "gps_precisao_fixa=?,dados_sensiveis_criptografados=? WHERE id=1", (*DEVICE.values(), token))
    conn.commit()
    return payload


def prepare_punch(conn, encrypted, use_uuid):
    record = "00000000-0000-4000-8000-000000000001" if use_uuid else 1
    payload = {field: value for field, value in PUNCH.items() if value not in (None, "")}
    if encrypted:
        payload["preservado"] = "extra sintetico"
    token = encrypt_tablet_json(payload, table="tablet_batidas", record=record, field="dados_sensiveis") if encrypted else ""
    assignments = ",".join(f"{field}=?" for field in PUNCH)
    conn.execute(f"UPDATE tablet_batidas SET {assignments},uuid_batida=?,dados_sensiveis_criptografados=?,"
                 "hash_integridade='legacy-synthetic-hash' WHERE id=1",
                 (*PUNCH.values(), record if use_uuid else "", token))
    conn.commit()
    return record, payload


@pytest.mark.parametrize("encrypted", [False, True])
@pytest.mark.parametrize("location", [None, "Novo local sintetico", ""])
@pytest.mark.parametrize("clear_gps", [False, True])
@pytest.mark.parametrize("gps", [None, {"latitude": -12.0, "longitude": -45.0, "precisao_metros": 0.0}])
def test_protect_device_preserva_campos_cripto_e_transacao(protected_db, encrypted, location, clear_gps, gps):
    conn = protected_db.conn
    expected = prepare_device(conn, encrypted)
    before = rows(conn, "tablet_dispositivos")
    official_before = official(conn)
    if location is not None:
        expected["local_instalacao"] = location
    if clear_gps:
        expected.update(gps_latitude_fixa=None, gps_longitude_fixa=None, gps_precisao_fixa=None)
    if gps is not None:
        expected.update(gps_latitude_fixa=gps["latitude"], gps_longitude_fixa=gps["longitude"], gps_precisao_fixa=gps["precisao_metros"])
    tablet._protect_device_sensitive(conn, "1", local_instalacao=location, gps=gps, clear_gps=clear_gps)
    after = rows(conn, "tablet_dispositivos")
    assert conn.in_transaction is True
    assert after[1] == before[1]
    assert after[0]["local_instalacao"] == ""
    assert all(after[0][field] is None for field in DEVICE if field != "local_instalacao")
    assert decrypt_tablet_json(after[0]["dados_sensiveis_criptografados"], table="tablet_dispositivos", record=1,
                               field="dados_sensiveis") == expected
    assert official(conn) == official_before
    with closing(sqlite3.connect(protected_db.path)) as independent:
        independent.row_factory = sqlite3.Row
        assert rows(independent, "tablet_dispositivos") == before
    conn.rollback()
    assert rows(conn, "tablet_dispositivos") == before


@pytest.mark.parametrize("encrypted", [False, True])
@pytest.mark.parametrize("use_uuid", [False, True])
@pytest.mark.parametrize("updates", [None, {}, {"observacao": "Nova observacao", "latitude": None},
                                      {"observacao": "", "campo_inexistente": "ignorar", "funcionario_id_sistema": 99}])
def test_protect_batida_vincula_uuid_identidade_mac_e_filtro_de_campos(protected_db, encrypted, use_uuid, updates):
    conn = protected_db.conn
    record, expected = prepare_punch(conn, encrypted, use_uuid)
    expected.update({field: value for field, value in (updates or {}).items() if field in tablet._TABLET_PUNCH_SENSITIVE_FIELDS})
    before = rows(conn, "tablet_batidas")
    official_before = official(conn)
    tablet._protect_batida_sensitive(conn, "1", updates=updates)
    after = rows(conn, "tablet_batidas")
    assert conn.in_transaction is True and after[1] == before[1]
    assert {field: after[0][field] for field in ("uuid_batida", "funcionario_id_sistema", "dispositivo_id", "data_hora_local",
                                               "status_aplicacao", "status_revisao")} == {
        field: before[0][field] for field in ("uuid_batida", "funcionario_id_sistema", "dispositivo_id", "data_hora_local",
                                             "status_aplicacao", "status_revisao")}
    assert all(after[0][field] in (None, "") for field in PUNCH) and after[0]["hash_integridade"] == ""
    assert decrypt_tablet_json(after[0]["dados_sensiveis_criptografados"], table="tablet_batidas", record=record,
                               field="dados_sensiveis") == expected
    canonical = json.dumps({"uuid": record, "funcionario_id": 1, "dispositivo_id": 1,
                            "data_hora_local": "2026-01-05T08:00:00", "dados_sensiveis": expected},
                           ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    keyring = json.loads(protected_db.key.read_text())
    kid = keyring["active_key_id"]
    material = base64.urlsafe_b64decode(keyring["keys"][kid]["material"] + "==")
    expected_mac = hmac.new(material, f"tablet_batidas:{record}:{canonical}".encode(), hashlib.sha256).hexdigest()
    assert after[0]["integridade_mac"] == f"tablet:hmac:v1:{kid}:{expected_mac}"
    assert official(conn) == official_before
    conn.rollback()
    assert rows(conn, "tablet_batidas") == before


@pytest.mark.parametrize("kind", ["device", "punch"])
def test_schema_legado_sem_coluna_nao_grava_nem_provisiona_chave(legacy_db, tmp_path, monkeypatch, kind):
    key = tmp_path / "absent-synthetic.keys.json"
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(key))
    conn = legacy_db.conn
    table = "tablet_dispositivos" if kind == "device" else "tablet_batidas"
    before = rows(conn, table)
    original_official = official(conn)
    changes = conn.total_changes
    if kind == "device":
        tablet._protect_device_sensitive(conn, 1, local_instalacao="Nao deve gravar")
    else:
        tablet._protect_batida_sensitive(conn, 1, updates={"observacao": "Nao deve gravar"})
    assert rows(conn, table) == before and conn.total_changes == changes
    assert official(conn) == original_official and key.exists() is False


def damaged_token(token):
    encoded = token.removeprefix(TOKEN_PREFIX)
    envelope = json.loads(base64.urlsafe_b64decode(encoded + "=="))
    ciphertext = bytearray(base64.urlsafe_b64decode(envelope["ct"] + "=="))
    ciphertext[-1] ^= 1
    envelope["ct"] = base64.urlsafe_b64encode(ciphertext).decode().rstrip("=")
    return TOKEN_PREFIX + base64.urlsafe_b64encode(json.dumps(envelope).encode()).decode().rstrip("=")


@pytest.mark.parametrize("kind", ["device", "punch"])
@pytest.mark.parametrize("attack", ["tamper", "other_record", "other_field"])
def test_envelope_adulterado_ou_trocado_falha_sem_fallback_ou_efeito(protected_db, kind, attack):
    conn = protected_db.conn
    table = "tablet_dispositivos" if kind == "device" else "tablet_batidas"
    if kind == "device":
        prepare_device(conn, True)
        record = 1
    else:
        record, _expected = prepare_punch(conn, True, True)
    token = encrypt_tablet_json({"observacao": "injetada"}, table=table,
                                record="outro-registro" if attack == "other_record" else record,
                                field="outro-campo" if attack == "other_field" else "dados_sensiveis")
    if attack == "tamper":
        token = damaged_token(token)
    conn.execute(f"UPDATE {table} SET dados_sensiveis_criptografados=? WHERE id=1", (token,))
    conn.commit()
    before = rows(conn, table)
    original_official = official(conn)
    changes = conn.total_changes
    with pytest.raises(TabletDataIntegrityError):
        if kind == "device":
            tablet._protect_device_sensitive(conn, 1)
        else:
            tablet._protect_batida_sensitive(conn, 1)
    assert rows(conn, table) == before and conn.total_changes == changes
    assert official(conn) == original_official


@pytest.mark.parametrize("kind", ["device", "punch"])
def test_sem_chave_nao_limpa_plaintext_nem_cria_dados(protected_db, tmp_path, monkeypatch, kind):
    conn = protected_db.conn
    table = "tablet_dispositivos" if kind == "device" else "tablet_batidas"
    if kind == "device":
        prepare_device(conn, False)
    else:
        prepare_punch(conn, False, True)
    before = rows(conn, table)
    original_official = official(conn)
    key = tmp_path / "unavailable.keys.json"
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(key))
    with pytest.raises(TabletDataKeyError):
        if kind == "device":
            tablet._protect_device_sensitive(conn, 1)
        else:
            tablet._protect_batida_sensitive(conn, 1)
    assert rows(conn, table) == before and official(conn) == original_official
    assert not key.exists()


@pytest.mark.parametrize("kind", ["device", "punch"])
def test_trigger_aborta_update_sem_perder_estado(protected_db, kind):
    conn = protected_db.conn
    table = "tablet_dispositivos" if kind == "device" else "tablet_batidas"
    if kind == "device":
        prepare_device(conn, False)
    else:
        prepare_punch(conn, False, True)
    conn.execute(f"CREATE TRIGGER synthetic_refuse_update BEFORE UPDATE ON {table} "
                 "BEGIN SELECT RAISE(ABORT, 'synthetic protection refusal'); END")
    conn.commit()
    before = rows(conn, table)
    original_official = official(conn)
    with pytest.raises(sqlite3.IntegrityError, match="synthetic protection refusal"):
        if kind == "device":
            tablet._protect_device_sensitive(conn, 1)
        else:
            tablet._protect_batida_sensitive(conn, 1)
    conn.rollback()
    assert rows(conn, table) == before and official(conn) == original_official
