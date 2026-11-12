import hmac
import json
import sqlite3
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import TypedDict, cast

from nucleo.field_crypto import decrypt_text, encrypt_json, encrypt_text, keyed_hmac


PONTO_SIGNED_FIELDS = (
    "funcionario_id",
    "data",
    "entrada1",
    "saida1",
    "entrada2",
    "saida2",
    "entrada3",
    "saida3",
    "total_horas",
    "status_dia",
    "horas_extras",
    "horas_extras_100",
    "horas_falta",
    "observacao",
    "mes",
    "ano",
)

_NUMERIC_FIELDS = {"total_horas", "horas_extras", "horas_extras_100", "horas_falta"}
_INTEGER_FIELDS = {"funcionario_id", "mes", "ano"}
_TEXT_FIELDS = {
    "data",
    "entrada1",
    "saida1",
    "entrada2",
    "saida2",
    "entrada3",
    "saida3",
    "status_dia",
    "observacao",
}


RowData = sqlite3.Row | Mapping[str, object]


class IntegrityResult(TypedDict):
    ok: bool
    status: str


def _as_dict(row: RowData | None) -> dict[str, object] | None:
    if row is None:
        return None
    if isinstance(row, dict):
        return row
    return cast(dict[str, object], dict(row))


def _normalize_decimal(value: object) -> str:
    try:
        number = Decimal(str(value if value not in (None, "") else "0").replace(",", "."))
    except (InvalidOperation, ValueError):
        number = Decimal("0")
    return format(number.quantize(Decimal("0.0001")), "f")


def _normalize_integer(value: object) -> str:
    try:
        return str(int(str(value if value not in (None, "") else 0)))
    except (TypeError, ValueError):
        return "0"


def canonical_ponto_payload(row: RowData | None) -> dict[str, str]:
    data = _as_dict(row) or {}
    payload: dict[str, str] = {}
    for field in PONTO_SIGNED_FIELDS:
        value = data.get(field, "")
        if field in _NUMERIC_FIELDS:
            payload[field] = _normalize_decimal(value)
        elif field in _INTEGER_FIELDS:
            payload[field] = _normalize_integer(value)
        elif field == "observacao":
            payload[field] = decrypt_text(value)
        elif field in _TEXT_FIELDS:
            payload[field] = "" if value is None else str(value)
        else:
            payload[field] = "" if value is None else str(value)
    return payload


def calculate_ponto_hash(row: RowData | None) -> str:
    payload = json.dumps(
        canonical_ponto_payload(row),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return keyed_hmac(payload, "ponto_integrity:v1")


def verify_ponto_integrity(row: RowData | None) -> IntegrityResult:
    data = _as_dict(row) or {}
    stored = str(data.get("integridade_hash") or "")
    if not stored:
        return {"ok": False, "status": "unsigned"}
    try:
        expected = calculate_ponto_hash(data)
    except RuntimeError:
        return {"ok": False, "status": "invalid"}
    ok = hmac.compare_digest(stored, expected)
    return {"ok": ok, "status": "ok" if ok else "tampered"}


def decrypt_ponto_row(row: RowData | None) -> dict[str, object] | None:
    data = _as_dict(row)
    if not data:
        return data
    if "observacao" in data:
        data["observacao"] = decrypt_text(data["observacao"])
    integrity = verify_ponto_integrity(row)
    data["integridade_ok"] = integrity["ok"]
    data["integridade_status"] = integrity["status"]
    return data


def encrypted_observacao(value: object) -> str:
    return encrypt_text(value or "")


def ensure_ponto_integrity_schema(conn: sqlite3.Connection) -> None:
    for sql in (
        "ALTER TABLE registros_ponto ADD COLUMN integridade_hash TEXT DEFAULT ''",
        "ALTER TABLE registros_ponto ADD COLUMN integridade_atualizada_em TEXT DEFAULT ''",
    ):
        try:
            conn.execute(sql)
        except sqlite3.DatabaseError:
            pass

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ponto_integridade_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registro_ponto_id INTEGER,
            funcionario_id INTEGER NOT NULL,
            data TEXT NOT NULL,
            acao TEXT NOT NULL,
            usuario TEXT DEFAULT 'system',
            hash_anterior TEXT DEFAULT '',
            hash_novo TEXT DEFAULT '',
            payload_anterior TEXT,
            payload_novo TEXT,
            previous_chain_hash TEXT DEFAULT '',
            chain_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (registro_ponto_id) REFERENCES registros_ponto(id) ON DELETE SET NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ponto_integridade_log_registro
        ON ponto_integridade_log(registro_ponto_id, created_at)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ponto_integridade_log_func_data
        ON ponto_integridade_log(funcionario_id, data)
        """
    )


def migrate_ponto_integrity(conn: sqlite3.Connection) -> None:
    ensure_ponto_integrity_schema(conn)
    rows = conn.execute("SELECT * FROM registros_ponto").fetchall()
    now = datetime.now().isoformat()
    for row in rows:
        data = _as_dict(row) or {}
        integrity = verify_ponto_integrity(data)
        if integrity["status"] in {"tampered", "invalid"}:
            continue

        data["observacao"] = encrypted_observacao(decrypt_text(data.get("observacao", "")))
        if integrity["status"] == "ok":
            if data["observacao"] != row["observacao"]:
                conn.execute(
                    """
                    UPDATE registros_ponto
                    SET observacao=?
                    WHERE id=?
                    """,
                    (data["observacao"], data["id"]),
                )
            continue

        data["integridade_hash"] = calculate_ponto_hash(data)
        conn.execute(
            """
            UPDATE registros_ponto
            SET observacao=?,
                integridade_hash=?,
                integridade_atualizada_em=?
            WHERE id=?
            """,
            (data["observacao"], data["integridade_hash"], now, data["id"]),
        )


def _log_payload(row: RowData | None) -> dict[str, object] | None:
    data = _as_dict(row)
    if not data:
        return None
    payload: dict[str, object] = dict(canonical_ponto_payload(data))
    payload["id"] = data.get("id")
    payload["integridade_hash"] = data.get("integridade_hash", "")
    return payload


def record_ponto_integrity_event(
    conn: sqlite3.Connection,
    acao: str,
    before_row: RowData | None = None,
    after_row: RowData | None = None,
    usuario: object = "system",
) -> None:
    before_data = _as_dict(before_row)
    after_data = _as_dict(after_row)
    ref = after_data or before_data
    if not ref:
        return

    previous_chain = conn.execute(
        """
        SELECT chain_hash
        FROM ponto_integridade_log
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()
    previous_chain_hash = (
        str(cast(object, previous_chain[0])) if previous_chain else ""
    )

    payload_anterior = encrypt_json(_log_payload(before_data)) if before_data else None
    payload_novo = encrypt_json(_log_payload(after_data)) if after_data else None
    created_at = datetime.now().isoformat()
    hash_anterior = str((before_data or {}).get("integridade_hash") or "")
    hash_novo = str((after_data or {}).get("integridade_hash") or "")

    chain_payload = json.dumps(
        {
            "previous_chain_hash": previous_chain_hash,
            "registro_ponto_id": ref.get("id"),
            "funcionario_id": ref.get("funcionario_id"),
            "data": ref.get("data"),
            "acao": acao,
            "usuario": usuario or "system",
            "hash_anterior": hash_anterior,
            "hash_novo": hash_novo,
            "payload_anterior": payload_anterior,
            "payload_novo": payload_novo,
            "created_at": created_at,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    chain_hash = keyed_hmac(chain_payload, "ponto_integrity_log:v1")

    conn.execute(
        """
        INSERT INTO ponto_integridade_log (
            registro_ponto_id,
            funcionario_id,
            data,
            acao,
            usuario,
            hash_anterior,
            hash_novo,
            payload_anterior,
            payload_novo,
            previous_chain_hash,
            chain_hash,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ref.get("id"),
            ref.get("funcionario_id"),
            ref.get("data"),
            acao,
            usuario or "system",
            hash_anterior,
            hash_novo,
            payload_anterior,
            payload_novo,
            previous_chain_hash,
            chain_hash,
            created_at,
        ),
    )
