from typing import Any
from datetime import datetime
from collections.abc import Iterable
from sqlite3 import Connection

from nucleo.database import get_conn
from nucleo.access_scope import can_access_employee
from nucleo.money import legacy_real, to_cents


def _decorate_money(row: Any, cents_field: Any, legacy_field: Any):
    item = dict(row) if row else None
    if (
        item
        and cents_field in item
        and (
            int(item.get(cents_field) or 0) != 0
            or float(item.get(legacy_field) or 0) == 0
        )
    ):
        item[legacy_field] = legacy_real(item[cents_field])
    return item


def proximo_mes(mes: Any, ano: Any):
    mes = int(mes)
    ano = int(ano)
    if mes == 12:
        return 1, ano + 1
    return mes + 1, ano


def get_ajustes(funcionario_id: Any, mes: Any, ano: Any):
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM ajustes_financeiros
            WHERE funcionario_id=? AND mes=? AND ano=?
            ORDER BY criado_em, id
            """,
            (funcionario_id, mes, ano),
        ).fetchall()
        return [_decorate_money(row, "valor_centavos", "valor") for row in rows]


def get_ajustes_lote(
    funcionario_ids: Iterable[int], mes: Any, ano: Any, *, conn: Connection
) -> dict[int, list[dict[str, Any]]]:
    """Busca ajustes somente dos IDs autorizados pelo chamador, na conexao atual."""
    ids = list(dict.fromkeys(funcionario_ids))
    ajustes: dict[int, list[dict[str, Any]]] = {}
    for inicio in range(0, len(ids), 500):
        lote = ids[inicio:inicio + 500]
        placeholders = ",".join("?" for _ in lote)
        rows = conn.execute(
            f"""
            SELECT *
            FROM ajustes_financeiros
            WHERE funcionario_id IN ({placeholders}) AND mes=? AND ano=?
            ORDER BY funcionario_id, criado_em, id
            """,
            [*lote, mes, ano],
        ).fetchall()
        for row in rows:
            item = _decorate_money(row, "valor_centavos", "valor")
            if item:
                ajustes.setdefault(int(item["funcionario_id"]), []).append(item)
    return ajustes


def get_fechamento(funcionario_id: Any, mes: Any, ano: Any):
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM fechamentos_mensais
            WHERE funcionario_id=? AND mes=? AND ano=?
            """,
            (funcionario_id, mes, ano),
        ).fetchone()
        return _decorate_money(row, "valor_liquido_centavos", "valor_liquido")


def fechamento_aceite_liberado(funcionario_id: Any, mes: Any, ano: Any):
    fechamento = get_fechamento(funcionario_id, mes, ano)
    return bool(fechamento and fechamento.get("aceite_liberado_em"))


def liberar_fechamento_aceite(
    funcionario_id: Any, mes: Any, ano: Any, valor_liquido: Any, usuario: Any="system", observacao: Any=""
):
    from modelos.auditoria_model import log_acao

    now = datetime.now().isoformat()
    valor_centavos = to_cents(valor_liquido)
    with get_conn() as conn:
        if not can_access_employee(conn, int(funcionario_id)):
            raise PermissionError("Funcionario fora do seu escopo de acesso.")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO fechamentos_mensais (
                funcionario_id, mes, ano, valor_liquido, valor_liquido_centavos,
                status, aceite_liberado_em, aceite_liberado_por,
                aceite_liberado_observacao, criado_por, criado_em, atualizado_em
            )
            VALUES (?, ?, ?, ?, ?, 'aberto', ?, ?, ?, ?, ?, ?)
            ON CONFLICT(funcionario_id, mes, ano) DO UPDATE SET
                valor_liquido=excluded.valor_liquido,
                valor_liquido_centavos=excluded.valor_liquido_centavos,
                aceite_liberado_em=excluded.aceite_liberado_em,
                aceite_liberado_por=excluded.aceite_liberado_por,
                aceite_liberado_observacao=excluded.aceite_liberado_observacao,
                atualizado_em=excluded.atualizado_em
            """,
            (
                funcionario_id,
                mes,
                ano,
                legacy_real(valor_centavos),
                valor_centavos,
                now,
                usuario,
                observacao,
                usuario,
                now,
                now,
            ),
        )
        row = conn.execute(
            """
            SELECT *
            FROM fechamentos_mensais
            WHERE funcionario_id=? AND mes=? AND ano=?
            """,
            (funcionario_id, mes, ano),
        ).fetchone()
        log_acao(
            usuario,
            "FECHAMENTO_ACEITE_LIBERADO",
            "fechamentos_mensais",
            registro_id=int(row["id"]),
            detalhes={
                "funcionario_id": int(funcionario_id),
                "mes": int(mes),
                "ano": int(ano),
                "valor_liquido_centavos": valor_centavos,
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
        return _decorate_money(row, "valor_liquido_centavos", "valor_liquido")


def revogar_fechamento_aceite(
    funcionario_id: Any, mes: Any, ano: Any, usuario: Any="system", observacao: Any=""
):
    from modelos.auditoria_model import log_acao

    now = datetime.now().isoformat()
    with get_conn() as conn:
        if not can_access_employee(conn, int(funcionario_id)):
            raise PermissionError("Funcionario fora do seu escopo de acesso.")
        conn.execute("BEGIN IMMEDIATE")
        anterior = conn.execute(
            """
            SELECT *
            FROM fechamentos_mensais
            WHERE funcionario_id=? AND mes=? AND ano=?
            """,
            (funcionario_id, mes, ano),
        ).fetchone()
        if not anterior or not anterior["aceite_liberado_em"]:
            conn.rollback()
            return None

        conn.execute(
            """
            UPDATE fechamentos_mensais
            SET aceite_liberado_em=NULL,
                aceite_liberado_por=NULL,
                aceite_liberado_observacao=NULL,
                atualizado_em=?
            WHERE funcionario_id=? AND mes=? AND ano=?
            """,
            (now, funcionario_id, mes, ano),
        )
        row = conn.execute(
            """
            SELECT *
            FROM fechamentos_mensais
            WHERE funcionario_id=? AND mes=? AND ano=?
            """,
            (funcionario_id, mes, ano),
        ).fetchone()
        log_acao(
            usuario,
            "FECHAMENTO_ACEITE_REVOGADO",
            "fechamentos_mensais",
            registro_id=int(row["id"]),
            detalhes={
                "funcionario_id": int(funcionario_id),
                "mes": int(mes),
                "ano": int(ano),
                "liberado_em": anterior["aceite_liberado_em"],
                "liberado_por": anterior["aceite_liberado_por"],
                "observacao": observacao,
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
        return _decorate_money(row, "valor_liquido_centavos", "valor_liquido")


def mes_fechado(funcionario_id: Any, mes: Any, ano: Any):
    fechamento = get_fechamento(funcionario_id, mes, ano)
    return bool(fechamento and fechamento.get("status") in {"pago", "transferido"})


def primeiro_mes_aberto(funcionario_id: Any, mes: Any, ano: Any):
    mes = int(mes)
    ano = int(ano)
    for _ in range(240):
        if not mes_fechado(funcionario_id, mes, ano):
            return mes, ano
        mes, ano = proximo_mes(mes, ano)
    raise RuntimeError("Nao foi encontrado mes aberto para lancamento.")


def marcar_fechamento_pago(
    funcionario_id: Any, mes: Any, ano: Any, valor_liquido: Any, usuario: Any="system", observacao: Any=""
):
    from modelos.auditoria_model import log_acao

    now = datetime.now().isoformat()
    valor_centavos = to_cents(valor_liquido)
    with get_conn() as conn:
        if not can_access_employee(conn, int(funcionario_id)):
            raise PermissionError("Funcionario fora do seu escopo de acesso.")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO fechamentos_mensais (
                funcionario_id, mes, ano, valor_liquido, valor_liquido_centavos, status,
                observacao, criado_por, criado_em, atualizado_em
            )
            VALUES (?, ?, ?, ?, ?, 'pago', ?, ?, ?, ?)
            ON CONFLICT(funcionario_id, mes, ano) DO UPDATE SET
                valor_liquido=excluded.valor_liquido,
                valor_liquido_centavos=excluded.valor_liquido_centavos,
                status='pago',
                observacao=excluded.observacao,
                transferido_para_mes=NULL,
                transferido_para_ano=NULL,
                atualizado_em=excluded.atualizado_em
            """,
            (
                funcionario_id,
                mes,
                ano,
                legacy_real(valor_centavos),
                valor_centavos,
                observacao,
                usuario,
                now,
                now,
            ),
        )
        row = conn.execute(
            """
            SELECT *
            FROM fechamentos_mensais
            WHERE funcionario_id=? AND mes=? AND ano=?
            """,
            (funcionario_id, mes, ano),
        ).fetchone()
        log_acao(
            usuario,
            "FECHAMENTO_PAGO",
            "fechamentos_mensais",
            registro_id=int(row["id"]),
            detalhes={
                "funcionario_id": int(funcionario_id),
                "mes": int(mes),
                "ano": int(ano),
                "valor_liquido_centavos": valor_centavos,
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
        return _decorate_money(row, "valor_liquido_centavos", "valor_liquido")


def transferir_saldo_proximo_mes(
    funcionario_id: Any, mes: Any, ano: Any, valor_liquido: Any, usuario: Any="system", observacao: Any=""
):
    from modelos.auditoria_model import log_acao

    valor_centavos = to_cents(valor_liquido)
    valor = legacy_real(valor_centavos)
    mes_destino, ano_destino = proximo_mes(mes, ano)
    now = datetime.now().isoformat()
    descricao = (
        observacao or f"Saldo transferido do fechamento {int(mes):02d}/{int(ano)}"
    )
    tipo = "credito" if valor >= 0 else "desconto"

    with get_conn() as conn:
        if not can_access_employee(conn, int(funcionario_id)):
            raise PermissionError("Funcionario fora do seu escopo de acesso.")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO fechamentos_mensais (
                funcionario_id, mes, ano, valor_liquido, valor_liquido_centavos, status,
                observacao, transferido_para_mes, transferido_para_ano,
                criado_por, criado_em, atualizado_em
            )
            VALUES (?, ?, ?, ?, ?, 'transferido', ?, ?, ?, ?, ?, ?)
            ON CONFLICT(funcionario_id, mes, ano) DO UPDATE SET
                valor_liquido=excluded.valor_liquido,
                valor_liquido_centavos=excluded.valor_liquido_centavos,
                status='transferido',
                observacao=excluded.observacao,
                transferido_para_mes=excluded.transferido_para_mes,
                transferido_para_ano=excluded.transferido_para_ano,
                atualizado_em=excluded.atualizado_em
            """,
            (
                funcionario_id,
                mes,
                ano,
                valor,
                valor_centavos,
                descricao,
                mes_destino,
                ano_destino,
                usuario,
                now,
                now,
            ),
        )
        fechamento = conn.execute(
            """
            SELECT *
            FROM fechamentos_mensais
            WHERE funcionario_id=? AND mes=? AND ano=?
            """,
            (funcionario_id, mes, ano),
        ).fetchone()
        fechamento_id = int(fechamento["id"])

        ajuste_existente = conn.execute(
            """
            SELECT id
            FROM ajustes_financeiros
            WHERE origem_fechamento_id=?
            """,
            (fechamento_id,),
        ).fetchone()
        if ajuste_existente:
            ajuste_id = int(ajuste_existente["id"])
            conn.execute(
                """
                UPDATE ajustes_financeiros
                SET funcionario_id=?, mes=?, ano=?, tipo=?, valor=?, valor_centavos=?, descricao=?
                WHERE id=?
                """,
                (
                    funcionario_id,
                    mes_destino,
                    ano_destino,
                    tipo,
                    abs(valor),
                    abs(valor_centavos),
                    descricao,
                    ajuste_id,
                ),
            )
        else:
            cursor = conn.execute(
                """
                INSERT INTO ajustes_financeiros (
                    funcionario_id, mes, ano, tipo, valor, valor_centavos, descricao,
                    origem_fechamento_id, criado_por, criado_em
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    funcionario_id,
                    mes_destino,
                    ano_destino,
                    tipo,
                    abs(valor),
                    abs(valor_centavos),
                    descricao,
                    fechamento_id,
                    usuario,
                    now,
                ),
            )
            if cursor.lastrowid is None:
                raise RuntimeError("O ajuste foi inserido sem identificador.")
            ajuste_id = int(cursor.lastrowid)

        conn.execute(
            """
            UPDATE fechamentos_mensais
            SET ajuste_gerado_id=?, atualizado_em=?
            WHERE id=?
            """,
            (ajuste_id, now, fechamento_id),
        )
        fechamento = conn.execute(
            "SELECT * FROM fechamentos_mensais WHERE id=?",
            (fechamento_id,),
        ).fetchone()
        ajuste = conn.execute(
            "SELECT * FROM ajustes_financeiros WHERE id=?",
            (ajuste_id,),
        ).fetchone()
        log_acao(
            usuario,
            "FECHAMENTO_TRANSFERIDO",
            "fechamentos_mensais",
            registro_id=int(fechamento_id),
            detalhes={
                "funcionario_id": int(funcionario_id),
                "mes": int(mes),
                "ano": int(ano),
                "valor_liquido_centavos": valor_centavos,
                "ajuste_gerado_id": int(ajuste_id),
                "mes_destino": int(mes_destino),
                "ano_destino": int(ano_destino),
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
        return (
            _decorate_money(fechamento, "valor_liquido_centavos", "valor_liquido"),
            _decorate_money(ajuste, "valor_centavos", "valor"),
        )
