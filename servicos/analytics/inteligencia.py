"""Inteligência operacional, painel executivo e checklist de fechamento."""

from collections.abc import Callable
from datetime import datetime
from typing import cast

import servicos.analytics_cockpit as analytics_cockpit
from nucleo.database import get_db
from servicos.analytics.alertas import AnalyticsAlertas
from servicos.analytics.comum import (
    AnalyticsResult,
    AnalyticsRows,
    Filters,
    _build_fato_filter_sql,
    _build_funcionario_filter_sql,
)
from servicos.analytics.justificativas import AnalyticsJustificativas
from servicos.analytics.previsoes import AnalyticsPrevisoes
from servicos.analytics.rankings import AnalyticsRankings
from servicos.analytics_common import periodo_anterior
from servicos.analytics_converters import _as_float, _as_mapping, _as_mapping_list
from servicos.analytics_risco_trabalhista import is_pj_row
from servicos.kpi_service import KPIService

montar_cockpit = cast(
    Callable[..., AnalyticsResult], analytics_cockpit.montar_cockpit
)


class AnalyticsInteligencia(
    AnalyticsRankings,
    AnalyticsAlertas,
    AnalyticsJustificativas,
    AnalyticsPrevisoes,
):
    """Inteligência operacional, painel executivo e checklist de fechamento."""

    def obter_checklist_fechamento_inteligente(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        inteligencia_base: AnalyticsResult | None = None,
    ) -> AnalyticsResult:
        inteligencia_base = inteligencia_base or {}
        risco_financeiro = inteligencia_base.get(
            "risco_trabalhista_financeiro"
        ) or self.obter_risco_trabalhista_financeiro(mes, ano, filters)
        mapa = inteligencia_base.get(
            "mapa_conformidade"
        ) or self.obter_mapa_conformidade_diario(mes, ano, filters)
        banco = inteligencia_base.get(
            "banco_horas"
        ) or self.obter_banco_horas_analytics(mes, ano, filters)
        pj = inteligencia_base.get("risco_vinculo_pj") or self.obter_risco_vinculo_pj(
            mes, ano, filters
        )
        auditoria = self.obter_auditoria_visual(
            mes,
            ano,
            filters,
            limite=None,
            apenas_ajustes_manuais=True,
        )

        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        where_sql, params = _build_funcionario_filter_sql(filtros, alias="f")
        funcionarios = cursor.execute(
            f"""
            SELECT f.id, f.nome, f.tipo_pagamento, f.assinatura_digital_ativa, f.cnpj_terceirizado_hash
            FROM funcionarios f
            WHERE {where_sql}
            """,
            params,
        ).fetchall()
        fechamento_rows = cursor.execute(
            """
            SELECT funcionario_id, status
            FROM fechamentos_mensais
            WHERE mes=? AND ano=?
            """,
            (mes, ano),
        ).fetchall()
        fechados = {row["funcionario_id"]: row["status"] for row in fechamento_rows}
        assinaturas = cursor.execute(
            """
            SELECT funcionario_id
            FROM assinaturas_espelho_ponto
            WHERE mes=? AND ano=?
            """,
            (mes, ano),
        ).fetchall()
        assinados = {row["funcionario_id"] for row in assinaturas}
        escala_rows = cursor.execute("""
            SELECT DISTINCT funcionario_id
            FROM escalas_funcionarios
            WHERE ativo = 1
            """).fetchall()
        com_escala = {row["funcionario_id"] for row in escala_rows}

        pend_assinatura = 0
        pend_fechamento = 0
        sem_escala = 0
        for row in funcionarios:
            if is_pj_row(row):
                continue
            if (
                int(row["assinatura_digital_ativa"] or 0) == 1
                and row["id"] not in assinados
            ):
                pend_assinatura += 1
            if row["id"] not in fechados:
                pend_fechamento += 1
            if row["id"] not in com_escala:
                sem_escala += 1

        itens: AnalyticsRows = [
            {
                "titulo": "Risco CLT financeiro",
                "status": (
                    "atencao" if risco_financeiro["valor_total_estimado"] else "ok"
                ),
                "valor": f"R$ {risco_financeiro['valor_total_estimado']:.2f}",
                "detalhe": f"{risco_financeiro['ocorrencias']} ocorrencia(s) estimadas.",
            },
            {
                "titulo": "Dias com conformidade em risco",
                "status": (
                    "atencao"
                    if mapa["resumo"]["risco"] or mapa["resumo"]["atencao"]
                    else "ok"
                ),
                "valor": mapa["resumo"]["risco"] + mapa["resumo"]["atencao"],
                "detalhe": "Dias sinalizados no mapa de conformidade.",
            },
            {
                "titulo": "Banco de horas",
                "status": (
                    "atencao"
                    if banco["saldo_positivo_min"] or banco["saldo_negativo_min"]
                    else "ok"
                ),
                "valor": f"+{banco['saldo_positivo_fmt']} / -{banco['saldo_negativo_fmt']}",
                "detalhe": f"{banco['ativos']} funcionario(s) com banco ativo.",
            },
            {
                "titulo": "Assinaturas pendentes",
                "status": "manual" if pend_assinatura else "ok",
                "valor": pend_assinatura,
                "detalhe": "Controle informativo; assinatura continua manual.",
            },
            {
                "titulo": "Fechamentos pendentes",
                "status": "manual" if pend_fechamento else "ok",
                "valor": pend_fechamento,
                "detalhe": "Nao bloqueia o fechamento; serve como conferencia.",
            },
            {
                "titulo": "Funcionarios sem escala formal",
                "status": "manual" if sem_escala else "ok",
                "valor": sem_escala,
                "detalhe": "Escala formal melhora a precisao dos analytics; nao e obrigatoria.",
            },
            {
                "titulo": "PJs monitorados",
                "status": (
                    "atencao" if any(item["score"] >= 35 for item in pj) else "ok"
                ),
                "valor": len(pj),
                "detalhe": "Risco contratual informativo, sem aplicar CLT automaticamente.",
            },
            {
                "titulo": "Auditoria de ajustes",
                "status": "atencao" if len(auditoria) >= 8 else "ok",
                "valor": len(auditoria),
                "detalhe": "Alteracoes de ponto registradas no periodo.",
            },
        ]
        return {
            "itens": itens,
            "pendencias": sum(1 for item in itens if item["status"] != "ok"),
            "modo": "informativo_manual",
        }

    def obter_central_impacto_jornada(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"impactos:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached
        simulador = self.obter_simulador_cenarios(mes, ano, filters)
        matriz = self.obter_matriz_clt_pj_horista(mes, ano, filters)
        risco_pj = self.obter_risco_vinculo_pj(mes, ano, filters)
        auditoria = self.obter_auditoria_visual(mes, ano, filters, limite=80)
        intervalos = self.obter_mapa_intervalos(mes, ano, filters)
        previsao = self.obter_previsao_folha_mes_atual(mes, ano, filters)
        documentos = self.obter_central_documentos_pendentes(mes, ano, filters)
        risco_financeiro = self.obter_risco_trabalhista_financeiro(mes, ano, filters)
        resultado: AnalyticsResult = {
            "mes": mes,
            "ano": ano,
            "simulador_jornada": simulador,
            "matriz_clt_pj_horista": matriz,
            "risco_vinculo_pj": risco_pj,
            "auditoria_alteracoes": auditoria,
            "mapa_intervalos": intervalos,
            "previsao_fechamento": previsao,
            "documentos_pendentes": documentos,
            "risco_trabalhista_financeiro": risco_financeiro,
        }
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado

    def obter_comparador_mensal_automatico(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        mes_ant, ano_ant = periodo_anterior(mes, ano)
        atual = self.obter_dashboard_executivo(mes, ano, filters)
        anterior = self.obter_dashboard_executivo(mes_ant, ano_ant, filters)
        risco_atual = atual["inteligencia"]["risco_trabalhista_financeiro"][
            "valor_total_estimado"
        ]
        risco_anterior = anterior["inteligencia"]["risco_trabalhista_financeiro"][
            "valor_total_estimado"
        ]
        metricas = [
            (
                "Assiduidade",
                atual["kpis"]["taxa_assiduidade_geral"],
                anterior["kpis"]["taxa_assiduidade_geral"],
                "p.p.",
                False,
            ),
            (
                "Absenteismo",
                atual["kpis"]["taxa_absenteismo_geral"],
                anterior["kpis"]["taxa_absenteismo_geral"],
                "p.p.",
                True,
            ),
            (
                "Horas extras",
                atual["kpis"]["total_horas_extras"],
                anterior["kpis"]["total_horas_extras"],
                "h",
                True,
            ),
            (
                "Custo ampliado",
                atual["financeiro"]["indicadores"]["custo_total_ampliado"],
                anterior["financeiro"]["indicadores"]["custo_total_ampliado"],
                "R$",
                True,
            ),
            ("Passivo CLT estimado", risco_atual, risco_anterior, "R$", True),
        ]
        saida: AnalyticsRows = []
        for nome, valor_atual, valor_anterior, unidade, menor_melhor in metricas:
            variacao = round((valor_atual or 0) - (valor_anterior or 0), 2)
            melhorou = variacao < 0 if menor_melhor else variacao > 0
            saida.append(
                {
                    "nome": nome,
                    "atual": valor_atual,
                    "anterior": valor_anterior,
                    "variacao": variacao,
                    "unidade": unidade,
                    "tendencia": (
                        "melhorou" if melhorou else "piorou" if variacao else "estavel"
                    ),
                }
            )
        return {
            "periodo_atual": f"{mes:02d}/{ano}",
            "periodo_anterior": f"{mes_ant:02d}/{ano_ant}",
            "metricas": saida,
        }

    def obter_analytics_complementares(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        alertas: AnalyticsRows | None = None,
        risco_financeiro: AnalyticsResult | None = None,
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        alertas = (
            alertas
            if alertas is not None
            else self.obter_alertas_inteligentes(mes, ano, filtros)
        )
        risco_financeiro = risco_financeiro or self.obter_risco_trabalhista_financeiro(
            mes, ano, filtros
        )
        join_sql, where_sql, params = _build_fato_filter_sql(
            mes, ano, filtros
        )

        where_func, params_func = _build_funcionario_filter_sql(
            filtros, alias="f"
        )
        total_funcionarios = (
            cursor.execute(
                f"SELECT COUNT(*) FROM funcionarios f WHERE {where_func}",
                params_func,
            ).fetchone()[0]
            or 0
        )
        funcionarios_com_ponto = (
            cursor.execute(
                f"""
            SELECT COUNT(DISTINCT fp.funcionario_id)
            FROM fato_ponto_dia fp
            {join_sql}
            WHERE {where_sql}
            """,
                params,
            ).fetchone()[0]
            or 0
        )
        dias_com_ponto = (
            cursor.execute(
                f"""
            SELECT COUNT(*)
            FROM fato_ponto_dia fp
            {join_sql}
            WHERE {where_sql}
            """,
                params,
            ).fetchone()[0]
            or 0
        )

        incompletos = sum(
            1 for item in alertas if item["tipo"] == "registro_incompleto"
        )
        cobertura = round(funcionarios_com_ponto / max(1, total_funcionarios) * 100, 2)
        qualidade = max(0, 100 - min(45, incompletos * 7) - (100 - cobertura) * 0.35)

        total_risco = _as_float(risco_financeiro.get("valor_total_estimado"))
        risco_por_funcionario = _as_mapping_list(
            risco_financeiro.get("por_funcionario")
        )
        top3 = sum(
            _as_float(item.get("valor_estimado"))
            for item in risco_por_funcionario[:3]
        )
        concentracao = round(top3 / total_risco * 100, 2) if total_risco else 0.0

        consolidado = self.obter_consolidado_mensal(mes, ano, 6, filtros)
        if len(consolidado) >= 2:
            primeiro = consolidado[0]
            ultimo = consolidado[-1]
            tendencia_custo = self._pct_variacao(
                ultimo["custo_total_ampliado"], primeiro["custo_total_ampliado"]
            )
            tendencia_abs = round(ultimo["absenteismo"] - primeiro["absenteismo"], 2)
        else:
            tendencia_custo = 0.0
            tendencia_abs = 0.0

        return {
            "qualidade_dados": {
                "score": round(qualidade, 1),
                "cobertura_funcionarios": cobertura,
                "funcionarios_com_ponto": funcionarios_com_ponto,
                "funcionarios_ativos": total_funcionarios,
                "registros_consolidados": dias_com_ponto,
                "registros_incompletos_alertados": incompletos,
            },
            "concentracao_risco": {
                "top3_percentual": concentracao,
                "classificacao": (
                    "Alta"
                    if concentracao >= 70
                    else "Moderada" if concentracao >= 40 else "Distribuida"
                ),
                "valor_top3": round(top3, 2),
            },
            "tendencia_recente": {
                "custo_ampliado_percentual": tendencia_custo,
                "absenteismo_pontos_percentuais": tendencia_abs,
                "meses_analisados": len(consolidado),
            },
            "curva_abc_risco": _as_mapping_list(
                risco_financeiro.get("por_categoria")
            )[:5],
        }

    def obter_inteligencia_operacional(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        alertas = self.obter_alertas_inteligentes(mes, ano, filters)
        risco_financeiro = self.obter_risco_trabalhista_financeiro(mes, ano, filters)
        mapa_conformidade = self.obter_mapa_conformidade_diario(mes, ano, filters)
        risco_pj = self.obter_risco_vinculo_pj(mes, ano, filters)
        banco_horas = self.obter_banco_horas_analytics(mes, ano, filters)
        simulador = self.obter_simulador_cenarios(mes, ano, filters)
        auditoria_visual = self.obter_auditoria_visual(mes, ano, filters)
        checklist = self.obter_checklist_fechamento_inteligente(
            mes,
            ano,
            filters,
            inteligencia_base={
                "risco_trabalhista_financeiro": risco_financeiro,
                "mapa_conformidade": mapa_conformidade,
                "risco_vinculo_pj": risco_pj,
                "banco_horas": banco_horas,
                "auditoria_visual": auditoria_visual,
            },
        )
        criticos = sum(1 for item in alertas if item["severidade"] == "critical")
        warnings = sum(1 for item in alertas if item["severidade"] == "warning")
        risco_score = min(
            100,
            criticos * 22
            + warnings * 9
            + max(0, len(alertas) - criticos - warnings) * 3
            + min(
                25,
                int(_as_float(risco_financeiro.get("valor_total_estimado")) // 1000),
            ),
        )
        risco_label = (
            "Alto"
            if risco_score >= 70
            else "Moderado" if risco_score >= 35 else "Controlado"
        )
        return {
            "alertas": alertas,
            "risco_trabalhista": {
                "score": risco_score,
                "classificacao": risco_label,
                "criticos": criticos,
                "atencao": warnings,
                "total_alertas": len(alertas),
                "valor_estimado": risco_financeiro["valor_total_estimado"],
                "ocorrencias_financeiras": risco_financeiro["ocorrencias"],
            },
            "risco_trabalhista_financeiro": risco_financeiro,
            "scores_funcionarios": self.obter_score_funcionarios(mes, ano, filters),
            "previsao_folha_mes_atual": self.obter_previsao_folha_mes_atual(
                mes, ano, filters
            ),
            "ranking_impacto_financeiro": self.obter_ranking_impacto_financeiro(
                mes, ano, filters
            ),
            "comparativo_mensal": self.obter_comparativo_mensal_detalhado(
                mes, ano, filters
            ),
            "auditoria_visual": auditoria_visual,
            "mapa_conformidade": mapa_conformidade,
            "risco_vinculo_pj": risco_pj,
            "banco_horas": banco_horas,
            "simulador_cenarios": simulador,
            "checklist_fechamento": checklist,
            "analise_setores": self.obter_analise_setores(mes, ano, filters),
            "tendencias_preditivas": self.obter_tendencias_preditivas(
                mes, ano, filters
            ),
            "regras_trabalhistas": self.obter_regras_trabalhistas(),
            "escalas_formais": self.listar_escalas_formais(filters),
            "justificativas": self.listar_justificativas(mes, ano, filters),
            "analytics_avancados": self.obter_analytics_complementares(
                mes,
                ano,
                filters,
                alertas=alertas,
                risco_financeiro=risco_financeiro,
            ),
        }

    def obter_dashboard_executivo(
        self, mes: int | None = None, ano: int | None = None, filters: Filters = None
    ) -> AnalyticsResult:
        if not mes:
            mes = datetime.now().month
        if not ano:
            ano = datetime.now().year
        filtros = self._normalize_filters(filters)

        cache_key = f"dashboard_executivo:{mes}:{ano}:{self._cache_suffix(filtros)}"
        resultado_cache = self.cache.get(cache_key)
        if resultado_cache:
            return resultado_cache

        periodo_anterior_mes, periodo_anterior_ano = periodo_anterior(mes, ano)

        kpis = KPIService.calcular_kpis_geral(mes, ano, filtros)
        financeiro = self.obter_dashboard_financeiro(mes, ano, filtros)
        financeiro_anterior = self.obter_dashboard_financeiro(
            periodo_anterior_mes, periodo_anterior_ano, filtros
        )
        comparacao = self.comparar_periodos(
            periodo_anterior_mes, periodo_anterior_ano, mes, ano, filtros
        )
        consolidado = self.obter_consolidado_mensal(mes, ano, 6, filtros)
        previsao = self.prever_absenteismo_e_custos_sazonal(mes, ano, filtros)
        projecao_pagamento = financeiro.get("projecao_pagamento")
        inteligencia = self.obter_inteligencia_operacional(mes, ano, filtros)

        indicadores_atuais = _as_mapping(financeiro.get("indicadores"))
        indicadores_anteriores = _as_mapping(
            financeiro_anterior.get("indicadores")
        )
        custo_atual = _as_float(indicadores_atuais.get("custo_total_periodo"))
        custo_anterior = _as_float(
            indicadores_anteriores.get("custo_total_periodo")
        )
        custo_ampliado_atual = _as_float(
            indicadores_atuais.get("custo_total_ampliado")
        )
        custo_ampliado_anterior = _as_float(
            indicadores_anteriores.get("custo_total_ampliado")
        )
        variacao_custo = round(custo_atual - custo_anterior, 2)
        variacao_custo_pct = round(
            (variacao_custo / custo_anterior * 100) if custo_anterior else 0,
            2,
        )
        variacao_custo_ampliado = round(
            custo_ampliado_atual - custo_ampliado_anterior, 2
        )

        indicadores_financeiros: AnalyticsResult = {
            "custo_total_periodo": custo_atual,
            "custo_total_periodo_anterior": custo_anterior,
            "variacao_custo_total": variacao_custo,
            "variacao_custo_total_percentual": variacao_custo_pct,
            "custo_total_ampliado": custo_ampliado_atual,
            "custo_total_ampliado_anterior": custo_ampliado_anterior,
            "variacao_custo_total_ampliado": variacao_custo_ampliado,
            "custo_medio_por_funcionario": indicadores_atuais.get(
                "custo_medio_por_funcionario", 0
            ),
            "custo_he_por_funcionario": indicadores_atuais.get(
                "custo_he_por_funcionario", 0
            ),
            "indice_utilizacao_vales": indicadores_atuais.get(
                "indice_utilizacao_vales", 0
            ),
            "impacto_absenteismo_estimado": indicadores_atuais.get(
                "impacto_absenteismo_estimado", 0
            ),
            "share_horas_extras": indicadores_atuais.get("share_horas_extras", 0),
        }

        resultado: AnalyticsResult = {
            "mes": mes,
            "ano": ano,
            "filters": filtros,
            "kpis": kpis,
            "financeiro": financeiro,
            "financeiro_periodo_anterior": financeiro_anterior,
            "indicadores_financeiros": indicadores_financeiros,
            "comparacao": comparacao,
            "consolidado_mensal": consolidado,
            "previsao": previsao,
            "projecao_pagamento": projecao_pagamento,
            "inteligencia": inteligencia,
            "frescor_dados": self.obter_frescor_analytics(),
            "data_atualizacao": datetime.now().isoformat(),
        }
        resultado["cockpit"] = montar_cockpit(
            self,
            mes,
            ano,
            filtros,
            kpis,
            financeiro,
            comparacao,
            previsao,
        )

        self.cache.set(cache_key, resultado, ttl=300)
        return resultado
