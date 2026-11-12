"""Avisos / recados do RH para o portal do funcionario."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_text


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _nome_func(row: Any) -> str:
    if not row:
        return ""
    try:
        if row["nome"] is not None:
            return decrypt_text(row["nome"])
    except Exception:
        pass
    return str(row["nome"] or "") if "nome" in row.keys() else ""


def criar_aviso(
    titulo: str,
    corpo: str,
    *,
    criado_por: str = "",
    ativo: bool = True,
    data_inicio: str = "",
    data_fim: str = "",
    funcionario_id: Optional[int] = None,
    destinatario: str = "todos",
) -> dict[str, Any]:
    """
    destinatario: 'todos' | 'funcionario'
    funcionario_id obrigatorio quando destinatario == 'funcionario'
    """
    titulo = str(titulo or "").strip()
    corpo = str(corpo or "").strip()
    if len(titulo) < 3:
        raise ValueError("Titulo do aviso deve ter ao menos 3 caracteres.")
    if len(corpo) < 3:
        raise ValueError("Texto do aviso deve ter ao menos 3 caracteres.")

    dest = str(destinatario or "todos").strip().lower()
    fid = None
    if dest in {"funcionario", "um", "unico", "individual"}:
        if funcionario_id in (None, "", 0, "0"):
            raise ValueError("Selecione o funcionario destinatario.")
        fid = int(funcionario_id)
        dest = "funcionario"
    else:
        dest = "todos"
        fid = None

    now = _now()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO avisos_portal (
                titulo, corpo, ativo, data_inicio, data_fim,
                criado_por, criado_em, atualizado_em,
                funcionario_id, destinatario
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                titulo[:160],
                corpo[:2000],
                1 if ativo else 0,
                str(data_inicio or "")[:10],
                str(data_fim or "")[:10],
                criado_por or "",
                now,
                now,
                fid,
                dest,
            ),
        )
        if cur.lastrowid is None:
            raise RuntimeError("O aviso foi inserido sem identificador.")
        aid = int(cur.lastrowid)
        conn.commit()
    item = get_aviso(aid)
    if not item:
        raise ValueError("Aviso nao encontrado apos criacao.")
    return item


def get_aviso(aviso_id: int) -> Optional[dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT a.*, f.nome
            FROM avisos_portal a
            LEFT JOIN funcionarios f ON f.id = a.funcionario_id
            WHERE a.id=?
            """,
            (int(aviso_id),),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["funcionario_nome"] = _nome_func(row) if item.get("funcionario_id") else "Todos"
    return item


def listar_avisos(
    *,
    apenas_ativos: bool = False,
    limit: int = 50,
    funcionario_id: Optional[int] = None,
    para_portal: bool = False,
) -> list[dict[str, Any]]:
    """
    para_portal=True: retorna avisos globais + os do funcionario_id informado.
    """
    q = [
        """
        SELECT a.*, f.nome
        FROM avisos_portal a
        LEFT JOIN funcionarios f ON f.id = a.funcionario_id
        WHERE 1=1
        """
    ]
    params: list[Any] = []
    if apenas_ativos:
        hoje = datetime.now().strftime("%Y-%m-%d")
        q.append(
            """
            AND COALESCE(a.ativo, 0)=1
            AND (a.data_inicio IS NULL OR a.data_inicio='' OR a.data_inicio<=?)
            AND (a.data_fim IS NULL OR a.data_fim='' OR a.data_fim>=?)
            """
        )
        params.extend([hoje, hoje])
    if para_portal:
        if funcionario_id is None:
            q.append(" AND (a.funcionario_id IS NULL OR a.destinatario='todos')")
        else:
            q.append(
                " AND (a.funcionario_id IS NULL OR a.destinatario='todos' OR a.funcionario_id=?)"
            )
            params.append(int(funcionario_id))
    q.append(" ORDER BY a.criado_em DESC, a.id DESC LIMIT ?")
    params.append(int(limit))
    with get_conn() as conn:
        rows = conn.execute("".join(q), params).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["funcionario_nome"] = (
            _nome_func(row) if item.get("funcionario_id") else "Todos os funcionarios"
        )
        out.append(item)
    return out


def atualizar_aviso(
    aviso_id: int,
    *,
    titulo: Optional[str] = None,
    corpo: Optional[str] = None,
    ativo: Optional[bool] = None,
    data_inicio: Optional[str] = None,
    data_fim: Optional[str] = None,
    funcionario_id: Optional[Any] = None,
    destinatario: Optional[str] = None,
) -> dict[str, Any]:
    atual = get_aviso(aviso_id)
    if not atual:
        raise ValueError("Aviso nao encontrado.")
    titulo_f = str(titulo if titulo is not None else atual["titulo"]).strip()
    corpo_f = str(corpo if corpo is not None else atual["corpo"]).strip()
    if len(titulo_f) < 3 or len(corpo_f) < 3:
        raise ValueError("Titulo e texto do aviso sao obrigatorios.")
    ativo_f = atual.get("ativo", 1) if ativo is None else (1 if ativo else 0)
    di = atual.get("data_inicio") or "" if data_inicio is None else str(data_inicio)[:10]
    df = atual.get("data_fim") or "" if data_fim is None else str(data_fim)[:10]

    dest = str(destinatario if destinatario is not None else (atual.get("destinatario") or "todos")).strip().lower()
    fid = atual.get("funcionario_id")
    if destinatario is not None or funcionario_id is not None:
        if dest in {"funcionario", "um", "unico", "individual"}:
            fid_raw = funcionario_id if funcionario_id is not None else atual.get("funcionario_id")
            if fid_raw in (None, "", 0, "0"):
                raise ValueError("Selecione o funcionario destinatario.")
            fid = int(fid_raw)
            dest = "funcionario"
        else:
            dest = "todos"
            fid = None

    with get_conn() as conn:
        conn.execute(
            """
            UPDATE avisos_portal
            SET titulo=?, corpo=?, ativo=?, data_inicio=?, data_fim=?,
                funcionario_id=?, destinatario=?, atualizado_em=?
            WHERE id=?
            """,
            (
                titulo_f[:160],
                corpo_f[:2000],
                int(ativo_f),
                di,
                df,
                fid,
                dest,
                _now(),
                int(aviso_id),
            ),
        )
        conn.commit()
    item = get_aviso(aviso_id)
    if not item:
        raise ValueError("Aviso nao encontrado apos atualizacao.")
    return item


def excluir_aviso(aviso_id: int) -> bool:
    import logging

    logger = logging.getLogger(__name__)
    aid = int(aviso_id)
    titulo = ""
    corpo = ""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT titulo, corpo, funcionario_id FROM avisos_portal WHERE id=?",
            (aid,),
        ).fetchone()
        if row:
            titulo = row["titulo"] or ""
            corpo = row["corpo"] or ""
        cur = conn.execute("DELETE FROM avisos_portal WHERE id=?", (aid,))
        deleted = cur.rowcount > 0
        conn.commit()
    if deleted:
        try:
            from servicos.push_notification_service import (
                excluir_notificacoes_por_aviso,
                excluir_notificacoes_aviso_por_titulo,
                purgar_notificacoes_aviso_orfaos,
            )

            excluir_notificacoes_por_aviso(aid)
            if titulo:
                # Sempre limpa por titulo em todos (cobre meta vazia / aviso 'todos')
                excluir_notificacoes_aviso_por_titulo(
                    titulo,
                    funcionario_id=None,
                    corpo=corpo,
                )
            purgar_notificacoes_aviso_orfaos()
        except Exception:
            logger.exception(
                "Falha ao limpar notificacoes do aviso_id=%s titulo=%r",
                aid,
                titulo,
            )
    return deleted
