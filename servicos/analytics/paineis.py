"""Painéis principal, RH, financeiro e operacional, consolidado mensal e comparações."""

from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any, cast

from nucleo.database import get_db
from servicos.analytics.base import AnalyticsBase
from servicos.analytics.comum import (
    AnalyticsResult,
    AnalyticsRows,
    Filters,
    FilterValue,
    SqlParams,
    _build_fato_filter_sql,
    decrypt_decimal,
)
from servicos.analytics_adicional_noturno import adicional_noturno_por_funcionario
from servicos.analytics_common import normalizar_data_base, periodo_anterior
from servicos.analytics_converters import _as_float, _as_mapping
from servicos.analytics_dashboard_financeiro import obter_dashboard_financeiro as calcular_dashboard_financeiro
from servicos.analytics_projecao_pagamento import (
    obter_projecao_pagamento_proximo_mes as calcular_projecao_pagamento_proximo_mes,
)
from servicos.cache_service import CacheManager
from servicos.kpi_service import KPIService

_kpi_hoje = cast(Callable[[], date], KPIService._hoje)
class _DashboardCacheAdapter:
    def __init__(self, cache: CacheManager) -> None:
        self._cache = cache

    def get(self, key: str) -> dict[str, object] | None:
        value: object = self._cache.get(key)
        return dict(_as_mapping(cast(object, value))) if isinstance(value, Mapping) else None

    def set(self, key: str, value: dict[str, object], *, ttl: int) -> None:
        self._cache.set(key, value, ttl=ttl)


class AnalyticsPaineis(AnalyticsBase):
    """Painéis principal, RH, financeiro e operacional, consolidado mensal e comparações."""

    def obter_projecao_pagamento_proximo_mes(
        self,
        referencia_mes: int | None = None,
        referencia_ano: int | None = None,
        filters: Filters = None,
        meses_historico: int = 3,
        as_of_date: date | datetime | None = None,
    ) -> AnalyticsResult:
        return cast(
            AnalyticsResult,
            calcular_projecao_pagamento_proximo_mes(
                self.cache,
                referencia_mes=referencia_mes,
                referencia_ano=referencia_ano,
                filters=filters,
                meses_historico=meses_historico,
                as_of_date=as_of_date,
            ),
        )

    def obter_dashboard_principal(
        self, mes: int | None = None, ano: int | None = None, filters: Filters = None
    ) -> AnalyticsResult:
        """Obter dados do dashboard principal"""
        if not mes:
            mes = datetime.now().month
        if not ano:
            ano = datetime.now().year
        filtros = self._normalize_filters(filters)

        # Tentar cache
        cache_key = f"dashboard_principal:{mes}:{ano}:{self._cache_suffix(filtros)}"
        resultado_cache = self.cache.get(cache_key)
        if resultado_cache:
            return resultado_cache

        # KPIs gerais
        kpis = KPIService.calcular_kpis_geral(mes, ano, filtros)

        # Distribuição de turnos
        turnos = KPIService.calcular_distribuicao_turnos(mes, ano, filtros)

        # Presença diária
        presenca_diaria = KPIService.calcular_presenca_diaria(mes, ano, filtros)

        # Top atrasos
        top_atrasos = KPIService.listar_top_atrasos(mes, ano, limite=5, filters=filtros)

        # Top faltas
        top_faltas = KPIService.listar_faltas_frequentes(
            mes, ano, limite=5, filters=filtros
        )

        resultado: AnalyticsResult = {
            "mes": mes,
            "ano": ano,
            "filters": filtros,
            "kpis": kpis,
            "turnos": turnos,
            "presenca_diaria": presenca_diaria,
            "top_atrasos": top_atrasos,
            "top_faltas": top_faltas,
            "data_atualizacao": datetime.now().isoformat(),
        }

        # Cachear por 5 minutos
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado

    def obter_dashboard_rh(
        self, mes: int | None = None, ano: int | None = None, filters: Filters = None
    ) -> AnalyticsResult:
        """Obter dados do dashboard de RH"""
        if not mes:
            mes = datetime.now().month
        if not ano:
            ano = datetime.now().year
        filtros = self._normalize_filters(filters)

        cache_key = f"dashboard_rh:{mes}:{ano}:{self._cache_suffix(filtros)}"
        resultado_cache = self.cache.get(cache_key)
        if resultado_cache:
            return resultado_cache

        db = get_db()
        cursor = db.cursor()

        # Obter todos os departamentos
        if filtros.get("departamento"):
            departamentos = [filtros["departamento"]]
        elif filtros.get("funcionario_id"):
            cursor.execute(
                "SELECT DISTINCT departamento FROM funcionarios WHERE ativo = 1 AND id = ?",
                (filtros["funcionario_id"],),
            )
            departamentos = [r[0] for r in cursor.fetchall()]
        else:
            cursor.execute(
                "SELECT DISTINCT departamento FROM funcionarios WHERE ativo = 1"
            )
            departamentos = [r[0] for r in cursor.fetchall()]

        # KPIs por departamento
        departamentos_kpi: AnalyticsRows = []
        for depto in departamentos:
            kpi = KPIService.calcular_kpis_departamento(
                str(depto or ""), mes, ano, filtros
            )
            if kpi:
                departamentos_kpi.append(kpi)

        # Top atrasos
        top_atrasos = KPIService.listar_top_atrasos(
            mes, ano, limite=10, filters=filtros
        )

        # Top faltas
        top_faltas = KPIService.listar_faltas_frequentes(
            mes, ano, limite=10, filters=filtros
        )

        # KPI geral
        kpi_geral = KPIService.calcular_kpis_geral(mes, ano, filtros)

        resultado: AnalyticsResult = {
            "mes": mes,
            "ano": ano,
            "filters": filtros,
            "kpi_geral": kpi_geral,
            "por_departamento": departamentos_kpi,
            "top_atrasos": top_atrasos,
            "top_faltas": top_faltas,
            "data_atualizacao": datetime.now().isoformat(),
        }

        # Cache por 5 minutos
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado

    def obter_dashboard_financeiro(
        self, mes: int | None = None, ano: int | None = None, filters: Filters = None
    ) -> AnalyticsResult:
        if not mes:
            mes = datetime.now().month
        if not ano:
            ano = datetime.now().year
        return calcular_dashboard_financeiro(
            _DashboardCacheAdapter(self.cache),
            mes,
            ano,
            filters,
            self.obter_projecao_pagamento_proximo_mes,
        )

    def obter_dashboard_operacional(
        self, mes: int | None = None, ano: int | None = None, filters: Filters = None
    ) -> AnalyticsResult:
        """Obter dados do dashboard operacional"""
        if not mes:
            mes = datetime.now().month
        if not ano:
            ano = datetime.now().year
        filtros = self._normalize_filters(filters)

        cache_key = f"dashboard_operacional:{mes}:{ano}:{self._cache_suffix(filtros)}"
        resultado_cache = self.cache.get(cache_key)
        if resultado_cache:
            return resultado_cache

        db = get_db()
        cursor = db.cursor()
        join_sql, where_sql, params = _build_fato_filter_sql(
            mes, ano, filtros
        )
        join_jornada_sql, where_jornada_sql, params_jornada = (
_build_fato_filter_sql(
                mes,
                ano,
                filtros,
                apenas_mensal=True,
                apenas_periodo_concluido=True,
            )
        )

        # Distribuição por turno
        turnos = KPIService.calcular_distribuicao_turnos(mes, ano, filtros)

        # Presença diária
        presenca_diaria = KPIService.calcular_presenca_diaria(mes, ano, filtros)

        # Produtividade por departamento
        cursor.execute(
            f"""
            SELECT f.departamento, COUNT(DISTINCT f.id) as func, COUNT(*) as dias_presentes
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON fp.funcionario_id = f.id
            {join_jornada_sql}
            WHERE {where_jornada_sql} AND fp.presente = 1
            GROUP BY f.departamento
        """,
            params_jornada,
        )
        produtividade: AnalyticsRows = []
        for r in cursor.fetchall():
            depto, func, dias = r
            filtros_departamento: dict[str, FilterValue] = {**filtros, "departamento": depto}
            presencas_esperadas = KPIService.calcular_presencas_esperadas(
                mes,
                ano,
                filtros_departamento,
            )
            eficiencia = (
                (dias / presencas_esperadas * 100) if presencas_esperadas > 0 else 0
            )
            produtividade.append(
                {
                    "departamento": depto,
                    "funcionarios": func,
                    "dias_presentes": dias,
                    "eficiencia": round(eficiencia, 2),
                    "presencas_esperadas": presencas_esperadas,
                }
            )

        # Padrão de trabalho (horários)
        cursor.execute(
            f"""
            SELECT hora_entrada, COUNT(*) as total
            FROM fato_ponto_dia
            {join_sql}
            WHERE {where_sql} AND presente = 1 AND hora_entrada IS NOT NULL
            GROUP BY hora_entrada
            ORDER BY hora_entrada
        """.replace("FROM fato_ponto_dia", "FROM fato_ponto_dia fp"),
            params,
        )
        padroes = [{"hora": r[0], "total": r[1]} for r in cursor.fetchall()]

        resultado: AnalyticsResult = {
            "mes": mes,
            "ano": ano,
            "filters": filtros,
            "turnos": turnos,
            "presenca_diaria": presenca_diaria,
            "produtividade_departamento": produtividade,
            "padroes_trabalho": padroes,
            "data_atualizacao": datetime.now().isoformat(),
        }

        # Cache por 5 minutos
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado

    def comparar_periodos(
        self,
        mes1: int,
        ano1: int,
        mes2: int,
        ano2: int,
        filters: Filters = None,
    ) -> AnalyticsResult:
        """Comparar KPIs de dois períodos"""
        filtros = self._normalize_filters(filters)
        kpi1 = KPIService.calcular_kpis_geral(mes1, ano1, filtros)
        kpi2 = KPIService.calcular_kpis_geral(mes2, ano2, filtros)

        comparacao: AnalyticsResult = {
            "periodo1": f"{mes1}/{ano1}",
            "periodo2": f"{mes2}/{ano2}",
            "filters": filtros,
            "assiduidade": {
                "p1": kpi1.get("taxa_assiduidade_geral", 0),
                "p2": kpi2.get("taxa_assiduidade_geral", 0),
                "variacao": round(
                    _as_float(kpi2.get("taxa_assiduidade_geral"))
                    - _as_float(kpi1.get("taxa_assiduidade_geral")),
                    2,
                ),
            },
            "absenteismo": {
                "p1": kpi1.get("taxa_absenteismo_geral", 0),
                "p2": kpi2.get("taxa_absenteismo_geral", 0),
                "variacao": round(
                    _as_float(kpi2.get("taxa_absenteismo_geral"))
                    - _as_float(kpi1.get("taxa_absenteismo_geral")),
                    2,
                ),
            },
            "atrasos": {
                "p1": kpi1.get("total_atrasos", 0),
                "p2": kpi2.get("total_atrasos", 0),
                "variacao": _as_float(kpi2.get("total_atrasos"))
                - _as_float(kpi1.get("total_atrasos")),
            },
            "horas_extras": {
                "p1": kpi1.get("total_horas_extras", 0),
                "p2": kpi2.get("total_horas_extras", 0),
                "variacao": round(
                    _as_float(kpi2.get("total_horas_extras"))
                    - _as_float(kpi1.get("total_horas_extras")),
                    2,
                ),
            },
        }

        return comparacao

    def obter_consolidado_mensal(
        self,
        referencia_mes: int,
        referencia_ano: int,
        limite_meses: int = 6,
        filters: Filters = None,
    ) -> AnalyticsRows:
        db = get_db()
        cursor = db.cursor()
        filtros, clauses, params = self._build_history_filter_sql(filters)
        custo_he_sql = self._sql_custo_horas_extras("fp", "f")
        valor_hora_base_sql = self._sql_valor_hora_base("f")
        jornada_valida_sql = """
            f.tipo_pagamento = 'mensal'
            AND (
                date(f.data_admissao) IS NULL
                OR date(fp.data_registro) >= date(f.data_admissao)
            )
        """

        where_clause = ["(fp.ano < ? OR (fp.ano = ? AND fp.mes <= ?))"]
        where_params: SqlParams = [referencia_ano, referencia_ano, referencia_mes]
        data_limite = KPIService.data_limite_referencia(referencia_mes, referencia_ano)
        if data_limite:
            where_clause.append("date(fp.data_registro) <= ?")
            where_params.append(data_limite.isoformat())
        elif date(referencia_ano, referencia_mes, 1) > _kpi_hoje():
            where_clause.append("date(fp.data_registro) < ?")
            where_params.append(_kpi_hoje().isoformat())
        else:
            where_clause.append("1 = 0")
        # clauses parte de ["f.ativo = 1"] — sempre não-vazio
        where_clause.extend(clauses)
        where_params.extend(params)

        cursor.execute(
            f"""
            SELECT
                fp.ano,
                fp.mes,
                COUNT(DISTINCT CASE
                    WHEN {jornada_valida_sql}
                    THEN fp.funcionario_id END
                ) as funcionarios_contexto,
                SUM(CASE
                    WHEN {jornada_valida_sql}
                     AND fp.presente = 1
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN 1 ELSE 0 END
                ) as presentes,
                SUM(CASE
                    WHEN {jornada_valida_sql}
                     AND fp.presente = 0 AND fp.tipo_dia = 'normal'
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN 1 ELSE 0 END
                ) as faltas,
                SUM(CASE
                    WHEN {jornada_valida_sql}
                     AND COALESCE(f.cnpj_terceirizado_hash, '') = ''
                     AND fp.atraso_minutos > 0
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN 1 ELSE 0 END
                ) as atrasos,
                SUM(
                    CASE
                        WHEN {jornada_valida_sql}
                        THEN COALESCE(fp.horas_extras, 0)
                        ELSE 0
                    END
                ) as horas_extras,
                SUM(CASE
                    WHEN {jornada_valida_sql} THEN ({custo_he_sql})
                    ELSE 0
                END) as custo_horas_extras,
                SUM(
                    CASE
                        WHEN {jornada_valida_sql}
                         AND fp.presente = 0 AND fp.tipo_dia = 'normal'
                         AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                         AND NOT EXISTS (
                             SELECT 1 FROM feriados fer
                             WHERE date(fer.data) = date(fp.data_registro)
                         )
                        THEN COALESCE(f.carga_horaria, 8) * ({valor_hora_base_sql})
                        ELSE 0
                    END
                ) as impacto_absenteismo
            FROM fato_ponto_dia fp
            JOIN funcionarios f ON fp.funcionario_id = f.id
            WHERE {" AND ".join(where_clause)}
            GROUP BY fp.ano, fp.mes
            ORDER BY fp.ano DESC, fp.mes DESC
            LIMIT ?
        """,
            [*where_params, limite_meses],
        )
        rows = list(cursor.fetchall())
        rows.reverse()

        vale_join_sql, vale_where_sql, vale_params = self._build_vales_filter_sql(
            referencia_mes,
            referencia_ano,
            filters,
        )
        cursor.execute(
            f"""
            SELECT fv.ano, fv.mes, fv.valor_utilizado
            FROM fato_vales fv
            {vale_join_sql}
            WHERE (fv.ano < ? OR (fv.ano = ? AND fv.mes <= ?))
              AND {vale_where_sql}
        """,
            [referencia_ano, referencia_ano, referencia_mes, *vale_params],
        )
        vales_por_periodo: dict[tuple[Any, Any], float] = {}
        for row in cursor.fetchall():
            key = (row[0], row[1])
            vales_por_periodo[key] = vales_por_periodo.get(key, 0.0) + decrypt_decimal(
                row[2]
            )

        serie: AnalyticsRows = []
        for row in rows:
            (
                ano,
                mes,
                funcionarios_contexto,
                presentes,
                faltas,
                atrasos,
                horas_extras,
                custo_he,
                impacto_absenteismo,
            ) = row
            presencas_esperadas = KPIService.calcular_presencas_esperadas(
                mes,
                ano,
                filtros,
            )
            assiduidade = (
                round((presentes or 0) / presencas_esperadas * 100, 2)
                if presencas_esperadas
                else 0.0
            )
            absenteismo = (
                round((faltas or 0) / presencas_esperadas * 100, 2)
                if presencas_esperadas
                else 0.0
            )
            custo_vales = round(vales_por_periodo.get((ano, mes), 0), 2)
            adicional_noturno = round(
                sum(adicional_noturno_por_funcionario(mes, ano, filtros).values()), 2
            )
            custo_total = round((custo_he or 0) + adicional_noturno + custo_vales, 2)
            serie.append(
                {
                    "ano": ano,
                    "mes": mes,
                    "periodo": f"{ano}-{mes:02d}",
                    "funcionarios_contexto": funcionarios_contexto or 0,
                    "presencas_esperadas": presencas_esperadas,
                    "presentes": presentes or 0,
                    "faltas": faltas or 0,
                    "atrasos": atrasos or 0,
                    "horas_extras": round(horas_extras or 0, 2),
                    "assiduidade": assiduidade,
                    "absenteismo": absenteismo,
                    "custo_horas_extras": round(custo_he or 0, 2),
                    "adicional_noturno": adicional_noturno,
                    "custo_vales": custo_vales,
                    "impacto_absenteismo": round(impacto_absenteismo or 0, 2),
                    "custo_total": custo_total,
                    "custo_total_ampliado": round(
                        custo_total + (impacto_absenteismo or 0), 2
                    ),
                }
            )

        return serie

    def obter_previsao_folha_mes_atual(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        as_of_date: date | datetime | None = None,
    ) -> AnalyticsResult:
        referencia = normalizar_data_base(as_of_date)
        financeiro = self.obter_dashboard_financeiro(mes, ano, filters)
        kpis = KPIService.calcular_kpis_geral(
            mes,
            ano,
            self._normalize_filters(filters),
            as_of_date=referencia,
        )
        dias_uteis = max(1, KPIService.calcular_dias_uteis(mes, ano))
        if referencia.year == ano and referencia.month == mes:
            dias_decorridos = KPIService.calcular_dias_uteis_referencia(
                mes,
                ano,
                as_of_date=referencia,
            )
            fator = dias_uteis / max(1, dias_decorridos)
            modo = "projecao_em_aberto"
        else:
            dias_decorridos = dias_uteis
            fator = 1
            modo = "periodo_fechado"

        indicadores_financeiros = _as_mapping(financeiro.get("indicadores"))
        vales_financeiros = _as_mapping(financeiro.get("vales"))
        custo_atual = _as_float(indicadores_financeiros.get("custo_total_periodo"))
        custo_ampliado_atual = _as_float(
            indicadores_financeiros.get("custo_total_ampliado")
        )
        return {
            "mes": mes,
            "ano": ano,
            "modo": modo,
            "dias_uteis": dias_uteis,
            "dias_uteis_decorridos": dias_decorridos,
            "fator_projecao": round(fator, 2),
            "custo_realizado": round(custo_atual, 2),
            "custo_ampliado_realizado": round(custo_ampliado_atual, 2),
            "custo_previsto_fechamento": round(custo_atual * fator, 2),
            "custo_ampliado_previsto_fechamento": round(
                custo_ampliado_atual * fator, 2
            ),
            "horas_extras_previstas": round(
                _as_float(kpis.get("total_horas_extras")) * fator, 2
            ),
            "faltas_previstas": round(_as_float(kpis.get("total_faltas")) * fator, 1),
            "vales_realizados": round(
                _as_float(vales_financeiros.get("utilizado")), 2
            ),
        }

    def obter_comparativo_mensal_detalhado(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        mes_ant, ano_ant = periodo_anterior(mes, ano)
        atual = self.obter_dashboard_financeiro(mes, ano, filters)
        anterior = self.obter_dashboard_financeiro(mes_ant, ano_ant, filters)
        kpi_atual = KPIService.calcular_kpis_geral(
            mes, ano, self._normalize_filters(filters)
        )
        kpi_anterior = KPIService.calcular_kpis_geral(
            mes_ant, ano_ant, self._normalize_filters(filters)
        )
        indicadores_atual = _as_mapping(atual.get("indicadores"))
        indicadores_anterior = _as_mapping(anterior.get("indicadores"))
        vales_atual = _as_mapping(atual.get("vales"))
        vales_anterior = _as_mapping(anterior.get("vales"))

        metricas: AnalyticsRows = []
        definicoes = [
            (
                "Assiduidade",
                _as_float(kpi_atual["taxa_assiduidade_geral"]),
                _as_float(kpi_anterior["taxa_assiduidade_geral"]),
                "%",
            ),
            (
                "Absenteismo",
                _as_float(kpi_atual["taxa_absenteismo_geral"]),
                _as_float(kpi_anterior["taxa_absenteismo_geral"]),
                "%",
            ),
            (
                "Atrasos",
                _as_float(kpi_atual["total_atrasos"]),
                _as_float(kpi_anterior["total_atrasos"]),
                "ocorrencias",
            ),
            (
                "Horas extras",
                _as_float(kpi_atual["total_horas_extras"]),
                _as_float(kpi_anterior["total_horas_extras"]),
                "h",
            ),
            (
                "Custo total",
                _as_float(indicadores_atual.get("custo_total_periodo")),
                _as_float(indicadores_anterior.get("custo_total_periodo")),
                "R$",
            ),
            (
                "Vales",
                _as_float(vales_atual.get("utilizado")),
                _as_float(vales_anterior.get("utilizado")),
                "R$",
            ),
        ]
        for nome, valor_atual, valor_anterior, unidade in definicoes:
            variacao = round((valor_atual or 0) - (valor_anterior or 0), 2)
            metricas.append(
                {
                    "nome": nome,
                    "atual": round(valor_atual or 0, 2),
                    "anterior": round(valor_anterior or 0, 2),
                    "variacao": variacao,
                    "variacao_percentual": self._pct_variacao(
                        valor_atual or 0, valor_anterior or 0
                    ),
                    "unidade": unidade,
                }
            )
        return {
            "periodo_atual": f"{ano}-{mes:02d}",
            "periodo_anterior": f"{ano_ant}-{mes_ant:02d}",
            "metricas": metricas,
        }
