"""Contestacao do espelho de ponto pelo funcionario e tratamento pelo RH."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from nucleo.database import get_conn
from nucleo.access_scope import can_access_employee, employee_scope_clause
from nucleo.field_crypto import decrypt_text

STATUS_ABERTA = "aberta"
STATUS_EM_ANALISE = "em_analise"
STATUS_ACEITA = "aceita"
STATUS_RECUSADA = "recusada"
STATUS_VALIDOS = {STATUS_ABERTA, STATUS_EM_ANALISE, STATUS_ACEITA, STATUS_RECUSADA}
STATUS_ABERTOS = {STATUS_ABERTA, STATUS_EM_ANALISE}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _decrypt_nome(row: Any) -> str:
    try:
        return decrypt_text(row["nome"]) if row and row["nome"] is not None else ""
    except Exception:
        return str(row["nome"] or "") if row else ""


def criar_contestacao(
    funcionario_id: int,
    mes: int,
    ano: int,
    motivo: str,
    *,
    criado_por: str = "",
) -> dict[str, Any]:
    from modelos.auditoria_model import log_acao

    motivo = str(motivo or "").strip()
    if len(motivo) < 8:
        raise ValueError("Descreva o motivo da contestacao (minimo 8 caracteres).")
    if len(motivo) > 2000:
        raise ValueError("Motivo muito longo (maximo 2000 caracteres).")
    mes, ano = int(mes), int(ano)
    if mes < 1 or mes > 12 or ano < 2000 or ano > 2100:
        raise ValueError("Periodo invalido.")
    fid = int(funcionario_id)
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        aberta = conn.execute(
            """
            SELECT id FROM contestacoes_espelho
            WHERE funcionario_id=? AND mes=? AND ano=?
              AND status IN ('aberta', 'em_analise')
            LIMIT 1
            """,
            (fid, mes, ano),
        ).fetchone()
        if aberta:
            raise ValueError("Ja existe contestacao em aberto para este espelho.")
        cur = conn.execute(
            """
            INSERT INTO contestacoes_espelho (
                funcionario_id, mes, ano, motivo, status,
                criado_por, criado_em, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (fid, mes, ano, motivo, STATUS_ABERTA, criado_por or "", _now(), _now()),
        )
        if cur.lastrowid is None:
            raise RuntimeError("A contestacao foi inserida sem identificador.")
        cid = int(cur.lastrowid)
        from servicos.portal_solicitacoes_service import create_receipt

        receipt = create_receipt(
            conn,
            tipo="contestacao",
            referencia_id=cid,
            funcionario_id=fid,
        )
        created = conn.execute(
            """
            SELECT c.*, f.nome
            FROM contestacoes_espelho c
            LEFT JOIN funcionarios f ON f.id=c.funcionario_id
            WHERE c.id=?
            """,
            (cid,),
        ).fetchone()
        log_acao(
            criado_por or "system",
            "CONTESTACAO_ESPELHO",
            "contestacoes_espelho",
            registro_id=cid,
            detalhes={"mes": mes, "ano": ano, "funcionario_id": fid},
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
    item = dict(created)
    item["funcionario_nome"] = _decrypt_nome(created)
    item["comprovante_token"] = receipt["token"]
    item["protocolo"] = receipt["protocolo"]
    return item


def get_contestacao(contestacao_id: int) -> Optional[dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT c.*, f.nome
            FROM contestacoes_espelho c
            LEFT JOIN funcionarios f ON f.id = c.funcionario_id
            WHERE c.id=?
            """,
            (int(contestacao_id),),
        ).fetchone()
        if row and not can_access_employee(conn, int(row["funcionario_id"])):
            return None
    if not row:
        return None
    item = dict(row)
    item["funcionario_nome"] = _decrypt_nome(row)
    return item


def listar_contestacoes(
    *,
    funcionario_id: Optional[int] = None,
    mes: Optional[int] = None,
    ano: Optional[int] = None,
    status: Optional[str] = None,
    apenas_abertas: bool = False,
    limit: int = 200,
) -> list[dict[str, Any]]:
    q = ["""
        SELECT c.*, f.nome
        FROM contestacoes_espelho c
        LEFT JOIN funcionarios f ON f.id = c.funcionario_id
        WHERE 1=1
        """]
    params: list[Any] = []
    if funcionario_id is not None:
        q.append(" AND c.funcionario_id=?")
        params.append(int(funcionario_id))
    if mes is not None:
        q.append(" AND c.mes=?")
        params.append(int(mes))
    if ano is not None:
        q.append(" AND c.ano=?")
        params.append(int(ano))
    if status:
        q.append(" AND c.status=?")
        params.append(str(status))
    if apenas_abertas:
        q.append(" AND c.status IN ('aberta', 'em_analise')")
    with get_conn() as conn:
        scope_clause, scope_params = employee_scope_clause(
            conn,
            "f.id",
            force_all=True,
        )
        q.append(scope_clause)
        params.extend(scope_params)
        q.append(" ORDER BY c.criado_em DESC, c.id DESC LIMIT ?")
        params.append(int(limit))
        rows = conn.execute("".join(q), params).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["funcionario_nome"] = _decrypt_nome(row)
        out.append(item)
    return out


def tratar_contestacao(
    contestacao_id: int,
    *,
    status: str,
    parecer_rh: str = "",
    tratado_por: str = "",
) -> dict[str, Any]:
    from modelos.auditoria_model import log_acao

    status = str(status or "").strip()
    if status not in STATUS_VALIDOS:
        raise ValueError("Status de contestacao invalido.")
    parecer = str(parecer_rh or "").strip()
    if status in {STATUS_ACEITA, STATUS_RECUSADA} and len(parecer) < 3:
        raise ValueError("Informe o parecer do RH ao aceitar ou recusar.")
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM contestacoes_espelho WHERE id=?",
            (int(contestacao_id),),
        ).fetchone()
        if not row:
            raise ValueError("Contestacao nao encontrada.")
        if not can_access_employee(conn, int(row["funcionario_id"])):
            raise PermissionError("Contestacao fora do seu escopo de acesso.")
        conn.execute(
            """
            UPDATE contestacoes_espelho
            SET status=?,
                parecer_rh=?,
                tratado_por=?,
                tratado_em=?,
                atualizado_em=?
            WHERE id=?
            """,
            (
                status,
                parecer[:2000],
                tratado_por or "",
                (
                    _now()
                    if status in {STATUS_ACEITA, STATUS_RECUSADA, STATUS_EM_ANALISE}
                    else row["tratado_em"]
                ),
                _now(),
                int(contestacao_id),
            ),
        )
        updated = conn.execute(
            """
            SELECT c.*, f.nome
            FROM contestacoes_espelho c
            LEFT JOIN funcionarios f ON f.id=c.funcionario_id
            WHERE c.id=?
            """,
            (int(contestacao_id),),
        ).fetchone()
        log_acao(
            tratado_por or "system",
            "CONTESTACAO_TRATADA",
            "contestacoes_espelho",
            registro_id=int(contestacao_id),
            detalhes={
                "status": status,
                "mes": int(row["mes"]),
                "ano": int(row["ano"]),
                "funcionario_id": int(row["funcionario_id"]),
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
    item = dict(updated) if updated else None
    if item:
        item["funcionario_nome"] = _decrypt_nome(updated)
    if not item:
        raise ValueError("Contestacao nao encontrada apos atualizacao.")
    return item


def contagem_abertas(mes: Optional[int] = None, ano: Optional[int] = None) -> int:
    q = "SELECT COUNT(*) AS total FROM contestacoes_espelho WHERE status IN ('aberta', 'em_analise')"
    params: list[Any] = []
    if mes is not None:
        q += " AND mes=?"
        params.append(int(mes))
    if ano is not None:
        q += " AND ano=?"
        params.append(int(ano))
    with get_conn() as conn:
        row = conn.execute(q, params).fetchone()
    return int(row["total"] or 0) if row else 0
