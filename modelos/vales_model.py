import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from modelos.financeiro_model import primeiro_mes_aberto
from nucleo.access_scope import can_access_employee, employee_scope_clause
from nucleo.database import (
    get_conn,
    get_current_func_id,
    get_current_role,
    get_current_user,
)
from nucleo.field_crypto import decrypt_vale, encrypt_vale_payload


class ValeComCienciaError(ValueError):
    """Impede apagar a prova historica de ciencia de um vale."""


def _assert_periodo_editavel_conn(conn: Any, mes: Any, ano: Any):
    if mes is None or ano is None:
        return
    row = conn.execute(
        "SELECT status FROM fechamento_mensal_guiado WHERE mes=? AND ano=?",
        (int(mes), int(ano)),
    ).fetchone()
    if row and str(row["status"] or "") == "fechado":
        raise ValueError(
            f"Periodo {int(mes):02d}/{int(ano)} esta fechado. "
            "Reabra o fechamento guiado com motivo para permitir alteracoes."
        )


def _ensure_vale_cancellation_ledger(conn: Any):
    # Mesmo contrato do Controle de Fluxo: sem FK para que o snapshot continue
    # existindo depois da exclusao fisica do vale ainda nao aceito.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS controle_fluxo_vales_cancelados (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vale_id_original INTEGER NOT NULL,
            cancelado_em TEXT NOT NULL,
            cancelado_por_id TEXT,
            cancelado_por_nome TEXT NOT NULL,
            motivo TEXT NOT NULL,
            vale_snapshot_json TEXT NOT NULL,
            vale_snapshot_sha256 TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_controle_fluxo_vales_cancelados_vale
        ON controle_fluxo_vales_cancelados(vale_id_original)
        """
    )


def _canonical_vale_snapshot(row: Any):
    return json.dumps(
        dict(row),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _resolve_mes_desconto(fid: Any, data: Any, mes_desconto: Any=None, ano_desconto: Any=None):
    if not mes_desconto or not ano_desconto:
        d = datetime.strptime(data, "%Y-%m-%d")
        mes_desconto = mes_desconto or d.month
        ano_desconto = ano_desconto or d.year
    return primeiro_mes_aberto(fid, int(mes_desconto), int(ano_desconto))


def get_vale_by_id(vid: Any, force_all: Any=False):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT v.*, f.nome as func_nome, f.cpf as func_cpf, f.cnpj_terceirizado as func_cnpj "
            "FROM vales v JOIN funcionarios f ON f.id = v.funcionario_id WHERE v.id=?",
            (vid,),
        ).fetchone()
        if row and get_current_role() != "admin":
            current_func_id = get_current_func_id()
            if force_all:
                if not can_access_employee(conn, int(row["funcionario_id"])):
                    return None
            elif not current_func_id or int(current_func_id) != int(
                row["funcionario_id"]
            ):
                return None
        return decrypt_vale(row)


def get_vales(
    funcionario_id: int | None = None,
    mes: int | None = None,
    ano: int | None = None,
    force_all: bool = False,
) -> list[dict[str, Any]]:
    with get_conn() as conn:
        q = "SELECT v.*, f.nome as func_nome FROM vales v JOIN funcionarios f ON f.id = v.funcionario_id WHERE 1=1"
        p: list[object] = []
        if get_current_role() != "admin" and not force_all:
            if not get_current_func_id():
                return []
            funcionario_id = int(str(get_current_func_id()))
        elif get_current_role() != "admin" and force_all:
            scope_clause, scope_params = employee_scope_clause(
                conn,
                "v.funcionario_id",
                force_all=True,
            )
            q += scope_clause
            p.extend(scope_params)
        if funcionario_id:
            q += " AND v.funcionario_id=?"
            p.append(funcionario_id)
        if mes and ano:
            q += " AND CAST(COALESCE(NULLIF(v.mes_desconto, ''), strftime('%m', v.data)) AS INTEGER) = ?"
            q += " AND CAST(COALESCE(NULLIF(v.ano_desconto, ''), strftime('%Y', v.data)) AS INTEGER) = ?"
            p += [int(mes), int(ano)]
        result: list[dict[str, Any]] = []
        # decrypt_vale só retorna None para linha None; rows de fetchall são dicts
        for row in conn.execute(q + " ORDER BY v.data", p).fetchall():
            vale = decrypt_vale(row)
            result.append(vale)
        return result


def add_vale(
    fid: Any, data: Any, valor: Any, descricao: Any="", mes_desconto: Any=None, ano_desconto: Any=None, *, actor: Any=None
):
    from modelos.auditoria_model import log_acao
    from servicos.fechamento_guiado_service import assert_periodo_editavel

    with get_conn() as conn:
        if not can_access_employee(conn, int(fid)):
            raise ValueError("Funcionario fora do escopo permitido.")
        conn.execute("BEGIN IMMEDIATE")
        mes_desconto, ano_desconto = _resolve_mes_desconto(
            fid, data, mes_desconto, ano_desconto
        )
        assert_periodo_editavel(mes=mes_desconto, ano=ano_desconto)
        sensitive = encrypt_vale_payload(valor, descricao)
        cursor = conn.execute(
            """
            INSERT INTO vales (
                funcionario_id, data, valor, valor_hash, descricao,
                descricao_hash, mes_desconto, ano_desconto
            ) VALUES (?,?,?,?,?,?,?,?)
            """,
            (
                fid,
                data,
                sensitive["valor"],
                sensitive["valor_hash"],
                sensitive["descricao"],
                sensitive["descricao_hash"],
                mes_desconto,
                ano_desconto,
            ),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("O vale foi inserido sem identificador.")
        vale_id = int(cursor.lastrowid)
        log_acao(
            actor or get_current_user() or "system",
            "INSERT",
            "vales",
            registro_id=vale_id,
            detalhes={"funcionario_id": int(fid), "valor": float(valor), "data": data},
            conn=conn,
            raise_on_error=True,
        )
        from nucleo.domain_outbox import record_analytics_invalidation

        record_analytics_invalidation(
            conn,
            "vale",
            vale_id,
            funcionario_id=fid,
            mes=mes_desconto,
            ano=ano_desconto,
        )
        conn.commit()
    try:
        from servicos.push_notification_service import notify_vale_lancado

        # Sempre notifica o portal do funcionario (Web Push se inscrito).
        # Ciencia/confirmacao do vale no portal e opcional — nao bloqueia folha.
        notify_vale_lancado(
            int(fid),
            float(valor or 0),
            descricao or "",
            mes_desconto=int(mes_desconto) if mes_desconto else None,
            ano_desconto=int(ano_desconto) if ano_desconto else None,
        )
    except Exception:
        pass
    return vale_id


def update_vale(
    vid: Any, data: Any, valor: Any, descricao: Any, mes_desconto: Any=None, ano_desconto: Any=None, *, actor: Any=None
):
    from modelos.auditoria_model import log_acao
    from servicos.fechamento_guiado_service import assert_periodo_editavel

    with get_conn() as conn:
        row = conn.execute(
            "SELECT funcionario_id FROM vales WHERE id=?", (vid,)
        ).fetchone()
        if not row:
            return
        if not can_access_employee(conn, int(row["funcionario_id"])):
            raise ValueError("Vale nao encontrado.")
        conn.execute("BEGIN IMMEDIATE")
        mes_desconto, ano_desconto = _resolve_mes_desconto(
            row["funcionario_id"], data, mes_desconto, ano_desconto
        )
        assert_periodo_editavel(mes=mes_desconto, ano=ano_desconto)
        sensitive = encrypt_vale_payload(valor, descricao)
        conn.execute(
            """
            UPDATE vales
            SET data=?,
                valor=?,
                valor_hash=?,
                descricao=?,
                descricao_hash=?,
                mes_desconto=?,
                ano_desconto=?
            WHERE id=?
            """,
            (
                data,
                sensitive["valor"],
                sensitive["valor_hash"],
                sensitive["descricao"],
                sensitive["descricao_hash"],
                mes_desconto,
                ano_desconto,
                vid,
            ),
        )
        log_acao(
            actor or get_current_user() or "system",
            "UPDATE",
            "vales",
            registro_id=int(vid),
            detalhes={
                "funcionario_id": int(row["funcionario_id"]),
                "valor_novo": float(valor),
                "data": data,
            },
            conn=conn,
            raise_on_error=True,
        )
        from nucleo.domain_outbox import record_analytics_invalidation

        record_analytics_invalidation(
            conn,
            "vale",
            vid,
            funcionario_id=row["funcionario_id"],
            mes=mes_desconto,
            ano=ano_desconto,
        )
        conn.commit()


def delete_vale(vid: Any, *, actor: Any=None, reason: Any=None, force: bool=False):
    from modelos.auditoria_model import log_acao

    with get_conn() as conn:
        # A trava vem antes da releitura, do periodo e da ciencia para eliminar
        # a janela TOCTOU entre a validacao e a exclusao.
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM vales WHERE id=?",
            (vid,),
        ).fetchone()
        if not row:
            conn.rollback()
            return False
        if not can_access_employee(conn, int(row["funcionario_id"])):
            raise ValueError("Vale nao encontrado.")

        _assert_periodo_editavel_conn(
            conn,
            row["mes_desconto"],
            row["ano_desconto"],
        )
        acceptance_rows = conn.execute(
            """
            SELECT *
            FROM ciencia_vales_itens
            WHERE vale_id=?
            ORDER BY id DESC
            """,
            (vid,),
        ).fetchall()
        if acceptance_rows and not force:
            raise ValeComCienciaError(
                "Vale com ciencia registrada nao pode ser excluido. "
                "A prova de aceite foi preservada. Use a exclusao forcada "
                "do gestor para remover um lancamento de teste."
            )

        _ensure_vale_cancellation_ledger(conn)
        snapshot = _canonical_vale_snapshot(row)
        snapshot_hash = hashlib.sha256(snapshot.encode("utf-8")).hexdigest()
        cancelled_at = (
            datetime.now(UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )
        actor_name = str(actor or get_current_user() or "system").strip()[:120]
        cancellation_reason = str(
            reason or "Exclusao solicitada pelo painel"
        ).strip()[:500]
        cancellation = conn.execute(
            """
            INSERT INTO controle_fluxo_vales_cancelados (
                vale_id_original,
                cancelado_em,
                cancelado_por_id,
                cancelado_por_nome,
                motivo,
                vale_snapshot_json,
                vale_snapshot_sha256
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(vid),
                cancelled_at,
                None,
                actor_name or "system",
                cancellation_reason,
                snapshot,
                snapshot_hash,
            ),
        )
        if acceptance_rows:
            # Exclusao forcada de um vale ja aceito: a prova fisica e removida
            # junto com o vale, mas o resumo do aceite fica registrado no log de
            # auditoria abaixo. A remocao explicita garante determinismo mesmo
            # se o ON DELETE CASCADE da FK nao estiver ativo na conexao.
            conn.execute(
                "DELETE FROM ciencia_vales_itens WHERE vale_id=?",
                (vid,),
            )
        deleted = conn.execute("DELETE FROM vales WHERE id=?", (vid,))
        if deleted.rowcount != 1:
            raise RuntimeError(
                "O vale mudou durante o cancelamento; tente novamente."
            )

        if cancellation.lastrowid is None:
            raise RuntimeError("O cancelamento foi inserido sem identificador.")
        cancelamento_id = int(cancellation.lastrowid)
        log_details: dict[str, Any] = {
            "funcionario_id": int(row["funcionario_id"]),
            "cancelamento_id": cancelamento_id,
            "snapshot_sha256": snapshot_hash,
        }
        if acceptance_rows:
            latest_acceptance = acceptance_rows[0]
            log_details["aceite_preservado"] = {
                "total": len(acceptance_rows),
                "exclusao_forcada": True,
                "ultimo": {
                    "id": int(latest_acceptance["id"]),
                    "vale_fingerprint": str(
                        latest_acceptance["vale_fingerprint"] or ""
                    ),
                    "valor_vale": float(latest_acceptance["valor_vale"] or 0),
                    "assinado_em": str(latest_acceptance["assinado_em"] or ""),
                    "assinado_por": str(latest_acceptance["assinado_por"] or ""),
                    "termo_versao": str(latest_acceptance["termo_versao"] or ""),
                },
            }
        log_acao(
            actor_name or "system",
            "DELETE",
            "vales",
            registro_id=int(vid),
            detalhes=log_details,
            conn=conn,
            raise_on_error=True,
        )
        from nucleo.domain_outbox import record_analytics_invalidation

        record_analytics_invalidation(
            conn,
            "vale",
            vid,
            funcionario_id=row["funcionario_id"],
            mes=row["mes_desconto"],
            ano=row["ano_desconto"],
        )
        conn.commit()
        return True
