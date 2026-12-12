import hashlib
import hmac
import json
import logging
import os
import sqlite3
import threading
from collections.abc import Mapping
from typing import Any, cast

from nucleo.access_scope import resolve_employee_scope
from nucleo.database import get_conn, get_current_user
from nucleo.field_crypto import decrypt_json_text, encrypt_json
from nucleo.time_utils import utc_now_iso

logger = logging.getLogger(__name__)

_AUDIT_KEY_ENV = "FOLHA_PONTO_AUDIT_KEY"
_AUDIT_KEY_MIN_LENGTH = 32
_AUDIT_KEY_ERROR_MISSING = (
    "FOLHA_PONTO_AUDIT_KEY nao configurada para a auditoria "
    f"(minimo {_AUDIT_KEY_MIN_LENGTH} caracteres)."
)
_AUDIT_KEY_ERROR_SHORT = (
    "FOLHA_PONTO_AUDIT_KEY invalida: minimo "
    f"{_AUDIT_KEY_MIN_LENGTH} caracteres para a auditoria."
)

_VERIFY_DEFAULT_LIMIT = 10000
_chain_lock = threading.Lock()
_chain_cache_key: tuple[str | None, bytes] | None = None
_chain_cache: dict[str, Any] | None = None


def _audit_key_state() -> tuple[bytes, str | None, str]:
    """Retorna (segredo, codigo_do_erro, mensagem_do_erro).

    A chave e obrigatoria e precisa ter pelo menos ``_AUDIT_KEY_MIN_LENGTH``
    caracteres uteis (espacos nas bordas sao ignorados). Apenas a variavel
    de ambiente e consultada; nenhum segredo real e lido ou registrado.
    """
    raw = (os.getenv(_AUDIT_KEY_ENV) or "").strip()
    if not raw:
        return b"", "audit_key_missing", _AUDIT_KEY_ERROR_MISSING
    if len(raw) < _AUDIT_KEY_MIN_LENGTH:
        return b"", "audit_key_too_short", _AUDIT_KEY_ERROR_SHORT
    return raw.encode("utf-8"), None, ""


def _audit_secret() -> bytes:
    return _audit_key_state()[0]


def audit_key_configured() -> bool:
    """Indica se a chave de auditoria existe e atende ao tamanho minimo."""
    return _audit_key_state()[1] is None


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
    timestamp = utc_now_iso(timespec="microseconds")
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
    secret, key_error, key_message = _audit_key_state()
    if key_error is not None:
        raise RuntimeError(key_message)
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


def _connection_identity(conn: Any) -> str | None:
    """Identifica o arquivo SQLite ``main`` para isolar o cache por base."""
    try:
        for entry in conn.execute("PRAGMA database_list").fetchall():
            if str(entry[1] or "") == "main":
                location = str(entry[2] or "")
                return f"file:{location}" if location else None
    except Exception:
        return None
    return None


def invalidate_audit_chain_cache() -> None:
    """Descarta o cursor em cache (chave, base ou trilha alterados)."""
    global _chain_cache_key, _chain_cache
    with _chain_lock:
        _chain_cache_key = None
        _chain_cache = None


def _audit_row_canonical(row: Any, previous_hash: str) -> str:
    """Serialização canônica idêntica à usada na gravação do HMAC."""
    return json.dumps(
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


def _verify_failure(row: Any) -> dict[str, object]:
    """Falha fechada: descarta o cursor e mantém o contrato de retorno antigo."""
    invalidate_audit_chain_cache()
    return {"ok": False, "invalid_id": int(row["id"]), "checked": 0}


def verify_audit_chain(
    conn: sqlite3.Connection | None = None,
    *,
    full: bool = False,
    limit: int | None = _VERIFY_DEFAULT_LIMIT,
) -> dict[str, object]:
    """Verifica a cadeia de HMACs do log de auditoria.

    Por padrão a trilha é percorrida em lotes de ``limit`` registros, com um
    cursor em cache indexado por (arquivo SQLite, segredo). As chamadas
    seguintes retomam do último ``id`` validado. ``full=True`` revalida todos
    os registros, sem consultar o cursor — uso obrigatório para detectar
    adulterações em linhas anteriores ao cursor.
    """
    global _chain_cache_key, _chain_cache
    owns_connection = conn is None
    local_conn = conn or get_conn()
    try:
        secret, key_error, key_message = _audit_key_state()
        if key_error is not None:
            invalidate_audit_chain_cache()
            return {
                "ok": False,
                "invalid_id": None,
                "checked": 0,
                "error": key_error,
                "error_message": key_message,
            }

        identity = _connection_identity(local_conn)
        cache_key = (identity, secret) if identity is not None else None

        cursor_id = 0
        previous_hash = ""
        cached_checked = 0
        cached = None
        use_cache = False

        if not full and cache_key is not None:
            with _chain_lock:
                cached = (
                    dict(_chain_cache)
                    if cache_key == _chain_cache_key and _chain_cache is not None
                    else None
                )
            if cached is not None:
                # Revalida a fronteira antes de confiar no cursor: se o último
                # registro verificado mudou, o cache é descartado.
                boundary = local_conn.execute(
                    """SELECT id, usuario, acao, tabela, registro_id, detalhes,
                              data_hora, hash_anterior, hash_registro
                       FROM auditoria_log
                       WHERE id = ? AND COALESCE(hash_registro, '') <> ''""",
                    (cached["last_id"],),
                ).fetchone()
                if boundary is not None:
                    probe_prev = str(cached["prev_hash"] or "")
                    if str(boundary["hash_anterior"] or "") == probe_prev:
                        probe_expected = hmac.new(
                            secret,
                            _audit_row_canonical(boundary, probe_prev).encode("utf-8"),
                            hashlib.sha256,
                        ).hexdigest()
                        if hmac.compare_digest(
                            probe_expected, str(cached["last_hash"] or "")
                        ) and hmac.compare_digest(
                            probe_expected, str(boundary["hash_registro"] or "")
                        ):
                            use_cache = True
                            cursor_id = int(cached["last_id"])
                            previous_hash = str(cached["last_hash"] or "")
                            cached_checked = int(cached["checked_total"])

        unlimited = full or limit is None
        cap = None if unlimited else max(int(limit), 0)
        where = (
            "id > ? AND COALESCE(hash_registro, '') <> ''"
            if use_cache
            else "COALESCE(hash_registro, '') <> ''"
        )
        base_params: list[object] = [cursor_id] if use_cache else []
        query = (
            "SELECT id, usuario, acao, tabela, registro_id, detalhes, "
            "data_hora, hash_anterior, hash_registro FROM auditoria_log "
            "WHERE " + where + " ORDER BY id"
            + ("" if unlimited else " LIMIT ?")
        )
        params = list(base_params) + ([] if unlimited else [cap + 1])
        rows = local_conn.execute(query, params).fetchall()
        if unlimited:
            to_check = rows
            has_more = False
        else:
            has_more = len(rows) > cap
            to_check = rows[:cap]

        last_id = cursor_id
        last_hash = previous_hash
        last_prev_hash = str(cached["prev_hash"] or "") if cached is not None else ""
        for row in to_check:
            row_prev = str(row["hash_anterior"] or "")
            if row_prev != previous_hash:
                return _verify_failure(row)
            expected = hmac.new(
                secret,
                _audit_row_canonical(row, previous_hash).encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(expected, str(row["hash_registro"] or "")):
                return _verify_failure(row)
            last_prev_hash = previous_hash
            previous_hash = expected
            last_hash = expected
            last_id = int(row["id"])

        checked_total = cached_checked + len(to_check)
        complete = full or not has_more
        if cache_key is not None:
            with _chain_lock:
                if cache_key == _chain_cache_key or _chain_cache_key is None:
                    current = _chain_cache
                    if full or current is None or last_id >= int(current["last_id"]):
                        _chain_cache_key = cache_key
                        _chain_cache = {
                            "last_id": last_id,
                            "last_hash": last_hash,
                            "prev_hash": last_prev_hash,
                            "checked_total": checked_total,
                        }
        return {
            "ok": True,
            "invalid_id": None,
            "checked": checked_total,
            "complete": complete,
            "checked_now": len(to_check),
        }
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
    raise_on_error: bool=True,
):
    """
    Registra uma ação no log de auditoria.

    Por padrão uma falha de gravação é propagada: uma trilha vazia não pode
    passar despercebida, principalmente em ações sensíveis (ponto,
    permissões, configuração e backup). Use ``raise_on_error=False``
    explicitamente apenas em gravações acessórias cuja falha é tolerada.

    Args:
        usuario: nome do usuário que executou a ação
        acao: tipo de ação (INSERT, UPDATE, DELETE, LOGIN, LOGOUT, etc)
        tabela: tabela afetada
        registro_id: ID do registro afetado (opcional)
        detalhes: dicionário com detalhes adicionais (opcional)
        conn: conexão externa opcional (sem abertura/fechamento pelo helper)
        raise_on_error: propaga exceções (padrão True); ``False`` preserva
            o contrato legado de retornar ``False`` em caso de erro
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
        logger.error(
            "Erro ao registrar log de auditoria (acao=%s, tabela=%s): %s",
            acao,
            tabela,
            exc,
        )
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


def get_security_alerts_paginated(
    filtro_tipo: Any = None,
    filtro_username: Any = None,
    filtro_origem: Any = None,
    filtro_severidade: Any = None,
    limite: int = 50,
    offset: int = 0,
):
    """Retorna alertas de segurança com filtros opcionais e paginação."""
    with get_conn() as conn:
        query = "SELECT * FROM security_alerts WHERE 1=1"
        count_query = "SELECT COUNT(*) FROM security_alerts WHERE 1=1"
        params: list[object] = []

        if filtro_tipo:
            query += " AND tipo = ?"
            count_query += " AND tipo = ?"
            params.append(filtro_tipo)
        if filtro_username:
            query += " AND username = ?"
            count_query += " AND username = ?"
            params.append(filtro_username)
        if filtro_origem:
            query += " AND origem = ?"
            count_query += " AND origem = ?"
            params.append(filtro_origem)
        if filtro_severidade:
            query += " AND severidade = ?"
            count_query += " AND severidade = ?"
            params.append(filtro_severidade)

        query += " ORDER BY criado_em DESC LIMIT ? OFFSET ?"
        params.extend([limite, offset])

        rows = conn.execute(query, params).fetchall()
        total = conn.execute(count_query, params[:-2]).fetchone()[0]

        alertas: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            alertas.append(item)

        return alertas, total

# pyright: reportUnusedFunction=false
