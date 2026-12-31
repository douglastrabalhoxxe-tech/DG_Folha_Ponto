"""Exportações comerciais em Excel e PDF."""

from servicos.analytics.comercial import AnalyticsComercial
from servicos.analytics.comum import Filters
from servicos.analytics.exportacoes import AnalyticsExportacoes
from servicos.analytics_converters import _as_float


class AnalyticsExportacoesComerciais(AnalyticsExportacoes, AnalyticsComercial):
    """Exportações comerciais em Excel e PDF."""

    def _linhas_painel_precificacao_comercial(
        self, mes: int, ano: int, filters: Filters = None
    ) -> list[list[object]]:
        dados = self.obter_painel_precificacao_comercial(mes, ano, filters)
        linhas: list[list[object]] = []

        def add(
            secao: str, indicador: str, valor: object, detalhe: str
        ) -> None:
            linhas.append([secao, indicador, valor, detalhe])

        for chave, valor in dados["empresa"].items():
            add("Empresa", chave, valor, dados["periodo"]["label"])
        for item in dados["modulos"]:
            add(
                "Módulos",
                item["nome"],
                "ativo" if item["ativo"] else "inativo",
                f"R$ {item['valor_base']:.2f} | {item['descricao']}",
            )
        componentes = dados["componentes"]
        add(
            "Componentes",
            "Valor por funcionário",
            componentes["valor_por_funcionario"],
            "Multiplicado pela quantidade ativa",
        )
        add(
            "Componentes",
            "Valor funcionários",
            componentes["valor_funcionarios"],
            "Volume operacional",
        )
        add(
            "Componentes",
            "Valor módulos",
            componentes["valor_modulos"],
            f"{dados['modulos_ativos']} módulo(s) ativo(s)",
        )
        add(
            "Componentes",
            "Suporte",
            componentes["suporte"]["valor"],
            componentes["suporte"]["descricao"],
        )
        add(
            "Componentes",
            "Fator complexidade",
            componentes["fator_complexidade"],
            "Volume, setores, pendências e alertas",
        )
        add(
            "Componentes",
            "Implantação",
            componentes["implantacao"]["valor"],
            componentes["implantacao"]["descricao"],
        )
        for chave, valor in dados["precos"].items():
            add("Preço sugerido", chave, valor, dados["recomendacao"]["plano"])
        for faixa in dados["faixas"]:
            add(
                "Faixas",
                faixa["nome"],
                faixa["mensal"],
                f"{faixa['limite']} | {faixa['perfil']}",
            )
        for item in dados["argumentos"]:
            add("Argumentos", "Valor comercial", "", item)
        for item in dados["premissas"]:
            add("Premissas", "Observação", "", item)
        return linhas

    def exportar_painel_precificacao_comercial_xlsx(
        self, mes: int, ano: int, filters: Filters = None
    ) -> bytes:
        linhas: list[list[object]] = [
            ["Seção", "Indicador", "Valor", "Detalhe comercial"]
        ]
        linhas.extend(self._linhas_painel_precificacao_comercial(mes, ano, filters))
        return self.xlsx_bytes(
            linhas, sheet_name="Precificacao", title=f"Precificacao {mes:02d}-{ano}"
        )

    def exportar_painel_precificacao_comercial_pdf(
        self, mes: int, ano: int, filters: Filters = None
    ) -> bytes:
        import io

        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import cm
        from reportlab.platypus import (
            Flowable,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
        )

        dados = self.obter_painel_precificacao_comercial(mes, ano, filters)
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=1.0 * cm,
            leftMargin=1.0 * cm,
            topMargin=1.0 * cm,
            bottomMargin=1.0 * cm,
        )
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "PrecificacaoTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=19,
            spaceAfter=8,
        )
        body_style = ParagraphStyle(
            "PrecificacaoBody",
            parent=styles["BodyText"],
            fontSize=8.5,
            leading=10.5,
        )
        small_style = ParagraphStyle(
            "PrecificacaoSmall",
            parent=styles["BodyText"],
            fontSize=7.5,
            leading=9.0,
        )

        def money(value: object) -> str:
            return (
                f"R$ {_as_float(value):,.2f}".replace(",", "X")
                .replace(".", ",")
                .replace("X", ".")
            )

        story: list[Flowable] = [
            Paragraph(
                f"Precificacao Comercial - {dados['periodo']['label']}", title_style
            ),
            Paragraph(
                "Sugestao comercial baseada em funcionarios ativos, modulos, implantacao, suporte e complexidade operacional.",
                body_style,
            ),
            Spacer(1, 0.25 * cm),
        ]

        empresa = dados["empresa"]
        precos = dados["precos"]
        componentes = dados["componentes"]
        cards: list[list[object]] = [
            ["Funcionarios", str(empresa["funcionarios"])],
            ["Plano sugerido", dados["recomendacao"]["plano"]],
            ["Mensalidade", money(precos["valor_mensal_sugerido"])],
            ["Implantacao", money(precos["valor_implantacao_sugerido"])],
            ["Primeiro mes", money(precos["ticket_primeiro_mes"])],
            ["Suporte", componentes["suporte"]["nivel"]],
        ]
        story.append(
            Table(
                cards,
                hAlign="LEFT",
                colWidths=[5.2 * cm, 10.5 * cm],
                style=[
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
                    ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#0f172a")),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ],
            )
        )
        story.append(Spacer(1, 0.3 * cm))

        component_rows: list[list[object]] = [
            ["Componente", "Valor", "Leitura"],
            [
                "Modulos ativos",
                money(componentes["valor_modulos"]),
                f"{dados['modulos_ativos']} modulo(s)",
            ],
            [
                "Funcionarios",
                money(componentes["valor_funcionarios"]),
                f"{money(componentes['valor_por_funcionario'])} por funcionario",
            ],
            [
                "Suporte",
                money(componentes["suporte"]["valor"]),
                componentes["suporte"]["descricao"],
            ],
            [
                "Fator complexidade",
                str(componentes["fator_complexidade"]),
                "Volume, setores, alertas e documentos",
            ],
            [
                "Implantacao",
                money(componentes["implantacao"]["valor"]),
                componentes["implantacao"]["descricao"],
            ],
        ]
        story.append(Paragraph("Composicao da proposta", styles["Heading2"]))
        story.append(
            Table(
                component_rows,
                hAlign="LEFT",
                colWidths=[4.3 * cm, 3 * cm, 8.4 * cm],
                style=[
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.8),
                ],
            )
        )
        story.append(Spacer(1, 0.3 * cm))

        module_rows: list[list[object]] = [["Modulo", "Status", "Base", "Descricao"]]
        for item in dados["modulos"]:
            module_rows.append(
                [
                    Paragraph(item["nome"], small_style),
                    "Ativo" if item["ativo"] else "Inativo",
                    money(item["valor_base"]),
                    Paragraph(item["descricao"], small_style),
                ]
            )
        story.append(Paragraph("Modulos considerados", styles["Heading2"]))
        story.append(
            Table(
                module_rows,
                hAlign="LEFT",
                colWidths=[4.0 * cm, 2 * cm, 2.2 * cm, 7.5 * cm],
                style=[
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ],
            )
        )
        story.append(Spacer(1, 0.3 * cm))

        story.append(Paragraph("Argumentos comerciais", styles["Heading2"]))
        for item in dados["argumentos"]:
            story.append(Paragraph(f"- {item}", body_style))
        story.append(Spacer(1, 0.15 * cm))
        story.append(Paragraph("Premissas", styles["Heading2"]))
        for item in dados["premissas"]:
            story.append(Paragraph(f"- {item}", body_style))

        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()

    def _linhas_relatorio_executivo_comercial(
        self, mes: int, ano: int, filters: Filters = None
    ) -> list[list[object]]:
        dados = self.obter_relatorio_executivo_comercial(mes, ano, filters)
        linhas: list[list[object]] = []

        def add(
            secao: str, indicador: str, valor: object, leitura: str
        ) -> None:
            linhas.append([secao, indicador, valor, leitura])

        resumo = dados["resumo_mes"]
        add(
            "Resumo do mês",
            "Funcionários ativos",
            resumo["funcionarios_ativos"],
            f"{resumo['setores']} setor(es) monitorado(s)",
        )
        add(
            "Resumo do mês",
            "Registros de ponto",
            resumo["registros_ponto"],
            "Base operacional analisada no período",
        )
        add(
            "Resumo do mês",
            "Custo monitorado",
            resumo["custo_monitorado"],
            "Custo operacional acompanhado pelo sistema",
        )

        valor = dados["valor_entregue"]
        add(
            "Valor entregue",
            "Passivo evitado",
            valor["passivo_evitado"],
            "Risco com tratamento manual ou mitigação documentada",
        )
        add(
            "Valor entregue",
            "Riscos acompanhados",
            valor["riscos_acompanhados_reais"],
            "Estimativa gerencial em reais",
        )
        add(
            "Valor entregue",
            "Horas extras monitoradas",
            valor["horas_extras_monitoradas"],
            f"Custo estimado R$ {valor['custo_horas_extras_monitorado']}",
        )
        add(
            "Valor entregue",
            "Alertas tratados",
            valor["alertas_tratados"],
            "Decisões manuais registradas no ciclo",
        )

        riscos = dados["riscos"]
        add(
            "Riscos",
            "Classificação",
            riscos["classificacao"],
            f"Score {riscos['score']} | R$ {riscos['valor_estimado']}",
        )
        for item in riscos["top_categorias"]:
            add(
                "Riscos por categoria",
                item["categoria"],
                item["valor_estimado"],
                f"{item['ocorrencias']} ocorrência(s)",
            )

        alertas = dados["alertas"]
        add(
            "Alertas",
            "Total",
            alertas["total"],
            f"{alertas['criticos']} crítico(s), {alertas['atencao']} em atenção",
        )
        for item in alertas["principais"][:6]:
            add(
                "Alertas principais",
                item["titulo"],
                item.get("severidade_label") or item.get("severidade"),
                item["descricao"],
            )

        qualidade = dados["qualidade_dados"]
        add(
            "Qualidade dos dados",
            "Score",
            f"{qualidade['score']}%",
            f"{qualidade['cobertura_funcionarios']}% de cobertura",
        )
        add(
            "Qualidade dos dados",
            "Problemas encontrados",
            qualidade["problemas_total"],
            f"{qualidade['problemas_alta']} alta(s), {qualidade['problemas_media']} média(s)",
        )
        for item in qualidade["problemas"][:6]:
            add(
                "Pontos de qualidade",
                item["tipo"],
                item["funcionario"],
                item["detalhe"],
            )

        for item in dados["linha_tempo"][:8]:
            add("Linha do tempo", item["data"], item["categoria"], item["titulo"])
        for item in dados["entregas"]:
            add("Entregas comerciais", item["titulo"], "", item["descricao"])
        for passo in dados["proximos_passos"]:
            add("Próximos passos", "Recomendação", "", passo)
        return linhas

    def exportar_relatorio_executivo_comercial_xlsx(
        self, mes: int, ano: int, filters: Filters = None
    ) -> bytes:
        linhas: list[list[object]] = [
            ["Seção", "Indicador", "Valor", "Leitura comercial"]
        ]
        linhas.extend(self._linhas_relatorio_executivo_comercial(mes, ano, filters))
        return self.xlsx_bytes(
            linhas,
            sheet_name="Executivo Comercial",
            title=f"Executivo Comercial {mes:02d}-{ano}",
        )

    def exportar_relatorio_executivo_comercial_pdf(
        self, mes: int, ano: int, filters: Filters = None
    ) -> bytes:
        import io

        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import cm
        from reportlab.platypus import (
            Flowable,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
        )

        dados = self.obter_relatorio_executivo_comercial(mes, ano, filters)
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=1.0 * cm,
            leftMargin=1.0 * cm,
            topMargin=1.0 * cm,
            bottomMargin=1.0 * cm,
        )
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "ComercialTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=19,
            spaceAfter=8,
        )
        body_style = ParagraphStyle(
            "ComercialBody", parent=styles["BodyText"], fontSize=8.5, leading=10.5
        )
        small_style = ParagraphStyle(
            "ComercialSmall", parent=styles["BodyText"], fontSize=7.5, leading=9.0
        )

        def money(value: object) -> str:
            return (
                f"R$ {_as_float(value):,.2f}".replace(",", "X")
                .replace(".", ",")
                .replace("X", ".")
            )

        story: list[Flowable] = [
            Paragraph(
                f"Relatório Executivo Comercial - {dados['periodo']['label']}",
                title_style,
            ),
            Paragraph(
                "Resumo de valor entregue, riscos acompanhados, alertas tratados e qualidade de dados para apresentação a clientes.",
                body_style,
            ),
            Spacer(1, 0.25 * cm),
        ]

        cards: list[list[object]] = [
            ["Funcionários", dados["resumo_mes"]["funcionarios_ativos"]],
            ["Custo monitorado", money(dados["resumo_mes"]["custo_monitorado"])],
            [
                "Riscos acompanhados",
                money(dados["valor_entregue"]["riscos_acompanhados_reais"]),
            ],
            ["Qualidade", f"{dados['qualidade_dados']['score']}%"],
        ]
        story.append(
            Table(
                cards,
                colWidths=[4 * cm, 3 * cm],
                hAlign="LEFT",
                style=[
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f6f8")),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#ced4da")),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ],
            )
        )
        story.append(Spacer(1, 0.25 * cm))

        resumo_rows: list[list[object]] = [
            ["Seção", "Indicador", "Valor", "Leitura comercial"]
        ]
        for (
            secao,
            indicador,
            valor,
            leitura,
        ) in self._linhas_relatorio_executivo_comercial(mes, ano, filters)[:34]:
            if isinstance(valor, (int, float)) and (
                "Risco" in str(secao)
                or "Valor" in str(secao)
                or "Custo" in str(indicador)
                or "Passivo" in str(indicador)
            ):
                valor = money(valor)
            resumo_rows.append(
                [secao, indicador, str(valor), Paragraph(str(leitura), small_style)]
            )

        story.append(
            Table(
                resumo_rows,
                hAlign="LEFT",
                colWidths=[3.2 * cm, 4.2 * cm, 2.6 * cm, 8.0 * cm],
                repeatRows=1,
                style=[
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9ecef")),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#dee2e6")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.2),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 3),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ],
            )
        )
        story.append(Spacer(1, 0.25 * cm))
        story.append(Paragraph("Premissas comerciais", styles["Heading2"]))
        for premissa in dados["premissas"] + dados["proximos_passos"]:
            story.append(Paragraph(f"- {premissa}", body_style))

        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()
