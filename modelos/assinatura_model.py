import base64
import contextlib
import hashlib
import json
import os
import re
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from modelos.financeiro_model import get_ajustes
from modelos.vales_model import get_vales
from nucleo import paths
from nucleo.database import get_conn
from nucleo.signature_photo_crypto import (
    LOGICAL_PHOTO_PREFIX,
    SignaturePhotoContent,
    read_signature_photo_file,
    signature_photo_storage_root,
    write_signature_photo_envelope,
)

BASE_DIR = Path(__file__).resolve().parent.parent
ASSINATURAS_FOTO_DIR = paths.data_path("assinaturas_espelho")
_FOTO_DATA_URL_RE = re.compile(
    r"^data:image/(png|jpeg|jpg);base64,(.+)$", re.IGNORECASE | re.DOTALL
)


def _aceite_exige_reconhecimento_facial():
    """Pode desligar em emergencia: FOLHA_PONTO_ACEITE_REQUIRE_FACE=0."""
    raw = (os.getenv("FOLHA_PONTO_ACEITE_REQUIRE_FACE") or "1").strip().lower()
    return raw not in {"0", "false", "no", "off", "nao", "não"}


def _mensagem_rejeicao_facial(motivo: Any, confianca: Any=0.0):
    motivo = str(motivo or "")
    mensagens = {
        "sem_foto_de_cadastro": (
            "Sem biometria facial cadastrada para este funcionário. "
            "O RH precisa cadastrar o rosto em Ponto Facial antes do aceite digital."
        ),
        "cadastro_facial_invalido": (
            "Biometria facial inválida no cadastro. Solicite recadastro facial ao RH."
        ),
        "identidade_divergente": (
            "O rosto capturado não confere com a biometria deste funcionário. "
            "Somente o próprio colaborador pode aceitar o espelho."
        ),
        "reconhecimento_ambiguo": (
            "Não foi possível confirmar a identidade com segurança. "
            "Tente novamente com boa iluminação e rosto centralizado."
        ),
        "rosto_nao_detectado": (
            "Nenhum rosto detectado na foto. Centralize o rosto e tente novamente."
        ),
        "multiplos_rostos": (
            "Mais de um rosto na foto. Fique sozinho no enquadramento e tente de novo."
        ),
        "rosto_muito_distante": "Aproxime o rosto da câmera e tente novamente.",
        "rosto_invalido": "Rosto inválido na captura. Tente novamente.",
        "foto_invalida": "Foto inválida. Capture novamente.",
        "motor_indisponivel": (
            "Reconhecimento facial indisponível no servidor. "
            "Tente mais tarde ou avise o suporte."
        ),
        "motor_ocupado": (
            "Reconhecimento facial ocupado. Aguarde alguns segundos e tente de novo."
        ),
    }
    base = mensagens.get(
        motivo,
        "Identidade facial não confirmada. Somente o próprio funcionário pode aceitar o espelho.",
    )
    if confianca and motivo == "identidade_divergente":
        return f"{base} (similaridade {float(confianca):.0%})"
    return base


def validar_identidade_facial_aceite(funcionario_id: Any, foto_data_url: Any):
    """
    Confere a foto do aceite com a biometria cadastrada do funcionario.

    Rejeita se: sem biometria, motor offline, sem rosto, ou rosto de outra pessoa.
    Retorna dict com confianca/motivo quando aprovado.
    """
    if not _aceite_exige_reconhecimento_facial():
        return {
            "aprovado": True,
            "motivo": "face_check_desligado",
            "confianca": 0.0,
            "funcionario_id_sistema": int(funcionario_id),
        }

    _ext, foto_bytes = _decode_foto_data_url(foto_data_url)

    from servicos.reconhecimento_facial_service import (
        comparar_rosto,
        status_motor_facial,
    )
    from servicos.tablet_piloto_service import obter_referencias_biometria_funcionario

    status = status_motor_facial()
    if not status.get("disponivel"):
        raise ValueError(_mensagem_rejeicao_facial("motor_indisponivel"))

    referencias = obter_referencias_biometria_funcionario(funcionario_id)
    if not referencias:
        raise ValueError(_mensagem_rejeicao_facial("sem_foto_de_cadastro"))

    resultado = comparar_rosto(foto_bytes, referencias)
    if not resultado.get("aprovado"):
        raise ValueError(
            _mensagem_rejeicao_facial(
                resultado.get("motivo"),
                resultado.get("confianca") or 0.0,
            )
        )

    matched = resultado.get("funcionario_id_sistema")
    if int(matched or 0) != int(funcionario_id):
        raise ValueError(_mensagem_rejeicao_facial("identidade_divergente"))

    return {
        "aprovado": True,
        "motivo": resultado.get("motivo") or "reconhecido_sface",
        "confianca": float(resultado.get("confianca") or 0.0),
        "funcionario_id_sistema": int(funcionario_id),
    }


def _decode_foto_data_url(value: Any):
    match = _FOTO_DATA_URL_RE.match(str(value or "").strip())
    if not match:
        raise ValueError("Foto facial obrigatoria para assinar o espelho.")
    ext = "jpg" if match.group(1).lower() in {"jpeg", "jpg"} else "png"
    try:
        data = base64.b64decode(match.group(2), validate=True)
    except Exception as exc:
        raise ValueError("Foto facial invalida. Capture novamente.") from exc
    if not data or len(data) > 2_500_000:
        raise ValueError("Foto facial vazia ou muito grande. Limite: 2,5 MB.")
    return ext, data


def _sha256_bytes(data: Any):
    return hashlib.sha256(data).hexdigest()


def _canonical_json_hash(payload: Any):
    raw = json.dumps(
        payload or {}, sort_keys=True, ensure_ascii=True, separators=(",", ":")
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _salvar_foto_assinatura(funcionario_id: Any, mes: Any, ano: Any, foto_data_url: Any):
    ext, data = _decode_foto_data_url(foto_data_url)
    digest = _sha256_bytes(data)
    funcionario_id_int = int(funcionario_id)
    mes_int = int(mes)
    ano_int = int(ano)
    filename = (
        f"{ano_int:04d}-{mes_int:02d}-{digest[:12]}-"
        f"{secrets.token_hex(8)}.fpae"
    )
    logical_path = f"{LOGICAL_PHOTO_PREFIX}/{funcionario_id_int}/{filename}"
    target = signature_photo_storage_root() / str(funcionario_id_int) / filename
    mimetype = "image/png" if ext == "png" else "image/jpeg"
    write_signature_photo_envelope(
        target,
        data,
        mimetype=mimetype,
        funcionario_id=funcionario_id_int,
        mes=mes_int,
        ano=ano_int,
        foto_hash=digest,
        logical_path=logical_path,
    )
    return {
        "foto_hash": digest,
        "foto_path": logical_path,
    }


class _NewSignaturePhotoGuard:
    """Remove somente o arquivo novo se a transacao SQLite nao confirmar."""

    def __init__(self, logical_path: str):
        self._logical_path = logical_path
        self._committed = False

    def __enter__(self):
        return self

    def commit(self):
        self._committed = True

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any):
        if self._committed:
            return False
        path = resolver_foto_assinatura_path(self._logical_path)
        if path is not None and path.suffix.lower() == ".fpae":
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
        return False


def calcular_hash_espelho(funcionario_id: Any, mes: Any, ano: Any):
    # Import adiado: modelos não devem depender de servicos no topo do módulo
    # (evita ciclo de importação). Ver tests/test_arquitetura_camadas.py.
    from servicos import ponto_service

    days = ponto_service.build_ponto_days(funcionario_id, mes, ano)
    vales = get_vales(funcionario_id, mes, ano)
    ajustes = get_ajustes(funcionario_id, mes, ano)
    payload = {
        "funcionario_id": int(funcionario_id),
        "mes": int(mes),
        "ano": int(ano),
        "dias": [
            {
                "data": d.get("data"),
                "e1": d.get("e1"),
                "s1": d.get("s1"),
                "e2": d.get("e2"),
                "s2": d.get("s2"),
                "e3": d.get("e3"),
                "s3": d.get("s3"),
                "status_dia": d.get("status_dia"),
                "total_min": d.get("total_min"),
                "extras_50_min": d.get("extras_50_min"),
                "extras_100_min": d.get("extras_100_min"),
                "faltas_min": d.get("faltas_min"),
                "observacao": d.get("observacao"),
            }
            for d in days
        ],
        "vales": [
            {
                "id": v.get("id"),
                "data": v.get("data"),
                "valor": v.get("valor"),
                "descricao": v.get("descricao"),
            }
            for v in (vales or [])
        ],
        "ajustes": [
            {
                "id": a.get("id"),
                "tipo": a.get("tipo"),
                "valor": a.get("valor"),
                "descricao": a.get("descricao"),
            }
            for a in (ajustes or [])
            if a is not None
        ],
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_assinatura(funcionario_id: Any, mes: Any, ano: Any):
    assinatura_hash_atual = calcular_hash_espelho(funcionario_id, mes, ano)
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM assinaturas_espelho_ponto
            WHERE funcionario_id=? AND mes=? AND ano=?
            """,
            (funcionario_id, mes, ano),
        ).fetchone()
    if not row:
        return {
            "assinado": False,
            "valida": False,
            "assinatura_hash_atual": assinatura_hash_atual,
        }
    item = dict(row)
    item["assinado"] = True
    item["valida"] = item.get("assinatura_hash") == assinatura_hash_atual
    item["assinatura_hash_atual"] = assinatura_hash_atual
    return item


def registrar_log_aceite_espelho(
    *,
    funcionario_id: Any,
    mes: Any,
    ano: Any,
    evento: Any="ACEITE",
    status: Any="ok",
    assinado_por: Any="",
    assinado_em: Any="",
    ip_address: Any="",
    user_agent: Any="",
    autenticacao_metodo: Any="",
    foto_hash: Any="",
    foto_path: Any="",
    assinatura_hash: Any="",
    dispositivo_info: Any=None,
    detalhes: Any=None,
):
    """Log append-only de cada aceite/tentativa para auditoria."""
    now = assinado_em or datetime.now().isoformat(timespec="seconds")
    info = dispositivo_info
    if not isinstance(info, str):
        try:
            info = json.dumps(info or {}, ensure_ascii=False)
        except Exception:
            info = str(dispositivo_info or "")
    det = detalhes
    if not isinstance(det, str):
        try:
            det = json.dumps(detalhes or {}, ensure_ascii=False)
        except Exception:
            det = str(detalhes or "")
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO assinaturas_espelho_log (
                funcionario_id, mes, ano, evento, status,
                assinado_por, assinado_em, ip_address, user_agent,
                autenticacao_metodo, foto_hash, foto_path, assinatura_hash,
                dispositivo_info, detalhes, criado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(funcionario_id),
                int(mes),
                int(ano),
                str(evento or "ACEITE")[:40],
                str(status or "ok")[:40],
                assinado_por or "",
                now,
                (ip_address or "")[:80],
                (user_agent or "")[:400],
                (autenticacao_metodo or "")[:80],
                foto_hash or "",
                foto_path or "",
                assinatura_hash or "",
                (info or "")[:4000],
                (det or "")[:4000],
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()


def listar_logs_aceite_espelho(
    *,
    funcionario_id: Any=None,
    mes: Any=None,
    ano: Any=None,
    limit: Any=100,
):
    from nucleo.access_scope import employee_scope_clause

    q = ["""
        SELECT l.*
        FROM assinaturas_espelho_log l
        JOIN funcionarios f ON f.id=l.funcionario_id
        WHERE 1=1
        """]
    params: list[object] = []
    if funcionario_id is not None:
        q.append(" AND l.funcionario_id=?")
        params.append(int(funcionario_id))
    if mes is not None:
        q.append(" AND l.mes=?")
        params.append(int(mes))
    if ano is not None:
        q.append(" AND l.ano=?")
        params.append(int(ano))
    with get_conn() as conn:
        scope_clause, scope_params = employee_scope_clause(
            conn,
            "f.id",
            force_all=True,
        )
        q.append(scope_clause)
        params.extend(scope_params)
        q.append(" ORDER BY l.id DESC LIMIT ?")
        params.append(int(limit))
        rows = conn.execute("".join(q), params).fetchall()
    return [dict(r) for r in rows]


def listar_status_aceites_espelho(mes: Any, ano: Any, *, apenas_obrigatorios: Any=True):
    """
    Painel admin: status da ciencia digital do espelho por funcionario/mes.

    Status:
      - pendente: obrigatorio e ainda sem aceite
      - assinado: aceite valido (hash confere com o espelho atual)
      - desatualizado: aceitou, mas o ponto/vales mudaram depois
      - registrado: tem aceite mas ciencia nao esta mais obrigatoria no cadastro
    """
    from nucleo.access_scope import employee_scope_clause
    from nucleo.field_crypto import decrypt_text, ordem_nome

    mes = int(mes)
    ano = int(ano)
    with get_conn() as conn:
        scope_clause, scope_params = employee_scope_clause(
            conn,
            "id",
            force_all=True,
        )
        funcs = conn.execute(
            """
            SELECT id, nome, cargo, departamento, ativo,
                   COALESCE(assinatura_digital_ativa, 0) AS assinatura_digital_ativa
            FROM funcionarios
            WHERE COALESCE(ativo, 1)=1
            """
            + scope_clause
            + """
            ORDER BY id
            """,
            scope_params,
        ).fetchall()
        assinaturas = conn.execute(
            """
            SELECT *
            FROM assinaturas_espelho_ponto
            WHERE mes=? AND ano=?
            """,
            (mes, ano),
        ).fetchall()
        fechamentos = conn.execute(
            """
            SELECT funcionario_id, aceite_liberado_em, aceite_liberado_por
            FROM fechamentos_mensais
            WHERE mes=? AND ano=?
            """,
            (mes, ano),
        ).fetchall()
    by_fid = {int(r["funcionario_id"]): dict(r) for r in assinaturas}
    fechamento_by_fid = {
        int(r["funcionario_id"]): dict(r) for r in fechamentos
    }

    # Biometria cadastrada (tablet_piloto)
    biometria_fids: set[int] = set()
    try:
        with get_conn() as conn:
            # schema tablet: funcionario_id_sistema + status
            rows_bio = conn.execute("""
                SELECT DISTINCT funcionario_id_sistema AS funcionario_id
                FROM tablet_biometrias
                WHERE LOWER(COALESCE(status, 'ativo')) IN ('ativo', 'active', '1')
                  AND funcionario_id_sistema IS NOT NULL
                """).fetchall()
        biometria_fids = {
            int(r["funcionario_id"]) for r in rows_bio if r["funcionario_id"]
        }
    except Exception:
        biometria_fids = set()

    itens: list[dict[str, Any]] = []
    for f in funcs:
        fid = int(f["id"])
        obrigatorio = int(f["assinatura_digital_ativa"] or 0) == 1
        reg = by_fid.get(fid)
        fechamento = fechamento_by_fid.get(fid) or {}
        aceite_liberado = bool(fechamento.get("aceite_liberado_em"))
        if apenas_obrigatorios and not obrigatorio and not reg:
            continue
        if not obrigatorio and not reg:
            continue

        try:
            nome = decrypt_text(f["nome"])
        except Exception:
            nome = f["nome"] or f"#{fid}"

        tem_biometria = fid in biometria_fids
        item = {
            "funcionario_id": fid,
            "nome": nome,
            "cargo": f["cargo"] or "",
            "departamento": f["departamento"] or "",
            "obrigatorio": obrigatorio,
            "tem_biometria": tem_biometria,
            "biometria_label": "Com biometria" if tem_biometria else "Sem biometria",
            "assinado": False,
            "valida": False,
            "aceite_liberado": aceite_liberado,
            "aceite_liberado_em": fechamento.get("aceite_liberado_em") or "",
            "aceite_liberado_por": fechamento.get("aceite_liberado_por") or "",
            "status": "pendente" if aceite_liberado else "bloqueado",
            "status_label": (
                "Pendente" if aceite_liberado else "Aguardando liberação RH"
            ),
            "assinado_em": "",
            "assinado_por": "",
            "autenticacao_metodo": "",
            "foto_path": "",
            "foto_hash": "",
            "ip_address": "",
            "url_espelho": f"/relatorio/imprimir/{fid}/{mes}/{ano}",
            "url_foto": "",
        }

        if reg:
            # Validacao de hash so para quem ja assinou (evita custo em todos os dias)
            hash_atual = calcular_hash_espelho(fid, mes, ano)
            valida = (reg.get("assinatura_hash") or "") == hash_atual
            item.update(
                {
                    "assinado": True,
                    "valida": valida,
                    "assinado_em": (reg.get("assinado_em") or "")[:19],
                    "assinado_por": reg.get("assinado_por") or "",
                    "autenticacao_metodo": reg.get("autenticacao_metodo") or "",
                    "foto_path": reg.get("foto_path") or "",
                    "foto_hash": reg.get("foto_hash") or "",
                    "ip_address": reg.get("ip_address") or "",
                    "url_foto": (
                        f"/api/relatorio/assinatura/{fid}/{mes}/{ano}/foto"
                        if reg.get("foto_path")
                        else ""
                    ),
                }
            )
            if valida:
                item["status"] = "assinado"
                item["status_label"] = "Aceito"
            else:
                item["status"] = "desatualizado"
                item["status_label"] = "Desatualizado"
            if not obrigatorio:
                item["status"] = "registrado" if valida else "desatualizado"
                item["status_label"] = (
                    "Registrado (ciência desligada)" if valida else "Desatualizado"
                )
        else:
            item["status"] = "pendente" if aceite_liberado else "bloqueado"
            item["status_label"] = (
                "Pendente" if aceite_liberado else "Aguardando liberação RH"
            )

        itens.append(item)

    ordem = {
        "bloqueado": 0,
        "pendente": 1,
        "desatualizado": 2,
        "registrado": 3,
        "assinado": 4,
    }
    itens.sort(key=lambda x: (ordem.get(x["status"], 9), ordem_nome(x["nome"])))

    resumo = {
        "total": len(itens),
        "obrigatorios": sum(1 for i in itens if i["obrigatorio"]),
        "bloqueados": sum(1 for i in itens if i["status"] == "bloqueado"),
        "pendentes": sum(1 for i in itens if i["status"] == "pendente"),
        "assinados": sum(1 for i in itens if i["status"] == "assinado"),
        "desatualizados": sum(1 for i in itens if i["status"] == "desatualizado"),
        "registrados": sum(1 for i in itens if i["status"] == "registrado"),
        "mes": mes,
        "ano": ano,
    }
    return {"resumo": resumo, "itens": itens}


def get_assinatura_foto_record(funcionario_id: Any, mes: Any, ano: Any):
    """Busca somente metadados da foto, aplicando o escopo do funcionario."""
    from nucleo.access_scope import employee_scope_clause

    with get_conn() as conn:
        scope_clause, scope_params = employee_scope_clause(
            conn,
            "f.id",
            force_all=True,
        )
        row = conn.execute(
            """
            SELECT a.id, a.funcionario_id, a.mes, a.ano, a.foto_hash, a.foto_path
            FROM assinaturas_espelho_ponto a
            JOIN funcionarios f ON f.id=a.funcionario_id
            WHERE a.funcionario_id=? AND a.mes=? AND a.ano=?
            """
            + scope_clause,
            [int(funcionario_id), int(mes), int(ano), *scope_params],
        ).fetchone()
    return dict(row) if row else None


def resolver_foto_assinatura_path(foto_path: str) -> Path | None:
    """Resolve caminho da foto do aceite com proteção de path traversal."""
    raw = str(foto_path or "").strip().replace("\\", "/")
    if not raw or ".." in raw or raw.startswith("/"):
        return None
    prefix = LOGICAL_PHOTO_PREFIX + "/"
    if not raw.startswith(prefix):
        return None
    relative_parts = raw[len(prefix) :].split("/")
    if not relative_parts or any(
        not part or part in {".", ".."} for part in relative_parts
    ):
        return None
    root = signature_photo_storage_root().resolve()
    full = root.joinpath(*relative_parts).resolve()
    try:
        full.relative_to(root)
    except ValueError:
        return None
    if not full.is_file():
        return None
    return full


def resolver_foto_assinatura_logical_path(record: dict[str, Any]) -> str:
    """Aplica o journal SEC-021 sem modificar o log historico do aceite."""
    legacy_path = str(record.get("foto_path") or "").strip().replace("\\", "/")
    if not legacy_path or legacy_path.lower().endswith(".fpae"):
        return legacy_path
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT encrypted_path
            FROM assinatura_foto_migracoes
            WHERE legacy_path=?
              AND funcionario_id=?
              AND mes=?
              AND ano=?
              AND foto_hash=?
              AND status='active'
            """,
            (
                legacy_path,
                int(record.get("funcionario_id") or 0),
                int(record.get("mes") or 0),
                int(record.get("ano") or 0),
                str(record.get("foto_hash") or "").strip().lower(),
            ),
        ).fetchone()
    return str(row["encrypted_path"] or "") if row else legacy_path


def ler_foto_assinatura(record: dict[str, Any]) -> SignaturePhotoContent | None:
    logical_path = resolver_foto_assinatura_logical_path(record)
    path = resolver_foto_assinatura_path(logical_path)
    if path is None:
        return None
    return read_signature_photo_file(
        path,
        funcionario_id=int(record.get("funcionario_id") or 0),
        mes=int(record.get("mes") or 0),
        ano=int(record.get("ano") or 0),
        foto_hash=record.get("foto_hash"),
        logical_path=logical_path,
    )


def assinar_espelho(
    funcionario_id: Any,
    mes: Any,
    ano: Any,
    usuario: Any,
    role: Any="",
    ip_address: Any="",
    user_agent: Any="",
    observacao: Any="",
    autenticacao_metodo: Any="",
    autenticacao_payload: Any=None,
    foto_data_url: Any="",
    dispositivo_info: Any=None,
    termo_aceito: Any=False,
    termo_versao: Any="",
):
    if not autenticacao_metodo or not autenticacao_payload:
        raise ValueError("Autenticacao do aparelho obrigatoria para assinar o espelho.")

    from servicos.termo_ciencia_service import validar_aceite_termo

    termo_meta = validar_aceite_termo(
        termo_aceito=bool(termo_aceito),
        termo_versao=str(termo_versao or ""),
    )

    # Identidade facial: so o rosto do proprio funcionario (biometria SFace)
    face_check = validar_identidade_facial_aceite(funcionario_id, foto_data_url)
    auth_payload = dict(autenticacao_payload or {})
    auth_payload["face_check"] = {
        "aprovado": True,
        "motivo": face_check.get("motivo"),
        "confianca": face_check.get("confianca"),
        "funcionario_id": int(funcionario_id),
    }
    auth_payload["termo_ciencia"] = termo_meta

    foto = _salvar_foto_assinatura(funcionario_id, mes, ano, foto_data_url)
    autenticacao_hash = _canonical_json_hash(auth_payload)
    assinatura_hash = calcular_hash_espelho(funcionario_id, mes, ano)
    now = datetime.now().isoformat(timespec="seconds")
    if isinstance(dispositivo_info, dict):
        dispositivo_info = dict(cast(dict[str, Any], dispositivo_info))
        dispositivo_info["termo_ciencia"] = termo_meta
        dispositivo_json = json.dumps(dispositivo_info, ensure_ascii=False)[:4000]
    else:
        dispositivo_json = str(dispositivo_info or "")[:4000]

    # Metodo de autenticacao mais descritivo
    if autenticacao_metodo in {
        "session_login_mais_foto",
        "session_fallback",
        "",
    } or str(autenticacao_metodo).startswith("session"):
        autenticacao_metodo = "session_challenge_mais_foto_biometrica"

    with _NewSignaturePhotoGuard(foto["foto_path"]) as photo_guard, get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO assinaturas_espelho_ponto (
                funcionario_id, mes, ano, assinatura_hash, assinado_por,
                assinado_role, assinado_em, ip_address, user_agent, observacao,
                autenticacao_metodo, autenticacao_hash, foto_hash, foto_path,
                dispositivo_info, termo_versao, termo_aceito_em
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(funcionario_id, mes, ano) DO UPDATE SET
                assinatura_hash=excluded.assinatura_hash,
                assinado_por=excluded.assinado_por,
                assinado_role=excluded.assinado_role,
                assinado_em=excluded.assinado_em,
                ip_address=excluded.ip_address,
                user_agent=excluded.user_agent,
                observacao=excluded.observacao,
                autenticacao_metodo=excluded.autenticacao_metodo,
                autenticacao_hash=excluded.autenticacao_hash,
                foto_hash=excluded.foto_hash,
                foto_path=excluded.foto_path,
                dispositivo_info=excluded.dispositivo_info,
                termo_versao=excluded.termo_versao,
                termo_aceito_em=excluded.termo_aceito_em
            """,
            (
                funcionario_id,
                mes,
                ano,
                assinatura_hash,
                usuario or "system",
                role or "",
                now,
                ip_address or "",
                (user_agent or "")[:255],
                observacao or "",
                autenticacao_metodo,
                autenticacao_hash,
                foto["foto_hash"],
                foto["foto_path"],
                dispositivo_json,
                termo_meta["versao"],
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO assinaturas_espelho_log (
                funcionario_id, mes, ano, evento, status,
                assinado_por, assinado_em, ip_address, user_agent,
                autenticacao_metodo, foto_hash, foto_path, assinatura_hash,
                dispositivo_info, detalhes, criado_em
            ) VALUES (?, ?, ?, 'ACEITE', 'ok', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(funcionario_id),
                int(mes),
                int(ano),
                usuario or "system",
                now,
                (ip_address or "")[:80],
                (user_agent or "")[:400],
                autenticacao_metodo,
                foto["foto_hash"],
                foto["foto_path"],
                assinatura_hash,
                dispositivo_json,
                json.dumps(
                    {
                        "observacao": observacao or "",
                        "role": role or "",
                        "face_check": face_check,
                        "autenticacao_payload": auth_payload,
                        "termo_ciencia": termo_meta,
                    },
                    ensure_ascii=False,
                )[:4000],
                now,
            ),
        )
        from modelos.auditoria_model import log_acao

        audit_row = conn.execute(
            """
            SELECT id FROM assinaturas_espelho_ponto
            WHERE funcionario_id=? AND mes=? AND ano=?
            """,
            (int(funcionario_id), int(mes), int(ano)),
        ).fetchone()
        log_acao(
            usuario or "system",
            "ASSINATURA_ESPELHO",
            "assinaturas_espelho_ponto",
            registro_id=int(audit_row["id"]) if audit_row else None,
            detalhes={
                "funcionario_id": int(funcionario_id),
                "mes": int(mes),
                "ano": int(ano),
                "autenticacao_metodo": autenticacao_metodo,
                "foto_hash": foto["foto_hash"],
                "ip_address": ip_address or "",
                "termo_versao": termo_meta["versao"],
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
        photo_guard.commit()
    result: dict[str, Any] = get_assinatura(funcionario_id, mes, ano)
    result["face_check"] = face_check
    result["termo_ciencia"] = termo_meta
    with contextlib.suppress(Exception):
        from servicos.system_events_service import emit_event

        emit_event(
            "ciencia_espelho",
            titulo=f"Ciencia do espelho {int(mes):02d}/{int(ano)}",
            payload={
                "funcionario_id": int(funcionario_id),
                "mes": int(mes),
                "ano": int(ano),
                "autenticacao_metodo": autenticacao_metodo,
                "face_confianca": face_check.get("confianca"),
                "foto_hash": foto.get("foto_hash"),
            },
            usuario=usuario or "",
            funcionario_id=int(funcionario_id),
            origem="portal",
        )
    return result
