"""Eventos internos do sistema (T6) — trilha append-only para integracoes."""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from nucleo.database import get_conn

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def emit_event(
    tipo: str,
    *,
    titulo: str = "",
    payload: dict[str, object] | None = None,
    usuario: str = "",
    funcionario_id: int | None = None,
    origem: str = "sistema",
) -> int:
    """
    Registra um evento de dominio (aviso, vale, ciencia, etc.).

    Nao lanca excecao para o fluxo principal: falha so loga.
    """
    tipo = str(tipo or "info")[:80]
    titulo = str(titulo or tipo)[:200]
    try:
        meta = json.dumps(payload or {}, ensure_ascii=False)[:4000]
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "system_events", "etapa": "payload_json"})
        meta = "{}"
    try:
        with get_conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO system_events (
                    tipo, titulo, payload_json, usuario, funcionario_id,
                    origem, criado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tipo,
                    titulo,
                    meta,
                    str(usuario or "")[:120],
                    int(funcionario_id) if funcionario_id not in (None, "", 0, "0") else None,
                    str(origem or "sistema")[:80],
                    _now(),
                ),
            )
            conn.commit()
            return int(cur.lastrowid or 0)
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "system_events", "etapa": "registro"})
        logger.exception("Falha ao registrar system_event tipo=%s", tipo)
        return 0


def listar_eventos(
    *,
    limit: int = 50,
    tipo: str = "",
    funcionario_id: int | None = None,
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 50), 200))
    q = ["SELECT * FROM system_events WHERE 1=1"]
    params: list[Any] = []
    if tipo:
        q.append(" AND tipo=?")
        params.append(str(tipo)[:80])
    if funcionario_id not in (None, "", 0, "0"):
        q.append(" AND funcionario_id=?")
        params.append(int(funcionario_id))
    q.append(" ORDER BY id DESC LIMIT ?")
    params.append(limit)
    with get_conn() as conn:
        rows = conn.execute("".join(q), params).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        raw = item.get("payload_json") or "{}"
        try:
            item["payload"] = json.loads(raw) if isinstance(raw, str) else (raw or {})
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "system_events", "etapa": "parse_payload"})
            item["payload"] = {}
        out.append(item)
    return out
