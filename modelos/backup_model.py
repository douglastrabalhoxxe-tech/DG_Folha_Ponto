import json
import os
from datetime import datetime
from typing import Any

from nucleo.database import get_conn


def registrar_backup_evento(
    tipo: Any,
    arquivo: Any="",
    arquivo_anterior: Any="",
    status: Any="ok",
    usuario: Any="system",
    origem: Any="system",
    detalhes: Any=None,
    *,
    conn: Any=None,
):
    tamanho_bytes = 0
    criptografado = 0
    if arquivo:
        try:
            tamanho_bytes = os.path.getsize(arquivo)
        except OSError:
            tamanho_bytes = 0
        criptografado = 1 if str(arquivo).lower().endswith(".enc") else 0

    owns_connection = conn is None
    local_conn = conn or get_conn()
    try:
        cursor = local_conn.execute(
            """
            INSERT INTO backup_eventos (
                tipo, arquivo, arquivo_anterior, tamanho_bytes, criptografado,
                status, usuario, origem, detalhes, criado_em
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tipo,
                os.path.basename(str(arquivo or "")),
                os.path.basename(str(arquivo_anterior or "")),
                tamanho_bytes,
                criptografado,
                status or "ok",
                usuario or "system",
                origem or "system",
                json.dumps(detalhes or {}, ensure_ascii=True),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        if owns_connection:
            local_conn.commit()
        return cursor.lastrowid
    finally:
        if owns_connection:
            local_conn.close()


def listar_backup_eventos(limit: Any=30):
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM backup_eventos
            ORDER BY criado_em DESC, id DESC
            LIMIT ?
            """,
            (max(1, min(int(limit or 30), 100)),),
        ).fetchall()

    items: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        try:
            item["detalhes"] = json.loads(item.get("detalhes") or "{}")
        except json.JSONDecodeError:
            item["detalhes"] = {"raw": item.get("detalhes") or ""}
        items.append(item)
    return items


def ultimo_backup_evento(
    tipo: str | None = None,
    status: str | None = "ok",
) -> dict[str, object] | None:
    query = "SELECT * FROM backup_eventos WHERE 1=1"
    params: list[object] = []
    if tipo:
        query += " AND tipo=?"
        params.append(tipo)
    if status:
        query += " AND status=?"
        params.append(status)
    query += " ORDER BY criado_em DESC, id DESC LIMIT 1"
    with get_conn() as conn:
        row = conn.execute(query, params).fetchone()
    return dict(row) if row else None
