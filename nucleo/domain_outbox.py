"""Eventos derivados persistidos junto com a transacao de dominio."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping


def record_domain_event(
    conn: sqlite3.Connection,
    event_type: str,
    aggregate_type: str,
    aggregate_id: object,
    payload: Mapping[str, object] | None = None,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO dominio_outbox (
            evento_tipo, agregado_tipo, agregado_id, payload_json
        ) VALUES (?, ?, ?, ?)
        """,
        (
            str(event_type or ""),
            str(aggregate_type or ""),
            str(aggregate_id or ""),
            json.dumps(payload or {}, ensure_ascii=True, sort_keys=True),
        ),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("O evento de dominio foi inserido sem identificador.")
    return int(cursor.lastrowid)


def record_analytics_invalidation(
    conn: sqlite3.Connection,
    aggregate_type: str,
    aggregate_id: object,
    *,
    funcionario_id: int | str | None = None,
    mes: int | str | None = None,
    ano: int | str | None = None,
) -> int:
    payload: dict[str, object] = {"source": f"outbox:{aggregate_type}"}
    if all(value not in (None, "") for value in (funcionario_id, mes, ano)):
        payload.update(
            {
                "mode": "incremental",
                "funcionario_id": int(str(funcionario_id)),
                "mes": int(str(mes)),
                "ano": int(str(ano)),
            }
        )
    return record_domain_event(
        conn,
        "analytics.invalidate_cache",
        aggregate_type,
        aggregate_id,
        payload,
    )
