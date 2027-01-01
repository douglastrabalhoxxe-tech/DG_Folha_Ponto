"""Dossiê do funcionário, linha do tempo e pacote mensal de auditoria."""

from datetime import datetime

from nucleo.database import get_db
from nucleo.field_crypto import decrypt_text
from servicos.analytics.comum import (
    AnalyticsResult,
    AnalyticsRows,
    Filters,
    _build_funcionario_filter_sql,
    decrypt_decimal,
)
from servicos.analytics.inteligencia import AnalyticsInteligencia
from servicos.analytics_common import periodo_anterior
from servicos.analytics_converters import _as_float, _as_mapping
from servicos.analytics_risco_trabalhista import is_pj_row


class AnalyticsDossie(AnalyticsInteligencia):
    """Dossiê do funcionário, linha do tempo e pacote mensal de auditoria."""

    def obter_dossie_mensal_funcionario(
        self, funcionario_id: int, mes: int, ano: int
    ) -> AnalyticsResult:
        db = get_db()
        func = db.execute(
            "SELECT * FROM funcionarios WHERE id=?", (funcionario_id,)
        ).fetchone()
        if not func:
            return {
                "erro": "Funcionario nao encontrado",
                "funcionario_id": funcionario_id,
            }
        filtros = {"funcionario_id": funcionario_id}
        rows = self._listar_registros_ponto_periodo(mes, ano, filtros)
        aplica_calculo_mensal = str(func["tipo_pagamento"] or "").lower() == "mensal"
        pontualidade_aplicavel = aplica_calculo_mensal and not bool(
            str(func["cnpj_terceirizado_hash"] or "").strip()
        )
        total_horas = round(sum(float(row["total_horas"] or 0) for row in rows), 2)
        total_extras = (
            round(
                sum(
                    float(row["horas_extras"] or 0)
                    + float(row["horas_extras_100"] or 0)
                    for row in rows
                ),
                2,
            )
            if aplica_calculo_mensal
            else 0.0
        )
        faltas = (
            sum(
                1
                for row in rows
                if str(row["status_dia"] or "").lower() == "falta"
                or float(row["total_horas"] or 0) <= 0
            )
            if aplica_calculo_mensal
            else 0
        )
        matriz = self.obter_matriz_clt_pj_horista(mes, ano, filtros)["itens"]
        risco_financeiro = self.obter_risco_trabalhista_financeiro(mes, ano, filtros)
        risco_pj = self.obter_risco_vinculo_pj(mes, ano, filtros)
        intervalos = self.obter_mapa_intervalos(mes, ano, filtros)
        vales = db.execute(
            """
            SELECT data, valor, descricao
            FROM vales
            WHERE funcionario_id=? AND mes_desconto=? AND ano_desconto=?
            ORDER BY data
            """,
            (funcionario_id, mes, ano),
        ).fetchall()
        vales_itens: AnalyticsRows = [
            {
                "data": row["data"],
                "valor": decrypt_decimal(row["valor"]),
                "descricao": decrypt_text(row["descricao"] or ""),
            }
            for row in vales
        ]
        return {
            "funcionario": {
                "id": func["id"],
                "nome": decrypt_text(func["nome"]),
                "cargo": func["cargo"] or "",
                "departamento": func["departamento"] or "Sem setor",
                "tipo_pagamento": func["tipo_pagamento"] or "hora",
                "categoria": (
                    matriz[0]["categoria"]
                    if matriz
                    else ("Horista/PJ" if is_pj_row(func) else "CLT")
                ),
                "jornada_aplicavel": aplica_calculo_mensal,
                "calculo_mensal_aplicavel": aplica_calculo_mensal,
                "pontualidade_aplicavel": pontualidade_aplicavel,
            },
            "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
            "resumo": {
                "dias_com_ponto": len(rows),
                "total_horas": total_horas,
                "horas_extras": total_extras,
                "faltas": faltas,
                "vales": round(sum(_as_float(item["valor"]) for item in vales_itens), 2),
                "risco_clt_estimado": risco_financeiro["valor_total_estimado"],
                "risco_pj_score": risco_pj[0]["score"] if risco_pj else 0,
                "ocorrencias_intervalo": intervalos["resumo"]["ocorrencias"],
            },
            "ponto": [
                {
                    "data": row["data"],
                    "status": (
                        row["status_dia"]
                        if aplica_calculo_mensal
                        else (
                            "Trabalho"
                            if float(row["total_horas"] or 0) > 0
                            else "Sem horas registradas"
                        )
                    ),
                    "entrada1": row["entrada1"],
                    "saida1": row["saida1"],
                    "entrada2": row["entrada2"],
                    "saida2": row["saida2"],
                    "entrada3": row["entrada3"],
                    "saida3": row["saida3"],
                    "total_horas": row["total_horas"],
                    "observacao": decrypt_text(row["observacao"] or ""),
                }
                for row in rows
            ],
            "vales": vales_itens,
            "justificativas": self.listar_justificativas(mes, ano, filtros),
            "auditoria": self.obter_auditoria_visual(mes, ano, filtros, limite=30),
            "riscos_clt": risco_financeiro["detalhes"],
            "risco_pj": risco_pj,
            "intervalos": intervalos["ocorrencias"],
            "linha_tempo": self.obter_linha_tempo_funcionario(
                funcionario_id, mes, ano, limite_meses=6
            )["linha_tempo"],
        }

    def obter_pacote_mensal_auditoria(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        db = get_db()
        where_func, params_func = _build_funcionario_filter_sql(
            filtros, alias="f"
        )
        funcionarios = db.execute(
            f"""
            SELECT id, nome, cargo, departamento, tipo_pagamento, cnpj_terceirizado_hash
            FROM funcionarios f
            WHERE {where_func}
            ORDER BY ordem_nome(nome)
            """,
            params_func,
        ).fetchall()
        ponto_rows = self._listar_registros_ponto_periodo(mes, ano, filtros)
        documentos = self.obter_central_documentos_pendentes(mes, ano, filtros)
        alertas = self.obter_central_alertas_inteligentes(mes, ano, filtros)
        decisoes = self.listar_decisoes_alertas(mes, ano)
        auditoria = self.obter_auditoria_visual(mes, ano, filtros, limite=100)
        justificativas = self.listar_justificativas(mes, ano, filtros)

        ponto: AnalyticsRows = []
        for row in ponto_rows:
            jornada_aplicavel = str(row["tipo_pagamento"] or "").lower() == "mensal"
            pontualidade_aplicavel = jornada_aplicavel and not bool(
                str(row["cnpj_terceirizado_hash"] or "").strip()
            )
            ponto.append(
                {
                    "funcionario_id": row["funcionario_id"],
                    "funcionario": decrypt_text(row["nome"]),
                    "departamento": row["departamento"] or "Sem setor",
                    "data": row["data"],
                    "status": (
                        row["status_dia"]
                        if jornada_aplicavel
                        else (
                            "Trabalho"
                            if float(row["total_horas"] or 0) > 0
                            else "Sem horas registradas"
                        )
                    ),
                    "entrada1": row["entrada1"],
                    "saida1": row["saida1"],
                    "entrada2": row["entrada2"],
                    "saida2": row["saida2"],
                    "entrada3": row["entrada3"],
                    "saida3": row["saida3"],
                    "total_horas": round(float(row["total_horas"] or 0), 2),
                    "horas_extras": (
                        round(
                            float(row["horas_extras"] or 0)
                            + float(row["horas_extras_100"] or 0),
                            2,
                        )
                        if jornada_aplicavel
                        else 0.0
                    ),
                    "horas_falta": (
                        round(float(row["horas_falta"] or 0), 2)
                        if jornada_aplicavel
                        else 0.0
                    ),
                    "jornada_aplicavel": jornada_aplicavel,
                    "pontualidade_aplicavel": pontualidade_aplicavel,
                    "observacao": decrypt_text(row["observacao"] or ""),
                }
            )

        dossies: AnalyticsRows = []
        for row in funcionarios:
            dados = self.obter_dossie_mensal_funcionario(row["id"], mes, ano)
            if dados.get("erro"):
                continue
            dossies.append(
                {
                    "funcionario_id": row["id"],
                    "funcionario": dados["funcionario"]["nome"],
                    "cargo": dados["funcionario"]["cargo"],
                    "departamento": dados["funcionario"]["departamento"],
                    "categoria": dados["funcionario"]["categoria"],
                    "resumo": dados["resumo"],
                    "justificativas": len(dados["justificativas"]),
                    "auditoria": len(dados["auditoria"]),
                    "riscos_clt": len(dados["riscos_clt"]),
                    "intervalos": len(dados["intervalos"]),
                }
            )

        resumo: AnalyticsResult = {
            "funcionarios": len(dossies),
            "registros_ponto": len(ponto),
            "horas_total": round(sum(item["total_horas"] for item in ponto), 2),
            "horas_extras": round(sum(item["horas_extras"] for item in ponto), 2),
            "faltas": sum(
                1
                for item in ponto
                if item["jornada_aplicavel"]
                and str(item["status"] or "").lower() == "falta"
            ),
            "documentos_pendentes": documentos["resumo"]["pendencias"],
            "alertas": alertas["resumo"]["total"],
            "alertas_tratados": alertas["resumo"]["tratados"],
            "decisoes_manuais": len(decisoes),
            "alteracoes_auditadas": len(auditoria),
            "justificativas": len(justificativas),
        }
        cobertura: dict[str, bool] = {
            "tem_ponto": resumo["registros_ponto"] > 0,
            "tem_dossies": resumo["funcionarios"] > 0,
            "tem_alertas": resumo["alertas"] > 0,
            "tem_auditoria": resumo["alteracoes_auditadas"] > 0,
            "tem_documentos": True,
        }
        checklist: AnalyticsRows = [
            {
                "item": "Dossies mensais",
                "status": "ok" if cobertura["tem_dossies"] else "pendente",
                "total": resumo["funcionarios"],
            },
            {
                "item": "Ponto consolidado",
                "status": "ok" if cobertura["tem_ponto"] else "pendente",
                "total": resumo["registros_ponto"],
            },
            {
                "item": "Alertas inteligentes",
                "status": "ok" if cobertura["tem_alertas"] else "sem_alertas",
                "total": resumo["alertas"],
            },
            {
                "item": "Decisoes manuais",
                "status": "ok" if resumo["decisoes_manuais"] else "sem_decisoes",
                "total": resumo["decisoes_manuais"],
            },
            {
                "item": "Alteracoes auditadas",
                "status": "ok" if cobertura["tem_auditoria"] else "sem_alteracoes",
                "total": resumo["alteracoes_auditadas"],
            },
            {
                "item": "Documentos pendentes",
                "status": "pendente" if resumo["documentos_pendentes"] else "ok",
                "total": resumo["documentos_pendentes"],
            },
        ]
        return {
            "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
            "filters": filtros,
            "resumo": resumo,
            "checklist": checklist,
            "dossies": dossies,
            "ponto": ponto,
            "alertas": alertas["alertas"],
            "decisoes": decisoes,
            "auditoria": auditoria,
            "documentos_pendentes": documentos["itens"],
            "justificativas": justificativas,
            "gerado_em": datetime.now().isoformat(),
            "observacao": (
                "Pacote mensal para conferencia e evidencia manual. "
                "Nao substitui assinatura, fechamento contabil ou validacao juridica."
            ),
        }

    def obter_linha_tempo_funcionario(
        self,
        funcionario_id: int,
        mes: int | None = None,
        ano: int | None = None,
        limite_meses: int = 6,
    ) -> AnalyticsResult:
        if not mes:
            mes = datetime.now().month
        if not ano:
            ano = datetime.now().year
        consolidado: AnalyticsRows = []
        atual_mes, atual_ano = mes, ano
        for _ in range(max(1, limite_meses)):
            dados = self.obter_inteligencia_operacional(
                atual_mes, atual_ano, {"funcionario_id": funcionario_id}
            )
            financeiro = self.obter_dashboard_financeiro(
                atual_mes, atual_ano, {"funcionario_id": funcionario_id}
            )
            indicadores_financeiros = _as_mapping(financeiro.get("indicadores"))
            consolidado.append(
                {
                    "periodo": f"{atual_ano}-{atual_mes:02d}",
                    "risco_clt": dados["risco_trabalhista_financeiro"][
                        "valor_total_estimado"
                    ],
                    "alertas": len(dados["alertas"]),
                    "custo_total": indicadores_financeiros.get(
                        "custo_total_periodo", 0
                    ),
                    "banco_horas": dados["banco_horas"],
                    "assinaturas_pendentes": [
                        item
                        for item in dados["checklist_fechamento"]["itens"]
                        if item["titulo"] == "Assinaturas pendentes"
                    ][0]["valor"],
                }
            )
            atual_mes, atual_ano = periodo_anterior(atual_mes, atual_ano)
        consolidado.reverse()
        return {"funcionario_id": funcionario_id, "linha_tempo": consolidado}
