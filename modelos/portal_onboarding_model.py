"""Persistencia do guia de primeira entrada no portal do funcionario (P-46)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any, Optional

from nucleo.database import get_conn

PORTAL_ONBOARDING_STATUS = {"concluido", "pulado"}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _identity(username: str, funcionario_id: int) -> tuple[str, int]:
    username_normalized = str(username or "").strip()
    if not username_normalized:
        raise ValueError("Usuario do portal nao informado.")
    try:
        fid = int(funcionario_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("Funcionario do portal invalido.") from exc
    if fid <= 0:
        raise ValueError("Funcionario do portal invalido.")
    return username_normalized, fid


def _usuario_id(
    conn: sqlite3.Connection, username: str, funcionario_id: int
) -> int:
    row = conn.execute(
        "SELECT id, funcionario_id FROM usuarios WHERE username=?",
        (username,),
    ).fetchone()
    if not row:
        raise ValueError("Conta do portal nao encontrada.")
    try:
        linked_fid = int(row["funcionario_id"] or 0)
    except (TypeError, ValueError):
        linked_fid = 0
    if linked_fid != int(funcionario_id):
        raise ValueError("Conta do portal nao esta vinculada a este funcionario.")
    return int(row["id"])


def obter_onboarding(
    username: str,
    funcionario_id: int,
) -> Optional[dict[str, Any]]:
    """Retorna a decisao persistida para a conta e o funcionario vinculados."""
    username_normalized, fid = _identity(username, funcionario_id)
    with get_conn() as conn:
        usuario_id = _usuario_id(conn, username_normalized, fid)
        row = conn.execute(
            """
            SELECT id, usuario_id, funcionario_id, status, criado_em, atualizado_em
            FROM portal_onboarding
            WHERE usuario_id=? AND funcionario_id=?
            """,
            (usuario_id, fid),
        ).fetchone()
    return dict(row) if row else None


def obter_estado_onboarding(username: str, funcionario_id: int) -> dict[str, Any]:
    """Payload estavel para a UI/API; ausencia de linha significa primeira entrada."""
    row = obter_onboarding(username, funcionario_id)
    if not row:
        return {
            "pendente": True,
            "status": "pendente",
            "atualizado_em": "",
        }
    return {
        "pendente": False,
        "status": row["status"],
        "atualizado_em": row.get("atualizado_em") or "",
    }


def registrar_decisao_onboarding(
    username: str,
    funcionario_id: int,
    status: str,
) -> dict[str, Any]:
    """Registra conclusao ou pulo de forma idempotente para a identidade do portal."""
    username_normalized, fid = _identity(username, funcionario_id)
    status_normalized = str(status or "").strip().lower()
    if status_normalized not in PORTAL_ONBOARDING_STATUS:
        raise ValueError("Status do onboarding invalido.")

    now = _now()
    with get_conn() as conn:
        usuario_id = _usuario_id(conn, username_normalized, fid)
        conn.execute(
            """
            INSERT INTO portal_onboarding (
                usuario_id, funcionario_id, status, criado_em, atualizado_em
            ) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(usuario_id, funcionario_id) DO UPDATE SET
                status=excluded.status,
                atualizado_em=excluded.atualizado_em
            """,
            (
                usuario_id,
                fid,
                status_normalized,
                now,
                now,
            ),
        )
        conn.commit()

    row = obter_onboarding(username_normalized, fid)
    if not row:
        raise RuntimeError("Nao foi possivel salvar o onboarding do portal.")
    return row
