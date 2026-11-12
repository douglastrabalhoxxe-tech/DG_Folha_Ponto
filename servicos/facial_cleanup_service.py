"""Outbox recuperável para revogação e eliminação de identidades faciais."""

from __future__ import annotations

import sqlite3
from typing import Protocol, cast
from datetime import timedelta

from nucleo.database import get_conn
from nucleo.time_utils import utc_now, utc_now_iso


def _now() -> str:
    return utc_now_iso()


class EnqueueJob(Protocol):
    def __call__(
        self,
        job_type: str,
        payload: dict[str, object] | None = None,
        created_by: str = "system",
        priority: int = 100,
        scheduled_for: object | None = None,
        idempotency_key: str = "",
    ) -> int | None: ...


class RevokePilotEmployee(Protocol):
    def __call__(
        self,
        funcionario_id: int,
        *,
        actor: str = "system",
        motivo: str = "revogacao_manual",
    ) -> dict[str, object]: ...


def queue_facial_cleanup(
    conn: sqlite3.Connection, funcionario_id: int, *, reason: str
) -> int:
    now = _now()
    existing = conn.execute(
        """
        SELECT id FROM facial_cleanup_outbox
        WHERE funcionario_id=? AND status IN ('pendente','processando','falhou')
        ORDER BY id DESC LIMIT 1
        """,
        (int(funcionario_id),),
    ).fetchone()
    if existing:
        conn.execute(
            """
            UPDATE facial_cleanup_outbox
            SET status='pendente', motivo=?, proxima_tentativa_em='',
                ultimo_erro='', atualizado_em=? WHERE id=?
            """,
            (str(reason), now, int(existing["id"])),
        )
        return int(existing["id"])
    cursor = conn.execute(
        """
        INSERT INTO facial_cleanup_outbox (
            funcionario_id, motivo, status, criado_em, atualizado_em
        ) VALUES (?, ?, 'pendente', ?, ?)
        """,
        (int(funcionario_id), str(reason), now, now),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("A limpeza facial foi enfileirada sem identificador.")
    return int(cursor.lastrowid)


def process_facial_cleanup(cleanup_id: int) -> dict[str, object]:
    now = _now()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM facial_cleanup_outbox WHERE id=?",
            (int(cleanup_id),),
        ).fetchone()
        if not row:
            raise ValueError("Limpeza facial não encontrada.")
        if row["status"] == "concluido":
            conn.commit()
            return {"cleanup_id": int(cleanup_id), "status": "concluido"}
        attempts = int(row["tentativas"] or 0) + 1
        conn.execute(
            """
            UPDATE facial_cleanup_outbox
            SET status='processando', tentativas=?, atualizado_em=? WHERE id=?
            """,
            (attempts, now, int(cleanup_id)),
        )
        conn.commit()

    try:
        from servicos import tablet_piloto_service

        revogar = cast(
            RevokePilotEmployee,
            getattr(tablet_piloto_service, "revogar_funcionario_piloto"),
        )
        result = revogar(
            int(row["funcionario_id"]),
            actor="facial_cleanup_outbox",
            motivo=str(row["motivo"] or "funcionario_inativado"),
        )
    except Exception as exc:
        delay = min(3600, 30 * (2 ** min(attempts - 1, 7)))
        retry_at = (
            (utc_now() + timedelta(seconds=delay))
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE facial_cleanup_outbox
                SET status='falhou', ultimo_erro=?, proxima_tentativa_em=?,
                    atualizado_em=? WHERE id=?
                """,
                (str(exc)[:1000], retry_at, _now(), int(cleanup_id)),
            )
            conn.commit()
        raise

    with get_conn() as conn:
        conn.execute(
            """
            UPDATE facial_cleanup_outbox
            SET status='concluido', ultimo_erro='', proxima_tentativa_em='',
                atualizado_em=?, concluido_em=? WHERE id=?
            """,
            (_now(), _now(), int(cleanup_id)),
        )
        conn.commit()
    return {"cleanup_id": int(cleanup_id), "status": "concluido", "resultado": result}


def request_facial_cleanup(
    funcionario_id: int, *, reason: str, actor: str
) -> dict[str, object]:
    """Persiste antes de agir e deixa job idempotente para reconciliar falhas."""
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cleanup_id = queue_facial_cleanup(conn, int(funcionario_id), reason=reason)
        conn.commit()
    from servicos.jobs_service import jobs_service

    enqueue = cast(EnqueueJob, jobs_service.enqueue)
    enqueue(
        "facial.cleanup",
        payload={"cleanup_id": cleanup_id, "funcionario_id": int(funcionario_id)},
        created_by=actor or "system",
        priority=10,
        idempotency_key=f"facial-cleanup:{cleanup_id}",
    )
    return process_facial_cleanup(cleanup_id)
