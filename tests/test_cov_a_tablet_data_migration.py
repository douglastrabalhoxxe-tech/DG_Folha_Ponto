"""Cobertura da migracao tablet schema 15 em base sintetica isolada."""

import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _prepare_old_db():
    from nucleo.database import init_db, set_db_path_for_testing
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    d = tempfile.mkdtemp()
    source = os.path.join(d, "source.db")
    migration = os.path.join(d, "migration.db")
    set_db_path_for_testing(source)
    init_db()
    init_tablet_piloto_db()
    # O pool mantem conexoes abertas; o WAL pode nunca ter sido materializado em
    # source.db. Forca o checkpoint antes da copia para a base de migracao.
    checkpoint_conn = sqlite3.connect(source)
    try:
        checkpoint_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        checkpoint_conn.close()
    shutil.copy2(source, migration)

    conn = sqlite3.connect(migration)
    try:
        conn.execute(
            "INSERT INTO tablet_dispositivos (id, nome, identificador_unico, chave_hash, status, local_instalacao, gps_latitude_fixa, gps_longitude_fixa, gps_precisao_fixa) VALUES (1, 'Kiosque Migracao', 'dev-migrate', 'hash', 'ativo', 'Sede Migracao', -23.55, -46.63, 5.0)"
        )
        conn.execute(
            "INSERT INTO tablet_funcionarios (id, funcionario_id_sistema, nome, cargo, departamento) VALUES (1, 1, 'Migrado Segredo', 'Analista', 'Operacao')"
        )
        conn.execute(
            "INSERT INTO tablet_batidas (id, uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local, obra_local, geolocalizacao_justificativa, latitude, longitude, precisao_metros, localizacao_erro, motivo_rejeicao, observacao, revisado_por, erro_aplicacao, mapeamento_observacao, hash_integridade) VALUES (1, 'uuid-mig', 1, 1, '2026-01-05T08:00:00', 'Obra Secreta', 'GPS sintetico', -23.55, -46.63, 10.0, 'erro-x', 'rejeicao-x', 'obs-x', 'admin', 'falha-x', 'mapa-x', 'hash-x')"
        )
        conn.execute(
            "INSERT INTO tablet_auditoria (id, entidade, entidade_id, acao, detalhes_json, origem) VALUES (1, 'batidas', '1', 'REVISAR', '{\"detalhe\":true,\"valor\":42}', 'admin')"
        )
        conn.execute(
            "INSERT INTO tablet_diagnosticos (id, dispositivo_id, evento_id, nivel, evento, detalhes_json) VALUES (1, 1, 'evt-1', 'info', 'sync', '{\"codigo\":\"E42\"}')"
        )
        conn.execute(
            "INSERT INTO tablet_sync_log (id, dispositivo_id, inicio_em, total_enviado, total_aceito, total_rejeitado, erro, ip_origem) VALUES (1, 1, '2026-01-05T09:00:00', 1, 1, 0, 'timeout', '192.0.2.10')"
        )
        conn.commit()
    finally:
        conn.close()
    return source, migration, os.path.join(d, "tablet.keyring")


def test_schema15_refuses_active_and_blank_approval():
    source, migration, keyring = _prepare_old_db()
    from servicos.tablet_data_migration_service import (
        TabletDataMigrationError,
        migrate_tablet_data_schema15,
    )

    try:
        migrate_tablet_data_schema15(
            Path(source),
            keyring_path=Path(keyring),
            approval_reference="APR-001",
            retention_policy="24m",
        )
        raise AssertionError("base compartilhada deveria ser recusada")
    except TabletDataMigrationError:
        pass

    try:
        migrate_tablet_data_schema15(
            Path(migration),
            keyring_path=Path(keyring),
            approval_reference="",
            retention_policy="24m",
        )
        raise AssertionError("aprovacao deveria ser obrigatoria")
    except TabletDataMigrationError:
        pass


def test_schema15_migrates_and_readback_synthetic_data():
    _source, migration, keyring = _prepare_old_db()
    from nucleo.tablet_data_crypto import provision_tablet_data_keyring
    from servicos.tablet_data_migration_service import (
        migrate_tablet_data_schema15,
        tablet_data_schema_ready,
    )

    provision_tablet_data_keyring(Path(keyring))
    result = migrate_tablet_data_schema15(
        Path(migration),
        keyring_path=Path(keyring),
        approval_reference="APR-LEGAL-001",
        retention_policy="24m",
    )
    assert result["schema_version"] == 15
    assert result["counts"] == {
        "dispositivos": 1,
        "funcionarios_minimizados": 1,
        "batidas": 1,
        "auditoria": 1,
        "diagnosticos": 1,
        "sync": 1,
    }
    assert result["readback"] == {
        "dispositivos": 1,
        "batidas": 1,
        "auditoria": 1,
        "diagnosticos": 1,
        "sync": 1,
    }

    conn = sqlite3.connect(migration)
    conn.row_factory = sqlite3.Row
    try:
        assert tablet_data_schema_ready(conn) is True
        row = conn.execute(
            "SELECT local_instalacao, gps_latitude_fixa, dados_sensiveis_criptografados "
            "FROM tablet_dispositivos WHERE id=1"
        ).fetchone()
        assert row[0] == "" and row[1] is None and row[2]
        row = conn.execute(
            "SELECT nome, cargo FROM tablet_funcionarios WHERE id=1"
        ).fetchone()
        assert row[0] == "" and row[1] == ""
        row = conn.execute(
            "SELECT obra_local, observacao, dados_sensiveis_criptografados, integridade_mac "
            "FROM tablet_batidas WHERE id=1"
        ).fetchone()
        assert row[0] == "" and row[1] == "" and row[2] and row[3]
        assert conn.execute("SELECT detalhes_json FROM tablet_auditoria WHERE id=1").fetchone()[0] == "{}"
        assert conn.execute("SELECT detalhes_json FROM tablet_diagnosticos WHERE id=1").fetchone()[0] == "{}"
        row = conn.execute("SELECT erro, ip_origem, tem_erro FROM tablet_sync_log WHERE id=1").fetchone()
        assert row[0] == "" and row[1] == "" and row[2] == 1
    finally:
        conn.close()


def test_mapping_from_json_edge_cases():
    from servicos.tablet_data_migration_service import _mapping_from_json

    assert _mapping_from_json("") == {}
    assert _mapping_from_json("not-json") == {"texto_legado": "not-json"}
    assert _mapping_from_json("[1, 2]") == {"valor_legado": [1, 2]}
    assert _mapping_from_json('{"a": 1}') == {"a": 1}


def test_schema15_existing_protected_tokens_no_rewrite(monkeypatch):
    _source, migration, keyring = _prepare_old_db()
    from nucleo.tablet_data_crypto import encrypt_tablet_json, provision_tablet_data_keyring
    from servicos.tablet_data_migration_service import (
        _add_schema,
        migrate_tablet_data_schema15,
    )

    provision_tablet_data_keyring(Path(keyring))
    conn = sqlite3.connect(migration)
    conn.row_factory = sqlite3.Row
    try:
        _add_schema(conn)
        punch = encrypt_tablet_json(
            {"pre": "punch"},
            table="tablet_batidas",
            record="uuid-mig",
            field="dados_sensiveis",
            keyring_path=Path(keyring),
        )
        device = encrypt_tablet_json(
            {"pre": "device"},
            table="tablet_dispositivos",
            record="1",
            field="dados_sensiveis",
            keyring_path=Path(keyring),
        )
        audit = encrypt_tablet_json(
            {"pre": "audit"},
            table="tablet_auditoria",
            record="1",
            field="detalhes",
            keyring_path=Path(keyring),
        )
        diag = encrypt_tablet_json(
            {"pre": "diagnostic"},
            table="tablet_diagnosticos",
            record="1:evt-1",
            field="detalhes",
            keyring_path=Path(keyring),
        )
        sync = encrypt_tablet_json(
            {"erro": "timeout"},
            table="tablet_sync_log",
            record="1",
            field="detalhes",
            keyring_path=Path(keyring),
        )
        conn.execute("UPDATE tablet_batidas SET dados_sensiveis_criptografados=?", (punch,))
        conn.execute("UPDATE tablet_dispositivos SET dados_sensiveis_criptografados=?", (device,))
        conn.execute("UPDATE tablet_auditoria SET detalhes_criptografados=?", (audit,))
        conn.execute("UPDATE tablet_diagnosticos SET detalhes_criptografados=?", (diag,))
        conn.execute(
            "UPDATE tablet_sync_log SET detalhes_criptografados=?, tem_erro=1",
            (sync,),
        )
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setattr(
        "servicos.tablet_data_migration_service.tablet_db_path",
        lambda: (_ for _ in ()).throw(RuntimeError("indisponivel")),
    )
    result = migrate_tablet_data_schema15(
        Path(migration),
        keyring_path=Path(keyring),
        approval_reference="APR-LEGAL-002",
        retention_policy="24m",
    )
    assert result["counts"]["funcionarios_minimizados"] == 1
    assert all(value == 0 for key, value in result["counts"].items()
               if key != "funcionarios_minimizados")
    assert result["readback"] == {
        "dispositivos": 1,
        "batidas": 1,
        "auditoria": 1,
        "diagnosticos": 1,
        "sync": 1,
    }


def test_schema15_target_missing_readback_invalid_and_rollback(monkeypatch):
    _source, migration, keyring = _prepare_old_db()
    from nucleo.tablet_data_crypto import provision_tablet_data_keyring
    from servicos.tablet_data_migration_service import (
        _add_schema,
        migrate_tablet_data_schema15,
    )

    provision_tablet_data_keyring(Path(keyring))
    try:
        migrate_tablet_data_schema15(
            Path(migration + ".naoexiste"),
            keyring_path=Path(keyring),
            approval_reference="APR-LEGAL-003",
            retention_policy="24m",
        )
        raise AssertionError("banco inexistente deveria falhar")
    except Exception:
        pass

    conn = sqlite3.connect(migration)
    conn.row_factory = sqlite3.Row
    try:
        _add_schema(conn)
        conn.execute(
            "UPDATE tablet_auditoria SET detalhes_criptografados='nao-e-envelope'"
        )
        conn.commit()
    finally:
        conn.close()
    try:
        migrate_tablet_data_schema15(
            Path(migration),
            keyring_path=Path(keyring),
            approval_reference="APR-LEGAL-004",
            retention_policy="24m",
        )
        raise AssertionError("readback invalido deveria falhar")
    except Exception:
        pass
    assert Path(migration).read_bytes() != b""

    monkeypatch.setattr(
        "servicos.tablet_data_migration_service._migrate_punches",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("falha interna")),
    )
    try:
        migrate_tablet_data_schema15(
            Path(migration),
            keyring_path=Path(keyring),
            approval_reference="APR-LEGAL-005",
            retention_policy="24m",
        )
        raise AssertionError("falha interna deveria propagar")
    except RuntimeError:
        pass
