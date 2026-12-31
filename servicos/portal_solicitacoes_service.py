"""Solicitações cadastrais e linha do tempo segura do Portal do Funcionário."""

from __future__ import annotations

import secrets
from typing import Any

from modelos.auditoria_model import log_acao
from nucleo.database import get_conn
from nucleo.field_crypto import blind_index, decrypt_text, encrypt_text
from nucleo.time_utils import local_now, to_local, utc_now_iso

ALLOWED_FIELDS = {
    "telefone": "Telefone",
    "email": "E-mail",
    "endereco": "Endereço",
    "pix": "PIX",
    "contato_emergencia": "Contato de emergência",
    "privacidade": "Pedido sobre meus dados (LGPD)",
}
ACTIVE_STATUSES = {"pendente", "em_analise"}
FINAL_STATUSES = {"aprovada", "recusada", "cancelada"}


def _now() -> str:
    return utc_now_iso()


def _protocol() -> str:
    stamp = local_now().strftime("%Y%m%d")
    return f"FP-{stamp}-{secrets.token_hex(4).upper()}"


def _local_label(value: object) -> str:
    try:
        return to_local(value).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return str(value or "")[:16].replace("T", " ")


def create_receipt(
    conn: Any,
    *,
    tipo: str,
    referencia_id: int,
    funcionario_id: int,
    protocolo: str | None = None,
) -> dict[str, Any]:
    existing = conn.execute(
        "SELECT token, protocolo FROM portal_comprovantes WHERE tipo=? AND referencia_id=?",
        (str(tipo), int(referencia_id)),
    ).fetchone()
    if existing:
        return dict(existing)
    receipt_protocol = protocolo or (
        f"{str(tipo)[:2].upper()}-{local_now():%Y%m%d}-{secrets.token_hex(4).upper()}"
    )
    token = secrets.token_urlsafe(18)
    conn.execute(
        """
        INSERT INTO portal_comprovantes (
            token, protocolo, tipo, referencia_id, funcionario_id, criado_em
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            token,
            receipt_protocol,
            str(tipo),
            int(referencia_id),
            int(funcionario_id),
            _now(),
        ),
    )
    return {"token": token, "protocolo": receipt_protocol}


def _serialize(row: Any, *, reveal_value: bool = True) -> dict[str, Any]:
    item = dict(row)
    field = str(item.get("campo") or "")
    item["campo_label"] = ALLOWED_FIELDS.get(field, field)
    encrypted = str(item.pop("valor_solicitado", "") or "")
    item["valor"] = decrypt_text(encrypted) if reveal_value else ""
    return item


def create_profile_request(
    funcionario_id: int, payload: dict[str, Any], *, actor: str
) -> dict[str, Any]:
    field = str(payload.get("campo") or "").strip().lower()
    value = str(payload.get("valor") or "").strip()
    reason = str(payload.get("justificativa") or "").strip()
    if field not in ALLOWED_FIELDS:
        raise ValueError("Campo cadastral não permitido.")
    if len(value) < 3 or len(value) > 500:
        raise ValueError("Informe um valor válido, com até 500 caracteres.")
    if len(reason) > 1000:
        raise ValueError("A justificativa deve ter até 1.000 caracteres.")

    now = _now()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        duplicate = conn.execute(
            """
            SELECT id FROM portal_solicitacoes_cadastrais
            WHERE funcionario_id=? AND campo=? AND status IN ('pendente','em_analise')
            """,
            (int(funcionario_id), field),
        ).fetchone()
        if duplicate:
            raise ValueError("Já existe uma solicitação em análise para este campo.")
        protocol = _protocol()
        cursor = conn.execute(
            """
            INSERT INTO portal_solicitacoes_cadastrais (
                protocolo, funcionario_id, campo, valor_solicitado,
                justificativa, status, criado_em, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, 'pendente', ?, ?)
            """,
            (
                protocol,
                int(funcionario_id),
                field,
                encrypt_text(value),
                reason,
                now,
                now,
            ),
        )
        request_id = int(cursor.lastrowid or 0)
        receipt = create_receipt(
            conn,
            tipo="cadastro",
            referencia_id=request_id,
            funcionario_id=int(funcionario_id),
            protocolo=protocol,
        )
        log_acao(
            actor,
            "PORTAL_SOLICITACAO_CADASTRAL_CRIADA",
            "portal_solicitacoes_cadastrais",
            registro_id=request_id,
            detalhes={"protocolo": protocol, "campo": field},
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM portal_solicitacoes_cadastrais WHERE id=?",
            (request_id,),
        ).fetchone()
    item = _serialize(row)
    item["comprovante_token"] = receipt["token"]
    return item


def list_profile_requests(
    funcionario_id: int, *, limit: int = 100
) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT s.*, c.token AS comprovante_token
            FROM portal_solicitacoes_cadastrais s
            LEFT JOIN portal_comprovantes c
              ON c.tipo='cadastro' AND c.referencia_id=s.id
            WHERE s.funcionario_id=? ORDER BY s.criado_em DESC LIMIT ?
            """,
            (int(funcionario_id), max(1, min(int(limit), 200))),
        ).fetchall()
    return [_serialize(row) for row in rows]


def get_profile_request(
    request_id: int, *, reveal_value: bool = True
) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM portal_solicitacoes_cadastrais WHERE id=?",
            (int(request_id),),
        ).fetchone()
    return _serialize(row, reveal_value=reveal_value) if row else None


def get_profile_request_detail(request_id: int) -> dict[str, Any] | None:
    """Devolve a comparação necessária para uma decisão administrativa."""
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT s.*,
                   f.nome AS funcionario_nome_cifrado,
                   f.pix AS pix_atual_cifrado,
                   d.telefone AS telefone_atual_cifrado,
                   d.email AS email_atual_cifrado,
                   d.endereco AS endereco_atual_cifrado,
                   d.contato_emergencia AS contato_emergencia_atual_cifrado
            FROM portal_solicitacoes_cadastrais s
            JOIN funcionarios f ON f.id=s.funcionario_id
            LEFT JOIN funcionario_dados_cadastrais d
              ON d.funcionario_id=s.funcionario_id
            WHERE s.id=?
            """,
            (int(request_id),),
        ).fetchone()
    if not row:
        return None
    raw = dict(row)
    employee_name = raw.pop("funcionario_nome_cifrado", "")
    current_values = {
        field: raw.pop(f"{field}_atual_cifrado", "") for field in ALLOWED_FIELDS
    }
    item = _serialize(raw, reveal_value=True)
    field = str(item.get("campo") or "")
    item["funcionario_nome"] = decrypt_text(employee_name)
    item["valor_atual"] = decrypt_text(current_values.get(field) or "")
    item["criado_em_label"] = _local_label(item.get("criado_em"))
    item["atualizado_em_label"] = _local_label(item.get("atualizado_em"))
    item["decidido_em_label"] = _local_label(item.get("decidido_em"))
    return item


def _apply_approved_profile_value(conn: Any, row: Any, *, actor: str, now: str) -> None:
    field = str(row["campo"])
    value = decrypt_text(row["valor_solicitado"])
    funcionario_id = int(row["funcionario_id"])
    if field == "privacidade":
        return  # Atendido fora do cadastro; aqui so se registra a decisao.
    if field == "pix":
        conn.execute(
            "UPDATE funcionarios SET pix=?, pix_hash=? WHERE id=?",
            (encrypt_text(value), blind_index(value, "pix"), funcionario_id),
        )
        return
    contact_fields = {"telefone", "email", "endereco", "contato_emergencia"}
    if field not in contact_fields:
        raise ValueError("Campo cadastral sem destino oficial configurado.")
    conn.execute(
        """
        INSERT INTO funcionario_dados_cadastrais (
            funcionario_id, atualizado_em, atualizado_por
        ) VALUES (?, ?, ?)
        ON CONFLICT(funcionario_id) DO NOTHING
        """,
        (funcionario_id, now, actor),
    )
    conn.execute(
        f"""
        UPDATE funcionario_dados_cadastrais
        SET {field}=?, atualizado_em=?, atualizado_por=?
        WHERE funcionario_id=?
        """,
        (encrypt_text(value), now, actor, funcionario_id),
    )


def decide_profile_request(
    request_id: int, decision: str, *, actor: str
) -> dict[str, Any]:
    status = str(decision or "").strip().lower()
    if status not in {"em_analise", "aprovada", "recusada"}:
        raise ValueError("Decisão inválida.")
    now = _now()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM portal_solicitacoes_cadastrais WHERE id=?",
            (int(request_id),),
        ).fetchone()
        if not row:
            raise ValueError("Solicitação não encontrada.")
        if str(row["status"]) in FINAL_STATUSES:
            raise ValueError("A solicitação já foi finalizada.")
        if status == "aprovada":
            _apply_approved_profile_value(conn, row, actor=actor, now=now)
        conn.execute(
            """
            UPDATE portal_solicitacoes_cadastrais
            SET status=?, responsavel=?, atualizado_em=?,
                decidido_em=CASE WHEN ? IN ('aprovada','recusada') THEN ? ELSE decidido_em END,
                decisao=CASE WHEN ? IN ('aprovada','recusada') THEN ? ELSE decisao END
            WHERE id=?
            """,
            (status, actor, now, status, now, status, status, int(request_id)),
        )
        log_acao(
            actor,
            "PORTAL_SOLICITACAO_CADASTRAL_DECIDIDA",
            "portal_solicitacoes_cadastrais",
            registro_id=int(request_id),
            detalhes={
                "protocolo": row["protocolo"],
                "status": status,
                "campo": row["campo"],
                "cadastro_aplicado": status == "aprovada",
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM portal_solicitacoes_cadastrais WHERE id=?",
            (int(request_id),),
        ).fetchone()
    return _serialize(updated)


def get_employee_contact_data(funcionario_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM funcionario_dados_cadastrais WHERE funcionario_id=?",
            (int(funcionario_id),),
        ).fetchone()
    if not row:
        return {
            "telefone": "",
            "email": "",
            "endereco": "",
            "contato_emergencia": "",
        }
    item = dict(row)
    for field in ("telefone", "email", "endereco", "contato_emergencia"):
        item[field] = decrypt_text(item.get(field))
    return item


def verify_protocol(protocol: str) -> dict[str, Any] | None:
    """Retorna somente dados mínimos, adequados a um comprovante compartilhável."""
    normalized = str(protocol or "").strip().upper()
    if not normalized.startswith("FP-") or len(normalized) > 40:
        return None
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT protocolo, campo, status, criado_em, atualizado_em
            FROM portal_solicitacoes_cadastrais WHERE protocolo=?
            """,
            (normalized,),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["tipo"] = "solicitacao_cadastral"
    item["campo_label"] = ALLOWED_FIELDS.get(item.pop("campo"), "Cadastro")
    return item


def verify_receipt(token: str) -> dict[str, Any] | None:
    """Valida token opaco e devolve apenas metadados não pessoais."""
    normalized = str(token or "").strip()
    if not 16 <= len(normalized) <= 80:
        return None
    with get_conn() as conn:
        receipt = conn.execute(
            "SELECT * FROM portal_comprovantes WHERE token=?",
            (normalized,),
        ).fetchone()
        if not receipt:
            return None
        item = dict(receipt)
        status = "registrado"
        if item["tipo"] == "cadastro":
            row = conn.execute(
                "SELECT status FROM portal_solicitacoes_cadastrais WHERE id=?",
                (int(item["referencia_id"]),),
            ).fetchone()
            status = str(row["status"]) if row else "indisponivel"
        elif item["tipo"] == "justificativa":
            row = conn.execute(
                "SELECT status FROM justificativas_ponto WHERE id=?",
                (int(item["referencia_id"]),),
            ).fetchone()
            status = str(row["status"]) if row else "indisponivel"
        elif item["tipo"] == "contestacao":
            row = conn.execute(
                "SELECT status FROM contestacoes_espelho WHERE id=?",
                (int(item["referencia_id"]),),
            ).fetchone()
            status = str(row["status"]) if row else "indisponivel"
    return {
        "protocolo": item["protocolo"],
        "tipo": item["tipo"],
        "status": status,
        "criado_em": item["criado_em"],
        "valido": True,
    }


def build_portal_hub(funcionario_id: int) -> dict[str, Any]:
    """Agrega solicitações e documentos sem criar uma nova navegação."""
    fid = int(funcionario_id)
    with get_conn() as conn:
        profile_rows = conn.execute(
            """
            SELECT s.*, c.token AS comprovante_token
            FROM portal_solicitacoes_cadastrais s
            LEFT JOIN portal_comprovantes c
              ON c.tipo='cadastro' AND c.referencia_id=s.id
            WHERE s.funcionario_id=? ORDER BY s.criado_em DESC LIMIT 100
            """,
            (fid,),
        ).fetchall()
        just_rows = conn.execute(
            """
            SELECT j.*, c.token AS comprovante_token, c.protocolo
            FROM justificativas_ponto j
            LEFT JOIN portal_comprovantes c
              ON c.tipo='justificativa' AND c.referencia_id=j.id
            WHERE j.funcionario_id=? ORDER BY j.criado_em DESC LIMIT 100
            """,
            (fid,),
        ).fetchall()
        contest_rows = conn.execute(
            """
            SELECT c.*, p.token AS comprovante_token, p.protocolo
            FROM contestacoes_espelho c
            LEFT JOIN portal_comprovantes p
              ON p.tipo='contestacao' AND p.referencia_id=c.id
            WHERE c.funcionario_id=? ORDER BY c.criado_em DESC LIMIT 100
            """,
            (fid,),
        ).fetchall()
        signed_rows = conn.execute(
            """
            SELECT mes, ano, assinado_em, termo_versao
            FROM assinaturas_espelho_ponto
            WHERE funcionario_id=? ORDER BY ano DESC, mes DESC LIMIT 36
            """,
            (fid,),
        ).fetchall()

    timeline: list[dict[str, Any]] = []
    for row in profile_rows:
        item = _serialize(row)
        timeline.append(
            {
                "tipo": "cadastro",
                "titulo": f"Alteração de {item['campo_label']}",
                "protocolo": item["protocolo"],
                "status": item["status"],
                "aberto_em": item["criado_em"],
                "aberto_em_local": _local_label(item["criado_em"]),
                "atualizado_em": item["atualizado_em"],
                "responsavel": item["responsavel"],
                "decisao": item["decisao"],
                "comprovante_token": item.get("comprovante_token") or "",
            }
        )
    for row in just_rows:
        item = dict(row)
        timeline.append(
            {
                "tipo": "justificativa",
                "titulo": f"Justificativa de {item['data']}",
                "protocolo": item.get("protocolo") or f"JP-{int(item['id']):06d}",
                "status": item["status"],
                "aberto_em": item["criado_em"],
                "aberto_em_local": _local_label(item["criado_em"]),
                "atualizado_em": item["atualizado_em"],
                "responsavel": "RH" if item["status"] != "pendente" else "Fila do RH",
                "decisao": "",
                "comprovante_token": item.get("comprovante_token") or "",
            }
        )
    for row in contest_rows:
        item = dict(row)
        timeline.append(
            {
                "tipo": "contestacao",
                "titulo": f"Contestação {int(item['mes']):02d}/{item['ano']}",
                "protocolo": item.get("protocolo") or f"CE-{int(item['id']):06d}",
                "status": item["status"],
                "aberto_em": item["criado_em"],
                "aberto_em_local": _local_label(item["criado_em"]),
                "atualizado_em": item["atualizado_em"],
                "responsavel": item["tratado_por"] or "Fila do RH",
                "decisao": item["parecer_rh"] or "",
                "comprovante_token": item.get("comprovante_token") or "",
            }
        )
    timeline.sort(key=lambda item: str(item.get("aberto_em") or ""), reverse=True)

    documents: list[dict[str, object]] = [
        {
            "tipo": "espelho",
            "titulo": f"Espelho assinado {int(row['mes']):02d}/{row['ano']}",
            "status": "assinado",
            "data": row["assinado_em"],
            "url": f"/relatorio/imprimir/{fid}/{int(row['mes'])}/{int(row['ano'])}",
        }
        for row in signed_rows
    ]
    documents.extend(
        {
            "tipo": "atestado",
            "titulo": f"{str(row['tipo']).replace('_', ' ').title()} · {row['data']}",
            "status": row["status"],
            "data": row["criado_em"],
            "url": f"/api/v1/portal/documentos/justificativas/{int(row['id'])}",
        }
        for row in just_rows
        if str(row["anexo_path"] or "").strip()
    )
    return {
        "solicitacoes": timeline,
        "documentos": documents,
        "solicitacoes_abertas": sum(
            1
            for item in timeline
            if item["status"] in {"pendente", "aberta", "em_analise"}
        ),
    }
