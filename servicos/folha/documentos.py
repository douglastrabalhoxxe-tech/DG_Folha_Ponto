"""Holerite em PDF e planilha para o contador, sempre a partir do calculo gravado."""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from html import escape
from typing import Any

from modelos.empresa_model import get_empresa
from servicos.folha import configuracao
from servicos.folha.comum import br, brl, comp_br

EM_CONFERENCIA = "EM CONFERÊNCIA: SEM VALOR OFICIAL"


def titulo(calculo: dict[str, Any]) -> str:
    """So vira recibo depois de pago; antes disso e demonstrativo."""
    tipo = "Recibo de pagamento" if calculo["status"] == "pago" else "Demonstrativo de pagamento"
    return f"{tipo} - {calculo['titulo']}"


def holerite_pdf(calculo: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    dados = calculo["resultado"]
    empresa = dict(get_empresa())
    estilos = getSampleStyleSheet()

    def celula(valor: object, estilo: str = "BodyText") -> Paragraph:
        return Paragraph(escape(str(valor)), estilos[estilo])

    def valor(bruto: str) -> str:
        return brl(Decimal(bruto))

    linhas = [[celula(t) for t in ("Código", "Descrição", "Referência", "A receber", "Desconto")]]
    for item in dados["linhas"]:
        colunas = (valor(item["valor"]), "") if item["provento"] else ("", valor(item["valor"]))
        linhas.append([celula(v) for v in (item["codigo"], item["nome"], item["referencia"], *colunas)])
    linhas.append([celula(v) for v in ("", "Totais", "", valor(dados["proventos"]), valor(dados["descontos"]))])
    linhas.append([celula(v) for v in ("", "Líquido", "", valor(dados["liquido"]), "")])
    tabela = Table(linhas, colWidths=[48, 190, 140, 78, 78], repeatRows=1)
    tabela.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
        ("BACKGROUND", (0, -2), (-1, -1), colors.whitesmoke), ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    pagamento = date.fromisoformat(calculo["pago_em"] or calculo["data_pagamento"])
    cabecalho = [
        f"Empregador: {empresa.get('nome') or '-'} - CNPJ {empresa.get('cnpj') or '-'}",
        f"Empregado: {dados['nome']} - Matrícula {dados['matricula'] or '-'}",
        f"Cargo: {dados['cargo'] or '-'} - CBO {dados['cbo'] or '-'} - "
        f"Admissão {br(date.fromisoformat(dados['admissao']))}",
        f"Referência: {dados.get('periodo') or comp_br(calculo['competencia'])} - "
        f"{'Pago em' if calculo['status'] == 'pago' else 'Pagamento previsto'} {br(pagamento)}",
    ]
    if calculo["tipo"] == "rescisao":
        cabecalho.append(f"Saída: {dados['saida']} - {dados['motivo_saida']} - Aviso prévio: {dados['aviso']}")
    rodape = [f"Base do FGTS {valor(dados['fgts_base'])} - FGTS a depositar pela empresa {valor(dados['fgts'])}"]
    if dados.get("multa_fgts"):
        rodape.append(
            f"Estimativa da multa do FGTS ({dados['multa_percentual']}%): {valor(dados['multa_fgts'])}. "
            "O valor oficial sai no FGTS Digital e não entra no líquido."
        )
    historia: list[Any] = [celula(titulo(calculo), "Heading3")]
    if calculo["status"] not in ("aprovado", "pago"):
        historia.append(celula(EM_CONFERENCIA, "Heading4"))
    historia += [celula(t) for t in cabecalho]
    historia += [Spacer(1, 8), tabela, Spacer(1, 8), *[celula(t) for t in rodape]]
    historia += [Spacer(1, 8), celula("Como foi calculado", "Heading4"), *[celula(t) for t in dados["memoria"]]]
    saida = io.BytesIO()
    SimpleDocTemplate(saida, pagesize=A4, leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28,
                      title=titulo(calculo)).build(historia)
    return saida.getvalue()


def _texto_csv(valor: object) -> str:
    """Planilha nao pode executar um texto digitado como formula."""
    texto = str(valor)
    return "'" + texto if texto[:1] in ("=", "+", "-", "@", "\t", "\r") else texto


def planilha_do_contador(calculos: list[dict[str, Any]]) -> bytes:
    """Uma linha por verba. Separador ; e virgula decimal, como o Excel em portugues abre."""
    saida = io.StringIO()
    escrever = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escrever.writerow([
        "Tipo", "Competência", "Pagamento", "Situação", "Matrícula", "Nome", "Código", "Verba", "Referência",
        "A receber", "Desconto",
    ])
    for calculo in calculos:
        dados = calculo["resultado"]
        fixos = [
            configuracao.TIPOS[calculo["tipo"]], comp_br(calculo["competencia"]),
            br(date.fromisoformat(calculo["data_pagamento"])), calculo["status"], dados["matricula"], dados["nome"],
        ]
        linhas = [
            (i["codigo"], i["nome"], i["referencia"], *((i["valor"], "") if i["provento"] else ("", i["valor"])))
            for i in dados["linhas"]
        ] + [("", "Líquido", "", dados["liquido"], ""), ("", "FGTS da empresa", "", dados["fgts"], "")]
        for codigo, nome, referencia, receber, desconto in linhas:
            escrever.writerow([_texto_csv(v) for v in (*fixos, codigo, nome, referencia)]
                              + [receber.replace(".", ","), desconto.replace(".", ",")])
    return saida.getvalue().encode("utf-8-sig")
