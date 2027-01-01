"""Autorização e revogação de funcionários nos aparelhos."""

from nucleo.field_crypto import ordem_nome
from servicos.tablet.biometria import excluir_biometria, sincronizar_biometria_com_foto_funcionario
from servicos.tablet.comum import (
    _funcionario_principal_ativo,
    _hydrate_funcionario_identity,
    _log_auditoria,
    _tablet_data_protection_enabled,
)
from servicos.tablet.tipos import (
    Record,
    _now_iso,
    _required_row_dict,
    _row_dict,
    excluir_foto_funcionario,
    get_funcionario,
    get_tablet_conn,
    init_tablet_piloto_db,
    log_acao,
    obter_foto_funcionario_meta,
)


def autorizar_funcionario(funcionario_id: int | str | None) -> Record | None:
    init_tablet_piloto_db()
    funcionario_id = int(str(funcionario_id))
    func = _row_dict(
        get_funcionario(funcionario_id, force_all=True, system_access=True)
    )
    if not func:
        raise ValueError("Funcionario nao encontrado.")
    if not _funcionario_principal_ativo(func):
        raise ValueError("Funcionario inativo nao pode ser autorizado no ponto mobile.")

    with get_tablet_conn() as conn:
        anterior = conn.execute(
            """
            SELECT autorizado_piloto
            FROM tablet_funcionarios
            WHERE funcionario_id_sistema=?
            """,
            (funcionario_id,),
        ).fetchone()
    if anterior and int(str(anterior["autorizado_piloto"] or 0)) != 1:
        # Uma nova autorizacao nunca reaproveita a identidade facial do ciclo
        # anterior. Se a limpeza anterior ficou incompleta, ela e concluida aqui.
        excluir_biometria(funcionario_id)
        excluir_foto_funcionario(funcionario_id)

    with get_tablet_conn() as conn:
        protected_identity = _tablet_data_protection_enabled(conn)
        conn.execute(
            """
            INSERT INTO tablet_funcionarios (
                funcionario_id_sistema, nome, cargo, departamento, status,
                autorizado_piloto, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(funcionario_id_sistema) DO UPDATE SET
                nome=excluded.nome,
                cargo=excluded.cargo,
                departamento=excluded.departamento,
                status=excluded.status,
                autorizado_piloto=1,
                atualizado_em=excluded.atualizado_em
            """,
            (
                funcionario_id,
                "" if protected_identity else func.get("nome") or "",
                "" if protected_identity else func.get("cargo") or "",
                "" if protected_identity else func.get("departamento") or "",
                func.get("status") or "Ativo",
                _now_iso(),
            ),
        )
        row = conn.execute(
            """
            SELECT *
            FROM tablet_funcionarios
            WHERE funcionario_id_sistema=?
            """,
            (funcionario_id,),
        ).fetchone()
        _log_auditoria(
            conn,
            "funcionario",
            funcionario_id,
            "autorizar_piloto",
            {"funcionario_id_sistema": funcionario_id},
        )
    funcionario = _hydrate_funcionario_identity(_required_row_dict(row))
    # Uma foto de cadastro existente passa a ser uma referencia facial assim
    # que o funcionario recebe autorizacao para uso no ponto mobile.
    sincronizar_biometria_com_foto_funcionario(funcionario_id)
    return funcionario


def revogar_funcionario_piloto(
    funcionario_id: int | str | None,
    *,
    actor: object="system",
    motivo: object="revogacao_manual",
):
    """Revoga o acesso mobile e elimina a identidade facial do ciclo atual."""
    init_tablet_piloto_db()
    fid = int(str(funcionario_id))
    now = _now_iso()
    status = "Inativo" if motivo == "funcionario_inativado" else "Revogado"
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT id, nome, autorizado_piloto
            FROM tablet_funcionarios
            WHERE funcionario_id_sistema=?
            """,
            (fid,),
        ).fetchone()
        biometria = conn.execute(
            """
            SELECT id
            FROM tablet_biometrias
            WHERE funcionario_id_sistema=?
            """,
            (fid,),
        ).fetchone()
        if row:
            conn.execute(
                """
                UPDATE tablet_funcionarios
                SET autorizado_piloto=0, status=?, atualizado_em=?
                WHERE funcionario_id_sistema=?
                """,
                (status, now, fid),
            )
        if biometria:
            # Bloqueio imediato, antes da eliminacao fisica coordenada abaixo.
            conn.execute(
                """
                UPDATE tablet_biometrias
                SET status='revogado', atualizado_em=?
                WHERE funcionario_id_sistema=?
                """,
                (now, fid),
            )
        if row or biometria:
            _log_auditoria(
                conn,
                "funcionario",
                fid,
                "revogar_piloto",
                {
                    "motivo": motivo,
                    "biometria_invalidada": bool(biometria),
                },
                origem=actor or "system",
            )

    foto_existia = bool(obter_foto_funcionario_meta(fid).get("tem_foto"))
    biometria_eliminada = excluir_biometria(fid) if biometria else False
    foto_eliminada = excluir_foto_funcionario(fid) if foto_existia else False
    log_acao(
        str(actor or "system"),
        "REVOKE_FACIAL_ACCESS",
        "tablet_funcionarios",
        registro_id=fid,
        detalhes={
            "funcionario_id": fid,
            "motivo": motivo,
            "biometria_eliminada": bool(biometria_eliminada),
            "foto_eliminada": bool(foto_eliminada),
            "exige_novo_cadastro_facial": True,
        },
        raise_on_error=True,
    )
    return {
        "funcionario_id_sistema": fid,
        "nome": row["nome"] if row else "",
        "status": status,
        "autorizado_piloto": 0,
        "biometria_eliminada": bool(biometria_eliminada),
        "foto_eliminada": bool(foto_eliminada),
        "exige_novo_cadastro_facial": True,
    }


def listar_funcionarios_piloto() -> list[Record]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT *
            FROM tablet_funcionarios
            ORDER BY funcionario_id_sistema
            """).fetchall()
    itens = [_hydrate_funcionario_identity(_required_row_dict(row)) for row in rows]
    return sorted(itens, key=lambda item: ordem_nome(item.get("nome")))
