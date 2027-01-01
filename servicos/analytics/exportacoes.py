"""Exportações em Excel, CSV, HTML e PDF."""

from collections.abc import Sequence

from servicos.analytics.comum import Filters
from servicos.analytics.estrategico import AnalyticsEstrategico
from servicos.kpi_service import KPIService


class AnalyticsExportacoes(AnalyticsEstrategico):
    """Exportações em Excel, CSV, HTML e PDF."""

    def exportar_central_estrategica_excel_html(
        self, mes: int, ano: int, filters: Filters = None
    ) -> str:
        from html import escape

        dados = self.obter_central_estrategica(mes, ano, filters)
        rows: list[str] = []

        def row(
            secao: object, nome: object, valor: object, detalhe: object = ""
        ) -> None:
            rows.append(
                "<tr>"
                f"<td>{escape(str(secao))}</td>"
                f"<td>{escape(str(nome))}</td>"
                f"<td>{escape(str(valor))}</td>"
                f"<td>{escape(str(detalhe))}</td>"
                "</tr>"
            )

        for item in dados["comparador_cenarios"]["cenarios"]:
            row(
                "Cenarios estrategicos",
                item["nome"],
                f"R$ {item['custo_estimado']}",
                item["recomendacao"],
            )
        for item in dados["previsoes_cenarios"]["cenarios"]:
            row(
                "Previsoes",
                item["nome"],
                f"R$ {item['custo_ampliado_previsto']}",
                item["leitura"],
            )
        for item in dados["relatorio_valor_sistema"]["detalhes"]:
            row("Valor do sistema", item["indicador"], item["valor"], item["leitura"])
        for item in dados["centro_evidencias"]["evidencias"]:
            row("Evidencias", item["origem"], item["titulo"], item["status"])
        for item in dados["mapa_dependencias"]["setores"]:
            row(
                "Dependencias",
                item["setor"],
                item["horas"],
                f"{item['funcionarios']} pessoa(s)",
            )
        for item in dados["qualidade_dados"]["problemas"]:
            row(
                "Qualidade de dados", item["tipo"], item["funcionario"], item["detalhe"]
            )
        for item in dados["linha_tempo_executiva"]["eventos"]:
            row("Linha do tempo", item["data"], item["titulo"], item["detalhe"])
        for categoria in dados["biblioteca_observacoes"]["categorias"]:
            for observacao in categoria["observacoes"]:
                row("Observacoes padronizadas", categoria["titulo"], observacao, "")

        return (
            '<html><head><meta charset="utf-8"></head><body>'
            f"<h1>Central Estrategica - {mes:02d}/{ano}</h1>"
            "<p>Exportacao executiva com cenarios, evidencias, dependencias operacionais, qualidade de dados, "
            "valor do sistema e linha do tempo mensal.</p>"
            '<table border="1">'
            "<thead><tr><th>Secao</th><th>Indicador</th><th>Valor</th><th>Detalhe</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody>"
            "</table></body></html>"
        )

    def exportar_central_estrategica_xlsx(
        self, mes: int, ano: int, filters: Filters = None
    ) -> bytes:
        dados = self.obter_central_estrategica(mes, ano, filters)
        linhas: list[list[object]] = [["Secao", "Indicador", "Valor", "Detalhe"]]

        def row(
            secao: object, nome: object, valor: object, detalhe: object = ""
        ) -> None:
            linhas.append([secao, nome, valor, detalhe])

        for item in dados["comparador_cenarios"]["cenarios"]:
            row(
                "Cenarios estrategicos",
                item["nome"],
                item["custo_estimado"],
                item["recomendacao"],
            )
        for item in dados["previsoes_cenarios"]["cenarios"]:
            row(
                "Previsoes",
                item["nome"],
                item["custo_ampliado_previsto"],
                item["leitura"],
            )
        for item in dados["relatorio_valor_sistema"]["detalhes"]:
            row("Valor do sistema", item["indicador"], item["valor"], item["leitura"])
        for item in dados["centro_evidencias"]["evidencias"]:
            row("Evidencias", item["origem"], item["titulo"], item["status"])
        for item in dados["mapa_dependencias"]["setores"]:
            row(
                "Dependencias",
                item["setor"],
                item["horas"],
                f"{item['funcionarios']} pessoa(s)",
            )
        for item in dados["qualidade_dados"]["problemas"]:
            row(
                "Qualidade de dados", item["tipo"], item["funcionario"], item["detalhe"]
            )
        for item in dados["linha_tempo_executiva"]["eventos"]:
            row("Linha do tempo", item["data"], item["titulo"], item["detalhe"])
        for categoria in dados["biblioteca_observacoes"]["categorias"]:
            for observacao in categoria["observacoes"]:
                row("Observacoes padronizadas", categoria["titulo"], observacao)
        return self.xlsx_bytes(
            linhas,
            sheet_name="Estrategico",
            title=f"Central Estrategica {mes:02d}-{ano}",
        )

    def exportar_central_estrategica_pdf(
        self, mes: int, ano: int, filters: Filters = None
    ) -> bytes:
        import io

        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import cm
        from reportlab.platypus import (
            Flowable,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
        )

        dados = self.obter_central_estrategica(mes, ano, filters)
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=1.2 * cm,
            leftMargin=1.2 * cm,
            topMargin=1.2 * cm,
            bottomMargin=1.2 * cm,
        )
        styles = getSampleStyleSheet()
        story: list[Flowable] = [
            Paragraph(f"Central Estrategica - {mes:02d}/{ano}", styles["Title"]),
            Paragraph(
                "Cenarios, evidencias, dependencias operacionais, qualidade de dados e valor do sistema.",
                styles["BodyText"],
            ),
            Spacer(1, 0.35 * cm),
        ]

        resumo = dados["relatorio_valor_sistema"]["resumo"]
        resumo_rows = [
            ["Indicador", "Valor"],
            ["Passivo evitado", f"R$ {resumo['passivo_evitado']:.2f}"],
            ["Horas extras monitoradas", f"{resumo['horas_extras_monitoradas']:.2f}h"],
            ["Inconsistencias encontradas", str(resumo["inconsistencias_encontradas"])],
            ["Riscos acompanhados", f"R$ {resumo['riscos_acompanhados_reais']:.2f}"],
        ]
        story.append(
            Table(
                resumo_rows,
                hAlign="LEFT",
                colWidths=[8 * cm, 7 * cm],
                style=[
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9ecef")),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#ced4da")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ],
            )
        )
        story.append(Spacer(1, 0.35 * cm))

        for titulo, itens, valor_key in [
            (
                "Cenarios estrategicos",
                dados["comparador_cenarios"]["cenarios"],
                "custo_estimado",
            ),
            (
                "Previsoes por cenario",
                dados["previsoes_cenarios"]["cenarios"],
                "custo_ampliado_previsto",
            ),
        ]:
            rows: list[list[object]] = [["Cenario", "Valor", "Leitura"]]
            for item in itens:
                rows.append(
                    [
                        Paragraph(str(item["nome"]), styles["BodyText"]),
                        f"R$ {float(item[valor_key]):.2f}",
                        Paragraph(
                            str(item.get("recomendacao") or item.get("leitura") or ""),
                            styles["BodyText"],
                        ),
                    ]
                )
            story.append(Paragraph(titulo, styles["Heading2"]))
            story.append(
                Table(
                    rows,
                    hAlign="LEFT",
                    colWidths=[4 * cm, 3 * cm, 8 * cm],
                    style=[
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f3f5")),
                        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#dee2e6")),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ],
                )
            )
            story.append(Spacer(1, 0.3 * cm))

        eventos = dados["linha_tempo_executiva"]["eventos"][:18]
        story.append(Paragraph("Linha do tempo executiva", styles["Heading2"]))
        timeline_rows: list[list[object]] = [["Data", "Categoria", "Evento"]]
        for item in eventos:
            timeline_rows.append(
                [
                    item["data"],
                    item["categoria"],
                    Paragraph(item["titulo"], styles["BodyText"]),
                ]
            )
        story.append(
            Table(
                timeline_rows,
                hAlign="LEFT",
                colWidths=[3 * cm, 4 * cm, 8 * cm],
                style=[
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f3f5")),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#dee2e6")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ],
            )
        )

        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()

    @staticmethod
    def xlsx_bytes(
        rows: Sequence[Sequence[object]],
        sheet_name: str = "Planilha",
        title: str = "Exportacao",
    ) -> bytes:
        import io
        import zipfile
        from xml.sax.saxutils import escape

        def cell_ref(row_idx: int, col_idx: int) -> str:
            col = ""
            index = col_idx
            while index:
                index, remainder = divmod(index - 1, 26)
                col = chr(65 + remainder) + col
            return f"{col}{row_idx}"

        sheet_rows: list[str] = []
        for row_idx, row in enumerate(rows, start=1):
            cells: list[str] = []
            for col_idx, value in enumerate(row, start=1):
                text = escape(str(value if value is not None else ""))
                cells.append(
                    f'<c r="{cell_ref(row_idx, col_idx)}" t="inlineStr"><is><t>{text}</t></is></c>'
                )
            sheet_rows.append(f'<row r="{row_idx}">{"".join(cells)}</row>')

        safe_sheet = escape(str(sheet_name or "Planilha")[:31])
        safe_title = escape(str(title or "Exportacao"))
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
            '<sheetFormatPr defaultRowHeight="15"/>'
            '<cols><col min="1" max="4" width="28" customWidth="1"/></cols>'
            f'<sheetData>{"".join(sheet_rows)}</sheetData>'
            "</worksheet>"
        )
        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<fileVersion appName="{safe_title}"/>'
            f'<sheets><sheet name="{safe_sheet}" sheetId="1" r:id="rId1"/></sheets>'
            "</workbook>"
        )
        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>"
        )
        root_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        )
        workbook_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>"
        )

        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types)
            zf.writestr("_rels/.rels", root_rels)
            zf.writestr("xl/workbook.xml", workbook_xml)
            zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
            zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
        output.seek(0)
        return output.getvalue()

    def exportar_kpis_csv(
        self, mes: int, ano: int, filters: Filters = None
    ) -> str:
        """Exportar KPIs para CSV"""
        import csv
        import io

        output = io.StringIO()
        writer = csv.writer(output)

        # Header
        writer.writerow(["KPI", "Valor", "Unidade"])

        # KPIs
        kpis = KPIService.calcular_kpis_geral(
            mes, ano, self._normalize_filters(filters)
        )

        writer.writerow(
            ["Taxa de Assiduidade", kpis.get("taxa_assiduidade_geral"), "%"]
        )
        writer.writerow(
            ["Taxa de Absenteísmo", kpis.get("taxa_absenteismo_geral"), "%"]
        )
        writer.writerow(["Total de Atrasos", kpis.get("total_atrasos"), "dias"])
        writer.writerow(
            ["Total de Horas Extras", kpis.get("total_horas_extras"), "horas"]
        )
        writer.writerow(
            ["Funcionários Ativos", kpis.get("total_funcionarios"), "pessoas"]
        )

        return output.getvalue()

    def exportar_inteligencia_csv(
        self, mes: int, ano: int, filters: Filters = None
    ) -> str:
        import csv
        import io

        dados = self.obter_inteligencia_operacional(mes, ano, filters)
        output = io.StringIO()
        writer = csv.writer(output)

        writer.writerow(["Secao", "Nome", "Valor", "Detalhe"])
        risco = dados["risco_trabalhista"]
        writer.writerow(
            [
                "Risco Trabalhista",
                risco["classificacao"],
                risco["score"],
                f"{risco['total_alertas']} alertas",
            ]
        )
        risco_fin = dados["risco_trabalhista_financeiro"]
        writer.writerow(
            [
                "Passivo CLT Estimado",
                "Total",
                risco_fin["valor_total_estimado"],
                f"{risco_fin['ocorrencias']} ocorrencias",
            ]
        )

        for item in risco_fin["por_categoria"]:
            writer.writerow(
                [
                    "Risco CLT por Categoria",
                    item["categoria"],
                    item["valor_estimado"],
                    f"{item['ocorrencias']} ocorrencias",
                ]
            )

        for item in risco_fin["por_funcionario"]:
            writer.writerow(
                [
                    "Risco CLT por Funcionario",
                    item["nome"],
                    item["valor_estimado"],
                    f"{item['tipo_pagamento']} | {item['ocorrencias']} ocorrencias",
                ]
            )

        for item in risco_fin["pjs_monitorados"]:
            writer.writerow(
                [
                    "PJ Monitorado",
                    item["nome"],
                    item["horas_registradas"],
                    item["observacao"],
                ]
            )

        for item in dados["checklist_fechamento"]["itens"]:
            writer.writerow(
                [
                    "Checklist Fechamento",
                    item["titulo"],
                    item["valor"],
                    f"{item['status']} | {item['detalhe']}",
                ]
            )

        for item in dados["risco_vinculo_pj"]:
            writer.writerow(
                [
                    "Risco Contratual PJ",
                    item["nome"],
                    item["score"],
                    " | ".join(item["sinais"]),
                ]
            )

        for item in dados["banco_horas"]["top_saldos"]:
            writer.writerow(
                ["Banco de Horas", item["nome"], item["saldo_fmt"], item["situacao"]]
            )

        for item in dados["simulador_cenarios"]["ranking_impacto_40h"]:
            writer.writerow(
                [
                    "Simulador 40h",
                    item["nome"],
                    item["impacto_incremental"],
                    item["departamento"],
                ]
            )

        for alerta in dados["alertas"]:
            writer.writerow(
                [
                    "Alerta",
                    alerta["titulo"],
                    alerta["severidade_label"],
                    alerta["descricao"],
                ]
            )

        for score in dados["scores_funcionarios"]:
            writer.writerow(
                [
                    "Score Funcionario",
                    score["nome"],
                    score["score"],
                    score["classificacao"],
                ]
            )

        for item in dados["ranking_impacto_financeiro"]:
            writer.writerow(
                [
                    "Ranking Financeiro",
                    item["nome"],
                    item["custo_total"],
                    f"HE {item['horas_extras']}h | Vales {item['vales']}",
                ]
            )

        for item in dados["comparativo_mensal"]["metricas"]:
            writer.writerow(
                [
                    "Comparativo Mensal",
                    item["nome"],
                    item["atual"],
                    f"Anterior {item['anterior']} | Variacao {item['variacao']}",
                ]
            )

        return output.getvalue()

    def exportar_inteligencia_excel_html(
        self, mes: int, ano: int, filters: Filters = None
    ) -> str:
        from html import escape

        dados = self.obter_inteligencia_operacional(mes, ano, filters)
        rows: list[str] = []

        def add_row(
            secao: object, nome: object, valor: object, detalhe: object = ""
        ) -> None:
            rows.append(
                "<tr>"
                f"<td>{escape(str(secao))}</td>"
                f"<td>{escape(str(nome))}</td>"
                f"<td>{escape(str(valor))}</td>"
                f"<td>{escape(str(detalhe))}</td>"
                "</tr>"
            )

        risco = dados["risco_trabalhista"]
        add_row(
            "Risco Trabalhista",
            risco["classificacao"],
            risco["score"],
            f"{risco['total_alertas']} alertas",
        )
        risco_fin = dados["risco_trabalhista_financeiro"]
        add_row(
            "Passivo CLT Estimado",
            "Total",
            risco_fin["valor_total_estimado"],
            f"{risco_fin['ocorrencias']} ocorrencias",
        )
        for item in risco_fin["por_categoria"]:
            add_row(
                "Risco CLT por Categoria",
                item["categoria"],
                item["valor_estimado"],
                f"{item['ocorrencias']} ocorrencias",
            )
        for item in risco_fin["por_funcionario"]:
            add_row(
                "Risco CLT por Funcionario",
                item["nome"],
                item["valor_estimado"],
                f"{item['tipo_pagamento']} | {item['ocorrencias']} ocorrencias",
            )
        for item in risco_fin["pjs_monitorados"]:
            add_row(
                "PJ Monitorado",
                item["nome"],
                item["horas_registradas"],
                item["observacao"],
            )
        for item in dados["checklist_fechamento"]["itens"]:
            add_row(
                "Checklist Fechamento",
                item["titulo"],
                item["valor"],
                f"{item['status']} | {item['detalhe']}",
            )
        for item in dados["risco_vinculo_pj"]:
            add_row(
                "Risco Contratual PJ",
                item["nome"],
                item["score"],
                " | ".join(item["sinais"]),
            )
        for item in dados["banco_horas"]["top_saldos"]:
            add_row("Banco de Horas", item["nome"], item["saldo_fmt"], item["situacao"])
        for item in dados["simulador_cenarios"]["ranking_impacto_40h"]:
            add_row(
                "Simulador 40h",
                item["nome"],
                item["impacto_incremental"],
                item["departamento"],
            )
        for alerta in dados["alertas"]:
            add_row(
                "Alerta",
                alerta["titulo"],
                alerta["severidade_label"],
                alerta["descricao"],
            )
        for score in dados["scores_funcionarios"]:
            add_row(
                "Score Funcionario",
                score["nome"],
                score["score"],
                score["classificacao"],
            )
        for item in dados["ranking_impacto_financeiro"]:
            add_row(
                "Ranking Financeiro",
                item["nome"],
                item["custo_total"],
                f"HE {item['horas_extras']}h | Vales {item['vales']}",
            )
        for item in dados["comparativo_mensal"]["metricas"]:
            add_row(
                "Comparativo Mensal",
                item["nome"],
                item["atual"],
                f"Anterior {item['anterior']} | Variacao {item['variacao']}",
            )

        return (
            '<html><head><meta charset="utf-8"></head><body>'
            f"<h1>Inteligencia Operacional {mes:02d}/{ano}</h1>"
            '<table border="1">'
            "<thead><tr><th>Secao</th><th>Nome</th><th>Valor</th><th>Detalhe</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody>"
            "</table></body></html>"
        )

    def exportar_inteligencia_operacional_xlsx(
        self, mes: int, ano: int, filters: Filters = None
    ) -> bytes:
        dados = self.obter_inteligencia_operacional(mes, ano, filters)
        linhas: list[list[object]] = [["Secao", "Nome", "Valor", "Detalhe"]]

        def add(
            secao: object, nome: object, valor: object, detalhe: object = ""
        ) -> None:
            linhas.append([secao, nome, valor, detalhe])

        risco = dados["risco_trabalhista"]
        add(
            "Risco Trabalhista",
            risco["classificacao"],
            risco["score"],
            f"{risco['total_alertas']} alertas",
        )
        risco_fin = dados["risco_trabalhista_financeiro"]
        add(
            "Passivo CLT Estimado",
            "Total",
            risco_fin["valor_total_estimado"],
            f"{risco_fin['ocorrencias']} ocorrencias",
        )
        for item in risco_fin["por_categoria"]:
            add(
                "Risco CLT por Categoria",
                item["categoria"],
                item["valor_estimado"],
                f"{item['ocorrencias']} ocorrencias",
            )
        for item in risco_fin["por_funcionario"]:
            add(
                "Risco CLT por Funcionario",
                item["nome"],
                item["valor_estimado"],
                f"{item['tipo_pagamento']} | {item['ocorrencias']} ocorrencias",
            )
        for item in risco_fin["pjs_monitorados"]:
            add(
                "PJ Monitorado",
                item["nome"],
                item["horas_registradas"],
                item["observacao"],
            )
        for item in dados["checklist_fechamento"]["itens"]:
            add(
                "Checklist Fechamento",
                item["titulo"],
                item["valor"],
                f"{item['status']} | {item['detalhe']}",
            )
        for item in dados["risco_vinculo_pj"]:
            add(
                "Risco Contratual PJ",
                item["nome"],
                item["score"],
                " | ".join(item["sinais"]),
            )
        for item in dados["banco_horas"]["top_saldos"]:
            add("Banco de Horas", item["nome"], item["saldo_fmt"], item["situacao"])
        for item in dados["simulador_cenarios"]["ranking_impacto_40h"]:
            add(
                "Simulador 40h",
                item["nome"],
                item["impacto_incremental"],
                item["departamento"],
            )
        for alerta in dados["alertas"]:
            add(
                "Alerta",
                alerta["titulo"],
                alerta["severidade_label"],
                alerta["descricao"],
            )
        for score in dados["scores_funcionarios"]:
            add(
                "Score Funcionario",
                score["nome"],
                score["score"],
                score["classificacao"],
            )
        for item in dados["ranking_impacto_financeiro"]:
            add(
                "Ranking Financeiro",
                item["nome"],
                item["custo_total"],
                f"HE {item['horas_extras']}h | Vales {item['vales']}",
            )
        for item in dados["comparativo_mensal"]["metricas"]:
            add(
                "Comparativo Mensal",
                item["nome"],
                item["atual"],
                f"Anterior {item['anterior']} | Variacao {item['variacao']}",
            )
        return self.xlsx_bytes(
            linhas,
            sheet_name="Inteligencia",
            title=f"Inteligencia Operacional {mes:02d}-{ano}",
        )
