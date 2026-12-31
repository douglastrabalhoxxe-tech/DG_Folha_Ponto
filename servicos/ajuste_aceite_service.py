"""Aceite do funcionario sobre ajuste manual de ponto: facial, GPS, data e hora.

O ajuste vale assim que o gestor grava; o aceite e a prova de que a pessoa
viu o antes e o depois e concordou (ou discordou).
"""

import hashlib
import json
from datetime import date
from typing import Any

from modelos.assinatura_model import (
    _salvar_foto_assinatura,
    validar_identidade_facial_aceite,
)
from modelos.auditoria_model import log_acao
from nucleo.database import get_conn
from nucleo.field_crypto import abrir_textos, encrypt_text
from nucleo.signature_photo_crypto import SignaturePhotoKeyError
from nucleo.time_utils import utc_now_iso

CAMPOS = ("entrada1", "saida1", "entrada2", "saida2", "entrada3", "saida3")


def horarios_de(registro: Any) -> list[str]:
    dados = dict(registro) if registro else {}
    return [str(dados.get(campo) or "")[:5] for campo in CAMPOS]


def abrir_aceite(
    conn: Any,
    funcionario_id: int,
    data: str,
    antes: list[str],
    depois: list[str],
    motivo: str,
    usuario: str,
) -> None:
    """Cria a pendencia; um ajuste novo substitui a pendencia anterior do dia."""
    if antes == depois:
        return
    conn.execute(
        "UPDATE ponto_ajuste_aceites SET status='substituido' "
        "WHERE funcionario_id=? AND data=? AND status='pendente'",
        (funcionario_id, data),
    )
    conn.execute(
        "INSERT INTO ponto_ajuste_aceites "
        "(funcionario_id, data, antes, depois, motivo, ajustado_por, ajustado_em) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (funcionario_id, data, json.dumps(antes), json.dumps(depois), encrypt_text(motivo), usuario, utc_now_iso()),
    )


def listar_aceites(funcionario_id: int, *, apenas_pendentes: bool = False) -> list[dict[str, Any]]:
    filtro = "AND status='pendente'" if apenas_pendentes else "AND status<>'substituido'"
    with get_conn() as conn:
        linhas = conn.execute(
            "SELECT id, data, antes, depois, motivo, ajustado_por, ajustado_em, status, "
            "respondido_em, resposta, latitude, longitude, comprovante_hash "
            f"FROM ponto_ajuste_aceites WHERE funcionario_id=? {filtro} "
            "ORDER BY data DESC, id DESC LIMIT 100",
            (funcionario_id,),
        ).fetchall()
    return [
        {
            **abrir_textos("ponto_ajuste_aceites", linha),
            "antes": json.loads(linha["antes"]),
            "depois": json.loads(linha["depois"]),
        }
        for linha in linhas
    ]


def _coordenada(valor: Any, limite: float) -> float:
    try:
        numero = float(valor)
    except (TypeError, ValueError) as exc:
        raise ValueError("Ative a localização (GPS) para responder.") from exc
    if not -limite <= numero <= limite:
        raise ValueError("Localização inválida.")
    return numero


def coletar_evidencia(
    funcionario_id: int, data: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """GPS obrigatorio e rosto reconhecido; guarda a foto cifrada."""
    latitude = _coordenada(payload.get("latitude"), 90)
    longitude = _coordenada(payload.get("longitude"), 180)
    foto = str(payload.get("foto") or "")
    facial = validar_identidade_facial_aceite(funcionario_id, foto)
    dia = date.fromisoformat(data)
    try:
        salvo = _salvar_foto_assinatura(funcionario_id, dia.month, dia.year, foto)
    except SignaturePhotoKeyError as exc:
        raise ValueError(
            "A guarda das fotos não está configurada nesta empresa. Avise o administrador."
        ) from exc
    return {"latitude": latitude, "longitude": longitude, "facial": facial["motivo"], **salvo}


def registrar_aceite_do_pedido(conn: Any, justificativa: dict[str, Any]) -> None:
    """Pedido feito pelo proprio funcionario ja vem com facial e GPS."""
    if not justificativa.get("foto_hash"):
        return
    conn.execute(
        "UPDATE ponto_ajuste_aceites SET status='aceito', respondido_em=?, latitude=?, "
        "longitude=?, foto_path=?, foto_hash=?, facial=?, resposta=? "
        "WHERE funcionario_id=? AND data=? AND status='pendente'",
        (str(justificativa.get("criado_em") or ""),
         *[encrypt_text(justificativa.get(c) or "") for c in ("latitude", "longitude")],
         *[str(justificativa.get(c) or "") for c in ("foto_path", "foto_hash", "facial")],
         encrypt_text("Pedido feito pelo próprio funcionário."), justificativa["funcionario_id"], justificativa["data"]),
    )


def responder_aceite(
    funcionario_id: int,
    aceite_id: int,
    payload: dict[str, Any],
    *,
    usuario: str,
    ip: str,
) -> dict[str, Any]:
    """Grava aceite ou discordancia; exige rosto reconhecido e GPS."""
    aceito = bool(payload.get("aceito"))
    resposta = str(payload.get("resposta") or "").strip()[:500]
    if not aceito and len(resposta) < 5:
        raise ValueError("Explique por que não concorda.")
    precisao = _coordenada(payload.get("precisao") or 0, 1_000_000)
    with get_conn() as conn:
        linha = conn.execute(
            "SELECT * FROM ponto_ajuste_aceites WHERE id=? AND funcionario_id=? AND status='pendente'",
            (aceite_id, funcionario_id),
        ).fetchone()
    if not linha:
        raise ValueError("Não há ajuste pendente com este código.")
    prova = coletar_evidencia(funcionario_id, linha["data"], payload)
    latitude, longitude = prova["latitude"], prova["longitude"]
    status = "aceito" if aceito else "recusado"
    agora = utc_now_iso()
    comprovante = hashlib.sha256(
        json.dumps(
            [funcionario_id, linha["data"], linha["antes"], linha["depois"], status,
             resposta, agora, latitude, longitude, prova["foto_hash"]],
            ensure_ascii=True,
        ).encode()
    ).hexdigest()
    with get_conn() as conn:
        gravado = conn.execute(
            "UPDATE ponto_ajuste_aceites SET status=?, respondido_em=?, resposta=?, latitude=?, "
            "longitude=?, precisao=?, foto_path=?, foto_hash=?, ip=?, facial=?, comprovante_hash=? "
            "WHERE id=? AND status='pendente'",
            (status, agora, encrypt_text(resposta), encrypt_text(latitude), encrypt_text(longitude), precisao, prova["foto_path"],
             prova["foto_hash"], ip, prova["facial"], comprovante, aceite_id),
        )
        if gravado.rowcount != 1:
            raise ValueError("Este ajuste mudou enquanto você respondia; abra a tela de novo.")
        log_acao(
            usuario,
            "PONTO_AJUSTE_" + status.upper(),
            "ponto_ajuste_aceites",
            registro_id=aceite_id,
            detalhes={"data": linha["data"], "comprovante": comprovante},
            conn=conn,
        )
        conn.commit()
    return {"status": status, "respondido_em": agora, "comprovante_hash": comprovante}
