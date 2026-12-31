import base64
import contextlib
import hashlib
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from nucleo import paths
from nucleo.access_scope import can_access_employee, employee_scope_clause
from nucleo.database import (
    get_conn,
    get_current_func_id,
    get_current_role,
    get_current_user,
)
from nucleo.field_crypto import (
    decrypt_funcionario,
    decrypt_json,
    encrypt_decimal,
    encrypt_funcionario_payload,
    encrypt_json,
)
from nucleo.money import MoneyInput
from nucleo.utils import row_has_key

BASE_DIR = Path(__file__).resolve().parent.parent
FUNCIONARIO_FOTO_DIR = paths.data_path("funcionarios_fotos")
_FOTO_DATA_URL_RE = re.compile(
    r"^data:(image/(png|jpeg));base64,(.+)$", re.IGNORECASE | re.DOTALL
)


def _status_to_ativo(status: Any):
    return 1 if str(status or "Ativo").strip().lower() == "ativo" else 0


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _sha256_bytes(data: Any):
    return hashlib.sha256(data).hexdigest()


def _decode_foto_data_url(value: Any):
    match = _FOTO_DATA_URL_RE.match(str(value or "").strip())
    if not match:
        raise ValueError("Foto invalida. Use PNG ou JPG.")
    mime = match.group(1).lower()
    ext = "jpg" if mime == "image/jpeg" else "png"
    try:
        data = base64.b64decode(match.group(3), validate=True)
    except Exception as exc:
        raise ValueError("Foto invalida. Nao foi possivel ler a imagem.") from exc
    if not data or len(data) > 2_500_000:
        raise ValueError("Foto vazia ou muito grande. Limite: 2,5 MB.")
    return ext, mime, data


def _safe_foto_path(rel_path: Any):
    return paths.resolve_stored_path(
        rel_path,
        root=FUNCIONARIO_FOTO_DIR,
        legacy_root=BASE_DIR,
    )


def _delete_foto_file(rel_path: Any):
    path = _safe_foto_path(rel_path)
    if path and path.exists():
        with contextlib.suppress(OSError):
            path.unlink()


def _cifrar_valor(campo: str, valor: MoneyInput, maximo: float) -> str:
    """Cifra salario ou valor da hora; a faixa que o gatilho conferia passa a ser conferida aqui."""
    from nucleo.money import as_decimal

    exato = as_decimal(valor)
    if exato < 0 or exato > maximo:
        raise sqlite3.IntegrityError(f"funcionarios.{campo}: valor fora da faixa permitida")
    return encrypt_decimal(exato)


def _decorate_funcionario(data: Any):
    if not data:
        return data
    fid = data.get("id")
    tem_foto = bool(data.get("foto_path"))
    data["foto_url"] = f"/api/funcionarios/{fid}/foto" if fid and tem_foto else ""
    data["foto_cadastrada"] = 1 if tem_foto else 0
    data.pop("foto_path", None)
    data.pop("foto_hash", None)
    from nucleo.money import legacy_real

    if "valor_hora_centavos" in data and (
        int(data.get("valor_hora_centavos") or 0) != 0
        or float(data.get("valor_hora") or 0) == 0
    ):
        data["valor_hora"] = legacy_real(data["valor_hora_centavos"])
    if "salario_mensal_centavos" in data and (
        int(data.get("salario_mensal_centavos") or 0) != 0
        or float(data.get("salario_mensal") or 0) == 0
    ):
        data["salario_mensal"] = legacy_real(data["salario_mensal_centavos"])
    return data


def get_funcionarios(apenas_ativos: Any=False, force_all: Any=False, *, system_access: Any=False):
    with get_conn() as conn:
        q = "SELECT * FROM funcionarios WHERE 1=1"
        params: list[object] = []
        if apenas_ativos:
            # Ativo por status textual e flag numerica (cadastros legados)
            q += """
                AND COALESCE(status, 'Ativo') = 'Ativo'
                AND COALESCE(ativo, 1) = 1
            """
        if get_current_role() != "admin" and not system_access:
            clause, scoped_params = employee_scope_clause(
                conn,
                "id",
                force_all=force_all,
            )
            q += clause
            params.extend(scoped_params)
        q += " ORDER BY id"
        rows = [
            _decorate_funcionario(decrypt_funcionario(row))
            for row in conn.execute(q, params).fetchall()
        ]
        return sorted(rows, key=lambda item: item.get("nome", "").lower())


def get_funcionario(fid: Any, force_all: Any=False, *, system_access: Any=False):
    with get_conn() as conn:
        if get_current_role() != "admin" and not system_access:
            if not force_all and get_current_func_id() != fid:
                return None
            if force_all and not can_access_employee(conn, int(fid)):
                return None
        row = conn.execute("SELECT * FROM funcionarios WHERE id=?", (fid,)).fetchone()
        return _decorate_funcionario(decrypt_funcionario(row))


def _normalize_relogio_id(value: Any):
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _bool_int(value: Any):
    return 1 if value in (True, 1, "1", "true", "True", "on", "yes", "sim") else 0


def add_funcionario(
    nome: str,
    cpf: str,
    cnpj_terc: str,
    pix: str,
    cargo: str,
    valor_hora: MoneyInput,
    data_admissao: str,
    status: str,
    tipo_pagamento: str = "hora",
    salario_mensal: MoneyInput = 0,
    carga_horaria: int | float = 8.0,
    carga_horaria_mensal: int | float = 220.0,
    departamento: str = "Administrativo",
    relogio_id: int | str | None = None,
    assinatura_digital_ativa: bool | int | str = 0,
    banco_horas_ativo: bool | int | str = 0,
    *,
    actor: str | None = None,
) -> int:
    from modelos.auditoria_model import log_acao

    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        sensitive = encrypt_funcionario_payload(nome, cpf, cnpj_terc, pix)
        cur = conn.execute(
            """
            INSERT INTO funcionarios (
                nome, nome_hash, cpf, cpf_hash, cnpj_terceirizado,
                cnpj_terceirizado_hash, pix, pix_hash, cargo, valor_hora,
                valor_hora_centavos,
                data_admissao, status, tipo_pagamento, salario_mensal,
                salario_mensal_centavos,
                carga_horaria, carga_horaria_mensal, departamento, relogio_id,
                assinatura_digital_ativa, banco_horas_ativo, ativo
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                sensitive["nome"],
                sensitive["nome_hash"],
                sensitive["cpf"],
                sensitive["cpf_hash"],
                sensitive["cnpj_terceirizado"],
                sensitive["cnpj_terceirizado_hash"],
                sensitive["pix"],
                sensitive["pix_hash"],
                cargo,
                _cifrar_valor("valor_hora", valor_hora, 1e9),
                0,
                data_admissao,
                status,
                tipo_pagamento,
                _cifrar_valor("salario_mensal", salario_mensal, 1e12),
                0,
                carga_horaria,
                carga_horaria_mensal,
                departamento or "Administrativo",
                _normalize_relogio_id(relogio_id),
                _bool_int(assinatura_digital_ativa),
                _bool_int(banco_horas_ativo),
                _status_to_ativo(status),
            ),
        )
        fid = cur.lastrowid
        if _normalize_relogio_id(relogio_id) is None:
            conn.execute("UPDATE funcionarios SET relogio_id=? WHERE id=?", (fid, fid))
        log_acao(
            actor or get_current_user() or "system",
            "INSERT",
            "funcionarios",
            registro_id=int(fid),
            detalhes={"funcionario_id": int(fid), "departamento": departamento},
            conn=conn,
            raise_on_error=True,
        )
        from nucleo.domain_outbox import record_analytics_invalidation

        record_analytics_invalidation(conn, "funcionario", fid)
        conn.commit()
        return fid


def update_funcionario(
    fid: Any,
    nome: Any,
    cpf: Any,
    cnpj_terc: Any,
    pix: Any,
    cargo: Any,
    valor_hora: Any,
    data_admissao: Any,
    status: Any,
    tipo_pagamento: Any="hora",
    salario_mensal: Any=0,
    carga_horaria: Any=8.0,
    carga_horaria_mensal: Any=220.0,
    departamento: Any="Administrativo",
    relogio_id: Any=None,
    assinatura_digital_ativa: Any=0,
    banco_horas_ativo: Any=0,
    *,
    actor: Any=None,
):
    from modelos.auditoria_model import log_acao

    became_inactive = False
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        previous = conn.execute(
            "SELECT status, ativo FROM funcionarios WHERE id=?", (int(fid),)
        ).fetchone()
        was_active = bool(
            previous
            and int(previous["ativo"] if previous["ativo"] is not None else 1) == 1
            and str(previous["status"] or "Ativo").strip().lower() == "ativo"
        )
        became_inactive = was_active and _status_to_ativo(status) == 0
        sensitive = encrypt_funcionario_payload(nome, cpf, cnpj_terc, pix)
        conn.execute(
            """
            UPDATE funcionarios
            SET nome=?,
                nome_hash=?,
                cpf=?,
                cpf_hash=?,
                cnpj_terceirizado=?,
                cnpj_terceirizado_hash=?,
                pix=?,
                pix_hash=?,
                cargo=?,
                valor_hora=?,
                valor_hora_centavos=?,
                data_admissao=?,
                status=?,
                tipo_pagamento=?,
                salario_mensal=?,
                salario_mensal_centavos=?,
                carga_horaria=?,
                carga_horaria_mensal=?,
                departamento=?,
                relogio_id=?,
                assinatura_digital_ativa=?,
                banco_horas_ativo=?,
                ativo=?
            WHERE id=?
            """,
            (
                sensitive["nome"],
                sensitive["nome_hash"],
                sensitive["cpf"],
                sensitive["cpf_hash"],
                sensitive["cnpj_terceirizado"],
                sensitive["cnpj_terceirizado_hash"],
                sensitive["pix"],
                sensitive["pix_hash"],
                cargo,
                _cifrar_valor("valor_hora", valor_hora, 1e9),
                0,
                data_admissao,
                status,
                tipo_pagamento,
                _cifrar_valor("salario_mensal", salario_mensal, 1e12),
                0,
                carga_horaria,
                carga_horaria_mensal,
                departamento or "Administrativo",
                _normalize_relogio_id(relogio_id) or fid,
                _bool_int(assinatura_digital_ativa),
                _bool_int(banco_horas_ativo),
                _status_to_ativo(status),
                fid,
            ),
        )
        log_acao(
            actor or get_current_user() or "system",
            "UPDATE",
            "funcionarios",
            registro_id=int(fid),
            detalhes={"funcionario_id": int(fid), "departamento": departamento},
            conn=conn,
            raise_on_error=True,
        )
        from nucleo.domain_outbox import record_analytics_invalidation

        record_analytics_invalidation(conn, "funcionario", fid)
        cleanup_id = None
        if became_inactive:
            from servicos.facial_cleanup_service import queue_facial_cleanup

            cleanup_id = queue_facial_cleanup(
                conn,
                int(fid),
                reason="funcionario_inativado",
            )
        conn.commit()

    if became_inactive:
        if cleanup_id is None:
            raise RuntimeError("A inativação não gerou a limpeza facial esperada.")
        _concluir_limpeza_facial(cleanup_id, int(fid), actor)


def salvar_foto_funcionario(fid: Any, foto_data_url: Any) -> dict[str, Any]:
    fid = int(fid)
    ext, mime, data = _decode_foto_data_url(foto_data_url)
    digest = _sha256_bytes(data)
    FUNCIONARIO_FOTO_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"funcionario_{fid}_{digest[:12]}.{ext}.enc"
    filepath = FUNCIONARIO_FOTO_DIR / filename
    encrypted_payload = encrypt_json(
        {
            "mime": mime,
            "ext": ext,
            "data_b64": base64.b64encode(data).decode("ascii"),
            "hash": digest,
        }
    )
    if not isinstance(encrypted_payload, str):
        raise RuntimeError("Nao foi possivel cifrar a foto do funcionario.")
    filepath.write_text(encrypted_payload, encoding="utf-8")
    rel_path = filepath.resolve().relative_to(FUNCIONARIO_FOTO_DIR.resolve()).as_posix()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT foto_path FROM funcionarios WHERE id=?", (fid,)
        ).fetchone()
        if not row:
            _delete_foto_file(rel_path)
            raise ValueError("Funcionario nao encontrado.")
        old_path = row["foto_path"] if row_has_key(row, "foto_path") else ""
        conn.execute(
            """
            UPDATE funcionarios
            SET foto_path=?, foto_hash=?, foto_atualizada_em=?
            WHERE id=?
            """,
            (rel_path, digest, _now_iso(), fid),
        )
    if old_path and old_path != rel_path:
        _delete_foto_file(old_path)
    return {
        "funcionario_id": fid,
        "foto_url": f"/api/funcionarios/{fid}/foto",
        "foto_hash": digest,
    }


def ler_foto_funcionario(fid: Any) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT foto_path FROM funcionarios WHERE id=?", (int(fid),)
        ).fetchone()
    if not row or not row["foto_path"]:
        return None
    path = _safe_foto_path(row["foto_path"])
    if not path or not path.exists():
        return None
    payload = cast(
        dict[str, Any],
        decrypt_json(path.read_text(encoding="utf-8"), default={}),
    )
    try:
        data = base64.b64decode(payload.get("data_b64") or "", validate=True)
    except Exception:
        return None
    return {
        "data": data,
        "mimetype": payload.get("mime") or "image/jpeg",
        "download_name": path.stem,
        "hash": payload.get("hash") or "",
    }


def obter_foto_funcionario_meta(fid: Any):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT foto_path, foto_hash, foto_atualizada_em FROM funcionarios WHERE id=?",
            (int(fid),),
        ).fetchone()
    if not row or not row["foto_path"]:
        return {"tem_foto": False, "foto_hash": "", "foto_atualizada_em": ""}
    return {
        "tem_foto": True,
        "foto_hash": row["foto_hash"] or "",
        "foto_atualizada_em": row["foto_atualizada_em"] or "",
    }


def excluir_foto_funcionario(fid: Any):
    fid = int(fid)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT foto_path FROM funcionarios WHERE id=?", (fid,)
        ).fetchone()
        if not row:
            return False
        old_path = row["foto_path"] if row["foto_path"] else ""
        conn.execute(
            """
            UPDATE funcionarios
            SET foto_path='', foto_hash='', foto_atualizada_em=?
            WHERE id=?
            """,
            (_now_iso(), fid),
        )
    _delete_foto_file(old_path)
    return True


def _concluir_limpeza_facial(cleanup_id: int, fid: int, actor: Any) -> None:
    """Elimina a identidade do ponto facial; uma reativacao exigira novo cadastro."""
    from servicos.facial_cleanup_service import process_facial_cleanup
    from servicos.jobs_service import jobs_service

    try:
        # Bloqueia o acesso mobile e elimina a identidade no mesmo fluxo
        # percebido pelo operador. O outbox continua sendo a fonte de
        # recuperação caso o banco facial esteja temporariamente fora.
        process_facial_cleanup(int(cleanup_id))
    except Exception:
        jobs_service.enqueue(
            "facial.cleanup",
            payload={"cleanup_id": int(cleanup_id), "funcionario_id": fid},
            created_by=actor or get_current_user() or "system",
            priority=10,
            idempotency_key=f"facial-cleanup:{int(cleanup_id)}",
        )
        raise


def delete_funcionario(fid: Any, *, actor: Any=None):
    from modelos.auditoria_model import log_acao

    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT foto_path, departamento FROM funcionarios WHERE id=?", (fid,)
        ).fetchone()
        foto_path = row["foto_path"] if row and row["foto_path"] else ""
        from servicos.facial_cleanup_service import queue_facial_cleanup
        from servicos.privacidade_service import exigir_exclusao_permitida

        exigir_exclusao_permitida(conn, int(fid))
        cleanup_id = queue_facial_cleanup(
            conn, int(fid), reason="funcionario_inativado"
        )
        conn.execute("DELETE FROM fato_horas_extras WHERE funcionario_id=?", (fid,))
        conn.execute("DELETE FROM fato_vales WHERE funcionario_id=?", (fid,))
        conn.execute("DELETE FROM fato_ponto_dia WHERE funcionario_id=?", (fid,))
        conn.execute(
            "DELETE FROM resumo_mensal_funcionario WHERE funcionario_id=?", (fid,)
        )
        conn.execute("DELETE FROM alertas_analytics WHERE funcionario_id=?", (fid,))
        if row:
            log_acao(
                actor or get_current_user() or "system",
                "DELETE",
                "funcionarios",
                registro_id=int(fid),
                detalhes={
                    "funcionario_id": int(fid),
                    "departamento": row["departamento"],
                },
                conn=conn,
                raise_on_error=True,
            )
        from nucleo.domain_outbox import record_analytics_invalidation

        record_analytics_invalidation(conn, "funcionario", fid)
        conn.execute("DELETE FROM funcionarios WHERE id=?", (fid,))
        conn.commit()
    _delete_foto_file(foto_path)
    # A exclusao ja foi gravada: se a limpeza falhar agora, a fila repete.
    with contextlib.suppress(Exception):
        _concluir_limpeza_facial(cleanup_id, int(fid), actor)
