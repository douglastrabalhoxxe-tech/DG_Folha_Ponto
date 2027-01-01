import hmac
import sqlite3
from datetime import datetime
from typing import Any

from nucleo.access_scope import can_access_employee, employee_scope_clause
from nucleo.database import get_conn, get_current_func_id, get_current_role
from nucleo.field_crypto import decrypt_text
from nucleo.ponto_integrity import (
    calculate_ponto_hash,
    decrypt_ponto_row,
    encrypted_observacao,
    record_ponto_integrity_event,
    verify_ponto_integrity,
)
from nucleo.utils import calc_day_total_min, min_to_decimal

_VERSION_UNSET = object()


class PontoVersionConflict(ValueError):
    """Indica que o registro mudou desde que foi exibido ao usuario."""

    def __init__(self, current_version: Any=""):
        super().__init__(
            "O registro de ponto foi atualizado por outra origem. "
            "Recarregue os dados antes de tentar novamente."
        )
        self.current_version = str(current_version or "")


def get_registros_mes(
    funcionario_id: Any, mes: Any, ano: Any, force_all: Any = False
) -> dict[str, dict[str, Any] | None]:
    with get_conn() as conn:
        if get_current_role() != "admin":
            if force_all:
                if not can_access_employee(conn, int(funcionario_id)):
                    return {}
            elif get_current_func_id() != funcionario_id:
                return {}
        rows = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND mes=? AND ano=?",
            (funcionario_id, int(mes), int(ano)),
        ).fetchall()
        return {str(r["data"]): decrypt_ponto_row(r) for r in rows}


def get_registros(
    funcionario_id: Any = None, mes: Any = None, ano: Any = None
) -> list[dict[str, Any]]:
    with get_conn() as conn:
        q = "SELECT rp.*, f.nome as func_nome FROM registros_ponto rp JOIN funcionarios f ON f.id = rp.funcionario_id WHERE 1=1"
        p: list[object] = []
        if get_current_role() != "admin":
            linked_employee = get_current_func_id()
            if linked_employee:
                funcionario_id = linked_employee
            elif funcionario_id:
                if not can_access_employee(conn, int(funcionario_id)):
                    return []
            else:
                scope_clause, scope_params = employee_scope_clause(
                    conn,
                    "f.id",
                    force_all=True,
                )
                q += scope_clause
                p.extend(scope_params)
        if funcionario_id:
            q += " AND rp.funcionario_id=?"
            p.append(funcionario_id)
        if mes and ano:
            q += " AND rp.mes=? AND rp.ano=?"
            p += [int(mes), int(ano)]
        rows: list[dict[str, object]] = []
        for row in conn.execute(q + " ORDER BY rp.data", p).fetchall():
            item = decrypt_ponto_row(row)
            if item is None:
                continue
            item["func_nome"] = decrypt_text(item.get("func_nome", ""))
            rows.append(item)
        return rows


def _mes_ano(data: Any):
    dt = datetime.strptime(data, "%Y-%m-%d")
    return dt.month, dt.year


def _assert_not_tampered(row: Any):
    if not row:
        return
    integrity = verify_ponto_integrity(row)
    if integrity["status"] in {"tampered", "invalid"}:
        raise ValueError(
            "Registro de ponto com integridade invalida. "
            "Revise o historico antes de alterar este dia."
        )


def _assert_expected_version(row: Any, expected_integrity_hash: Any):
    # Testes e ferramentas de desenvolvimento podem recarregar este módulo.
    # Nesse caso, funções importadas antes do reload conservam o sentinela
    # antigo como argumento padrão, embora o global já aponte para outro objeto.
    if (
        expected_integrity_hash is _VERSION_UNSET
        or type(expected_integrity_hash) is object
    ):
        return

    current_version = str((dict(row) if row else {}).get("integridade_hash") or "")
    expected_version = str(expected_integrity_hash or "")
    if not hmac.compare_digest(current_version, expected_version):
        raise PontoVersionConflict(current_version)


def _iniciar_escrita(conn: sqlite3.Connection) -> None:
    """Conferir a versao e gravar precisam ocorrer sob a mesma trava."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")


def _build_signed_payload(
    fid: int,
    data: str,
    e1: str | None,
    s1: str | None,
    e2: str | None,
    s2: str | None,
    e3: str | None,
    s3: str | None,
    total_horas: int | float,
    status_dia: str,
    horas_extras_50: int | float,
    horas_extras_100: int | float,
    horas_falta: int | float,
    observacao: str,
) -> dict[str, Any]:
    mes, ano = _mes_ano(data)
    payload = {
        "funcionario_id": fid,
        "data": data,
        "entrada1": e1 or "",
        "saida1": s1 or "",
        "entrada2": e2 or "",
        "saida2": s2 or "",
        "entrada3": e3 or "",
        "saida3": s3 or "",
        "total_horas": total_horas,
        "status_dia": status_dia or "Trabalho",
        "horas_extras": horas_extras_50 or 0,
        "horas_extras_100": horas_extras_100 or 0,
        "horas_falta": horas_falta or 0,
        "observacao": encrypted_observacao(observacao or ""),
        "mes": mes,
        "ano": ano,
    }
    payload["integridade_hash"] = calculate_ponto_hash(payload)
    payload["integridade_atualizada_em"] = datetime.now().isoformat()
    return payload


def upsert_registro(
    fid: int,
    data: str,
    e1: str | None,
    s1: str | None,
    e2: str | None,
    s2: str | None,
    e3: str | None,
    s3: str | None,
    status_dia: str = "Trabalho",
    horas_extras_50: int | float = 0,
    horas_extras_100: int | float = 0,
    horas_falta: int | float = 0,
    observacao: str = "",
    usuario: str = "system",
    *,
    conn: sqlite3.Connection | None = None,
    expected_integrity_hash: str | None | object = _VERSION_UNSET,
) -> dict[str, Any] | None:
    from servicos.fechamento_guiado_service import assert_periodo_editavel

    assert_periodo_editavel(data=data)
    if (
        not any(x for x in [e1, s1, e2, s2, e3, s3] if x and x.strip())
        and status_dia == "Trabalho"
    ):
        return delete_registro_data(
            fid,
            data,
            usuario=usuario,
            conn=conn,
            expected_integrity_hash=expected_integrity_hash,
        )
    from modelos.funcionarios_model import get_funcionario
    from servicos.ponto_service import calcular_mensalista_dia

    func = get_funcionario(fid, force_all=True, system_access=True)
    calculo = calcular_mensalista_dia(
        dict(func) if func else None, data, e1, s1, e2, s2, e3, s3, status_dia
    )
    total_min = (
        calc_day_total_min(e1, s1, e2, s2, e3, s3)
        + calculo["reducao_noturna_min"]
    )
    total_horas = min_to_decimal(total_min)

    owns_connection = conn is None
    if owns_connection:
        conn = get_conn()
    try:
        _iniciar_escrita(conn)
        before = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (fid, data),
        ).fetchone()
        _assert_not_tampered(before)
        _assert_expected_version(before, expected_integrity_hash)
        payload = _build_signed_payload(
            fid,
            data,
            e1,
            s1,
            e2,
            s2,
            e3,
            s3,
            total_horas,
            status_dia,
            horas_extras_50,
            horas_extras_100,
            horas_falta,
            observacao,
        )
        conn.execute(
            """
            INSERT INTO registros_ponto (
                funcionario_id, data, entrada1, saida1, entrada2, saida2,
                entrada3, saida3, total_horas, status_dia, horas_extras,
                horas_extras_100, horas_falta, observacao, mes, ano,
                integridade_hash, integridade_atualizada_em
            )
            VALUES (
                :funcionario_id, :data, :entrada1, :saida1, :entrada2,
                :saida2, :entrada3, :saida3, :total_horas, :status_dia,
                :horas_extras, :horas_extras_100, :horas_falta,
                :observacao, :mes, :ano, :integridade_hash,
                :integridade_atualizada_em
            )
            ON CONFLICT(funcionario_id, data) DO UPDATE SET
                entrada1=excluded.entrada1,
                saida1=excluded.saida1,
                entrada2=excluded.entrada2,
                saida2=excluded.saida2,
                entrada3=excluded.entrada3,
                saida3=excluded.saida3,
                total_horas=excluded.total_horas,
                status_dia=excluded.status_dia,
                horas_extras=excluded.horas_extras,
                horas_extras_100=excluded.horas_extras_100,
                horas_falta=excluded.horas_falta,
                observacao=excluded.observacao,
                mes=excluded.mes,
                ano=excluded.ano,
                integridade_hash=excluded.integridade_hash,
                integridade_atualizada_em=excluded.integridade_atualizada_em
            """,
            payload,
        )
        # Derivados dos horarios assinados; usados pelas somas em SQL.
        conn.execute(
            "UPDATE registros_ponto SET noturno_min=?, adicional_noturno_min=? "
            "WHERE funcionario_id=? AND data=?",
            (calculo["noturno_min"], calculo["adicional_noturno_min"], fid, data),
        )
        after = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (fid, data),
        ).fetchone()
        record_ponto_integrity_event(
            conn,
            "INSERT" if before is None else "UPDATE",
            before,
            after,
            usuario=usuario,
        )
        from nucleo.domain_outbox import record_analytics_invalidation

        record_analytics_invalidation(
            conn,
            "registro_ponto",
            after["id"],
            funcionario_id=fid,
            mes=payload["mes"],
            ano=payload["ano"],
        )
        if owns_connection:
            conn.commit()
        return decrypt_ponto_row(after)
    except Exception:
        if owns_connection:
            conn.rollback()
        raise
    finally:
        if owns_connection:
            conn.close()


def delete_registro_data(
    fid: Any,
    data: Any,
    usuario: Any="system",
    *,
    conn: Any=None,
    expected_integrity_hash: Any=_VERSION_UNSET,
):
    owns_connection = conn is None
    if owns_connection:
        conn = get_conn()
    try:
        _iniciar_escrita(conn)
        before = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (fid, data),
        ).fetchone()
        _assert_not_tampered(before)
        _assert_expected_version(before, expected_integrity_hash)
        if before:
            record_ponto_integrity_event(conn, "DELETE", before, None, usuario=usuario)
        conn.execute(
            "DELETE FROM registros_ponto WHERE funcionario_id=? AND data=?", (fid, data)
        )
        if before:
            from nucleo.domain_outbox import record_analytics_invalidation

            record_analytics_invalidation(
                conn,
                "registro_ponto",
                before["id"],
                funcionario_id=fid,
                mes=int(str(data)[5:7]),
                ano=int(str(data)[:4]),
            )
        if owns_connection:
            conn.commit()
        return None
    except Exception:
        if owns_connection:
            conn.rollback()
        raise
    finally:
        if owns_connection:
            conn.close()


def delete_registro(rid: Any, usuario: Any="system"):
    with get_conn() as conn:
        before = conn.execute(
            "SELECT * FROM registros_ponto WHERE id=?", (rid,)
        ).fetchone()
        _assert_not_tampered(before)
        if before:
            record_ponto_integrity_event(conn, "DELETE", before, None, usuario=usuario)
        conn.execute("DELETE FROM registros_ponto WHERE id=?", (rid,))
        if before:
            from nucleo.domain_outbox import record_analytics_invalidation

            record_analytics_invalidation(
                conn,
                "registro_ponto",
                before["id"],
                funcionario_id=before["funcionario_id"],
                mes=int(str(before["data"])[5:7]),
                ano=int(str(before["data"])[:4]),
            )
        conn.commit()
