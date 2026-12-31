"""
Analytics Service - Serviço principal de analytics e inteligência de negócio
Integra KPIs, alertas e relatórios em um único lugar
"""

from collections.abc import Sequence
from typing import Any

from servicos.analytics.comercial import AnalyticsComercial
from servicos.analytics.comum import (
    Filters,
)
from servicos.analytics.dossie import AnalyticsDossie
from servicos.analytics_converters import (  # noqa: F401 - reexportado para quem importa daqui
    _as_float,
    _as_int,
    _as_mapping,
    _as_mapping_list,
)
from servicos.analytics_forecast_freshness import (  # noqa: F401 - reexportado para quem importa daqui
    listar_premissas_cenarios,
    salvar_premissas_cenarios,
)
from servicos.kpi_service import KPIService

# Os retornos deste agregador formam documentos JSON heterogêneos consumidos
# pelas rotas. ``Any`` fica deliberadamente contido nesta fronteira dinâmica;
# entradas escalares e operações internas continuam tipadas e normalizadas.









# _as_mapping, _as_mapping_list, _as_float e _as_int foram extraidos para
# servicos/analytics_converters.py (Lote G, 2026-12-02) e sao reexportados
# pelo import acima, preservando a API publica deste modulo.


class AnalyticsService(AnalyticsComercial, AnalyticsDossie):
    """Serviço de Analytics - BI e Inteligência de Negócio"""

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

    def _linhas_pacote_mensal_auditoria(
        self, mes: int, ano: int, filters: Filters = None
    ) -> list[list[object]]:
        dados = self.obter_pacote_mensal_auditoria(mes, ano, filters)
        linhas: list[list[object]] = []

        def add(
            secao: str, nome: str, valor: object, detalhe: str = ""
        ) -> None:
            linhas.append([secao, nome, valor, detalhe])

        for chave, valor in dados["resumo"].items():
            add("Resumo", chave, valor, dados["periodo"]["label"])
        for item in dados["checklist"]:
            add("Checklist", item["item"], item["status"], f"Total: {item['total']}")
        for item in dados["dossies"]:
            resumo = item["resumo"]
            add(
                "Dossie",
                item["funcionario"],
                item["categoria"],
                (
                    f"Horas {resumo['total_horas']} | Faltas {resumo['faltas']} | "
                    f"HE {resumo['horas_extras']} | Pendencias doc {dados['resumo']['documentos_pendentes']}"
                ),
            )
        for item in dados["ponto"]:
            add(
                "Ponto",
                item["funcionario"],
                item["data"],
                f"{item['status']} | {item['entrada1']}-{item['saida1']} | {item['entrada2']}-{item['saida2']} | Total {item['total_horas']} | {item['observacao']}",
            )
        for item in dados["alertas"]:
            add(
                "Alertas",
                item["titulo"],
                item.get("severidade_label") or item.get("severidade"),
                item["descricao"],
            )
        for item in dados["decisoes"]:
            add(
                "Decisoes manuais",
                item["titulo"],
                item["status"],
                f"{item['comentario']} | Tratado: {item['tratado_manualmente']}",
            )
        for item in dados["auditoria"]:
            add(
                "Auditoria",
                item.get("funcionario") or item["usuario"],
                item["acao"],
                f"{item.get('data') or ''} | {item['data_hora']}",
            )
        for item in dados["documentos_pendentes"]:
            add(
                "Documentos pendentes",
                item["funcionario"],
                item["tipo"],
                f"{item['status']} | {item['detalhe']}",
            )
        for item in dados["justificativas"]:
            add(
                "Justificativas",
                item.get("funcionario") or item.get("funcionario_nome") or "",
                item.get("status", ""),
                f"{item.get('data') or ''} | {item.get('motivo') or item.get('descricao', '')}",
            )
        return linhas

    def exportar_pacote_mensal_auditoria_xlsx(
        self, mes: int, ano: int, filters: Filters = None
    ) -> bytes:
        linhas: list[list[object]] = [["Secao", "Nome", "Valor", "Detalhe"]]
        linhas.extend(self._linhas_pacote_mensal_auditoria(mes, ano, filters))
        return self.xlsx_bytes(
            linhas,
            sheet_name="Pacote Auditoria",
            title=f"Pacote Auditoria {mes:02d}-{ano}",
        )

    def exportar_dossie_funcionario_html(
        self, funcionario_id: int, mes: int, ano: int
    ) -> str:
        from html import escape

        dados = self.obter_dossie_mensal_funcionario(funcionario_id, mes, ano)
        if dados.get("erro"):
            return f"<html><body><p>{escape(dados['erro'])}</p></body></html>"
        funcionario = dados["funcionario"]

        def tr(*cols: object) -> str:
            return (
                "<tr>"
                + "".join(f"<td>{escape(str(col))}</td>" for col in cols)
                + "</tr>"
            )

        resumo_rows = "".join(
            tr(chave, valor) for chave, valor in dados["resumo"].items()
        )
        ponto_rows = "".join(
            tr(
                item["data"],
                item["status"],
                item["entrada1"],
                item["saida1"],
                item["entrada2"],
                item["saida2"],
                item["total_horas"],
                item["observacao"],
            )
            for item in dados["ponto"]
        )
        riscos_rows = "".join(
            tr(
                item["data"],
                item["categoria"],
                item["valor_estimado"],
                item["descricao"],
            )
            for item in dados["riscos_clt"]
        )
        intervalos_rows = "".join(
            tr(
                item["data"],
                item["tipo"],
                item["esperado"],
                item["realizado"],
                item["severidade"],
            )
            for item in dados["intervalos"]
        )
        return (
            '<html><head><meta charset="utf-8"></head><body>'
            f"<h1>Dossie Mensal de Gestão - {escape(funcionario['nome'])}</h1>"
            f"<p><strong>Período:</strong> {escape(dados['periodo']['label'])} | "
            f"<strong>Classificação:</strong> {escape(funcionario['categoria'])} | "
            f"<strong>Setor:</strong> {escape(funcionario['departamento'])}</p>"
            "<p>Este dossiê reúne ponto, vales, justificativas, auditoria e riscos estimados para apoiar a conferência manual mensal. "
            "Ele não altera folha, assinatura, contrato ou fechamento automaticamente.</p>"
            '<h2>Resumo executivo do colaborador</h2><table border="1"><tbody>'
            f"{resumo_rows}</tbody></table>"
            '<h2>Espelho de ponto para conferência</h2><table border="1"><thead><tr><th>Data</th><th>Status</th><th>E1</th><th>S1</th><th>E2</th><th>S2</th><th>Total</th><th>Obs</th></tr></thead><tbody>'
            f"{ponto_rows}</tbody></table>"
            '<h2>Riscos CLT estimados para análise preventiva</h2><table border="1"><tbody>'
            f"{riscos_rows}</tbody></table>"
            '<h2>Intervalos e marcações que merecem revisão</h2><table border="1"><tbody>'
            f"{intervalos_rows}</tbody></table>"
            "</body></html>"
        )

    def exportar_dossie_funcionario_xlsx(
        self, funcionario_id: int, mes: int, ano: int
    ) -> bytes:
        dados = self.obter_dossie_mensal_funcionario(funcionario_id, mes, ano)
        if dados.get("erro"):
            return self.xlsx_bytes(
                [["Erro", dados["erro"], "", ""]],
                sheet_name="Dossie",
                title="Dossie de funcionario",
            )

        funcionario = dados["funcionario"]
        linhas: list[Any] = [["Seção", "Indicador", "Valor", "Detalhe"]]
        linhas.extend(
            [
                (
                    "Funcionário",
                    "Nome",
                    funcionario.get("nome", ""),
                    dados["periodo"]["label"],
                ),
                (
                    "Funcionário",
                    "Classificação",
                    funcionario.get("categoria", ""),
                    funcionario.get("departamento", ""),
                ),
            ]
        )
        for chave, valor in dados["resumo"].items():
            linhas.append(("Resumo", chave, valor, dados["periodo"]["label"]))
        for item in dados["ponto"]:
            linhas.append(
                (
                    "Ponto",
                    item.get("data", ""),
                    item.get("status", ""),
                    (
                        f"E1 {item.get('entrada1', '')} | S1 {item.get('saida1', '')} | "
                        f"E2 {item.get('entrada2', '')} | S2 {item.get('saida2', '')} | "
                        f"Total {item.get('total_horas', '')} | {item.get('observacao', '')}"
                    ),
                )
            )
        for item in dados["riscos_clt"]:
            linhas.append(
                (
                    "Risco CLT",
                    item.get("data", ""),
                    item.get("valor_estimado", ""),
                    f"{item.get('categoria', '')} | {item.get('descricao', '')}",
                )
            )
        for item in dados["intervalos"]:
            linhas.append(
                (
                    "Intervalos",
                    item.get("data", ""),
                    item.get("severidade", ""),
                    f"{item.get('tipo', '')} | esperado {item.get('esperado', '')} | realizado {item.get('realizado', '')}",
                )
            )
        return self.xlsx_bytes(
            linhas,
            sheet_name="Dossie Mensal",
            title=f"Dossie {mes:02d}-{ano}",
        )

    def exportar_relatorio_gerencial_mensal_html(
        self, mes: int, ano: int, filters: Filters = None
    ) -> str:
        from html import escape

        linhas = [
            "<tr>"
            f"<td>{escape(str(secao))}</td>"
            f"<td>{escape(str(nome))}</td>"
            f"<td>{escape(str(valor))}</td>"
            f"<td>{escape(str(detalhe))}</td>"
            "</tr>"
            for secao, nome, valor, detalhe in self._linhas_relatorio_gerencial_mensal(
                mes, ano, filters
            )
        ]
        return (
            '<html><head><meta charset="utf-8"></head><body>'
            f"<h1>Relatório Gerencial de Valor - {mes:02d}/{ano}</h1>"
            "<p>Documento para apresentação executiva: resume custo, risco, pendências e pontos de atenção. "
            "As informações são estimativas gerenciais e preservam o fluxo manual da empresa.</p>"
            '<table border="1">'
            "<thead><tr><th>Área</th><th>Indicador</th><th>Valor</th><th>Leitura gerencial</th></tr></thead>"
            f"<tbody>{''.join(linhas)}</tbody>"
            "</table></body></html>"
        )

    def exportar_relatorio_gerencial_mensal_xlsx(
        self, mes: int, ano: int, filters: Filters = None
    ) -> bytes:
        linhas: list[Sequence[object]] = [
            ["Área", "Indicador", "Valor", "Leitura gerencial"]
        ]
        linhas.extend(self._linhas_relatorio_gerencial_mensal(mes, ano, filters))
        return self.xlsx_bytes(
            linhas, sheet_name="Relatorio", title=f"Relatorio Gerencial {mes:02d}-{ano}"
        )

    def _linhas_relatorio_gerencial_mensal(
        self, mes: int, ano: int, filters: Filters = None
    ) -> list[tuple[str, str, object, str]]:
        dados = self.obter_inteligencia_operacional(mes, ano, filters)
        setores = self.obter_analise_setores(mes, ano, filters)["setores"]
        linhas = [
            (
                "Resumo executivo",
                "Nível de atenção trabalhista",
                dados["risco_trabalhista"]["classificacao"],
                f"Score {dados['risco_trabalhista']['score']} em escala gerencial",
            ),
            (
                "Resumo executivo",
                "Valor provável envolvido em riscos CLT",
                dados["risco_trabalhista_financeiro"]["valor_total_estimado"],
                "PJ e horistas são analisados separadamente como contratos",
            ),
            (
                "Resumo executivo",
                "Pendências para conferência manual",
                dados["checklist_fechamento"]["pendencias"],
                "Não bloqueia fechamento, assinatura ou ponto",
            ),
        ]
        for item in setores[:10]:
            linhas.append(
                (
                    "Eficiência por setor",
                    item["departamento"],
                    item["score_setor"],
                    f"Risco estimado R$ {item['risco_clt_estimado']}",
                )
            )
        for item in dados["risco_trabalhista_financeiro"]["por_categoria"]:
            linhas.append(
                (
                    "Categorias de risco CLT",
                    item["categoria"],
                    item["valor_estimado"],
                    f"{item['ocorrencias']} ocorrência(s) para revisão",
                )
            )
        for item in dados["risco_vinculo_pj"]:
            linhas.append(
                (
                    "Monitoramento PJ/Horista",
                    item["nome"],
                    item["score"],
                    ", ".join(item["sinais"]),
                )
            )
        return linhas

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
