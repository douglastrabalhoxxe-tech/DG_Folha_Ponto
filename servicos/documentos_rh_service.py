"""Documentos pedidos pelo RH: pedido, envio pelo portal e conferencia.

O arquivo fica cifrado em disco e so sai pelo servidor, para o dono ou para quem o gere.
"""

import base64
import hashlib
from typing import Any

from modelos.auditoria_model import log_acao
from nucleo.anexos_seguranca import (
    extensao_normalizada,
    nome_unico,
    permissao_restrita,
    validar_conteudo,
)
from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_text, encrypt_text
from nucleo.path_utils import documentacao_root
from nucleo.paths import project_root
from nucleo.time_utils import utc_now_iso
from servicos.rh_comum_service import Payload, carregar, data, funcionario, identificador, texto

EXTENSOES = {"pdf", "png", "jpg", "jpeg", "webp"}
LIMITE_BYTES = 12 * 1024 * 1024
DECISOES = {"aprovar": "aprovado", "recusar": "recusado"}


def solicitar(payload: Payload, *, usuario: str) -> list[int]:
    """Um pedido por funcionario; devolve os funcionarios avisados."""
    escolhidos = payload.get("funcionarios") or []
    if not isinstance(escolhidos, list):
        escolhidos = [escolhidos]
    ids = list(dict.fromkeys(identificador({"funcionarios": item}, "funcionarios") for item in escolhidos))
    if not ids:
        raise ValueError("Escolha ao menos um funcionário.")
    for fid in ids:
        funcionario(fid)
    titulo = texto(payload, "titulo", 120, 2)
    descricao = texto(payload, "descricao", 1000)
    prazo = data(payload, "prazo").isoformat()
    with get_conn() as conn:
        for fid in ids:
            novo = conn.execute(
                "INSERT INTO documentos_solicitados "
                "(funcionario_id, titulo, descricao, prazo, solicitado_por, solicitado_em) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (fid, titulo, descricao, prazo, usuario, utc_now_iso()),
            ).lastrowid
            log_acao(
                usuario, "DOCUMENTO_PEDIDO", "documentos_solicitados", registro_id=novo,
                detalhes={"funcionario_id": fid, "titulo": titulo}, conn=conn,
            )
        conn.commit()
    return ids


def enviar(documento_id: int, arquivo: Any, *, usuario: str) -> None:
    """Primeiro envio ou reenvio depois de recusado."""
    documento = carregar("documentos_solicitados", documento_id)
    if documento["status"] not in ("pendente", "recusado"):
        raise ValueError("Este documento já foi enviado.")
    extensao = extensao_normalizada(getattr(arquivo, "filename", ""))
    if extensao not in EXTENSOES:
        raise ValueError("Envie um arquivo PDF, PNG, JPG ou WEBP.")
    raiz = documentacao_root(project_root())
    pasta = raiz / "documentos_rh" / str(documento["funcionario_id"])
    pasta.mkdir(parents=True, exist_ok=True)
    destino = nome_unico(pasta, "jpg" if extensao == "jpeg" else extensao)
    try:
        arquivo.save(str(destino))
        if destino.stat().st_size > LIMITE_BYTES:
            raise ValueError("Arquivo muito grande. Limite de 12 MB.")
        validar_conteudo(destino, destino.suffix[1:])
        conteudo = destino.read_bytes()
        destino.write_text(encrypt_text(base64.b64encode(conteudo).decode()), encoding="ascii")
        permissao_restrita(destino)
        with get_conn() as conn:
            gravado = conn.execute(
                "UPDATE documentos_solicitados SET status='enviado', arquivo=?, arquivo_hash=?, enviado_em=?, "
                "motivo='' WHERE id=? AND status=?",
                (destino.relative_to(raiz).as_posix(), hashlib.sha256(conteudo).hexdigest(), utc_now_iso(),
                 documento_id, documento["status"]),
            )
            if gravado.rowcount != 1:
                raise ValueError("Este pedido mudou; abra a tela de novo.")
            log_acao(
                usuario, "DOCUMENTO_ENVIADO", "documentos_solicitados", registro_id=documento_id, conn=conn
            )
            conn.commit()
    except Exception:
        destino.unlink(missing_ok=True)
        raise
    if documento["arquivo"]:
        (raiz / documento["arquivo"]).unlink(missing_ok=True)


def decidir(documento_id: int, acao: str, payload: Payload, *, usuario: str) -> dict[str, Any]:
    if acao not in DECISOES:
        raise ValueError("Ação inválida.")
    motivo = texto(payload, "motivo", 500, 5 if acao == "recusar" else 0)
    documento = carregar("documentos_solicitados", documento_id)
    with get_conn() as conn:
        gravado = conn.execute(
            "UPDATE documentos_solicitados SET status=?, motivo=?, decidido_por=?, decidido_em=? "
            "WHERE id=? AND status='enviado'",
            (DECISOES[acao], motivo, usuario, utc_now_iso(), documento_id),
        )
        if gravado.rowcount != 1:
            raise ValueError("Não há envio esperando conferência.")
        log_acao(
            usuario, "DOCUMENTO_" + DECISOES[acao].upper(), "documentos_solicitados",
            registro_id=documento_id, detalhes={"motivo": motivo}, conn=conn,
        )
        conn.commit()
    return {**documento, "status": DECISOES[acao], "motivo": motivo}


def abrir(documento_id: int) -> tuple[bytes, str]:
    """Conteudo decifrado e nome para baixar; ``carregar`` barra quem nao e dono nem gestor."""
    documento = carregar("documentos_solicitados", documento_id)
    caminho = documentacao_root(project_root()) / documento["arquivo"]
    if not caminho.is_file():
        raise ValueError("Arquivo não encontrado.")
    conteudo = base64.b64decode(decrypt_text(caminho.read_text(encoding="ascii")))
    return conteudo, f"documento-{documento_id}{caminho.suffix}"


def listar(funcs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pedidos das pessoas recebidas (ja filtradas por escopo); envios a conferir primeiro."""
    nomes = {func["id"]: func["nome"] for func in funcs}
    with get_conn() as conn:
        linhas = conn.execute(
            "SELECT * FROM documentos_solicitados ORDER BY status<>'enviado', id DESC"
        ).fetchall()
    return [
        {**dict(linha), "nome": nomes[linha["funcionario_id"]]}
        for linha in linhas
        if linha["funcionario_id"] in nomes
    ]
