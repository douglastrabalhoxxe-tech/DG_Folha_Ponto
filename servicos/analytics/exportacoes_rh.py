"""Exportações do dossiê, do pacote mensal e do relatório gerencial."""

from collections.abc import Sequence
from typing import Any

from servicos.analytics.comum import Filters
from servicos.analytics.dossie import AnalyticsDossie
from servicos.analytics.exportacoes import AnalyticsExportacoes


class AnalyticsExportacoesRh(AnalyticsExportacoes, AnalyticsDossie):
    """Exportações do dossiê, do pacote mensal e do relatório gerencial."""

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
