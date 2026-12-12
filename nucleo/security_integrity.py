import contextlib
import hmac
import json
import os as _os
import re
import sqlite3
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import TypedDict, cast

from nucleo.field_crypto import keyed_hmac
from nucleo.time_utils import parse_stored_datetime, utc_iso, utc_now

# Ajuste via env em producao (padroes mais rígidos).
LOGIN_FAILURE_WINDOW_MINUTES = int(
    _os.getenv("FOLHA_PONTO_LOGIN_FAIL_WINDOW_MIN", "15")
)
LOGIN_LOCK_MINUTES = int(_os.getenv("FOLHA_PONTO_LOGIN_LOCK_MIN", "30"))
LOGIN_MAX_FAILURES = int(_os.getenv("FOLHA_PONTO_LOGIN_MAX_FAILURES", "5"))
PASSWORD_MIN_LENGTH = 8
_COMPROMISED_PASSWORDS = {
    "12345678",
    "admin123",
    "password",
    "qwerty123",
    "senha1234",
}


class LoginBlockedError(Exception):
    pass


class PasswordPolicyError(ValueError):
    pass


class SecurityIntegrityError(RuntimeError):
    pass


RowData = sqlite3.Row | Mapping[str, object]


class IntegrityResult(TypedDict):
    ok: bool
    status: str


def _as_dict(row: RowData) -> dict[str, object]:
    if isinstance(row, dict):
        return row
    return cast(dict[str, object], dict(row))


def validate_password_policy(password: object) -> None:
    text = str(password or "")
    valid = (
        len(text) >= PASSWORD_MIN_LENGTH
        and bool(re.search(r"[A-Za-z]", text))
        and bool(re.search(r"\d", text))
        and text.casefold() not in _COMPROMISED_PASSWORDS
    )
    if not valid:
        raise PasswordPolicyError(
            "A senha deve ter pelo menos 8 caracteres, uma letra e um numero, "
            "e nao pode ser uma senha comum."
        )


def _canonical_value(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _canonical_int(value: object) -> str:
    try:
        return str(int(str(value if value not in (None, "") else 0)))
    except (TypeError, ValueError):
        return "0"


def canonical_user_payload(row: RowData) -> dict[str, str]:
    data = _as_dict(row)
    return {
        "username": _canonical_value(data.get("username")).strip(),
        "password": _canonical_value(data.get("password")),
        "role": _canonical_value(data.get("role") or "padrao"),
        "funcionario_id": _canonical_int(data.get("funcionario_id")),
        "profile_key": _canonical_value(data.get("profile_key", "")),
        "must_change_password": _canonical_int(data.get("must_change_password", 0)),
        "authz_version": _canonical_int(data.get("authz_version", 1)),
        "failed_login_count": _canonical_int(data.get("failed_login_count")),
        "failed_login_first_at": _canonical_value(data.get("failed_login_first_at")),
        "locked_until": _canonical_value(data.get("locked_until")),
        "password_changed_at": _canonical_value(data.get("password_changed_at")),
    }


def calculate_user_hash(row: RowData) -> str:
    payload = json.dumps(
        canonical_user_payload(row),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return keyed_hmac(payload, "user_integrity:v2")


def verify_user_integrity(row: RowData | None) -> IntegrityResult:
    if row is None:
        return {"ok": False, "status": "missing"}
    data = _as_dict(row)
    stored = str(data.get("integridade_hash") or "")
    if not stored:
        return {"ok": False, "status": "unsigned"}
    expected = calculate_user_hash(data)
    ok = hmac.compare_digest(stored, expected)
    return {"ok": ok, "status": "ok" if ok else "tampered"}


def canonical_permission_payload(row: RowData) -> dict[str, str]:
    data = _as_dict(row)
    return {
        "username": _canonical_value(data.get("username")).strip(),
        "permissao": _canonical_value(data.get("permissao")).strip(),
    }


def calculate_permission_hash(row: RowData) -> str:
    payload = json.dumps(
        canonical_permission_payload(row),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return keyed_hmac(payload, "permission_integrity:v1")


def verify_permission_integrity(row: RowData | None) -> IntegrityResult:
    if row is None:
        return {"ok": False, "status": "missing"}
    data = _as_dict(row)
    stored = str(data.get("integridade_hash") or "")
    if not stored:
        return {"ok": False, "status": "unsigned"}
    expected = calculate_permission_hash(data)
    ok = hmac.compare_digest(stored, expected)
    return {"ok": ok, "status": "ok" if ok else "tampered"}


def ensure_security_integrity_schema(conn: sqlite3.Connection) -> None:
    user_columns = [
        "ALTER TABLE usuarios ADD COLUMN integridade_hash TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN integridade_atualizada_em TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN failed_login_count INTEGER DEFAULT 0",
        "ALTER TABLE usuarios ADD COLUMN failed_login_first_at TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN locked_until TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN last_login_at TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN last_failed_login_at TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN password_changed_at TEXT DEFAULT ''",
    ]
    permission_columns = [
        "ALTER TABLE usuario_permissoes ADD COLUMN integridade_hash TEXT DEFAULT ''",
        "ALTER TABLE usuario_permissoes ADD COLUMN integridade_atualizada_em TEXT DEFAULT ''",
    ]
    for sql in (*user_columns, *permission_columns):
        with contextlib.suppress(sqlite3.DatabaseError):
            conn.execute(sql)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS login_failure_buckets (
            username TEXT NOT NULL,
            origin TEXT NOT NULL,
            failed_count INTEGER NOT NULL DEFAULT 0,
            first_at TEXT NOT NULL DEFAULT '',
            locked_until TEXT NOT NULL DEFAULT '',
            last_failed_at TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (username, origin)
        )
        """
    )


def _now() -> str:
    """Timestamp UTC canônico para persistência (substitui naive datetime.now)."""
    return utc_iso()


def sign_user(conn: sqlite3.Connection, uid: int) -> None:
    row = conn.execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()
    if not row:
        return
    data = _as_dict(row)
    if not data.get("password_changed_at"):
        data["password_changed_at"] = _now()
        conn.execute(
            "UPDATE usuarios SET password_changed_at=? WHERE id=?",
            (data["password_changed_at"], uid),
        )
    digest = calculate_user_hash(data)
    conn.execute(
        """
        UPDATE usuarios
        SET integridade_hash=?,
            integridade_atualizada_em=?
        WHERE id=?
        """,
        (digest, _now(), uid),
    )


def sign_permission(conn: sqlite3.Connection, permission_id: int) -> None:
    row = conn.execute(
        "SELECT * FROM usuario_permissoes WHERE id=?",
        (permission_id,),
    ).fetchone()
    if not row:
        return
    digest = calculate_permission_hash(row)
    conn.execute(
        """
        UPDATE usuario_permissoes
        SET integridade_hash=?,
            integridade_atualizada_em=?
        WHERE id=?
        """,
        (digest, _now(), permission_id),
    )


def migrate_security_integrity(conn: sqlite3.Connection) -> None:
    ensure_security_integrity_schema(conn)
    for row in conn.execute("SELECT * FROM usuarios").fetchall():
        integrity = verify_user_integrity(row)
        if integrity["status"] in {"tampered", "invalid"}:
            continue
        if integrity["status"] == "unsigned":
            sign_user(conn, row["id"])

    for row in conn.execute("SELECT * FROM usuario_permissoes").fetchall():
        integrity = verify_permission_integrity(row)
        if integrity["status"] in {"tampered", "invalid"}:
            continue
        if integrity["status"] == "unsigned":
            sign_permission(conn, row["id"])


def is_user_locked(row: RowData) -> tuple[bool, datetime | None]:
    locked_until = str(_as_dict(row).get("locked_until") or "")
    if not locked_until:
        return False, None
    try:
        until = parse_stored_datetime(locked_until)
    except ValueError:
        return False, None
    if until > utc_now():
        return True, until
    return False, None


def register_login_success(
    conn: sqlite3.Connection, uid: int, *, username: str = "", origin: str = ""
) -> None:
    conn.execute(
        """
        UPDATE usuarios
        SET failed_login_count=0,
            failed_login_first_at='',
            locked_until='',
            last_login_at=?
        WHERE id=?
        """,
        (_now(), uid),
    )
    if username:
        conn.execute(
            "DELETE FROM login_failure_buckets WHERE username=? AND origin=?",
            (username, origin or "unknown"),
        )
    sign_user(conn, uid)


def register_login_failure(
    conn: sqlite3.Connection, row: RowData, *, origin: str = ""
) -> tuple[int, str]:
    data = _as_dict(row)
    username = str(data.get("username") or "")
    bucket_origin = str(origin or "unknown")[:255]
    now = utc_now()
    bucket = conn.execute(
        """
        SELECT failed_count, first_at
        FROM login_failure_buckets
        WHERE username=? AND origin=?
        """,
        (username, bucket_origin),
    ).fetchone()
    first_raw = str(bucket["first_at"] if bucket else "")
    try:
        first_at = parse_stored_datetime(first_raw) if first_raw else now
    except ValueError:
        first_at = now

    if now - first_at > timedelta(minutes=LOGIN_FAILURE_WINDOW_MINUTES):
        first_at = now
        count = 1
    else:
        count = int(bucket["failed_count"] if bucket else 0) + 1

    locked_until = ""
    if count >= LOGIN_MAX_FAILURES:
        locked_until = utc_iso(now + timedelta(minutes=LOGIN_LOCK_MINUTES))

    now_iso = utc_iso(now)
    first_at_iso = utc_iso(first_at)
    conn.execute(
        """
        UPDATE usuarios
        SET failed_login_count=?,
            failed_login_first_at=?,
            locked_until=?,
            last_failed_login_at=?
        WHERE id=?
        """,
        (count, first_at_iso, locked_until, now_iso, data["id"]),
    )
    conn.execute(
        """
        INSERT INTO login_failure_buckets
            (username, origin, failed_count, first_at, locked_until, last_failed_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(username, origin) DO UPDATE SET
            failed_count=excluded.failed_count,
            first_at=excluded.first_at,
            locked_until=excluded.locked_until,
            last_failed_at=excluded.last_failed_at
        """,
        (
            username,
            bucket_origin,
            count,
            first_at_iso,
            locked_until,
            now_iso,
        ),
    )
    sign_user(conn, int(str(data["id"])))
    
    # OBS-04: Alerta de lockout repetido
    if locked_until:
        _registrar_alerta_lockout(conn, username, count, locked_until, origin)
    
    return count, locked_until


def is_login_origin_locked(
    conn: sqlite3.Connection, username: str, origin: str = ""
) -> bool:
    row = conn.execute(
        """
        SELECT locked_until FROM login_failure_buckets
        WHERE username=? AND origin=?
        """,
        (str(username or ""), str(origin or "unknown")[:255]),
    ).fetchone()
    if not row:
        return False
    try:
        return parse_stored_datetime(row["locked_until"]) > utc_now()
    except ValueError:
        return False


def _registrar_alerta_lockout(
    conn: sqlite3.Connection,
    username: str,
    failed_count: int,
    locked_until: str,
    origin: str,
) -> None:
    """Registra alerta de lockout repetido (OBS-04).
    
    Cria entrada na tabela de alertas de segurança para monitoramento
    de contas com lockout repetido.
    """
    try:
        from nucleo.time_utils import utc_iso, utc_now
        
        alerta = {
            "tipo": "lockout_repetido",
            "username": username,
            "origem": origin,
            "failed_count": failed_count,
            "locked_until": locked_until,
            "detalhes": f"Conta {username} bloqueada por {failed_count} tentativas falhas. Origem: {origin}",
            "severidade": "alta" if failed_count >= 10 else "media",
            "criado_em": utc_iso(utc_now()),
        }
        
        conn.execute(
            """
            INSERT INTO security_alerts (
                tipo, username, origem, detalhes, severidade, criado_em
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                alerta["tipo"],
                alerta["username"],
                alerta["origem"],
                alerta["detalhes"],
                alerta["severidade"],
                alerta["criado_em"],
            ),
        )
    except Exception:
        # Silencioso: não deve quebrar o fluxo de login
        import logging
        logging.getLogger(__name__).exception(
            "Falha ao registrar alerta de lockout para %s", username
        )
