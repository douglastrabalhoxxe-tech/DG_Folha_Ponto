"""Equipamentos e EPI: catalogo, entregas com recibo do funcionario e ficha (NR-6, 6.5.1).

A entrega nunca e apagada: termina por devolucao ou cancelamento, com historico.
"""

import hashlib
import io
import json
from datetime import date
from html import escape
from typing import Any

from modelos.auditoria_model import log_acao
from nucleo.database import get_conn
from nucleo.time_utils import utc_now_iso
from nucleo.validacao import parse_date_arg, parse_int_required
from servicos.ajuste_aceite_service import _coordenada, coletar_evidencia
from servicos.rep_service import _empregador
from servicos.rh_comum_service import Payload, carregar, data, data_br, funcionario, identificador, texto

BAIXAS = {"devolver": "devolvido", "cancelar": "cancelado"}
TERMO = (
    "Declaro que recebi os itens abaixo, com orientação sobre uso, guarda e conservação, "
    "e que devo comunicar qualquer alteração que os torne impróprios para uso."
)


def listar_equipamentos() -> list[dict[str, Any]]:
    with get_conn() as conn:
        return [dict(linha) for linha in conn.execute("SELECT * FROM equipamentos ORDER BY ativo DESC, nome")]


def salvar_equipamento(payload: Payload, *, usuario: str) -> int:
    """Cria ou, com ``id``, altera um item; as entregas ja feitas guardam o CA da epoca."""
    valores = (
        texto(payload, "nome", 120, 2),
        texto(payload, "ca_numero", 20),
        parse_date_arg("ca_validade", fonte=payload) or "",
        int(str(payload.get("ativo", "1")) == "1"),
    )
    item_id = identificador(payload, "id") if payload.get("id") else None
    with get_conn() as conn:
        gravado = conn.execute(
            "INSERT INTO equipamentos (id, nome, ca_numero, ca_validade, ativo) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET nome=excluded.nome, ca_numero=excluded.ca_numero, "
            "ca_validade=excluded.ca_validade, ativo=excluded.ativo",
            (item_id, *valores),
        )
        registro = item_id or int(gravado.lastrowid or 0)
        log_acao(
            usuario, "EQUIPAMENTO_SALVO", "equipamentos", registro_id=registro,
            detalhes=dict(zip(("nome", "ca_numero", "ca_validade", "ativo"), valores, strict=True)), conn=conn,
        )
        conn.commit()
    return registro


def entregar(payload: Payload, *, usuario: str) -> dict[str, Any]:
    fid = identificador(payload, "funcionario_id")
    funcionario(fid)
    quando = data(payload, "data")
    if quando > date.today():
        raise ValueError("A data da entrega não pode ser futura.")
    quantidade = parse_int_required("quantidade", fonte=payload, min_value=1, max_value=1000)
    motivo = texto(payload, "motivo", 200, 3)
    with get_conn() as conn:
        item = conn.execute(
            "SELECT * FROM equipamentos WHERE id=? AND ativo=1", (identificador(payload, "equipamento_id"),)
        ).fetchone()
        if not item:
            raise ValueError("Equipamento não encontrado ou inativo.")
        novo = conn.execute(
            "INSERT INTO equipamento_entregas (funcionario_id, equipamento_id, nome, ca_numero, ca_validade, "
            "quantidade, data, motivo, entregue_por, registrado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (fid, item["id"], item["nome"], item["ca_numero"], item["ca_validade"], quantidade,
             quando.isoformat(), motivo, usuario, utc_now_iso()),
        ).lastrowid
        log_acao(
            usuario, "EQUIPAMENTO_ENTREGUE", "equipamento_entregas", registro_id=novo,
            detalhes={"funcionario_id": fid, "equipamento": item["nome"], "quantidade": quantidade}, conn=conn,
        )
        conn.commit()
    vencido = bool(item["ca_validade"]) and item["ca_validade"] < quando.isoformat()
    aviso = f"O CA deste item venceu em {data_br(item['ca_validade'])}." if vencido else ""
    return {"id": novo, "funcionario_id": fid, "nome": item["nome"], "avisos": [aviso] if aviso else []}


def baixar(entrega_id: int, acao: str, payload: Payload, *, usuario: str) -> None:
    """Devolucao ou troca (data e estado do item) ou cancelamento de entrega lancada errada."""
    if acao not in BAIXAS:
        raise ValueError("Ação inválida.")
    condicao = texto(payload, "motivo", 300, 3)
    entrega = carregar("equipamento_entregas", entrega_id)
    quando = data(payload, "data").isoformat() if acao == "devolver" else date.today().isoformat()
    if not entrega["data"] <= quando <= date.today().isoformat():
        raise ValueError("A data da devolução deve ficar entre a entrega e hoje.")
    with get_conn() as conn:
        gravado = conn.execute(
            "UPDATE equipamento_entregas SET status=?, baixa_data=?, baixa_condicao=?, baixa_por=?, baixa_em=? "
            "WHERE id=? AND status='entregue'",
            (BAIXAS[acao], quando, condicao, usuario, utc_now_iso(), entrega_id),
        )
        if gravado.rowcount != 1:
            raise ValueError("Esta entrega já foi encerrada.")
        log_acao(
            usuario, "EQUIPAMENTO_" + BAIXAS[acao].upper(), "equipamento_entregas", registro_id=entrega_id,
            detalhes={"data": quando, "condicao": condicao}, conn=conn,
        )
        conn.commit()


def confirmar_recebimento(entrega_id: int, payload: Payload, *, usuario: str, ip: str) -> str:
    """Recibo do funcionario com rosto reconhecido e GPS, como no aceite de ajuste do ponto."""
    entrega = carregar("equipamento_entregas", entrega_id)
    if entrega["status"] != "entregue" or entrega["ciencia_em"]:
        raise ValueError("Não há entrega esperando a sua confirmação.")
    precisao = _coordenada(payload.get("precisao") or 0, 1_000_000)
    prova = coletar_evidencia(entrega["funcionario_id"], date.today().isoformat(), dict(payload))
    agora = utc_now_iso()
    comprovante = hashlib.sha256(
        json.dumps(
            [entrega[campo] for campo in ("id", "funcionario_id", "nome", "ca_numero", "quantidade", "data")]
            + [agora, prova["latitude"], prova["longitude"], prova["foto_hash"]],
            ensure_ascii=True,
        ).encode()
    ).hexdigest()
    with get_conn() as conn:
        gravado = conn.execute(
            "UPDATE equipamento_entregas SET ciencia_em=?, latitude=?, longitude=?, precisao=?, foto_path=?, "
            "foto_hash=?, facial=?, ip=?, comprovante_hash=? "
            "WHERE id=? AND status='entregue' AND ciencia_em=''",
            (agora, prova["latitude"], prova["longitude"], precisao, prova["foto_path"], prova["foto_hash"],
             prova["facial"], ip, comprovante, entrega_id),
        )
        if gravado.rowcount != 1:
            raise ValueError("Esta entrega mudou enquanto você confirmava; abra a tela de novo.")
        log_acao(
            usuario, "EQUIPAMENTO_RECEBIDO", "equipamento_entregas", registro_id=entrega_id,
            detalhes={"comprovante": comprovante}, conn=conn,
        )
        conn.commit()
    return comprovante


def listar_entregas(funcs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Entregas das pessoas recebidas (ja filtradas por escopo), mais novas primeiro."""
    # shortcut: sem paginacao; paginar quando a lista passar de alguns milhares de entregas
    nomes = {func["id"]: func["nome"] for func in funcs}
    with get_conn() as conn:
        linhas = conn.execute("SELECT * FROM equipamento_entregas ORDER BY data DESC, id DESC").fetchall()
    return [
        {**dict(linha), "funcionario": nomes[linha["funcionario_id"]]}
        for linha in linhas
        if linha["funcionario_id"] in nomes
    ]


def gerar_ficha_pdf(funcionario_id: int) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

    func = funcionario(funcionario_id)
    _tipo, documento, razao, _local = _empregador()
    estilos = getSampleStyleSheet()

    def celula(valor: object) -> Paragraph:
        return Paragraph(escape(str(valor)), estilos["BodyText"])

    linhas = [[celula(t) for t in ("Entrega", "Item", "CA", "Qtd.", "Motivo", "Devolução / estado", "Recibo")]]
    for item in reversed(listar_entregas([func])):
        baixa = f"{item['status']} em {data_br(item['baixa_data'])}: {item['baixa_condicao']}"
        recibo = f"Rosto e GPS em {item['ciencia_em']} (UTC). Código {item['comprovante_hash'][:16]}"
        validade = f" (val. {data_br(item['ca_validade'])})" if item["ca_validade"] else ""
        linhas.append([celula(valor) for valor in (
            data_br(item["data"]), item["nome"], (item["ca_numero"] or "-") + validade, item["quantidade"],
            item["motivo"], baixa if item["baixa_data"] else "-", recibo if item["ciencia_em"] else "Pendente",
        )])
    tabela = Table(linhas, colWidths=[62, 140, 95, 35, 120, 160, 170], repeatRows=1)
    tabela.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    titulo = "Ficha de entrega de equipamentos e EPI"
    historia = [
        Paragraph(titulo, estilos["Heading3"]),
        celula(f"Empregador: {razao} - CNPJ/CPF {documento}"),
        celula(f"Trabalhador: {func['nome']} - {func.get('cargo') or '-'}"),
        celula(TERMO), Paragraph("&nbsp;", estilos["BodyText"]), tabela,
    ]
    saida = io.BytesIO()
    SimpleDocTemplate(saida, pagesize=landscape(A4), leftMargin=28, rightMargin=28, topMargin=28,
                      bottomMargin=28, title=titulo).build(historia)
    return saida.getvalue()
