"""Reconhecimento facial e fotos biométricas."""

import base64
import re
import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from nucleo import paths
from nucleo.database import get_conn, get_current_db_path, get_current_user
from nucleo.field_crypto import ordem_nome
from servicos.privacidade_service import AVISO_VERSAO
from servicos.reconhecimento_facial_service import MotorFacialIndisponivel, validate_face_image_bytes
from servicos.tablet.acesso import (
    _buscar_dispositivo_autorizado,
    _candidatos_reconhecimento,
    _funcionario_terminal,
    funcionario_autorizado_piloto,
)
from servicos.tablet.comum import (
    _emitir_token_reconhecimento,
    _hydrate_funcionario_identity,
    _log_auditoria,
    _prova_vida_desativada,
    _sha256,
)
from servicos.tablet.tipos import (
    BASE_DIR,
    BIOMETRIA_DIR,
    FotoData,
    Record,
    _now_iso,
    _required_row_dict,
    comparar_rosto,
    decrypt_json,
    encrypt_json,
    get_tablet_conn,
    init_tablet_piloto_db,
    ler_foto_funcionario,
    log_acao,
    obter_foto_funcionario_meta,
    salvar_foto_funcionario,
    tablet_db_path,
    validar_foto_cadastro,
)


def reconhecer_rosto_piloto(payload: Mapping[str, object] | None) -> Record:
    init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    funcionario_id_informado = payload.get("funcionario_id_sistema")
    uuid_batida = str(payload.get("uuid_batida") or "").strip()
    data_hora_local = str(payload.get("data_hora_local") or "").strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")

    try:
        _ext, _mime, foto_data = _decode_data_url_image(
            payload.get("foto_data_url") or payload.get("foto_frontal_data_url") or ""
        )
    except ValueError:
        comparacao: Record = {
            "aprovado": False,
            "confianca": 0.0,
            "motivo": "foto_invalida",
            "funcionario_id_sistema": None,
        }
    else:
        candidatos = _candidatos_reconhecimento()
        if funcionario_id_informado not in (None, ""):
            funcionario_id_informado = int(str(funcionario_id_informado))
            candidatos = [
                item
                for item in candidatos
                if int(str(item.get("funcionario_id_sistema") or 0))
                == funcionario_id_informado
            ]
        referencias: list[Record] = []
        for candidato in candidatos:
            candidato_id = int(str(candidato["funcionario_id_sistema"]))
            embedding_payload = {}
            if (
                candidato.get("tem_biometria")
                and candidato.get("versao_modelo") == "sface-2021dec-v1"
            ):
                embedding_payload = decrypt_json(
                    candidato.get("embedding_criptografado") or "",
                    default={},
                )
            embedding = embedding_payload.get("valores")
            if isinstance(embedding, list) and embedding:
                embedding_values = [
                    float(str(value)) for value in cast(list[object], embedding)
                ]
                referencias.append(
                    {
                        "funcionario_id_sistema": candidato_id,
                        "embedding": embedding_values,
                    }
                )
                continue
            foto = None
            if candidato.get("tem_biometria"):
                foto = ler_foto_biometria(candidato_id)
            if not foto and candidato.get("tem_foto_oficial"):
                foto = ler_foto_funcionario(candidato_id)
            foto_bytes = foto.get("data") if foto else None
            if isinstance(foto_bytes, bytes):
                referencias.append(
                    {
                        "funcionario_id_sistema": candidato_id,
                        "foto_data": foto_bytes,
                    }
                )
        comparacao = comparar_rosto(foto_data, referencias)

    aprovado = bool(comparacao.get("aprovado"))
    funcionario_id = (
        int(str(comparacao["funcionario_id_sistema"]))
        if aprovado and comparacao.get("funcionario_id_sistema")
        else None
    )
    funcionario = _funcionario_terminal(funcionario_id) if funcionario_id else None
    if aprovado and not funcionario:
        aprovado = False
        funcionario_id = None
        comparacao = {
            **comparacao,
            "aprovado": False,
            "motivo": "funcionario_nao_autorizado",
            "confianca": 0.0,
        }

    reconhecimento_token = (
        _emitir_token_reconhecimento(
            identificador,
            funcionario_id,
            uuid_batida=uuid_batida,
            data_hora_local=data_hora_local,
        )
        if aprovado
        else ""
    )

    resultado = {
        "aprovado": aprovado,
        "status": "aprovado" if aprovado else "nao_reconhecido",
        "confianca": float(str(comparacao.get("confianca") or 0.0)),
        "motivo": comparacao.get("motivo") or "nao_reconhecido",
        "funcionario_id_sistema": funcionario_id,
        "funcionario": funcionario if aprovado else None,
        "reconhecimento_token": reconhecimento_token,
        "uuid_batida": uuid_batida,
        "data_hora_local": data_hora_local,
        "servidor_hora": _now_iso(),
    }
    with get_tablet_conn() as conn:
        _log_auditoria(
            conn,
            "reconhecimento",
            funcionario_id or "auto",
            "validar_online",
            {
                "identificador_unico": identificador,
                "status": resultado["status"],
                "confianca": resultado["confianca"],
                "motivo": resultado["motivo"],
            },
        )
    return resultado


def _decode_data_url_image(data_url: object):
    raw = str(data_url or "").strip()
    match = re.match(r"^data:image/(jpeg|jpg|png);base64,(.+)$", raw, re.IGNORECASE)
    if not match:
        raise ValueError("Imagem de cadastro invalida.")
    ext = "jpg" if match.group(1).lower() in {"jpeg", "jpg"} else "png"
    mime = "image/jpeg" if ext == "jpg" else "image/png"
    encoded = match.group(2)
    max_encoded_chars = ((2_500_000 + 2) // 3) * 4
    if len(encoded) > max_encoded_chars:
        raise ValueError("Imagem de cadastro vazia ou muito grande.")
    try:
        data = base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise ValueError("Imagem de cadastro invalida.") from exc
    if not data or len(data) > 2_500_000:
        raise ValueError("Imagem de cadastro vazia ou muito grande.")
    try:
        validate_face_image_bytes(data)
    except ValueError as exc:
        raise ValueError("Imagem de cadastro invalida ou muito grande.") from exc
    return ext, mime, data


def cadastrar_biometria_facial(
    funcionario_id: int | str | None,
    foto_data_url: object,
    foto_movimento_data_url: object=None,
    prova_vida_acao: object=None,
    origem: object="admin",
) -> Record:
    init_tablet_piloto_db()
    funcionario_id = int(str(funcionario_id))
    if not funcionario_autorizado_piloto(funcionario_id):
        raise ValueError("Funcionario nao autorizado no piloto.")

    ext, mime, data = _decode_data_url_image(foto_data_url)
    # Mantem os parametros legados da API para compatibilidade, mas o cadastro
    # facial do quiosque utiliza somente a foto frontal.
    _ = foto_movimento_data_url, prova_vida_acao
    prova_vida = _prova_vida_desativada()
    try:
        embedding_sface = validar_foto_cadastro(data)
    except MotorFacialIndisponivel as exc:
        raise ValueError(str(exc)) from exc
    foto_oficial = salvar_foto_funcionario(funcionario_id, str(foto_data_url))
    BIOMETRIA_DIR.mkdir(parents=True, exist_ok=True)
    digest = _sha256(data.hex())
    filename = f"funcionario_{funcionario_id}_{digest[:12]}.{ext}.enc"
    filepath = BIOMETRIA_DIR / filename
    foto_criptografada = encrypt_json(
        {
            "mime": mime,
            "ext": ext,
            "data_b64": base64.b64encode(data).decode("ascii"),
        }
    )
    if not isinstance(foto_criptografada, str):
        raise RuntimeError("Nao foi possivel cifrar a foto biometrica.")
    filepath.write_text(foto_criptografada, encoding="utf-8")
    rel_path = filepath.resolve().relative_to(BIOMETRIA_DIR.resolve()).as_posix()
    embedding_criptografado = encrypt_json(
        {
            "modelo": "sface-2021dec-v1",
            "valores": embedding_sface,
        }
    )

    with get_tablet_conn() as conn:
        conn.execute(
            """
            INSERT INTO tablet_biometrias (
                funcionario_id_sistema, versao_modelo, foto_cadastro_path,
                foto_cadastro_hash, embedding_criptografado,
                prova_vida_status, prova_vida_motivo, prova_vida_acao,
                prova_vida_confianca, prova_vida_movimento, status,
                origem_cadastro, atualizado_em, excluido_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ativo', ?, ?, '')
            ON CONFLICT(funcionario_id_sistema) DO UPDATE SET
                versao_modelo=excluded.versao_modelo,
                foto_cadastro_path=excluded.foto_cadastro_path,
                foto_cadastro_hash=excluded.foto_cadastro_hash,
                embedding_criptografado=excluded.embedding_criptografado,
                prova_vida_status=excluded.prova_vida_status,
                prova_vida_motivo=excluded.prova_vida_motivo,
                prova_vida_acao=excluded.prova_vida_acao,
                prova_vida_confianca=excluded.prova_vida_confianca,
                prova_vida_movimento=excluded.prova_vida_movimento,
                status='ativo',
                origem_cadastro=excluded.origem_cadastro,
                atualizado_em=excluded.atualizado_em,
                excluido_em=''
            """,
            (
                funcionario_id,
                "sface-2021dec-v1",
                rel_path,
                digest,
                embedding_criptografado,
                prova_vida["status"],
                prova_vida["motivo"],
                prova_vida["acao"],
                prova_vida["confianca"],
                prova_vida["movimento"],
                origem or "admin",
                _now_iso(),
            ),
        )
        row = conn.execute(
            """
            SELECT id, funcionario_id_sistema, versao_modelo, foto_cadastro_hash,
                   prova_vida_status, prova_vida_motivo, prova_vida_acao,
                   prova_vida_confianca, prova_vida_movimento,
                   status, origem_cadastro, criado_em, atualizado_em
            FROM tablet_biometrias
            WHERE funcionario_id_sistema=?
            """,
            (funcionario_id,),
        ).fetchone()
        _log_auditoria(
            conn,
            "biometria",
            funcionario_id,
            "cadastrar_ou_atualizar",
            {
                "foto_hash": digest,
                "versao_modelo": "sface-2021dec-v1",
                "foto_oficial_url": foto_oficial["foto_url"],
                "aviso_privacidade_versao": AVISO_VERSAO,
                "prova_vida_status": prova_vida["status"],
                "prova_vida_motivo": prova_vida["motivo"],
                "prova_vida_acao": prova_vida["acao"],
            },
            origem=origem or "admin",
        )
    item = _required_row_dict(row)
    item["foto_url"] = f"/api/tablet-piloto/funcionarios/{funcionario_id}/foto"
    return item


def sincronizar_biometria_com_foto_funcionario(
    funcionario_id: int | str | None,
    foto_data_url: object | None = None,
) -> bool:
    """Cria/atualiza a referencia SFace a partir da unica foto de cadastro.

    E um no-op para funcionarios sem autorizacao ativa. Quando chamado apos
    uma autorizacao, usa a foto oficial ja armazenada se nao recebeu o conteudo
    original do formulario.
    """
    fid = int(str(funcionario_id))
    if not funcionario_autorizado_piloto(fid):
        return False

    data_url = str(foto_data_url or "").strip()
    if not data_url:
        foto = ler_foto_funcionario(fid)
        if not foto or not isinstance(foto.get("data"), bytes):
            return False
        mime = str(foto.get("mimetype") or "image/jpeg").lower()
        if mime not in {"image/jpeg", "image/png"}:
            raise ValueError("Formato da foto facial nao suportado.")
        encoded_photo = base64.b64encode(cast(bytes, foto["data"])).decode("ascii")
        data_url = f"data:{mime};base64,{encoded_photo}"

    cadastrar_biometria_facial(fid, data_url, origem="foto_cadastro_funcionario")
    return True


def listar_biometrias() -> list[Record]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT b.id, b.funcionario_id_sistema, f.nome, f.cargo,
                   b.versao_modelo, b.status, b.origem_cadastro,
                   b.prova_vida_status, b.prova_vida_motivo, b.prova_vida_acao,
                   b.prova_vida_confianca, b.prova_vida_movimento,
                   b.criado_em, b.atualizado_em
            FROM tablet_biometrias b
            JOIN tablet_funcionarios f
              ON f.funcionario_id_sistema = b.funcionario_id_sistema
            ORDER BY b.id
            """).fetchall()
    items: list[Record] = []
    for row in rows:
        item = _hydrate_funcionario_identity(_required_row_dict(row))
        if str(item.get("status") or "").lower() != "ativo":
            item["foto_url"] = ""
            items.append(item)
            continue
        item["foto_url"] = (
            f"/api/tablet-piloto/biometrias/{item['funcionario_id_sistema']}/foto"
        )
        items.append(item)
    items.sort(key=lambda item: ordem_nome(item.get("nome")))
    return items


def migrar_fotos_biometricas_para_cadastro_principal() -> dict[str, int]:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        rows = conn.execute("""
            SELECT funcionario_id_sistema
            FROM tablet_biometrias
            WHERE status='ativo'
            ORDER BY funcionario_id_sistema
            """).fetchall()
    result = {"migradas": 0, "ja_existentes": 0, "sem_arquivo": 0}
    for row in rows:
        funcionario_id = int(str(row["funcionario_id_sistema"]))
        if obter_foto_funcionario_meta(funcionario_id).get("tem_foto"):
            result["ja_existentes"] += 1
            continue
        foto = ler_foto_biometria(funcionario_id)
        if foto is None:
            result["sem_arquivo"] += 1
            continue
        foto_bytes = foto.get("data")
        if not isinstance(foto_bytes, bytes):
            result["sem_arquivo"] += 1
            continue
        data_url = (
            f"data:{foto.get('mimetype') or 'image/jpeg'};base64,"
            + base64.b64encode(foto_bytes).decode("ascii")
        )
        salvar_foto_funcionario(funcionario_id, data_url)
        result["migradas"] += 1
    return result


def caminho_foto_biometria(funcionario_id: int | str | None) -> Path | None:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT foto_cadastro_path
            FROM tablet_biometrias
            WHERE funcionario_id_sistema=? AND status='ativo'
            """,
            (int(str(funcionario_id)),),
        ).fetchone()
    if not row or not row["foto_cadastro_path"]:
        return None
    path = paths.resolve_stored_path(
        row["foto_cadastro_path"],
        root=BIOMETRIA_DIR,
        legacy_root=BASE_DIR,
    )
    if path is None:
        return None
    return path if path.exists() else None


def ler_foto_biometria(
    funcionario_id: int | str | None,
) -> FotoData | None:
    path = caminho_foto_biometria(funcionario_id)
    if not path:
        return None
    if path.suffix.lower() == ".enc":
        payload = decrypt_json(path.read_text(encoding="utf-8"), default={})
        try:
            data = base64.b64decode(
                str(payload.get("data_b64") or ""),
                validate=True,
            )
        except Exception:
            return None
        return {
            "data": data,
            "mimetype": str(payload.get("mime") or "image/jpeg"),
            "download_name": path.stem,
        }
    raw = path.read_bytes()
    suffix = path.suffix.lower()
    mimetype = "image/png" if suffix == ".png" else "image/jpeg"
    return {"data": raw, "mimetype": mimetype, "download_name": path.name}


def obter_referencias_biometria_funcionario(funcionario_id: int | str | None) -> list[Record]:
    """
    Referencias faciais ativas de um unico funcionario (para ciencia digital).

    Prefere embedding SFace criptografado; se ausente, usa a foto de cadastro.
    """
    init_tablet_piloto_db()
    fid = int(str(funcionario_id))
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT embedding_criptografado, foto_cadastro_path, status
            FROM tablet_biometrias
            WHERE funcionario_id_sistema=? AND status='ativo'
            LIMIT 1
            """,
            (fid,),
        ).fetchone()
    if not row:
        return []

    referencias: list[Record] = []
    embedding_payload = decrypt_json(row["embedding_criptografado"] or "", default={})
    embedding = embedding_payload.get("valores")
    if isinstance(embedding, list) and embedding:
        embedding_values = [
            float(str(value)) for value in cast(list[object], embedding)
        ]
        referencias.append(
            {
                "funcionario_id_sistema": fid,
                "embedding": embedding_values,
            }
        )
    else:
        foto = ler_foto_biometria(fid)
        foto_bytes = foto.get("data") if foto else None
        if isinstance(foto_bytes, bytes):
            referencias.append(
                {
                    "funcionario_id_sistema": fid,
                    "foto_data": foto_bytes,
                }
            )
    return referencias


_TABLET_SCHEMA_PREFIXES = {"": "", "tablet_store": "tablet_store."}


def _table_prefix(tablet_schema: str) -> str:
    """Prefixo SQL a partir de uma lista fechada de schemas anexados.

    Nunca interpolar ``tablet_schema`` diretamente: se um dia o valor vier de
    fora, a lista fechada recusa qualquer schema não previsto.
    """
    try:
        return _TABLET_SCHEMA_PREFIXES[tablet_schema]
    except KeyError:
        raise ValueError(
            f"schema do tablet desconhecido: {tablet_schema!r}"
        ) from None


def excluir_biometria(funcionario_id: int | str | None):
    from modelos.auditoria_model import audit_key_configured

    if not audit_key_configured():
        raise RuntimeError("Exclusao bloqueada: configure FOLHA_PONTO_AUDIT_KEY.")
    init_tablet_piloto_db()
    fid = int(str(funcionario_id))
    photo_path = None
    quarantine_path = None
    try:
        main_path = Path(get_current_db_path()).resolve()
        biometric_db_path = tablet_db_path().resolve()
        separate_tablet_db = biometric_db_path != main_path
        with get_conn() as conn:
            tablet_schema = ""
            if separate_tablet_db:
                conn.execute(
                    "ATTACH DATABASE ? AS tablet_store", (str(biometric_db_path),)
                )
                tablet_schema = "tablet_store"
            table_prefix = _table_prefix(tablet_schema)
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                f"""
                SELECT id, foto_cadastro_path
                FROM {table_prefix}tablet_biometrias
                WHERE funcionario_id_sistema=?
                """,
                (fid,),
            ).fetchone()
            if not row:
                conn.rollback()
                return False

            raw_path = str(row["foto_cadastro_path"] or "").strip()
            if raw_path:
                photo_path = paths.resolve_stored_path(
                    raw_path,
                    root=BIOMETRIA_DIR,
                    legacy_root=BASE_DIR,
                )
                if photo_path is None:
                    conn.rollback()
                    raise RuntimeError(
                        "Caminho de biometria fora do diretorio permitido."
                    )
                if photo_path.exists():
                    quarantine_path = photo_path.with_name(
                        f".{photo_path.name}.delete-{secrets.token_hex(6)}"
                    )
                    photo_path.replace(quarantine_path)

            now = _now_iso()
            cur = conn.execute(
                f"""
                UPDATE {table_prefix}tablet_biometrias
                SET status='excluido',
                    embedding_criptografado='',
                    foto_cadastro_path='',
                    foto_cadastro_hash='',
                    prova_vida_status='eliminada',
                    prova_vida_motivo='',
                    prova_vida_acao='',
                    prova_vida_confianca=NULL,
                    prova_vida_movimento=NULL,
                    excluido_em=?, atualizado_em=?
                WHERE funcionario_id_sistema=?
                """,
                (now, now, fid),
            )
            if cur.rowcount:
                _log_auditoria(
                    conn,
                    "biometria",
                    fid,
                    "eliminar_dados_sensiveis",
                    detalhes={"arquivo_removido": bool(quarantine_path)},
                    schema=tablet_schema,
                )
                log_acao(
                    get_current_user() or "system",
                    "DELETE_BIOMETRIC_DATA",
                    "tablet_biometrias",
                    registro_id=int(str(row["id"])),
                    detalhes={
                        "funcionario_id": fid,
                        "arquivo_removido": bool(quarantine_path),
                    },
                    conn=conn,
                    raise_on_error=True,
                )
            conn.commit()
    except Exception:
        if quarantine_path and quarantine_path.exists() and photo_path:
            quarantine_path.replace(photo_path)
        raise
    if quarantine_path and quarantine_path.exists():
        if cur.rowcount:
            quarantine_path.unlink()
        else:
            quarantine_path.replace(photo_path)
    return cur.rowcount > 0
