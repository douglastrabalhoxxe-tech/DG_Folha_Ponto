"""Migracao explicita e transacional da protecao de dados do tablet.

Este modulo nao e chamado pelo bootstrap. A base ativa e recusada por padrao;
assim, preparar e validar o codigo nao antecipa a migracao operacional.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, cast

from nucleo.tablet_data_crypto import (
    decrypt_tablet_json,
    encrypt_tablet_json,
    is_tablet_data_encrypted,
    tablet_data_mac,
)
from servicos.tablet_piloto_db import tablet_db_path

SCHEMA_VERSION = 15

DEVICE_FIELDS = (
    "local_instalacao",
    "gps_latitude_fixa",
    "gps_longitude_fixa",
    "gps_precisao_fixa",
)
PUNCH_FIELDS = (
    "obra_local",
    "geolocalizacao_justificativa",
    "latitude",
    "longitude",
    "precisao_metros",
    "localizacao_erro",
    "motivo_rejeicao",
    "observacao",
    "revisado_por",
    "erro_aplicacao",
    "mapeamento_observacao",
)


class TabletDataMigrationError(RuntimeError):
    """A migracao nao pode ser concluida com seguranca."""


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    from nucleo.database import validate_sql_identifier

    safe_table = validate_sql_identifier(table, kind="table")
    return {
        str(row["name"])
        for row in conn.execute(f"PRAGMA table_info({safe_table})").fetchall()
    }


def tablet_data_schema_ready(conn: sqlite3.Connection) -> bool:
    required = {
        "tablet_dispositivos": "dados_sensiveis_criptografados",
        "tablet_batidas": "dados_sensiveis_criptografados",
        "tablet_auditoria": "detalhes_criptografados",
        "tablet_diagnosticos": "detalhes_criptografados",
        "tablet_sync_log": "detalhes_criptografados",
    }
    return all(column in _table_columns(conn, table) for table, column in required.items())


def _add_schema(conn: sqlite3.Connection) -> None:
    additions: dict[str, tuple[str, ...]] = {
        "tablet_dispositivos": (
            "dados_sensiveis_criptografados TEXT NOT NULL DEFAULT ''",
        ),
        "tablet_batidas": (
            "dados_sensiveis_criptografados TEXT NOT NULL DEFAULT ''",
            "integridade_mac TEXT NOT NULL DEFAULT ''",
        ),
        "tablet_auditoria": (
            "detalhes_criptografados TEXT NOT NULL DEFAULT ''",
        ),
        "tablet_diagnosticos": (
            "detalhes_criptografados TEXT NOT NULL DEFAULT ''",
        ),
        "tablet_sync_log": (
            "detalhes_criptografados TEXT NOT NULL DEFAULT ''",
            "tem_erro INTEGER NOT NULL DEFAULT 0",
        ),
    }
    for table, definitions in additions.items():
        columns = _table_columns(conn, table)
        from nucleo.database import validate_sql_identifier

        safe_table = validate_sql_identifier(table, kind="table")
        for definition in definitions:
            column = definition.split()[0]
            safe_column = validate_sql_identifier(column, kind="column")
            if safe_column not in columns:
                conn.execute(f"ALTER TABLE {safe_table} ADD COLUMN {definition}")


def _mapping_from_json(value: object) -> dict[str, object]:
    raw = str(value or "")
    if not raw:
        return {}
    try:
        decoded: object = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {"texto_legado": raw}
    if isinstance(decoded, dict):
        return {str(key): item for key, item in cast(dict[object, object], decoded).items()}
    return {"valor_legado": decoded}


def _sensitive_payload(row: Mapping[str, object], fields: Iterable[str]) -> dict[str, object]:
    return {field: row.get(field) for field in fields if row.get(field) not in (None, "")}


def _migrate_devices(conn: sqlite3.Connection, keyring_path: Path) -> int:
    migrated = 0
    rows = conn.execute("SELECT * FROM tablet_dispositivos ORDER BY id").fetchall()
    for raw in rows:
        row = dict(raw)
        token = str(row.get("dados_sensiveis_criptografados") or "")
        payload = _sensitive_payload(row, DEVICE_FIELDS)
        if not token:
            token = encrypt_tablet_json(
                payload,
                table="tablet_dispositivos",
                record=row["id"],
                field="dados_sensiveis",
                keyring_path=keyring_path,
            )
            migrated += 1
        conn.execute(
            """
            UPDATE tablet_dispositivos
            SET dados_sensiveis_criptografados=?, local_instalacao='',
                gps_latitude_fixa=NULL, gps_longitude_fixa=NULL,
                gps_precisao_fixa=NULL
            WHERE id=?
            """,
            (token, row["id"]),
        )
    return migrated


def _migrate_employees(conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        """
        UPDATE tablet_funcionarios
        SET nome='', cargo='', departamento=''
        WHERE nome<>'' OR cargo<>'' OR departamento<>''
        """
    )
    return int(cur.rowcount)


def _migrate_punches(conn: sqlite3.Connection, keyring_path: Path) -> int:
    migrated = 0
    rows = conn.execute("SELECT * FROM tablet_batidas ORDER BY id").fetchall()
    for raw in rows:
        row = dict(raw)
        record = str(row.get("uuid_batida") or row["id"])
        token = str(row.get("dados_sensiveis_criptografados") or "")
        if token:
            payload = decrypt_tablet_json(
                token,
                table="tablet_batidas",
                record=record,
                field="dados_sensiveis",
                keyring_path=keyring_path,
            )
        else:
            payload = _sensitive_payload(row, PUNCH_FIELDS)
            token = encrypt_tablet_json(
                payload,
                table="tablet_batidas",
                record=record,
                field="dados_sensiveis",
                keyring_path=keyring_path,
            )
            migrated += 1
        mac = tablet_data_mac(
            json.dumps(
                {
                    "uuid": record,
                    "funcionario_id": row.get("funcionario_id_sistema"),
                    "dispositivo_id": row.get("dispositivo_id"),
                    "data_hora_local": row.get("data_hora_local"),
                    "dados_sensiveis": payload,
                },
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            ),
            domain=f"tablet_batidas:{record}",
            keyring_path=keyring_path,
        )
        conn.execute(
            """
            UPDATE tablet_batidas
            SET dados_sensiveis_criptografados=?, integridade_mac=?,
                obra_local='', geolocalizacao_justificativa='',
                latitude=NULL, longitude=NULL, precisao_metros=NULL,
                localizacao_erro='', motivo_rejeicao='', observacao='',
                revisado_por='', erro_aplicacao='', mapeamento_observacao='',
                hash_integridade=''
            WHERE id=?
            """,
            (token, mac, row["id"]),
        )
    return migrated


def _migrate_json_table(
    conn: sqlite3.Connection,
    *,
    table: str,
    source_column: str,
    record_expression: str,
    keyring_path: Path,
) -> int:
    migrated = 0
    rows = conn.execute(f"SELECT *, {record_expression} AS _record FROM {table} ORDER BY id").fetchall()
    for raw in rows:
        row = dict(raw)
        record = str(row["_record"])
        token = str(row.get("detalhes_criptografados") or "")
        if not token:
            token = encrypt_tablet_json(
                _mapping_from_json(row.get(source_column)),
                table=table,
                record=record,
                field="detalhes",
                keyring_path=keyring_path,
            )
            migrated += 1
        conn.execute(
            f"UPDATE {table} SET detalhes_criptografados=?, {source_column}='{{}}' WHERE id=?",
            (token, row["id"]),
        )
    return migrated


def _migrate_sync(conn: sqlite3.Connection, keyring_path: Path) -> int:
    migrated = 0
    rows = conn.execute("SELECT * FROM tablet_sync_log ORDER BY id").fetchall()
    for raw in rows:
        row = dict(raw)
        token = str(row.get("detalhes_criptografados") or "")
        if token:
            protected = decrypt_tablet_json(
                token,
                table="tablet_sync_log",
                record=row["id"],
                field="detalhes",
                keyring_path=keyring_path,
            )
        else:
            protected = {
                "erro": row.get("erro") or "",
                "ip_origem": row.get("ip_origem") or "",
            }
            token = encrypt_tablet_json(
                protected,
                table="tablet_sync_log",
                record=row["id"],
                field="detalhes",
                keyring_path=keyring_path,
            )
            migrated += 1
        conn.execute(
            "UPDATE tablet_sync_log SET detalhes_criptografados=?, tem_erro=?, erro='', ip_origem='' WHERE id=?",
            (token, int(bool(protected.get("erro"))), row["id"]),
        )
    return migrated


def _readback(conn: sqlite3.Connection, keyring_path: Path) -> dict[str, int]:
    checked = {"dispositivos": 0, "batidas": 0, "auditoria": 0, "diagnosticos": 0, "sync": 0}
    for table, record_expr, field, bucket in (
        ("tablet_dispositivos", "CAST(id AS TEXT)", "dados_sensiveis", "dispositivos"),
        ("tablet_batidas", "COALESCE(NULLIF(uuid_batida, ''), CAST(id AS TEXT))", "dados_sensiveis", "batidas"),
        ("tablet_auditoria", "CAST(id AS TEXT)", "detalhes", "auditoria"),
        (
            "tablet_diagnosticos",
            "CAST(dispositivo_id AS TEXT) || ':' || evento_id",
            "detalhes",
            "diagnosticos",
        ),
        ("tablet_sync_log", "CAST(id AS TEXT)", "detalhes", "sync"),
    ):
        column = "dados_sensiveis_criptografados" if table in {"tablet_dispositivos", "tablet_batidas"} else "detalhes_criptografados"
        rows = conn.execute(f"SELECT {record_expr} AS record, {column} AS token FROM {table}").fetchall()
        for row in rows:
            token = str(row["token"] or "")
            if not is_tablet_data_encrypted(token):
                raise TabletDataMigrationError(f"Envelope ausente durante readback: {table}.")
            decrypt_tablet_json(
                token,
                table=table,
                record=row["record"],
                field=field,
                keyring_path=keyring_path,
            )
            checked[bucket] += 1
    return checked


def migrate_tablet_data_schema15(
    db_path: Path,
    *,
    keyring_path: Path,
    approval_reference: str,
    retention_policy: str,
    allow_operational: bool = False,
) -> dict[str, Any]:
    """Migra uma base explicitamente indicada; a base ativa falha por padrao."""
    target = Path(db_path).resolve()
    if not approval_reference.strip() or not retention_policy.strip():
        raise TabletDataMigrationError("Aprovacao e politica de retencao sao obrigatorias.")
    try:
        active = tablet_db_path().resolve()
    except (OSError, RuntimeError):
        active = None
    if active == target and not allow_operational:
        raise TabletDataMigrationError(
            "Base tablet ativa recusada sem autorizacao operacional especifica."
        )
    if not target.is_file():
        raise TabletDataMigrationError("Banco tablet indicado nao existe.")
    before_sha256 = hashlib.sha256(target.read_bytes()).hexdigest()
    conn = sqlite3.connect(str(target))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.execute("BEGIN IMMEDIATE")
        _add_schema(conn)
        counts = {
            "dispositivos": _migrate_devices(conn, keyring_path),
            "funcionarios_minimizados": _migrate_employees(conn),
            "batidas": _migrate_punches(conn, keyring_path),
            "auditoria": _migrate_json_table(
                conn,
                table="tablet_auditoria",
                source_column="detalhes_json",
                record_expression="CAST(id AS TEXT)",
                keyring_path=keyring_path,
            ),
            "diagnosticos": _migrate_json_table(
                conn,
                table="tablet_diagnosticos",
                source_column="detalhes_json",
                record_expression="CAST(dispositivo_id AS TEXT) || ':' || evento_id",
                keyring_path=keyring_path,
            ),
            "sync": _migrate_sync(conn, keyring_path),
        }
        readback = _readback(conn, keyring_path)
        conn.execute(
            """
            INSERT INTO tablet_configuracoes (chave, valor, descricao, atualizado_em)
            VALUES ('versao_schema', ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor,
                descricao=excluded.descricao, atualizado_em=CURRENT_TIMESTAMP
            """,
            (
                str(SCHEMA_VERSION),
                "Schema 15: dados sensiveis tablet protegidos; "
                f"retencao={retention_policy}; aprovacao={approval_reference}",
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    after_sha256 = hashlib.sha256(target.read_bytes()).hexdigest()
    return {
        "schema_version": SCHEMA_VERSION,
        "counts": counts,
        "readback": readback,
        "before_sha256": before_sha256,
        "after_sha256": after_sha256,
        "retention_policy": retention_policy,
        "approval_reference": approval_reference,
    }
