import hashlib
import hmac
import json
import logging
import os
import sqlite3
from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

from nucleo.access_scope import resolve_employee_scope
from nucleo.database import get_conn, get_current_user
from nucleo.field_crypto import decrypt_json_text, encrypt_json

logger = logging.getLogger(__name__)


def _audit_secret():
    return (os.getenv("FOLHA_PONTO_AUDIT_KEY") or "").strip().encode("utf-8")


def audit_key_configured():
    return bool(_audit_secret())


def _employee_id_from_audit(item: Any):
    item_map = cast(Mapping[str, Any], item)
    details = item_map.get("detalhes")
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except (TypeError, ValueError):
            details = {}
    if isinstance(details, dict):
        details_map = cast(dict[str, Any], details)
        for key in ("funcionario_id", "funcionario_id_sistema"):
            try:
                if details_map.get(key):
                    return int(details_map[key])
            except (TypeError, ValueError):
                pass
        for nested_key in ("antes", "depois"):
            nested = details_map.get(nested_key)
            if isinstance(nested, dict):
                nested_map = cast(dict[str, Any], nested)
                for key in ("funcionario_id", "funcionario_id_sistema"):
                    try:
                        if nested_map.get(key):
                            return int(nested_map[key])
                    except (TypeError, ValueError):
                        pass
    table = str(item_map.get("tabela") or "")
    record_id = str(item_map.get("registro_id") or "")
    if table == "funcionarios" and record_id.isdigit():
        return int(record_id)
    if table == "registros_ponto" and "_" in record_id:
        prefix = record_id.split("_", 1)[0]
        return int(prefix) if prefix.isdigit() else None
    return None


def _insert_log(conn: Any, usuario: Any, acao: Any, tabela: Any, registro_id: Any=None, detalhes: Any=None):
    encrypted_details = encrypt_json(detalhes) if detalhes else None
    previous = conn.execute("""
        SELECT hash_registro
        FROM auditoria_log
        WHERE COALESCE(hash_registro, '') <> ''
        ORDER BY id DESC
        LIMIT 1
        """).fetchone()
    previous_hash = str(previous["hash_registro"] if previous else "")
    timestamp = datetime.now().astimezone().isoformat(timespec="microseconds")
    canonical = json.dumps(
        {
            "usuario": str(usuario or ""),
            "acao": str(acao or ""),
            "tabela": str(tabela or ""),
            "registro_id": registro_id,
            "detalhes": encrypted_details or "",
            "data_hora": timestamp,
            "hash_anterior": previous_hash,
        },
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )
    secret = _audit_secret()
    if not secret:
        raise RuntimeError("FOLHA_PONTO_AUDIT_KEY nao configurada para a auditoria.")
    entry_hash = hmac.new(secret, canonical.encode("utf-8"), hashlib.sha256).hexdigest()
    conn.execute(
        """
        INSERT INTO auditoria_log (
            usuario, acao, tabela, registro_id, detalhes, data_hora,
            hash_anterior, hash_registro
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            usuario,
            acao,
            tabela,
            registro_id,
            encrypted_details,
            timestamp,
            previous_hash,
            entry_hash,
        ),
    )


def verify_audit_chain(
    conn: sqlite3.Connection | None = None,
) -> dict[str, object]:
    owns_connection = conn is None
    local_conn = conn or get_conn()
    try:
        rows = local_conn.execute("""
            SELECT id, usuario, acao, tabela, registro_id, detalhes, data_hora,
                   hash_anterior, hash_registro
            FROM auditoria_log
            WHERE COALESCE(hash_registro, '') <> ''
            ORDER BY id
            """).fetchall()
        secret = _audit_secret()
        if not secret:
            return {
                "ok": False,
                "invalid_id": None,
                "checked": 0,
                "error": "audit_key_missing",
            }
        previous_hash = ""
        for row in rows:
            if str(row["hash_anterior"] or "") != previous_hash:
                return {"ok": False, "invalid_id": int(row["id"]), "checked": 0}
            canonical = json.dumps(
                {
                    "usuario": str(row["usuario"] or ""),
                    "acao": str(row["acao"] or ""),
                    "tabela": str(row["tabela"] or ""),
                    "registro_id": row["registro_id"],
                    "detalhes": row["detalhes"] or "",
                    "data_hora": row["data_hora"],
                    "hash_anterior": previous_hash,
                },
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            )
            expected = hmac.new(
                secret, canonical.encode("utf-8"), hashlib.sha256
            ).hexdigest()
            if not hmac.compare_digest(expected, str(row["hash_registro"] or "")):
                return {"ok": False, "invalid_id": int(row["id"]), "checked": 0}
            previous_hash = expected
        return {"ok": True, "invalid_id": None, "checked": len(rows)}
    finally:
        if owns_connection:
            local_conn.close()


def log_acao(
    usuario: Any,
    acao: Any,
    tabela: Any,
    registro_id: Any=None,
    detalhes: Any=None,
    *,
    conn: Any=None,
    raise_on_error: Any=False,
):
    """
    Registra uma ação no log de auditoria

    Args:
        usuario: nome do usuário que executou a ação
        acao: tipo de ação (INSERT, UPDATE, DELETE, LOGIN, LOGOUT, etc)
        tabela: tabela afetada
        registro_id: ID do registro afetado (opcional)
        detalhes: dicionário com detalhes adicionais (opcional)
    """
    owns_connection = conn is None
    try:
        if owns_connection:
            with get_conn() as local_conn:
                local_conn.execute("BEGIN IMMEDIATE")
                _insert_log(
                    local_conn,
                    usuario,
                    acao,
                    tabela,
                    registro_id,
                    detalhes,
                )
                local_conn.commit()
        else:
            _insert_log(conn, usuario, acao, tabela, registro_id, detalhes)
        return True
    except Exception as exc:
        logger.error("Erro ao registrar log: %s", exc)
        if raise_on_error:
            raise
        return False


def get_logs_paginated(
    filtro_usuario: Any=None, filtro_acao: Any=None, filtro_tabela: Any=None, limite: Any=100, offset: Any=0
):
    """Retorna logs de auditoria com filtros opcionais e paginação"""
    with get_conn() as conn:
        query = "SELECT * FROM auditoria_log WHERE 1=1"
        count_query = "SELECT COUNT(*) FROM auditoria_log WHERE 1=1"
        params: list[object] = []
        total = 0

        if filtro_usuario:
            query += " AND usuario = ?"
            count_query += " AND usuario = ?"
            params.append(filtro_usuario)
        if filtro_acao:
            query += " AND acao = ?"
            count_query += " AND acao = ?"
            params.append(filtro_acao)
        if filtro_tabela:
            query += " AND tabela = ?"
            count_query += " AND tabela = ?"
            params.append(filtro_tabela)

        scope = resolve_employee_scope(conn)
        if scope.global_access:
            query += " ORDER BY data_hora DESC LIMIT ? OFFSET ?"
            params.extend([limite, offset])
            rows = conn.execute(query, params).fetchall()
            total = conn.execute(count_query, params[:-2]).fetchone()[0]
        else:
            rows = conn.execute(query + " ORDER BY data_hora DESC", params).fetchall()

        logs: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            if item.get("detalhes"):
                item["detalhes"] = decrypt_json_text(item["detalhes"])
            logs.append(item)

        if not scope.global_access:
            employee_ids = {
                fid for fid in (_employee_id_from_audit(item) for item in logs) if fid
            }
            departments = {}
            if employee_ids:
                placeholders = ",".join("?" for _ in employee_ids)
                departments = {
                    int(row["id"]): str(row["departamento"] or "")
                    for row in conn.execute(
                        f"SELECT id, departamento FROM funcionarios WHERE id IN ({placeholders})",
                        list(employee_ids),
                    ).fetchall()
                }
            allowed_ids = set(scope.employee_ids) | {
                fid
                for fid, department in departments.items()
                if department in scope.sectors
            }
            logs = [
                item
                for item in logs
                if (
                    (
                        (fid := _employee_id_from_audit(item)) is not None
                        and fid in allowed_ids
                    )
                    or (
                        fid is None
                        and str(item.get("usuario") or "")
                        == str(get_current_user() or "")
                    )
                )
            ]
            total = len(logs)
            logs = logs[int(offset) : int(offset) + int(limite)]

        return logs, total
