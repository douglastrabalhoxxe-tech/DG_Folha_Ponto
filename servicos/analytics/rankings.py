"""Pontuação de funcionários, rankings e análise por setor."""

from typing import Any

from nucleo.database import get_db
from nucleo.field_crypto import decrypt_text
from servicos.analytics.comum import AnalyticsResult, AnalyticsRows, Filters, _build_fato_filter_sql
from servicos.analytics.documentos import AnalyticsDocumentos
from servicos.analytics.paineis import AnalyticsPaineis
from servicos.analytics_adicional_noturno import adicional_noturno_por_funcionario
from servicos.analytics_converters import _as_mapping, _as_mapping_list
from servicos.kpi_service import KPIService


class AnalyticsRankings(AnalyticsDocumentos, AnalyticsPaineis):
    """Pontuação de funcionários, rankings e análise por setor."""

    def obter_analise_setores(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        inteligencia: AnalyticsResult = {
            "risco": self.obter_risco_trabalhista_financeiro(mes, ano, filters),
            "pj": self.obter_risco_vinculo_pj(mes, ano, filters),
            "banco": self.obter_banco_horas_analytics(mes, ano, filters),
        }
        financeiro = self.obter_dashboard_financeiro(mes, ano, filters)
        horas_extras_financeiro = _as_mapping(financeiro.get("horas_extras"))
        kpis = KPIService.calcular_kpis_geral(
            mes, ano, self._normalize_filters(filters)
        )
        setores: dict[Any, dict[str, Any]] = {}
        for item in inteligencia["risco"]["por_setor"]:
            setores.setdefault(item["departamento"], {}).update(
                {
                    "departamento": item["departamento"],
                    "risco_clt_estimado": item["valor_estimado"],
                    "ocorrencias_risco": item["ocorrencias"],
                }
            )
        for item in _as_mapping_list(
            horas_extras_financeiro.get("por_departamento")
        ):
            setores.setdefault(item["departamento"], {}).update(
                {
                    "departamento": item["departamento"],
                    "horas_extras": item["horas"],
                    "custo_he": item["custo_estimado"],
                    "funcionarios": item["funcionarios"],
                }
            )
        for item in inteligencia["pj"]:
            setor = setores.setdefault(
                item["departamento"], {"departamento": item["departamento"]}
            )
            setor["pjs_monitorados"] = setor.get("pjs_monitorados", 0) + 1
            setor["risco_pj_max"] = max(setor.get("risco_pj_max", 0), item["score"])
        for item in setores.values():
            item.setdefault("risco_clt_estimado", 0.0)
            item.setdefault("ocorrencias_risco", 0)
            item.setdefault("horas_extras", 0.0)
            item.setdefault("custo_he", 0.0)
            item.setdefault("funcionarios", 0)
            item.setdefault("pjs_monitorados", 0)
            item.setdefault("risco_pj_max", 0)
            item["score_setor"] = min(
                100,
                int(
                    item["ocorrencias_risco"] * 8
                    + item["risco_clt_estimado"] // 500
                    + item["risco_pj_max"] * 0.3
                ),
            )
        return {
            "mes": mes,
            "ano": ano,
            "kpis_contexto": kpis,
            "setores": sorted(
                setores.values(),
                key=lambda item: (item["score_setor"], item["risco_clt_estimado"]),
                reverse=True,
            ),
        }

    def obter_ranking_eficiencia_setores(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        rh = self.obter_dashboard_rh(mes, ano, filters)
        financeiro = self.obter_dashboard_financeiro(mes, ano, filters)
        horas_extras_financeiro = _as_mapping(financeiro.get("horas_extras"))
        risco = self.obter_risco_trabalhista_financeiro(mes, ano, filters)
        documentos = self.obter_central_documentos_pendentes(mes, ano, filters)
        matriz_por_funcionario = {
            item["funcionario_id"]: item.get("departamento") or "Sem setor"
            for item in self.obter_matriz_clt_pj_horista(mes, ano, filters)["itens"]
        }
        setores: dict[Any, dict[str, Any]] = {}
        for item in rh["por_departamento"]:
            setores.setdefault(
                item["departamento"], {"departamento": item["departamento"]}
            ).update(
                {
                    "assiduidade": item.get("taxa_assiduidade", 0),
                    "absenteismo": item.get("taxa_absenteismo", 0),
                    "atrasos": item.get("atrasos", 0),
                    "funcionarios": item.get("total_funcionarios", 0),
                    "jornada_aplicavel": item.get("jornada_aplicavel", False),
                }
            )
        for item in _as_mapping_list(
            horas_extras_financeiro.get("por_departamento")
        ):
            setores.setdefault(
                item["departamento"], {"departamento": item["departamento"]}
            ).update(
                {
                    "horas_extras": item["horas"],
                    "custo_he": item["custo_estimado"],
                }
            )
        for item in _as_mapping_list(risco.get("por_setor")):
            setores.setdefault(
                item["departamento"], {"departamento": item["departamento"]}
            ).update(
                {
                    "risco_clt": item["valor_estimado"],
                    "ocorrencias_risco": item["ocorrencias"],
                }
            )
        for pend in documentos["itens"]:
            dept = matriz_por_funcionario.get(pend["funcionario_id"], "Sem setor")
            setores.setdefault(dept, {"departamento": dept})["documentos_pendentes"] = (
                setores.setdefault(dept, {"departamento": dept}).get(
                    "documentos_pendentes", 0
                )
                + 1
            )
        for item in setores.values():
            item.setdefault("assiduidade", 0)
            item.setdefault("absenteismo", 0)
            item.setdefault("atrasos", 0)
            item.setdefault("horas_extras", 0)
            item.setdefault("custo_he", 0)
            item.setdefault("risco_clt", 0)
            item.setdefault("ocorrencias_risco", 0)
            item.setdefault("documentos_pendentes", 0)
            item.setdefault("jornada_aplicavel", False)
            penalidade = (
                item["absenteismo"] * 1.2
                + item["atrasos"] * 1.5
                + item["ocorrencias_risco"] * 5
                + item["documentos_pendentes"] * 3
            )
            item["score_eficiencia"] = (
                round(max(0, min(100, item["assiduidade"] - penalidade)), 2)
                if item["jornada_aplicavel"]
                else None
            )
        return {
            "setores": sorted(
                setores.values(),
                key=lambda item: (
                    item["score_eficiencia"]
                    if item["score_eficiencia"] is not None
                    else -1
                ),
                reverse=True,
            )
        }

    def obter_score_funcionarios(
        self, mes: int, ano: int, filters: Filters = None, limite: int = 20
    ) -> AnalyticsRows:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        join_sql, where_sql, params = _build_fato_filter_sql(
            mes,
            ano,
            filtros,
            apenas_mensal=True,
            apenas_periodo_concluido=True,
        )
        rows = cursor.execute(
            f"""
            SELECT
                fp.funcionario_id,
                f.nome,
                f.departamento,
                f.data_admissao,
                f.cnpj_terceirizado_hash,
                COUNT(*) AS dias_com_registro,
                SUM(CASE
                    WHEN fp.presente = 1
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN 1 ELSE 0 END
                ) AS presentes,
                SUM(CASE
                    WHEN fp.presente = 0 AND fp.tipo_dia = 'normal'
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN 1 ELSE 0 END
                ) AS faltas,
                SUM(CASE
                    WHEN COALESCE(f.cnpj_terceirizado_hash, '') = ''
                     AND fp.atraso_minutos > 0
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN 1 ELSE 0 END
                ) AS atrasos,
                SUM(CASE
                    WHEN COALESCE(f.cnpj_terceirizado_hash, '') = ''
                    THEN COALESCE(fp.atraso_minutos, 0) ELSE 0 END
                ) AS minutos_atraso,
                SUM(COALESCE(fp.horas_extras, 0)) AS horas_extras,
                SUM(COALESCE(fp.duracao_horas, 0)) AS horas
            FROM fato_ponto_dia fp
            {join_sql}
            JOIN funcionarios f ON fp.funcionario_id = f.id
            WHERE {where_sql}
              AND f.tipo_pagamento = 'mensal'
            GROUP BY fp.funcionario_id, f.nome, f.departamento,
                     f.data_admissao, f.cnpj_terceirizado_hash
            """,
            params,
        ).fetchall()
        vales = self._listar_vales_por_funcionario(mes, ano, filtros)
        scores: AnalyticsRows = []
        for row in rows:
            presentes = row["presentes"] or 0
            faltas = row["faltas"] or 0
            atrasos = row["atrasos"] or 0
            horas_extras = row["horas_extras"] or 0
            dias_uteis = KPIService.calcular_dias_uteis_referencia(
                mes,
                ano,
                data_admissao=row["data_admissao"],
            )
            # filtro apenas_mensal/periodo_concluido barra admissao apos o mes;
            # fallback explicito caso a invariante mude no futuro
            assiduidade = round(presentes / dias_uteis * 100, 2) if dias_uteis > 0 else 0.0
            pontualidade_aplicavel = not bool(
                str(row["cnpj_terceirizado_hash"] or "").strip()
            )
            pontualidade = (
                round((presentes - atrasos) / max(1, presentes) * 100, 2)
                if presentes and pontualidade_aplicavel
                else None
            )
            score = 100.0
            score -= min(45, faltas * 12)
            score -= min(25, atrasos * 4)
            score -= min(15, max(0, horas_extras - 20) * 0.8)
            score -= min(
                10,
                (
                    vales.get(row["funcionario_id"], {}).get("vales", 0)
                    / max(1, vales.get(row["funcionario_id"], {}).get("salario_ref", 0))
                )
                * 20,
            )
            score = round(max(0, min(100, score)), 1)
            scores.append(
                {
                    "funcionario_id": row["funcionario_id"],
                    "nome": decrypt_text(row["nome"]),
                    "departamento": row["departamento"] or "Sem setor",
                    "score": score,
                    "classificacao": (
                        "Excelente"
                        if score >= 85
                        else (
                            "Bom"
                            if score >= 70
                            else "Atenção" if score >= 50 else "Crítico"
                        )
                    ),
                    "assiduidade": assiduidade,
                    "pontualidade": pontualidade,
                    "pontualidade_aplicavel": pontualidade_aplicavel,
                    "faltas": faltas,
                    "atrasos": atrasos,
                    "horas_extras": round(horas_extras, 2),
                    "vales": round(
                        vales.get(row["funcionario_id"], {}).get("vales", 0), 2
                    ),
                }
            )
        scores.sort(key=lambda item: item["score"])
        return scores[:limite]

    def obter_ranking_impacto_financeiro(
        self, mes: int, ano: int, filters: Filters = None, limite: int = 10
    ) -> AnalyticsRows:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        join_sql, where_sql, params = _build_fato_filter_sql(
            mes, ano, filtros
        )
        custo_he_sql = self._sql_custo_horas_extras("fp", "f")
        data_limite = KPIService.data_limite_referencia(mes, ano)
        periodo_concluido_sql = (
            f"date(fp.data_registro) <= date('{data_limite.isoformat()}')"
            if data_limite
            else "1 = 0"
        )
        jornada_valida_sql = f"""
            f.tipo_pagamento = 'mensal'
            AND (date(f.data_admissao) IS NULL
                 OR date(fp.data_registro) >= date(f.data_admissao))
            AND {periodo_concluido_sql}
        """
        rows = cursor.execute(
            f"""
            SELECT
                fp.funcionario_id,
                f.nome,
                SUM(CASE WHEN {jornada_valida_sql}
                         THEN COALESCE(fp.horas_extras, 0) ELSE 0 END) AS horas_extras,
                SUM(CASE WHEN {jornada_valida_sql}
                         THEN ({custo_he_sql}) ELSE 0 END) AS custo_he,
                SUM(CASE
                    WHEN {jornada_valida_sql}
                     AND fp.presente = 0 AND fp.tipo_dia = 'normal'
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN COALESCE(fp.duracao_horas, 0) ELSE 0 END
                ) AS faltas_horas,
                SUM(CASE
                    WHEN {jornada_valida_sql}
                     AND fp.presente = 0 AND fp.tipo_dia = 'normal'
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN 1 ELSE 0 END
                ) AS faltas_dias
            FROM fato_ponto_dia fp
            {join_sql}
            JOIN funcionarios f ON fp.funcionario_id = f.id
            WHERE {where_sql}
            GROUP BY fp.funcionario_id, f.nome
            """,
            params,
        ).fetchall()
        vales = self._listar_vales_por_funcionario(mes, ano, filtros)
        adicionais = adicional_noturno_por_funcionario(mes, ano, filtros)
        ranking: AnalyticsRows = []
        for row in rows:
            adicional = adicionais.get(row["funcionario_id"], 0.0)
            vale = vales.get(row["funcionario_id"], {}).get("vales", 0.0)
            custo_he = row["custo_he"] or 0
            custo_total = round(custo_he + adicional + vale, 2)
            ranking.append(
                {
                    "funcionario_id": row["funcionario_id"],
                    "nome": decrypt_text(row["nome"]),
                    "custo_total": custo_total,
                    "custo_horas_extras": round(custo_he, 2),
                    "adicional_noturno": adicional,
                    "vales": round(vale, 2),
                    "horas_extras": round(row["horas_extras"] or 0, 2),
                    "faltas_dias": row["faltas_dias"] or 0,
                }
            )
        ranking.sort(key=lambda item: item["custo_total"], reverse=True)
        return ranking[:limite]
