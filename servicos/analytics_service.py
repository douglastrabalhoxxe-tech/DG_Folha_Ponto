"""
Analytics Service - Serviço principal de analytics e inteligência de negócio
Integra KPIs, alertas e relatórios em um único lugar
"""

import calendar
import json
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from typing import Any, Protocol, cast

import servicos.analytics_cockpit as analytics_cockpit
import servicos.analytics_forecast_freshness as forecast_freshness
import servicos.analytics_profitability as profitability
from modelos.analytics_model import AnalyticsModel
from nucleo import field_crypto
from nucleo.access_scope import can_access_employee, resolve_employee_scope
from nucleo.database import get_db
from nucleo.documentos_vinculo import registrar_vinculo
from nucleo.field_crypto import decrypt_text
from servicos.analytics_adicional_noturno import adicional_noturno_por_funcionario
from servicos.analytics_anomalias_service import (
    AnalyticsServiceProtocol,
)
from servicos.analytics_anomalias_service import (
    obter_analise_anomalias as calcular_analise_anomalias,
)
from servicos.analytics_cache import (
    invalidar_cache_analytics as invalidar_caches_derivados,
)
from servicos.analytics_comercial import (
    ImplantacaoPrecificacao,
    PlanoPrecificacao,
    SuportePrecificacao,
    fator_complexidade_precificacao,
    implantacao_precificacao,
    plano_recomendado_precificacao,
    suporte_precificacao,
    valor_unitario_precificacao,
)
from servicos.analytics_common import (
    formatar_periodo,
    media_ponderada,
    mes_em_aberto,
    normalizar_data_base,
    periodo_anterior,
    periodo_seguinte,
)
from servicos.analytics_converters import (
    _as_float,
    _as_int,
    _as_mapping,
    _as_mapping_list,
)
from servicos.analytics_dashboard_financeiro import (
    obter_dashboard_financeiro as calcular_dashboard_financeiro,
)
from servicos.analytics_forecast_freshness import (
    listar_premissas_cenarios,
    registrar_inicio_sincronizacao,
)
from servicos.analytics_projecao_pagamento import (
    Funcionario,
    HistoricoPagamento,
    ProjecaoFuncionario,
    calcular_valor_bruto_mensalista,
    carregar_historico_pagamento,
    listar_funcionarios_para_projecao,
    montar_projecao_funcionario,
)
from servicos.analytics_projecao_pagamento import (
    obter_projecao_pagamento_proximo_mes as calcular_projecao_pagamento_proximo_mes,
)
from servicos.analytics_risco_trabalhista import (
    RiscoAgregado,
    add_risco_bucket,
    intervalo_intrajornada_minutos,
    is_pj_row,
    time_to_minutes,
    valor_hora_funcionario,
)
from servicos.analytics_risco_trabalhista import (
    obter_risco_trabalhista_financeiro as calcular_risco_trabalhista_financeiro,
)
from servicos.analytics_workflow_service import AnalyticsWorkflowService, Meta
from servicos.cache_service import CacheManager
from servicos.jornada_service import resumo_jornada_funcionario
from servicos.kpi_service import KPIService

type FilterValue = int | str
type Filters = Mapping[str, FilterValue] | None
type SqlValue = None | bool | int | float | str | bytes
type SqlParams = list[SqlValue]
# Os retornos deste agregador formam documentos JSON heterogêneos consumidos
# pelas rotas. ``Any`` fica deliberadamente contido nesta fronteira dinâmica;
# entradas escalares e operações internas continuam tipadas e normalizadas.
type AnalyticsResult = dict[str, Any]
type AnalyticsRows = list[AnalyticsResult]
type AnalyticsResponse = AnalyticsResult | AnalyticsRows
type Record = Mapping[str, Any]
type Payload = Mapping[str, object]


class _BuildFatoFilter(Protocol):
    def __call__(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        alias: str = "fp",
        apenas_mensal: bool = False,
        apenas_horario_fixo: bool = False,
        apenas_periodo_concluido: bool = False,
        as_of_date: date | datetime | None = None,
    ) -> tuple[str, str, list[int | str]]: ...


class _BuildFuncionarioFilter(Protocol):
    def __call__(
        self,
        filters: Filters = None,
        alias: str = "f",
        apenas_mensal: bool = False,
        apenas_horario_fixo: bool = False,
    ) -> tuple[str, list[int | str]]: ...


_build_fato_filter_sql = cast(
    _BuildFatoFilter, KPIService._build_fato_filter_sql
)
_build_funcionario_filter_sql = cast(
    _BuildFuncionarioFilter, KPIService._build_funcionario_filter_sql
)
_kpi_hoje = cast(Callable[[], date], KPIService._hoje)
_model_rebuild = cast(
    Callable[[], AnalyticsResult],
    AnalyticsModel.sincronizar_operacao_para_analytics,
)
_model_sync_funcionario_periodo = cast(
    Callable[[int, int, int], AnalyticsResult],
    AnalyticsModel.sincronizar_funcionario_periodo,
)
_model_sync_funcionario = cast(
    Callable[[int], AnalyticsResult], AnalyticsModel.sincronizar_funcionario
)
_model_sync_periodo = cast(
    Callable[[int, int], AnalyticsResult], AnalyticsModel.sincronizar_periodo
)

decrypt_decimal = cast(
    Callable[[object], float], field_crypto.decrypt_decimal
)
decrypt_json_text = cast(
    Callable[[object], str | None], field_crypto.decrypt_json_text
)
enriquecer_forecast_confiavel = cast(
    Callable[..., AnalyticsResult],
    forecast_freshness.enriquecer_forecast,
)
listar_snapshots_forecast = cast(
    Callable[..., AnalyticsRows], forecast_freshness.listar_snapshots
)
obter_frescor_dados = cast(
    Callable[..., AnalyticsResult], forecast_freshness.obter_frescor_dados
)
registrar_fim_sincronizacao = cast(
    Callable[..., AnalyticsResult],
    forecast_freshness.registrar_fim_sincronizacao,
)
salvar_premissas_cenarios = cast(
    Callable[..., AnalyticsRows],
    forecast_freshness.salvar_premissas_cenarios,
)
calcular_painel_lucratividade = cast(
    Callable[..., AnalyticsResult],
    profitability.calcular_painel_lucratividade,
)
desativar_cliente_receita = cast(
    Callable[..., AnalyticsResult | None],
    profitability.desativar_cliente,
)
desativar_contrato_receita = cast(
    Callable[..., AnalyticsResult | None],
    profitability.desativar_contrato,
)
listar_clientes_receita = cast(
    Callable[..., AnalyticsRows], profitability.listar_clientes
)
listar_contratos_receita = cast(
    Callable[..., AnalyticsRows], profitability.listar_contratos
)
obter_cliente_receita = cast(
    Callable[..., AnalyticsResult | None], profitability.obter_cliente
)
obter_contrato_receita = cast(
    Callable[..., AnalyticsResult | None], profitability.obter_contrato
)
salvar_cliente_receita = cast(
    Callable[..., AnalyticsResult | None], profitability.salvar_cliente
)
salvar_contrato_receita = cast(
    Callable[..., AnalyticsResult | None], profitability.salvar_contrato
)
montar_cockpit = cast(
    Callable[..., AnalyticsResult], analytics_cockpit.montar_cockpit
)


# _as_mapping, _as_mapping_list, _as_float e _as_int foram extraidos para
# servicos/analytics_converters.py (Lote G, 2026-12-02) e sao reexportados
# pelo import acima, preservando a API publica deste modulo.


class _DashboardCacheAdapter:
    def __init__(self, cache: CacheManager) -> None:
        self._cache = cache

    def get(self, key: str) -> dict[str, object] | None:
        value: object = self._cache.get(key)
        return dict(_as_mapping(cast(object, value))) if isinstance(value, Mapping) else None

    def set(self, key: str, value: dict[str, object], *, ttl: int) -> None:
        self._cache.set(key, value, ttl=ttl)


class AnalyticsService:
    """Serviço de Analytics - BI e Inteligência de Negócio"""

    def __init__(self) -> None:
        self.cache = CacheManager()

    @staticmethod
    def _normalize_filters(filters: Filters = None) -> dict[str, FilterValue]:
        return KPIService.normalizar_filtros(filters)

    @staticmethod
    def _cache_suffix(filters: Filters = None) -> str:
        filtros = AnalyticsService._normalize_filters(filters)
        if not filtros:
            return "default"
        return "|".join(f"{key}={filtros[key]}" for key in sorted(filtros))

    @staticmethod
    def _build_vales_filter_sql(
        mes: int, ano: int, filters: Filters = None, alias: str = "fv"
    ) -> tuple[str, str, SqlParams]:
        filtros = AnalyticsService._normalize_filters(filters)
        joins = [f"JOIN funcionarios f_vale ON {alias}.funcionario_id = f_vale.id"]
        clauses = [f"{alias}.mes = ?", f"{alias}.ano = ?"]
        params: SqlParams = [mes, ano]

        clauses.append("f_vale.ativo = 1")

        if filtros.get("funcionario_id"):
            clauses.append(f"{alias}.funcionario_id = ?")
            params.append(filtros["funcionario_id"])

        if filtros.get("departamento"):
            clauses.append("f_vale.departamento = ?")
            params.append(filtros["departamento"])

        return " ".join(joins), " AND ".join(clauses), params

    @staticmethod
    def _build_history_filter_sql(
        filters: Filters = None,
        alias: str = "fp",
        funcionario_alias: str = "f",
    ) -> tuple[dict[str, FilterValue], list[str], SqlParams]:
        filtros = AnalyticsService._normalize_filters(filters)
        clauses = [f"{funcionario_alias}.ativo = 1"]
        params: SqlParams = []

        if filtros.get("funcionario_id"):
            clauses.append(f"{alias}.funcionario_id = ?")
            params.append(filtros["funcionario_id"])

        if filtros.get("turno"):
            clauses.append(f"{alias}.turno = ?")
            params.append(filtros["turno"])

        if filtros.get("departamento"):
            clauses.append(f"{funcionario_alias}.departamento = ?")
            params.append(filtros["departamento"])

        return filtros, clauses, params

    @staticmethod
    def _periodo_anterior(mes: int, ano: int) -> tuple[int, int]:
        return periodo_anterior(mes, ano)

    @staticmethod
    def _periodo_seguinte(mes: int, ano: int) -> tuple[int, int]:
        return periodo_seguinte(mes, ano)

    @staticmethod
    def _formatar_periodo(mes: int, ano: int) -> str:
        return formatar_periodo(mes, ano)

    @staticmethod
    def _normalizar_data_base(as_of_date: date | datetime | None = None) -> date:
        return normalizar_data_base(as_of_date)

    @staticmethod
    def _mes_em_aberto(
        mes: int, ano: int, as_of_date: date | datetime | None = None
    ) -> bool:
        return mes_em_aberto(mes, ano, as_of_date)

    @staticmethod
    def _media_ponderada(valores: Sequence[int | float]) -> float:
        return media_ponderada(valores)

    @staticmethod
    def _calcular_valor_bruto_mensalista(
        funcionario: Record,
        extras_50: float,
        extras_100: float,
        faltas: float,
    ) -> float:
        return calcular_valor_bruto_mensalista(
            funcionario, extras_50, extras_100, faltas
        )

    def _listar_funcionarios_para_projecao(
        self,
        referencia_mes: int,
        referencia_ano: int,
        filters: Filters = None,
    ) -> dict[int, Funcionario]:
        return listar_funcionarios_para_projecao(
            referencia_mes, referencia_ano, filters
        )

    def _carregar_historico_pagamento(
        self, funcionario_ids: Sequence[int], alvo_mes: int, alvo_ano: int
    ) -> dict[int, list[HistoricoPagamento]]:
        return carregar_historico_pagamento(funcionario_ids, alvo_mes, alvo_ano)

    def _montar_projecao_funcionario(
        self,
        funcionario: Mapping[str, object],
        historico_disponivel: Sequence[HistoricoPagamento],
        alvo_mes: int,
        alvo_ano: int,
        meses_historico: int = 3,
        as_of_date: date | datetime | None = None,
    ) -> ProjecaoFuncionario:
        return montar_projecao_funcionario(
            funcionario,
            historico_disponivel,
            alvo_mes,
            alvo_ano,
            meses_historico=meses_historico,
            as_of_date=as_of_date,
        )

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

    @staticmethod
    def _sql_valor_hora_base(funcionario_alias: str = "f") -> str:
        return f"""
            CASE
                WHEN {funcionario_alias}.tipo_pagamento = 'mensal'
                     AND COALESCE({funcionario_alias}.carga_horaria_mensal, 0) > 0
                    THEN COALESCE({funcionario_alias}.salario_mensal, 0)
                         / {funcionario_alias}.carga_horaria_mensal
                ELSE COALESCE({funcionario_alias}.valor_hora, 0)
            END
        """

    @classmethod
    def _sql_horas_extras_50(cls, ponto_alias: str = "fp") -> str:
        return f"""
            CASE
                WHEN COALESCE({ponto_alias}.horas_extras_50, 0) > 0
                     OR COALESCE({ponto_alias}.horas_extras_100, 0) > 0
                    THEN COALESCE({ponto_alias}.horas_extras_50, 0)
                ELSE COALESCE({ponto_alias}.horas_extras, 0)
            END
        """

    @classmethod
    def _sql_custo_horas_extras(
        cls, ponto_alias: str = "fp", funcionario_alias: str = "f"
    ) -> str:
        valor_hora_base = cls._sql_valor_hora_base(funcionario_alias)
        horas_extras_50 = cls._sql_horas_extras_50(ponto_alias)
        return f"""
        CASE
            WHEN {funcionario_alias}.tipo_pagamento = 'mensal'
                THEN (
                        ({horas_extras_50}) * ({valor_hora_base}) * 1.5
                        + COALESCE({ponto_alias}.horas_extras_100, 0) * ({valor_hora_base}) * 2.0
                    )
                ELSE 0
            END
        """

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

    def _enriquecer_previsao(
        self,
        dados: AnalyticsResult,
        mes: int,
        ano: int,
        filters: Filters = None,
        persist: bool = True,
    ) -> AnalyticsResult:
        resultado = enriquecer_forecast_confiavel(
            dados,
            mes,
            ano,
            self._normalize_filters(filters),
            self.obter_consolidado_mensal,
            persist=persist,
        )
        resultado["frescor_dados"] = self.obter_frescor_analytics()
        resultado["premissas_cenarios"] = self.listar_premissas_forecast()
        return resultado

    def prever_absenteismo_e_custos(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        meses_historico: int = 6,
        enriquecer: bool = True,
    ) -> AnalyticsResult:
        historico = self.obter_consolidado_mensal(
            referencia_mes=mes,
            referencia_ano=ano,
            limite_meses=meses_historico,
            filters=filters,
        )
        if not historico:
            resultado: AnalyticsResult = {
                "mes": mes,
                "ano": ano,
                "forecast_absenteismo": 0.0,
                "forecast_custo_total": 0.0,
                "forecast_custo_total_ampliado": 0.0,
                "historico": [],
                "dados_suficientes": False,
            }
            return (
                self._enriquecer_previsao(
                    resultado,
                    mes,
                    ano,
                    filters,
                    persist=enriquecer,
                )
                if enriquecer
                else resultado
            )

        base = historico[-3:] if len(historico) >= 3 else historico
        media_abs = sum(item["absenteismo"] for item in base) / len(base)
        media_custo = sum(item["custo_total"] for item in base) / len(base)
        media_custo_ampliado = sum(item["custo_total_ampliado"] for item in base) / len(
            base
        )
        tendencia_abs = 0.0
        tendencia_custo = 0.0
        tendencia_custo_ampliado = 0.0
        if len(base) > 1:
            tendencia_abs = (base[-1]["absenteismo"] - base[0]["absenteismo"]) / (
                len(base) - 1
            )
            tendencia_custo = (base[-1]["custo_total"] - base[0]["custo_total"]) / (
                len(base) - 1
            )
            tendencia_custo_ampliado = (
                base[-1]["custo_total_ampliado"] - base[0]["custo_total_ampliado"]
            ) / (len(base) - 1)

        resultado = {
            "mes": mes,
            "ano": ano,
            "forecast_absenteismo": round(max(0.0, media_abs + tendencia_abs), 2),
            "forecast_custo_total": round(max(0.0, media_custo + tendencia_custo), 2),
            "forecast_custo_total_ampliado": round(
                max(0.0, media_custo_ampliado + tendencia_custo_ampliado),
                2,
            ),
            "meses_historico": len(historico),
            "dados_suficientes": len(historico) >= 2,
            "historico": historico,
        }
        return (
            self._enriquecer_previsao(
                resultado,
                mes,
                ano,
                filters,
                persist=True,
            )
            if enriquecer
            else resultado
        )

    def prever_absenteismo_e_custos_sazonal(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        meses_historico: int = 12,
    ) -> AnalyticsResult:
        historico = self.obter_consolidado_mensal(
            referencia_mes=mes,
            referencia_ano=ano,
            limite_meses=max(6, min(meses_historico, 24)),
            filters=filters,
        )
        base = self.prever_absenteismo_e_custos(
            mes,
            ano,
            filters,
            meses_historico=min(12, max(3, len(historico) or 6)),
            enriquecer=False,
        )
        if not historico:
            base["metodo"] = "media_recente_sem_historico"
            base["sazonalidade"] = {
                "aplicada": False,
                "fator_absenteismo": 1.0,
                "fator_custo": 1.0,
            }
            return self._enriquecer_previsao(base, mes, ano, filters)

        meses_iguais = [item for item in historico[:-1] if item["mes"] == mes]
        media_hist_abs = sum(item["absenteismo"] for item in historico) / len(historico)
        media_hist_custo = sum(item["custo_total"] for item in historico) / len(
            historico
        )
        if meses_iguais:
            media_mes_abs = sum(item["absenteismo"] for item in meses_iguais) / len(
                meses_iguais
            )
            media_mes_custo = sum(item["custo_total"] for item in meses_iguais) / len(
                meses_iguais
            )
        else:
            vizinhos = [item for item in historico if abs(item["mes"] - mes) <= 1]
            media_mes_abs = (
                sum(item["absenteismo"] for item in vizinhos) / len(vizinhos)
                if vizinhos
                else media_hist_abs
            )
            media_mes_custo = (
                sum(item["custo_total"] for item in vizinhos) / len(vizinhos)
                if vizinhos
                else media_hist_custo
            )

        fator_abs = max(
            0.7, min(1.35, (media_mes_abs / media_hist_abs) if media_hist_abs else 1.0)
        )
        fator_custo = max(
            0.75,
            min(
                1.30, (media_mes_custo / media_hist_custo) if media_hist_custo else 1.0
            ),
        )
        base["forecast_absenteismo"] = round(
            max(0.0, base["forecast_absenteismo"] * fator_abs), 2
        )
        base["forecast_custo_total"] = round(
            max(0.0, base["forecast_custo_total"] * fator_custo), 2
        )
        # prever_absenteismo_e_custos sempre define forecast_custo_total_ampliado
        base["forecast_custo_total_ampliado"] = round(
            max(0.0, base["forecast_custo_total_ampliado"] * fator_custo), 2
        )
        base["metodo"] = "media_ponderada_com_sazonalidade"
        base["sazonalidade"] = {
            "aplicada": len(historico) >= 6,
            "mes_referencia": mes,
            "meses_historico": len(historico),
            "meses_mesmo_periodo": len(meses_iguais),
            "fator_absenteismo": round(fator_abs, 3),
            "fator_custo": round(fator_custo, 3),
        }
        base["historico"] = historico
        return self._enriquecer_previsao(base, mes, ano, filters)

    def obter_frescor_analytics(self) -> AnalyticsResult:
        return obter_frescor_dados(self.cache)

    def listar_premissas_forecast(self) -> AnalyticsRows:
        return listar_premissas_cenarios()

    def listar_snapshots_forecast(
        self, filters: Filters = None, limite: int = 24
    ) -> AnalyticsRows:
        return listar_snapshots_forecast(self._normalize_filters(filters), limite)

    def salvar_premissas_forecast(
        self, payload: Payload, usuario: str = "system"
    ) -> AnalyticsRows:
        premissas = salvar_premissas_cenarios(payload, usuario=usuario)
        self.cache.invalidate_pattern("dashboard_*")
        self.cache.invalidate_pattern("estrategico:*")
        return premissas

    @staticmethod
    def _pct_variacao(atual: float, anterior: float) -> float:
        if not anterior:
            return 0.0
        return round(((atual - anterior) / anterior) * 100, 2)

    @staticmethod
    def _severidade_por_pontos(pontos: int) -> str:
        if pontos >= 70:
            return "critical"
        if pontos >= 35:
            return "warning"
        return "info"

    @staticmethod
    def _label_severidade(severidade: str) -> str:
        return {
            "critical": "Crítico",
            "warning": "Atenção",
            "info": "Informativo",
        }.get(severidade, "Informativo")

    @staticmethod
    def _risco_item(
        tipo: str,
        titulo: object,
        descricao: object,
        pontos: int,
        funcionario_id: object = None,
        funcionario: object = None,
        data: object = None,
        valor: object = None,
    ) -> AnalyticsResult:
        severidade = AnalyticsService._severidade_por_pontos(pontos)
        return {
            "tipo": tipo,
            "titulo": titulo,
            "descricao": descricao,
            "severidade": severidade,
            "severidade_label": AnalyticsService._label_severidade(severidade),
            "pontos": pontos,
            "funcionario_id": funcionario_id,
            "funcionario": funcionario,
            "data": data,
            "valor": valor,
        }

    @staticmethod
    def _valor_hora_funcionario(row: Record) -> float:
        return valor_hora_funcionario(row)

    @staticmethod
    def _is_pj_row(row: Record) -> bool:
        return is_pj_row(row)

    @staticmethod
    def _is_clt_row(row: Record) -> bool:
        return not AnalyticsService._is_pj_row(row)

    @staticmethod
    def _documento_conferencia_periodo(
        tipo: str, mes: int, ano: int
    ) -> tuple[int, int, str]:
        if tipo == "Contrato PJ/Horista":
            return 0, 0, "cadastro"
        return int(mes or 0), int(ano or 0), "mensal"

    def _documentos_conferidos(
        self, mes: int, ano: int, filters: Filters = None
    ) -> set[tuple[int, str, int, int]]:
        filtros = self._normalize_filters(filters)
        db = get_db()
        clauses = [
            "dc.status = 'conferido'",
            "((dc.mes = 0 AND dc.ano = 0) OR (dc.mes = ? AND dc.ano = ?))",
            "f.ativo = 1",
        ]
        params: SqlParams = [mes, ano]
        if filtros.get("funcionario_id"):
            clauses.append("dc.funcionario_id = ?")
            params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            clauses.append("f.departamento = ?")
            params.append(filtros["departamento"])
        rows = db.execute(
            f"""
            SELECT dc.*
            FROM documentos_conferencias dc
            JOIN funcionarios f ON f.id = dc.funcionario_id
            WHERE {" AND ".join(clauses)}
            """,
            params,
        ).fetchall()
        return {
            (row["funcionario_id"], row["tipo"], row["mes"], row["ano"]) for row in rows
        }

    def _documento_esta_conferido(
        self,
        conferidos: set[tuple[int, str, int, int]],
        funcionario_id: int,
        tipo: str,
        mes: int,
        ano: int,
    ) -> bool:
        conf_mes, conf_ano, _escopo = self._documento_conferencia_periodo(
            tipo, mes, ano
        )
        return (funcionario_id, tipo, conf_mes, conf_ano) in conferidos

    def salvar_documento_conferencia(
        self, payload: Payload, usuario: str = "system"
    ) -> AnalyticsResult:
        funcionario_id = _as_int(payload.get("funcionario_id"))
        tipo = str(payload.get("tipo") or "").strip()
        if not funcionario_id or not tipo:
            return {"erro": "Funcionário e tipo de documento são obrigatórios."}

        mes = _as_int(payload.get("mes"), datetime.now().month)
        ano = _as_int(payload.get("ano"), datetime.now().year)
        conf_mes, conf_ano, escopo = self._documento_conferencia_periodo(tipo, mes, ano)
        now = datetime.now().isoformat()
        db = get_db()
        func = db.execute(
            "SELECT id FROM funcionarios WHERE id=?", (funcionario_id,)
        ).fetchone()
        if not func:
            return {"erro": "Funcionário não encontrado."}

        db.execute(
            """
            INSERT INTO documentos_conferencias (
                funcionario_id, tipo, mes, ano, escopo, status, detalhe,
                referencia, criado_por, criado_em, atualizado_em
            )
            VALUES (?, ?, ?, ?, ?, 'conferido', ?, ?, ?, ?, ?)
            ON CONFLICT(funcionario_id, tipo, mes, ano) DO UPDATE SET
                escopo=excluded.escopo,
                status='conferido',
                detalhe=excluded.detalhe,
                referencia=excluded.referencia,
                atualizado_em=excluded.atualizado_em
            """,
            (
                funcionario_id,
                tipo,
                conf_mes,
                conf_ano,
                escopo,
                payload.get("detalhe") or "",
                payload.get("referencia") or "",
                usuario,
                now,
                now,
            ),
        )
        db.commit()
        self.invalidar_cache_analytics()
        return {
            "ok": True,
            "funcionario_id": funcionario_id,
            "tipo": tipo,
            "mes": conf_mes,
            "ano": conf_ano,
            "escopo": escopo,
            "status": "conferido",
        }

    def obter_regras_trabalhistas(self) -> AnalyticsResult:
        from servicos.analytics_regras_service import AnalyticsRegrasService

        return AnalyticsRegrasService().obter_regras_trabalhistas()

    def salvar_regras_trabalhistas(
        self, payload: Payload, usuario: str = "system"
    ) -> AnalyticsResult:
        from servicos.analytics_regras_service import AnalyticsRegrasService

        resultado = AnalyticsRegrasService().salvar_regras_trabalhistas(payload, usuario)
        self.reconstruir_analytics_operacionais()
        return resultado

    @staticmethod
    def _time_to_minutes(value: object) -> int | None:
        return time_to_minutes(value)

    @classmethod
    def _intervalo_intrajornada_minutos(cls, row: Record) -> int | None:
        return intervalo_intrajornada_minutos(row)

    @staticmethod
    def _add_risco_bucket(
        buckets: dict[str, RiscoAgregado],
        chave: str,
        valor: float,
        ocorrencias: int = 1,
    ) -> None:
        add_risco_bucket(buckets, chave, valor, ocorrencias)

    def obter_risco_trabalhista_financeiro(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        return calcular_risco_trabalhista_financeiro(
            mes,
            ano,
            filters,
            self.obter_regras_trabalhistas(),
        )

    def _listar_registros_ponto_periodo(
        self, mes: int, ano: int, filters: Filters = None
    ) -> list[Record]:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        clauses = [
            "CAST(strftime('%m', rp.data) AS INTEGER) = ?",
            "CAST(strftime('%Y', rp.data) AS INTEGER) = ?",
            "f.ativo = 1",
        ]
        params: SqlParams = [mes, ano]
        if filtros.get("funcionario_id"):
            clauses.append("rp.funcionario_id = ?")
            params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            clauses.append("f.departamento = ?")
            params.append(filtros["departamento"])
        rows = cursor.execute(
            f"""
            SELECT
                rp.*,
                f.nome,
                f.departamento,
                f.tipo_pagamento,
                f.valor_hora,
                f.salario_mensal,
                f.carga_horaria,
                f.carga_horaria_mensal,
                f.cnpj_terceirizado_hash,
                f.assinatura_digital_ativa,
                f.banco_horas_ativo
            FROM registros_ponto rp
            JOIN funcionarios f ON f.id = rp.funcionario_id
            WHERE {" AND ".join(clauses)}
            ORDER BY rp.data, rp.funcionario_id
            """,
            params,
        ).fetchall()
        return [cast(Record, row) for row in rows]

    def obter_mapa_conformidade_diario(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        rows = self._listar_registros_ponto_periodo(mes, ano, filters)
        data_limite = KPIService.data_limite_referencia(mes, ano)
        feriados = {
            row[0]
            for row in get_db()
            .execute(
                """
                SELECT data FROM feriados
                WHERE CAST(strftime('%m', data) AS INTEGER) = ?
                  AND CAST(strftime('%Y', data) AS INTEGER) = ?
                """,
                (mes, ano),
            )
            .fetchall()
        }
        mapa: dict[Any, dict[str, Any]] = {}
        for row in rows:
            if not data_limite or str(row["data"]) > data_limite.isoformat():
                continue
            data_obj = datetime.strptime(row["data"], "%Y-%m-%d").date()
            chave = row["data"]
            item = mapa.setdefault(
                chave,
                {
                    "data": chave,
                    "dia": data_obj.day,
                    "dia_semana": data_obj.strftime("%a"),
                    "status": "ok",
                    "peso": 0,
                    "riscos": [],
                    "funcionarios": 0,
                    "pjs": 0,
                    "clts": 0,
                },
            )
            item["funcionarios"] += 1
            is_pj = self._is_pj_row(row)
            if is_pj:
                item["pjs"] += 1
                continue
            item["clts"] += 1

            riscos: list[str] = []
            total_horas = float(row["total_horas"] or 0)
            extras = float(row["horas_extras"] or 0) + float(
                row["horas_extras_100"] or 0
            )
            intervalo = self._intervalo_intrajornada_minutos(row)
            if total_horas > 10:
                riscos.append("Jornada > 10h")
            if extras > 2:
                riscos.append("HE > 2h")
            if total_horas > 6 and intervalo is not None and intervalo < 60:
                riscos.append("Intervalo < 1h")
            if (
                total_horas > 4
                and total_horas <= 6
                and intervalo is not None
                and intervalo < 15
            ):
                riscos.append("Intervalo < 15min")
            if total_horas > 0 and (data_obj.weekday() == 6 or row["data"] in feriados):
                riscos.append("Domingo/feriado")
            if any(
                (row[entrada] and not row[saida]) or (not row[entrada] and row[saida])
                for entrada, saida in (
                    ("entrada1", "saida1"),
                    ("entrada2", "saida2"),
                    ("entrada3", "saida3"),
                )
            ):
                riscos.append("Ponto incompleto")

            if riscos:
                item["riscos"].extend(riscos[:])
                item["peso"] += len(riscos)
                item["status"] = "risco" if item["peso"] >= 3 else "atencao"

        dias = [mapa[key] for key in sorted(mapa)]
        resumo = {
            "ok": sum(1 for item in dias if item["status"] == "ok"),
            "atencao": sum(1 for item in dias if item["status"] == "atencao"),
            "risco": sum(1 for item in dias if item["status"] == "risco"),
            "total": len(dias),
        }
        return {"dias": dias, "resumo": resumo}

    def obter_risco_vinculo_pj(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsRows:
        rows = self._listar_registros_ponto_periodo(mes, ano, filters)
        pjs: dict[Any, dict[str, Any]] = {}
        for row in rows:
            if not self._is_pj_row(row):
                continue
            total_horas = float(row["total_horas"] or 0)
            if total_horas <= 0:
                continue
            item = pjs.setdefault(
                row["funcionario_id"],
                {
                    "funcionario_id": row["funcionario_id"],
                    "nome": decrypt_text(row["nome"]),
                    "departamento": row["departamento"] or "Sem setor",
                    "dias_com_ponto": 0,
                    "horas": 0.0,
                    "dias_jornada_cheia": 0,
                    "score": 0,
                    "sinais": [],
                },
            )
            item["dias_com_ponto"] += 1
            item["horas"] += total_horas
            if total_horas >= float(row["carga_horaria"] or 8) * 0.9:
                item["dias_jornada_cheia"] += 1

        for item in pjs.values():
            score = 0
            sinais: list[str] = []
            if item["dias_com_ponto"] >= 18:
                score += 35
                sinais.append("muitos dias com ponto no mês")
            if item["horas"] >= 160:
                score += 35
                sinais.append("carga mensal semelhante a jornada integral")
            if item["dias_jornada_cheia"] >= 12:
                score += 20
                sinais.append("jornada diária recorrente")
            item["score"] = min(100, score)
            item["classificacao"] = (
                "Alto" if score >= 70 else "Moderado" if score >= 35 else "Baixo"
            )
            item["horas"] = round(item["horas"], 2)
            item["sinais"] = sinais or ["monitoramento informativo"]
        return sorted(pjs.values(), key=lambda item: item["score"], reverse=True)

    def obter_banco_horas_analytics(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        where_sql, params = _build_funcionario_filter_sql(filtros, alias="f")
        rows = cursor.execute(
            f"""
            SELECT id, nome, departamento, tipo_pagamento, banco_horas_ativo, cnpj_terceirizado_hash
            FROM funcionarios f
            WHERE {where_sql}
            ORDER BY nome
            """,
            params,
        ).fetchall()
        itens: AnalyticsRows = []
        total_pos = 0
        total_neg = 0
        for row in rows:
            if self._is_pj_row(row):
                continue
            resumo = resumo_jornada_funcionario(row["id"], mes, ano)
            if not resumo or not resumo.get("banco_horas_ativo"):
                continue
            saldo_min = int(str(resumo.get("saldo_min") or 0))
            if saldo_min > 0:
                total_pos += saldo_min
            if saldo_min < 0:
                total_neg += abs(saldo_min)
            itens.append(
                {
                    "funcionario_id": row["id"],
                    "nome": decrypt_text(row["nome"]),
                    "departamento": row["departamento"] or "Sem setor",
                    "saldo_min": saldo_min,
                    "saldo_fmt": resumo.get("saldo_fmt"),
                    "situacao": resumo.get("situacao"),
                    "trabalhado_fmt": resumo.get("trabalhado_fmt"),
                    "esperado_fmt": resumo.get("esperado_fmt"),
                }
            )
        itens.sort(key=lambda item: abs(item["saldo_min"]), reverse=True)
        return {
            "ativos": len(itens),
            "saldo_positivo_min": total_pos,
            "saldo_negativo_min": total_neg,
            "saldo_positivo_fmt": self._fmt_minutos(total_pos),
            "saldo_negativo_fmt": self._fmt_minutos(total_neg),
            "top_saldos": itens[:12],
        }

    @staticmethod
    def _fmt_minutos(total_min: int | float) -> str:
        sinal = "-" if total_min < 0 else ""
        total_min = abs(int(round(total_min or 0)))
        return f"{sinal}{total_min // 60:02d}:{total_min % 60:02d}"

    def obter_simulador_cenarios(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        rows = self._listar_registros_ponto_periodo(mes, ano, filters)
        total_44 = 0.0
        total_40 = 0.0
        por_func: dict[Any, dict[str, Any]] = {}
        semanas: dict[tuple[Any, Any], dict[str, Any]] = {}
        for row in rows:
            if self._is_pj_row(row):
                continue
            data_obj = datetime.strptime(row["data"], "%Y-%m-%d").date()
            key = (row["funcionario_id"], data_obj.isocalendar()[1])
            semanas.setdefault(key, {"row": row, "horas": 0.0})
            semanas[key]["horas"] += float(row["total_horas"] or 0)
        for item in semanas.values():
            row = item["row"]
            horas = item["horas"]
            valor_hora = self._valor_hora_funcionario(row)
            excesso_44 = max(0.0, horas - 44)
            excesso_40 = max(0.0, horas - 40)
            custo_44 = excesso_44 * valor_hora * 1.5
            custo_40 = excesso_40 * valor_hora * 1.5
            total_44 += custo_44
            total_40 += custo_40
            if custo_40 > 0:
                func = por_func.setdefault(
                    row["funcionario_id"],
                    {
                        "funcionario_id": row["funcionario_id"],
                        "nome": decrypt_text(row["nome"]),
                        "departamento": row["departamento"] or "Sem setor",
                        "impacto_40h": 0.0,
                        "impacto_incremental": 0.0,
                    },
                )
                func["impacto_40h"] += custo_40
                func["impacto_incremental"] += max(0.0, custo_40 - custo_44)
        ranking = sorted(
            por_func.values(),
            key=lambda item: item["impacto_incremental"],
            reverse=True,
        )
        for item in ranking:
            item["impacto_40h"] = round(item["impacto_40h"], 2)
            item["impacto_incremental"] = round(item["impacto_incremental"], 2)
        return {
            "custo_cenario_44h": round(total_44, 2),
            "custo_cenario_40h": round(total_40, 2),
            "impacto_incremental_40h": round(max(0.0, total_40 - total_44), 2),
            "ranking_impacto_40h": ranking[:10],
        }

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
            if self._is_pj_row(row):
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

    def listar_escalas_formais(self, filters: Filters = None) -> AnalyticsRows:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        clauses = [
            "f.ativo = 1",
            "f.tipo_pagamento = 'mensal'",
            "COALESCE(f.cnpj_terceirizado_hash, '') = ''",
        ]
        params: SqlParams = []
        if filtros.get("funcionario_id"):
            clauses.append("f.id = ?")
            params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            clauses.append("f.departamento = ?")
            params.append(filtros["departamento"])
        rows = cursor.execute(
            f"""
            SELECT e.*, f.nome AS funcionario_nome, f.departamento
            FROM escalas_funcionarios e
            JOIN funcionarios f ON f.id = e.funcionario_id
            WHERE {" AND ".join(clauses)}
            ORDER BY f.nome, e.ativo DESC, e.nome
            """,
            params,
        ).fetchall()
        return [
            {
                **dict(row),
                "funcionario_nome": decrypt_text(row["funcionario_nome"]),
                "dias_semana_lista": [
                    int(dia)
                    for dia in str(row["dias_semana"] or "").split(",")
                    if str(dia).strip().isdigit()
                ],
            }
            for row in rows
        ]

    def salvar_escala_formal(self, payload: Payload) -> AnalyticsResponse:
        db = get_db()
        now = datetime.now().isoformat()
        escala_id = payload.get("id")
        funcionario_id = _as_int(payload.get("funcionario_id"))
        funcionario = db.execute(
            """
            SELECT id, tipo_pagamento, cnpj_terceirizado_hash
            FROM funcionarios
            WHERE id=? AND ativo=1
            """,
            (funcionario_id,),
        ).fetchone()
        if not funcionario:
            return {"erro": "Funcionário não encontrado."}
        if self._is_pj_row(funcionario):
            return {
                "erro": "Escala formal é aplicada apenas a CLT mensalista. PJ/Horista recebe somente pelas horas trabalhadas."
            }
        values: dict[str, object] = {
            "funcionario_id": funcionario_id,
            "nome": payload.get("nome") or "Padrao",
            "tipo": payload.get("tipo") or "personalizada",
            "hora_entrada": payload.get("hora_entrada") or "",
            "hora_saida": payload.get("hora_saida") or "",
            "intervalo_min": _as_int(payload.get("intervalo_min"), 60),
            "carga_diaria_horas": _as_float(payload.get("carga_diaria_horas") or 8),
            "carga_semanal_horas": _as_float(payload.get("carga_semanal_horas") or 44),
            "dias_semana": payload.get("dias_semana") or "0,1,2,3,4",
            "ativo": (
                1 if payload.get("ativo", 1) in (1, True, "1", "true", "on") else 0
            ),
            "observacao": payload.get("observacao") or "",
        }
        if escala_id:
            db.execute(
                """
                UPDATE escalas_funcionarios
                SET funcionario_id=?, nome=?, tipo=?, hora_entrada=?, hora_saida=?,
                    intervalo_min=?, carga_diaria_horas=?, carga_semanal_horas=?,
                    dias_semana=?, ativo=?, observacao=?, atualizado_em=?
                WHERE id=?
                """,
                [*values.values(), now, escala_id],
            )
        else:
            db.execute(
                """
                INSERT INTO escalas_funcionarios (
                    funcionario_id, nome, tipo, hora_entrada, hora_saida,
                    intervalo_min, carga_diaria_horas, carga_semanal_horas,
                    dias_semana, ativo, observacao, criado_em, atualizado_em
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [*values.values(), now, now],
            )
        db.commit()
        self.sincronizar_funcionario(funcionario_id)
        return self.listar_escalas_formais({"funcionario_id": funcionario_id})

    def listar_justificativas(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsRows:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        clauses = [
            "CAST(strftime('%m', j.data) AS INTEGER) = ?",
            "CAST(strftime('%Y', j.data) AS INTEGER) = ?",
            "f.ativo = 1",
            "((f.tipo_pagamento = 'mensal' AND COALESCE(f.cnpj_terceirizado_hash, '') = '') "
            "OR j.tipo IN ('esquecimento', 'ajuste_saude'))",
        ]
        params: SqlParams = [mes, ano]
        if filtros.get("funcionario_id"):
            clauses.append("j.funcionario_id = ?")
            params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            clauses.append("f.departamento = ?")
            params.append(filtros["departamento"])
        # Reaplica o escopo efetivo no objeto, independentemente de a chamada
        # ter vindo pela rota (que também valida os filtros) ou diretamente do
        # serviço. Isso impede que um ID externo apareça em justificativas.
        scope = resolve_employee_scope(db)
        if not scope.global_access:
            scope_predicates: list[str] = []
            if scope.employee_ids:
                placeholders = ",".join("?" for _ in scope.employee_ids)
                scope_predicates.append(f"j.funcionario_id IN ({placeholders})")
                params.extend(scope.employee_ids)
            if scope.sectors:
                placeholders = ",".join("?" for _ in scope.sectors)
                scope_predicates.append(f"f.departamento IN ({placeholders})")
                params.extend(scope.sectors)
            clauses.append(
                "(" + " OR ".join(scope_predicates) + ")"
                if scope_predicates
                else "1=0"
            )
        rows = cursor.execute(
            f"""
            SELECT j.*, f.nome AS funcionario_nome, f.departamento
            FROM justificativas_ponto j
            JOIN funcionarios f ON f.id = j.funcionario_id
            WHERE {" AND ".join(clauses)}
            ORDER BY j.data DESC, j.id DESC
            """,
            params,
        ).fetchall()
        return [
            {**dict(row), "funcionario_nome": decrypt_text(row["funcionario_nome"])}
            for row in rows
        ]

    def criar_justificativa(
        self, payload: Payload, usuario: str = "system"
    ) -> AnalyticsResponse:
        db = get_db()
        now = datetime.now().isoformat()
        funcionario_id = _as_int(payload.get("funcionario_id"))
        funcionario = db.execute(
            """
            SELECT id, tipo_pagamento, cnpj_terceirizado_hash
            FROM funcionarios
            WHERE id=? AND ativo=1
            """,
            (funcionario_id,),
        ).fetchone()
        if not funcionario:
            return {"erro": "Funcionário não encontrado."}
        if not can_access_employee(db, int(funcionario["id"])):
            raise PermissionError("Funcionário fora do seu escopo de acesso.")
        from servicos.justificativa_service import TIPOS_AJUSTE

        if self._is_pj_row(funcionario) and payload.get("tipo") not in TIPOS_AJUSTE:
            return {
                "erro": "Justificativas de falta/atestado são aplicadas apenas a CLT. Para PJ/Horista use a observação do ponto."
            }
        from servicos.justificativa_service import aplicar_aprovacao, validar_pedido

        try:
            data_fim, horarios = validar_pedido(
                str(payload.get("tipo") or "justificativa"),
                str(payload.get("data") or ""),
                str(payload.get("data_fim") or ""),
                payload.get("horarios") or payload,
            )
        except ValueError as exc:
            return {"erro": str(exc)}
        db.execute(
            """
            INSERT INTO justificativas_ponto (
                funcionario_id, data, tipo, descricao, status, anexo_path,
                criado_por, criado_em, atualizado_em, data_fim, horarios,
                latitude, longitude, foto_path, foto_hash, facial
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                funcionario_id,
                payload.get("data"),
                payload.get("tipo") or "justificativa",
                payload.get("descricao") or "",
                payload.get("status") or "pendente",
                payload.get("anexo_path") or "",
                usuario,
                now,
                now,
                data_fim,
                horarios,
                *[
                    str((payload.get("evidencia") or {}).get(chave) or "")
                    for chave in ("latitude", "longitude", "foto_path", "foto_hash", "facial")
                ],
            ),
        )
        justificativa_id = int(db.execute("SELECT last_insert_rowid()").fetchone()[0])
        # R-01: o vinculo entre arquivo, justificativa e funcionario e mantido
        # pelo servidor; nunca e inferido a partir do caminho informado.
        anexo_path = str(payload.get("anexo_path") or "").strip()
        if anexo_path:
            registrar_vinculo(db, justificativa_id, funcionario_id, anexo_path)
        db.commit()
        if payload.get("status") == "aprovado":
            nova = db.execute(
                "SELECT * FROM justificativas_ponto WHERE id=?", (justificativa_id,)
            ).fetchone()
            try:
                aplicar_aprovacao(dict(nova), usuario)
            except ValueError as exc:
                db.execute(
                    "UPDATE justificativas_ponto SET status='pendente' WHERE id=?",
                    (justificativa_id,),
                )
                db.commit()
                return {"erro": str(exc)}
        self.invalidar_cache_analytics()
        data = str(payload.get("data") or datetime.now().date().isoformat())
        dt = datetime.strptime(data, "%Y-%m-%d")
        return self.listar_justificativas(
            dt.month, dt.year, {"funcionario_id": funcionario_id}
        )

    def atualizar_justificativa(
        self,
        justificativa_id: int,
        payload: Payload,
        usuario: str = "system",
    ) -> AnalyticsResponse:
        db = get_db()
        row = db.execute(
            "SELECT * FROM justificativas_ponto WHERE id=?",
            (justificativa_id,),
        ).fetchone()
        if not row:
            return {"erro": "Justificativa não encontrada."}
        if not can_access_employee(db, int(row["funcionario_id"])):
            raise PermissionError("Justificativa fora do seu escopo de acesso.")

        status = str(payload.get("status") or row["status"] or "pendente").strip().lower()
        if status not in {"pendente", "manual", "aprovado", "recusado"}:
            return {"erro": "Status de justificativa inválido."}
        if row["status"] == "aprovado" and status != "aprovado":
            return {
                "erro": "Justificativa já aplicada ao ponto; corrija o dia manualmente."
            }
        if status == "aprovado" and row["status"] != "aprovado":
            from servicos.justificativa_service import aplicar_aprovacao

            try:
                aplicar_aprovacao(
                    {**dict(row), "tipo": payload.get("tipo") or row["tipo"]}, usuario
                )
            except ValueError as exc:
                return {"erro": str(exc)}

        now = datetime.now().isoformat()
        db.execute(
            """
            UPDATE justificativas_ponto
            SET tipo=?, descricao=?, status=?, anexo_path=?, atualizado_em=?
            WHERE id=?
            """,
            (
                payload.get("tipo") or row["tipo"],
                (
                    payload.get("descricao")
                    if "descricao" in payload
                    else row["descricao"]
                ),
                status,
                (
                    payload.get("anexo_path")
                    if "anexo_path" in payload
                    else row["anexo_path"]
                ),
                now,
                justificativa_id,
            ),
        )
        # R-01: ao trocar o anexo, o vinculo do servidor e refeito junto.
        if "anexo_path" in payload:
            novo_anexo = str(payload.get("anexo_path") or "").strip()
            if novo_anexo:
                registrar_vinculo(
                    db,
                    justificativa_id,
                    int(row["funcionario_id"]),
                    novo_anexo,
                )
        db.commit()
        self.invalidar_cache_analytics()
        dt = datetime.strptime(str(row["data"]), "%Y-%m-%d")
        return self.listar_justificativas(
            dt.month, dt.year, {"funcionario_id": row["funcionario_id"]}
        )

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

    def obter_tendencias_preditivas(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        historico = self.obter_consolidado_mensal(mes, ano, 6, filters)
        base = historico[-3:] if len(historico) >= 3 else historico
        if not base:
            return {"dados_suficientes": False, "series": [], "proximos_3_meses": []}
        media_custo = sum(item["custo_total_ampliado"] for item in base) / len(base)
        media_abs = sum(item["absenteismo"] for item in base) / len(base)
        media_he = sum(item["horas_extras"] for item in base) / len(base)
        inc_custo = (
            base[-1]["custo_total_ampliado"] - base[0]["custo_total_ampliado"]
        ) / max(1, len(base) - 1)
        inc_abs = (base[-1]["absenteismo"] - base[0]["absenteismo"]) / max(
            1, len(base) - 1
        )
        inc_he = (base[-1]["horas_extras"] - base[0]["horas_extras"]) / max(
            1, len(base) - 1
        )
        prox: AnalyticsRows = []
        pm, pa = mes, ano
        for i in range(1, 4):
            pm, pa = self._periodo_seguinte(pm, pa)
            prox.append(
                {
                    "mes": pm,
                    "ano": pa,
                    "periodo": f"{pa}-{pm:02d}",
                    "custo_total_ampliado_previsto": round(
                        max(0.0, media_custo + inc_custo * i), 2
                    ),
                    "absenteismo_previsto": round(max(0.0, media_abs + inc_abs * i), 2),
                    "horas_extras_previstas": round(max(0.0, media_he + inc_he * i), 2),
                }
            )
        return {
            "dados_suficientes": len(historico) >= 2,
            "series": historico,
            "proximos_3_meses": prox,
        }

    def obter_matriz_clt_pj_horista(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        where_sql, params = _build_funcionario_filter_sql(filtros, alias="f")
        rows = cursor.execute(
            f"""
            SELECT
                f.id,
                f.nome,
                f.cargo,
                f.departamento,
                f.tipo_pagamento,
                f.valor_hora,
                f.salario_mensal,
                f.carga_horaria,
                f.cnpj_terceirizado_hash,
                COUNT(rp.id) AS dias_com_ponto,
                ROUND(SUM(COALESCE(rp.total_horas, 0)), 2) AS horas_mes,
                ROUND(SUM(COALESCE(rp.horas_extras, 0) + COALESCE(rp.horas_extras_100, 0)), 2) AS horas_extras
            FROM funcionarios f
            LEFT JOIN registros_ponto rp
                ON rp.funcionario_id = f.id
               AND CAST(strftime('%m', rp.data) AS INTEGER) = ?
               AND CAST(strftime('%Y', rp.data) AS INTEGER) = ?
            WHERE {where_sql}
            GROUP BY f.id
            ORDER BY f.departamento, f.nome
            """,
            [mes, ano, *params],
        ).fetchall()

        itens: AnalyticsRows = []
        resumo = {"clt": 0, "pj": 0, "horista_pj": 0, "total": 0}
        for row in rows:
            tipo = str(row["tipo_pagamento"] or "hora").lower()
            aplica_calculo_mensal = tipo == "mensal"
            has_cnpj = bool(str(row["cnpj_terceirizado_hash"] or "").strip())
            if tipo == "mensal" and not has_cnpj:
                categoria = "CLT"
                chave = "clt"
                aplica_clt = True
                observacao = "Entra nos indicadores CLT estimados."
            elif tipo == "hora":
                categoria = "Horista/PJ"
                chave = "horista_pj"
                aplica_clt = False
                observacao = "Tratado como PJ/contratual; fora do passivo CLT estimado."
            else:
                categoria = "PJ"
                chave = "pj"
                aplica_clt = False
                observacao = (
                    "PJ mensal: mantém saldo de faltas/HE; atraso por chegada não se aplica."
                    if aplica_calculo_mensal
                    else "Contrato PJ/terceirizado; fora do passivo CLT estimado."
                )

            horas_mes = float(row["horas_mes"] or 0)
            custo_ref = (
                float(row["salario_mensal"] or 0)
                if tipo == "mensal"
                else horas_mes * float(row["valor_hora"] or 0)
            )
            resumo[chave] += 1
            resumo["total"] += 1
            itens.append(
                {
                    "funcionario_id": row["id"],
                    "nome": decrypt_text(row["nome"]),
                    "cargo": row["cargo"] or "",
                    "departamento": row["departamento"] or "Sem setor",
                    "tipo_pagamento": tipo,
                    "categoria": categoria,
                    "aplica_clt": aplica_clt,
                    "calculo_mensal_aplicavel": aplica_calculo_mensal,
                    "pontualidade_aplicavel": aplica_clt,
                    "dias_com_ponto": row["dias_com_ponto"] or 0,
                    "horas_mes": round(horas_mes, 2),
                    "horas_extras": (
                        round(row["horas_extras"] or 0, 2)
                        if aplica_calculo_mensal
                        else 0.0
                    ),
                    "custo_referencia": round(custo_ref, 2),
                    "observacao": observacao,
                }
            )
        return {"resumo": resumo, "itens": itens}

    def obter_mapa_intervalos(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        rows = self._listar_registros_ponto_periodo(mes, ano, filters)
        regras = self.obter_regras_trabalhistas()
        data_limite = KPIService.data_limite_referencia(mes, ano)
        ocorrencias: AnalyticsRows = []
        por_funcionario: dict[Any, dict[str, Any]] = {}
        anteriores: dict[Any, Any] = {}

        def add(
            row: Record,
            tipo: str,
            esperado: str,
            realizado: str,
            severidade: str = "atencao",
        ) -> None:
            nome = decrypt_text(row["nome"])
            item: AnalyticsResult = {
                "funcionario_id": row["funcionario_id"],
                "funcionario": nome,
                "departamento": row["departamento"] or "Sem setor",
                "data": row["data"],
                "tipo": tipo,
                "esperado": esperado,
                "realizado": realizado,
                "severidade": severidade,
            }
            ocorrencias.append(item)
            bucket = por_funcionario.setdefault(
                row["funcionario_id"],
                {
                    "funcionario_id": row["funcionario_id"],
                    "nome": nome,
                    "departamento": item["departamento"],
                    "ocorrencias": 0,
                },
            )
            bucket["ocorrencias"] += 1

        for row in rows:
            if self._is_pj_row(row):
                continue
            if not data_limite or str(row["data"]) > data_limite.isoformat():
                continue
            total_horas = float(row["total_horas"] or 0)
            intervalo = self._intervalo_intrajornada_minutos(row)
            minimo = (
                int(regras["intervalo_min_maior_6h"] or 60)
                if total_horas > 6
                else int(regras["intervalo_min_4h_6h"] or 15) if total_horas > 4 else 0
            )
            if minimo and intervalo is not None and intervalo < minimo:
                add(row, "Intrajornada", f"{minimo} min", f"{intervalo} min", "risco")

            primeira = next(
                (
                    self._time_to_minutes(row[field])
                    for field in ("entrada1", "entrada2", "entrada3")
                    if self._time_to_minutes(row[field]) is not None
                ),
                None,
            )
            ultima = next(
                (
                    self._time_to_minutes(row[field])
                    for field in ("saida3", "saida2", "saida1")
                    if self._time_to_minutes(row[field]) is not None
                ),
                None,
            )
            anterior = anteriores.get(row["funcionario_id"])
            data_obj = datetime.strptime(row["data"], "%Y-%m-%d").date()
            if anterior and primeira is not None:
                descanso = (
                    (data_obj - anterior["data"]).days * 1440
                    + primeira
                    - anterior["saida"]
                )
                esperado = float(regras["interjornada_min_horas"] or 11) * 60
                if 0 < descanso < esperado:
                    add(
                        row,
                        "Interjornada",
                        self._fmt_minutos(esperado),
                        self._fmt_minutos(descanso),
                        "risco",
                    )
            if ultima is not None:
                anteriores[row["funcionario_id"]] = {"data": data_obj, "saida": ultima}

            incompleto = any(
                (row[entrada] and not row[saida]) or (not row[entrada] and row[saida])
                for entrada, saida in (
                    ("entrada1", "saida1"),
                    ("entrada2", "saida2"),
                    ("entrada3", "saida3"),
                )
            )
            if incompleto:
                add(
                    row,
                    "Marcação incompleta",
                    "pares de entrada/saida",
                    "registro parcial",
                    "atencao",
                )

        ranking = sorted(
            por_funcionario.values(), key=lambda item: item["ocorrencias"], reverse=True
        )
        resumo = {
            "ocorrencias": len(ocorrencias),
            "funcionarios_afetados": len(ranking),
            "intrajornada": sum(
                1 for item in ocorrencias if item["tipo"] == "Intrajornada"
            ),
            "interjornada": sum(
                1 for item in ocorrencias if item["tipo"] == "Interjornada"
            ),
            "incompletos": sum(
                1 for item in ocorrencias if item["tipo"] == "Marcação incompleta"
            ),
        }
        return {
            "resumo": resumo,
            "ocorrencias": ocorrencias[:80],
            "ranking": ranking[:12],
        }

    def obter_central_documentos_pendentes(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        where_sql, params = _build_funcionario_filter_sql(filtros, alias="f")
        funcionarios = cursor.execute(
            f"""
            SELECT f.id, f.nome, f.departamento, f.tipo_pagamento,
                   f.assinatura_digital_ativa, f.cnpj_terceirizado_hash
            FROM funcionarios f
            WHERE {where_sql}
            ORDER BY f.nome
            """,
            params,
        ).fetchall()
        fechados = {
            row["funcionario_id"]: row["status"]
            for row in cursor.execute(
                "SELECT funcionario_id, status FROM fechamentos_mensais WHERE mes=? AND ano=?",
                (mes, ano),
            ).fetchall()
        }
        assinados = {
            row["funcionario_id"]
            for row in cursor.execute(
                "SELECT funcionario_id FROM assinaturas_espelho_ponto WHERE mes=? AND ano=?",
                (mes, ano),
            ).fetchall()
        }
        com_escala = {
            row["funcionario_id"]
            for row in cursor.execute(
                "SELECT DISTINCT funcionario_id FROM escalas_funcionarios WHERE ativo=1"
            ).fetchall()
        }
        justificativas_pendentes: dict[int, int] = {}
        for row in cursor.execute(
            """
            SELECT funcionario_id, COUNT(*) AS total
            FROM justificativas_ponto
            JOIN funcionarios f ON f.id = justificativas_ponto.funcionario_id
            WHERE CAST(strftime('%m', data) AS INTEGER)=?
              AND CAST(strftime('%Y', data) AS INTEGER)=?
              AND justificativas_ponto.status IN ('pendente', 'manual')
              AND f.ativo = 1
              AND f.tipo_pagamento = 'mensal'
              AND COALESCE(f.cnpj_terceirizado_hash, '') = ''
            GROUP BY justificativas_ponto.funcionario_id
            """,
            (mes, ano),
        ).fetchall():
            justificativas_pendentes[row["funcionario_id"]] = row["total"]

        conferidos = self._documentos_conferidos(mes, ano, filtros)
        itens: AnalyticsRows = []
        for row in funcionarios:
            is_pj = self._is_pj_row(row)
            nome = decrypt_text(row["nome"])
            if not is_pj and row["id"] not in fechados:
                itens.append(
                    {
                        "funcionario_id": row["id"],
                        "funcionario": nome,
                        "tipo": "Fechamento mensal",
                        "status": "pendente",
                        "detalhe": "Conferir e fechar manualmente.",
                        "confirmavel": False,
                        "acao_label": "Abrir fechamento",
                        "acao_href": f"/relatorio/imprimir/{row['id']}/{mes}/{ano}",
                    }
                )
            if (
                not is_pj
                and int(row["assinatura_digital_ativa"] or 0) == 1
                and row["id"] not in assinados
            ):
                itens.append(
                    {
                        "funcionario_id": row["id"],
                        "funcionario": nome,
                        "tipo": "Espelho de ponto",
                        "status": "manual",
                        "detalhe": "Assinatura continua fora do fluxo automatico.",
                        "confirmavel": False,
                        "acao_label": "Abrir espelho",
                        "acao_href": f"/relatorio/imprimir/{row['id']}/{mes}/{ano}",
                    }
                )
            if not is_pj and row["id"] not in com_escala:
                itens.append(
                    {
                        "funcionario_id": row["id"],
                        "funcionario": nome,
                        "tipo": "Escala formal",
                        "status": "manual",
                        "detalhe": "Cadastro informativo melhora os analytics.",
                        "confirmavel": False,
                        "acao_label": "Cadastrar escala",
                        "acao_href": f"/analytics/gestao?mes={mes}&ano={ano}&funcionario_id={row['id']}#tab-escalas",
                    }
                )
            if is_pj and not self._documento_esta_conferido(
                conferidos, row["id"], "Contrato PJ/Horista", mes, ano
            ):
                conf_mes, conf_ano, escopo = self._documento_conferencia_periodo(
                    "Contrato PJ/Horista", mes, ano
                )
                itens.append(
                    {
                        "funcionario_id": row["id"],
                        "funcionario": nome,
                        "tipo": "Contrato PJ/Horista",
                        "status": "manual",
                        "detalhe": "Confirmar contrato/ordem de servico guardado manualmente.",
                        "confirmavel": True,
                        "conferencia_mes": conf_mes,
                        "conferencia_ano": conf_ano,
                        "conferencia_escopo": escopo,
                        "confirmacao_label": "Confirmar documento",
                        "acao_label": "Editar cadastro",
                        "acao_href": f"/funcionarios?edit={row['id']}",
                    }
                )
            if justificativas_pendentes.get(row["id"], 0):
                itens.append(
                    {
                        "funcionario_id": row["id"],
                        "funcionario": nome,
                        "tipo": "Justificativas",
                        "status": "pendente",
                        "detalhe": f"{justificativas_pendentes[row['id']]} justificativa(s) pendente(s).",
                        "confirmavel": False,
                        "acao_label": "Abrir justificativas",
                        "acao_href": f"/analytics/gestao?mes={mes}&ano={ano}&funcionario_id={row['id']}#tab-justificativas",
                    }
                )

        por_tipo: dict[Any, int] = {}
        for item in itens:
            por_tipo[item["tipo"]] = por_tipo.get(item["tipo"], 0) + 1
        return {
            "resumo": {
                "pendencias": len(itens),
                "tipos": len(por_tipo),
                "por_tipo": por_tipo,
            },
            "itens": itens,
            "modo": "checklist_manual",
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

    def obter_painel_lucratividade_contratos(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        return calcular_painel_lucratividade(
            mes,
            ano,
            self._normalize_filters(filters),
        )

    def listar_clientes_receita(self, ativo: bool | None = None) -> AnalyticsRows:
        return listar_clientes_receita(ativo=ativo)

    def obter_cliente_receita(self, cliente_id: int) -> AnalyticsResult | None:
        return obter_cliente_receita(cliente_id)

    def salvar_cliente_receita(
        self,
        payload: Payload,
        cliente_id: int | None = None,
        usuario: str = "system",
    ) -> AnalyticsResult | None:
        resultado = salvar_cliente_receita(payload, cliente_id, usuario)
        self.invalidar_cache_analytics()
        return resultado

    def desativar_cliente_receita(
        self, cliente_id: int, usuario: str = "system"
    ) -> AnalyticsResult | None:
        resultado = desativar_cliente_receita(cliente_id, usuario)
        self.invalidar_cache_analytics()
        return resultado

    def listar_contratos_receita(
        self,
        ativo: bool | None = None,
        cliente_id: int | None = None,
        departamento: str | None = None,
        mes: int | None = None,
        ano: int | None = None,
    ) -> AnalyticsRows:
        return listar_contratos_receita(
            ativo=ativo,
            cliente_id=cliente_id,
            departamento=departamento,
            mes=mes,
            ano=ano,
        )

    def obter_contrato_receita(self, contrato_id: int) -> AnalyticsResult | None:
        return obter_contrato_receita(contrato_id)

    def salvar_contrato_receita(
        self,
        payload: Payload,
        contrato_id: int | None = None,
        usuario: str = "system",
    ) -> AnalyticsResult | None:
        resultado = salvar_contrato_receita(payload, contrato_id, usuario)
        self.invalidar_cache_analytics()
        return resultado

    def desativar_contrato_receita(
        self, contrato_id: int, usuario: str = "system"
    ) -> AnalyticsResult | None:
        resultado = desativar_contrato_receita(contrato_id, usuario)
        self.invalidar_cache_analytics()
        return resultado

    def obter_analise_anomalias(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        return calcular_analise_anomalias(
            cast(AnalyticsServiceProtocol, self), mes, ano, filters
        )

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

    def obter_calendario_risco(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        mapa = self.obter_mapa_conformidade_diario(mes, ano, filters)
        intervalos = self.obter_mapa_intervalos(mes, ano, filters)
        risco_fin = self.obter_risco_trabalhista_financeiro(mes, ano, filters)
        por_data: dict[str, AnalyticsResult] = {
            item["data"]: {**item, "valor_estimado": 0.0, "intervalos": 0}
            for item in mapa["dias"]
        }
        for item in intervalos["ocorrencias"]:
            dia = por_data.setdefault(
                str(item["data"]),
                {
                    "data": item["data"],
                    "status": "atencao",
                    "riscos": [],
                    "peso": 0,
                    "funcionarios": 0,
                    "pjs": 0,
                    "clts": 0,
                    "valor_estimado": 0.0,
                    "intervalos": 0,
                },
            )
            dia["intervalos"] += 1
            dia["peso"] += 1
            dia["riscos"].append(item["tipo"])
        for item in _as_mapping_list(risco_fin.get("detalhes")):
            data_key = str(item["data"])
            dia = por_data.setdefault(
                data_key,
                {
                    "data": item["data"],
                    "status": "atencao",
                    "riscos": [],
                    "peso": 0,
                    "funcionarios": 0,
                    "pjs": 0,
                    "clts": 0,
                    "valor_estimado": 0.0,
                    "intervalos": 0,
                },
            )
            dia["valor_estimado"] += _as_float(item.get("valor_estimado"))
            dia["peso"] += 2
            dia["riscos"].append(item["categoria"])
        dias: AnalyticsRows = []
        for item in por_data.values():
            item["valor_estimado"] = round(item["valor_estimado"], 2)
            if item["peso"] >= 5:
                item["status"] = "risco"
            elif item["peso"] > 0:
                item["status"] = "atencao"
            dias.append(item)
        dias.sort(key=lambda item: item["data"])
        return {
            "dias": dias,
            "resumo": {
                "risco": sum(1 for i in dias if i["status"] == "risco"),
                "atencao": sum(1 for i in dias if i["status"] == "atencao"),
                "ok": sum(1 for i in dias if i["status"] == "ok"),
            },
        }

    def obter_comparador_mensal_automatico(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        mes_ant, ano_ant = self._periodo_anterior(mes, ano)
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

    def obter_central_alertas_inteligentes(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        alertas: AnalyticsRows = []
        for item in self.obter_analise_anomalias(mes, ano, filters)["anomalias"][:20]:
            alertas.append(
                self._risco_item(
                    "anomalia",
                    item["tipo"],
                    item["detalhe"],
                    item["pontos"],
                    item["funcionario_id"],
                    item["funcionario"],
                    item["data"],
                )
            )
        risco_financeiro = self.obter_risco_trabalhista_financeiro(
            mes, ano, filters
        )
        for item in _as_mapping_list(risco_financeiro.get("detalhes"))[:20]:
            pontos = 80 if item["severidade"] == "critical" else 45
            alertas.append(
                self._risco_item(
                    "risco_clt",
                    item["categoria"],
                    item["descricao"],
                    pontos,
                    item["funcionario_id"],
                    item["funcionario"],
                    item["data"],
                    item["valor_estimado"],
                )
            )
        for item in self.obter_risco_vinculo_pj(mes, ano, filters)[:20]:
            if item["score"] >= 35:
                alertas.append(
                    self._risco_item(
                        "risco_pj",
                        f"Risco PJ: {item['nome']}",
                        ", ".join(item["sinais"]),
                        item["score"],
                        item["funcionario_id"],
                        item["nome"],
                    )
                )
        for item in self.obter_central_documentos_pendentes(mes, ano, filters)["itens"][
            :30
        ]:
            alertas.append(
                self._risco_item(
                    "documento",
                    item["tipo"],
                    item["detalhe"],
                    35,
                    item["funcionario_id"],
                    item["funcionario"],
                )
            )
        alertas.sort(key=lambda item: item["pontos"], reverse=True)
        periodo = f"{ano}-{mes:02d}"
        decisoes = {
            item["alert_key"]: item for item in self.listar_decisoes_alertas(mes, ano)
        }
        for alerta in alertas:
            alerta["key"] = self._alerta_key(alerta, periodo)
            decisao = decisoes.get(alerta["key"])
            alerta["decisao"] = decisao or {
                "status": "pendente",
                "comentario": "",
                "tratado_manualmente": 0,
            }
        return {
            "resumo": {
                "total": len(alertas),
                "criticos": sum(1 for i in alertas if i["severidade"] == "critical"),
                "atencao": sum(1 for i in alertas if i["severidade"] == "warning"),
                "tratados": sum(
                    1 for i in alertas if i["decisao"].get("tratado_manualmente")
                ),
            },
            "alertas": alertas[:80],
        }

    @staticmethod
    def _alerta_key(alerta: Record, periodo: str) -> str:
        raw = "|".join(
            [
                periodo,
                str(alerta.get("tipo") or ""),
                str(alerta.get("funcionario_id") or ""),
                str(alerta.get("data") or ""),
                str(alerta.get("titulo") or ""),
            ]
        )
        return raw.lower().replace(" ", "_")[:220]

    def listar_decisoes_alertas(
        self, mes: int, ano: int
    ) -> list[Mapping[str, Any]]:
        AnalyticsWorkflowService.garantir_schema()
        periodo = f"{ano}-{mes:02d}"
        rows = (
            get_db()
            .execute(
                """
            SELECT *
            FROM alerta_decisoes
            WHERE periodo=?
            ORDER BY atualizado_em DESC
            """,
                (periodo,),
            )
            .fetchall()
        )
        return [dict(row) for row in rows]

    def _obter_resumo_auditoria_comercial(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        resumo: AnalyticsResult | None = None,
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        resumo = resumo or {}
        periodo = f"{ano}-{mes:02d}"
        db = get_db()
        tratados = (
            db.execute(
                """
            SELECT COUNT(*)
            FROM alerta_decisoes
            WHERE periodo = ? AND tratado_manualmente = 1
            """,
                (periodo,),
            ).fetchone()[0]
            or 0
        )

        if filtros:
            alteracoes = len(self.obter_auditoria_visual(mes, ano, filtros, limite=100))
        else:
            inicio = f"{ano}-{mes:02d}-01"
            fim = f"{ano}-{mes:02d}-{calendar.monthrange(ano, mes)[1]:02d}"
            alteracoes = (
                db.execute(
                    """
                SELECT COUNT(*)
                FROM auditoria_log
                WHERE date(data_hora) BETWEEN ? AND ?
                """,
                    (inicio, fim),
                ).fetchone()[0]
                or 0
            )

        return {
            "alteracoes_auditadas": int(alteracoes or 0),
            "documentos_pendentes": int(resumo.get("documentos_pendentes") or 0),
            "alertas_tratados": int(tratados or 0),
        }

    def salvar_decisao_alerta(
        self, payload: Payload, usuario: str = "system"
    ) -> list[Mapping[str, Any]]:
        periodo = str(
            payload.get("periodo")
            or f"{_as_int(payload.get('ano'), datetime.now().year)}-"
            f"{_as_int(payload.get('mes'), datetime.now().month):02d}"
        )
        now = datetime.now().isoformat()
        db = AnalyticsWorkflowService.garantir_schema()
        atual = db.execute(
            "SELECT * FROM alerta_decisoes WHERE alert_key=? AND periodo=?",
            (payload.get("alert_key") or payload.get("key"), periodo),
        ).fetchone()
        workflow = AnalyticsWorkflowService.normalizar_decisao(
            payload,
            dict(atual) if atual else None,
            usuario=usuario,
        )
        tratado_manualmente = payload.get("tratado_manualmente") in (
            1,
            True,
            "1",
            "true",
            "on",
        ) or workflow["resultado_revisao"] in {"confirmada", "falso_positivo"}
        db.execute(
            """
            INSERT INTO alerta_decisoes (
                alert_key, tipo, titulo, funcionario_id, periodo, status,
                comentario, tratado_manualmente, criado_por, criado_em, atualizado_em,
                responsavel, prioridade, vencimento, sla_horas, impacto_financeiro,
                evidencia, proximo_passo, concluido_em, resultado_revisao,
                revisado_por, revisado_em
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(alert_key, periodo) DO UPDATE SET
                tipo=excluded.tipo,
                titulo=excluded.titulo,
                funcionario_id=excluded.funcionario_id,
                status=excluded.status,
                comentario=excluded.comentario,
                tratado_manualmente=excluded.tratado_manualmente,
                responsavel=excluded.responsavel,
                prioridade=excluded.prioridade,
                vencimento=excluded.vencimento,
                sla_horas=excluded.sla_horas,
                impacto_financeiro=excluded.impacto_financeiro,
                evidencia=excluded.evidencia,
                proximo_passo=excluded.proximo_passo,
                concluido_em=excluded.concluido_em,
                resultado_revisao=excluded.resultado_revisao,
                revisado_por=excluded.revisado_por,
                revisado_em=excluded.revisado_em,
                atualizado_em=excluded.atualizado_em
            """,
            (
                payload.get("alert_key") or payload.get("key"),
                payload.get("tipo") or "analytics",
                payload.get("titulo") or "",
                payload.get("funcionario_id") or None,
                periodo,
                workflow["status"],
                payload.get("comentario") or "",
                1 if tratado_manualmente else 0,
                usuario,
                now,
                now,
                workflow["responsavel"],
                workflow["prioridade"],
                workflow["vencimento"],
                workflow["sla_horas"],
                workflow["impacto_financeiro"],
                workflow["evidencia"],
                workflow["proximo_passo"],
                workflow["concluido_em"],
                workflow["resultado_revisao"],
                workflow["revisado_por"],
                workflow["revisado_em"],
            ),
        )
        db.commit()
        self.invalidar_cache_analytics()
        return self.listar_decisoes_alertas(
            int(periodo.split("-")[1]), int(periodo.split("-")[0])
        )

    def listar_metas_analytics(
        self,
        data_referencia: str = "",
        escopo_tipo: str = "",
        escopo_valor: str = "",
    ) -> list[Meta]:
        return AnalyticsWorkflowService.listar_metas(
            data_referencia, escopo_tipo, escopo_valor
        )

    def salvar_meta_analytics(
        self, payload: Payload, usuario: str = "system"
    ) -> list[Meta]:
        resultado = AnalyticsWorkflowService.salvar_meta(payload, usuario)
        self.invalidar_cache_analytics()
        return resultado

    def obter_onboarding_guiado(
        self, mes: int | None = None, ano: int | None = None, filters: Filters = None
    ) -> AnalyticsResult:
        db = get_db()
        hoje = date.today()
        mes = int(mes or hoje.month)
        ano = int(ano or hoje.year)
        filtros = self._normalize_filters(filters)
        empresa = db.execute("SELECT nome, cnpj FROM empresa WHERE id=1").fetchone()
        funcionarios = (
            db.execute("SELECT COUNT(*) FROM funcionarios WHERE ativo=1").fetchone()[0]
            or 0
        )
        mensalistas = db.execute("""
            SELECT COUNT(*)
            FROM funcionarios
            WHERE ativo=1
              AND tipo_pagamento='mensal'
              AND COALESCE(cnpj_terceirizado_hash, '') = ''
            """).fetchone()[0] or 0
        horistas = max(0, funcionarios - mensalistas)
        escalas = db.execute("""
            SELECT COUNT(DISTINCT e.funcionario_id)
            FROM escalas_funcionarios e
            JOIN funcionarios f ON f.id = e.funcionario_id
            WHERE e.ativo=1
              AND f.ativo=1
              AND f.tipo_pagamento='mensal'
              AND COALESCE(f.cnpj_terceirizado_hash, '') = ''
            """).fetchone()[0] or 0
        regras = self.obter_regras_trabalhistas()
        documentos = self.obter_central_documentos_pendentes(mes, ano, filtros)
        pendencias_documentos = documentos.get("itens", [])
        salvos = {
            row["chave"]: dict(row)
            for row in db.execute("SELECT * FROM onboarding_itens").fetchall()
        }
        itens_base: list[tuple[str, str, str, bool, str, str, str]] = [
            (
                "empresa",
                "Dados da empresa",
                "empresa",
                bool(
                    empresa and empresa["nome"] and empresa["nome"] != "Minha Empresa"
                ),
                "Nome e dados principais cadastrados.",
                "/configuracoes",
                "Configurar",
            ),
            (
                "funcionarios",
                "Funcionários ativos",
                "cadastro",
                funcionarios > 0,
                f"{funcionarios} funcionário(s) ativo(s).",
                "/funcionarios",
                "Gerenciar",
            ),
            (
                "classificacao",
                "Classificação CLT/PJ/Horista",
                "cadastro",
                mensalistas + horistas > 0,
                f"{mensalistas} CLT mensalista(s), {horistas} horista(s)/PJ.",
                "/funcionarios",
                "Classificar",
            ),
            (
                "regras",
                "Regras trabalhistas CLT de referência",
                "analytics",
                bool(regras),
                "Limites e adicionais configurados para simulação de CLT.",
                f"/analytics/gestao?mes={mes}&ano={ano}#tab-regras",
                "Configurar",
            ),
            (
                "escalas",
                "Escalas informativas CLT",
                "jornada",
                mensalistas == 0 or escalas > 0,
                f"{escalas} escala(s) CLT cadastrada(s) para {mensalistas} CLT ativo(s).",
                f"/analytics/gestao?mes={mes}&ano={ano}#tab-escalas",
                "Cadastrar",
            ),
            (
                "documentos",
                "Documentos e assinatura manual",
                "governanca",
                len(pendencias_documentos) == 0,
                (
                    f"Sem pendências documentais em {mes:02d}/{ano}."
                    if not pendencias_documentos
                    else f"{len(pendencias_documentos)} pendência(s) documental(is) em {mes:02d}/{ano}."
                ),
                f"/analytics/impactos?mes={mes}&ano={ano}#tab-documentos",
                "Abrir",
            ),
            (
                "backup",
                "Backup e saúde técnica",
                "operacao",
                True,
                "Healthcheck, jobs e backup disponíveis.",
                "/configuracoes",
                "Abrir",
            ),
        ]
        itens: AnalyticsRows = []
        for chave, titulo, categoria, ok, detalhe, acao_href, acao_label in itens_base:
            salvo = salvos.get(chave, {})
            status = salvo.get("status") or ("concluido" if ok else "pendente")
            itens.append(
                {
                    "chave": chave,
                    "titulo": titulo,
                    "categoria": categoria,
                    "status": status,
                    "detalhe": detalhe,
                    "comentario": salvo.get("comentario", ""),
                    "automatico_ok": ok,
                    "acao_href": acao_href,
                    "acao_label": acao_label,
                    "confirmavel": False,
                    "funcionario_id": "",
                    "tipo": "",
                }
            )

        def doc_chave(item: Record) -> str:
            raw = f"{item.get('funcionario_id', '')}_{item.get('tipo', '')}"
            slug = "".join(ch.lower() if ch.isalnum() else "_" for ch in raw)
            return "documento_" + "_".join(part for part in slug.split("_") if part)

        for pendencia in pendencias_documentos:
            chave = doc_chave(pendencia)
            salvo = salvos.get(chave, {})
            status_calculado = pendencia.get("status") or "pendente"
            status_padrao = (
                "em_andamento" if status_calculado == "manual" else "pendente"
            )
            itens.append(
                {
                    "chave": chave,
                    "titulo": f"{pendencia.get('funcionario', '-')}: {pendencia.get('tipo', 'Documento')}",
                    "categoria": "governanca",
                    "status": salvo.get("status") or status_padrao,
                    "detalhe": pendencia.get("detalhe")
                    or "Pendência documental calculada.",
                    "comentario": salvo.get("comentario", ""),
                    "automatico_ok": False,
                    "confirmavel": bool(pendencia.get("confirmavel")),
                    "funcionario_id": pendencia.get("funcionario_id") or "",
                    "tipo": pendencia.get("tipo") or "",
                    "acao_href": pendencia.get("acao_href")
                    or f"/analytics/impactos?mes={mes}&ano={ano}#tab-documentos",
                    "acao_label": pendencia.get("acao_label") or "Abrir",
                }
            )
        concluidos = sum(1 for item in itens if item["status"] == "concluido")
        return {
            "resumo": {
                "total": len(itens),
                "concluidos": concluidos,
                "percentual": round(concluidos / max(1, len(itens)) * 100, 1),
            },
            "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
            "filters": filtros,
            "itens": itens,
        }

    def salvar_onboarding_item(
        self, payload: Payload, usuario: str = "system"
    ) -> AnalyticsResult:
        now = datetime.now().isoformat()
        db = get_db()
        if (
            payload.get("status") == "concluido"
            and payload.get("confirmavel") in (1, True, "1", "true", "on")
            and payload.get("funcionario_id")
            and payload.get("tipo")
        ):
            self.salvar_documento_conferencia(payload, usuario=usuario)

        db.execute(
            """
            INSERT INTO onboarding_itens (chave, titulo, categoria, status, comentario, atualizado_por, atualizado_em)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(chave) DO UPDATE SET
                titulo=excluded.titulo,
                categoria=excluded.categoria,
                status=excluded.status,
                comentario=excluded.comentario,
                atualizado_por=excluded.atualizado_por,
                atualizado_em=excluded.atualizado_em
            """,
            (
                payload.get("chave"),
                payload.get("titulo") or payload.get("chave"),
                payload.get("categoria") or "geral",
                payload.get("status") or "pendente",
                payload.get("comentario") or "",
                usuario,
                now,
            ),
        )
        db.commit()
        mes = _as_int(payload.get("mes")) or None
        ano = _as_int(payload.get("ano")) or None
        return self.obter_onboarding_guiado(mes, ano)

    def obter_comparador_cenarios_estrategicos(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        financeiro = self.obter_dashboard_financeiro(mes, ano, filters)
        simulador = self.obter_simulador_cenarios(mes, ano, filters)
        matriz = self.obter_matriz_clt_pj_horista(mes, ano, filters)
        risco = self.obter_risco_trabalhista_financeiro(mes, ano, filters)
        resumo_financeiro = _as_mapping(financeiro.get("resumo"))
        total_atual = _as_float(
            resumo_financeiro.get("custo_total") or financeiro.get("custo_total")
        )
        impacto_40h = _as_float(simulador.get("impacto_incremental_40h"))
        passivo = _as_float(risco.get("valor_total_estimado"))
        custo_regularizacao = round(passivo * 0.35, 2)
        return {
            "resumo": {
                "custo_atual": round(total_atual, 2),
                "impacto_40h": round(impacto_40h, 2),
                "passivo_estimado": round(passivo, 2),
                "colaboradores": matriz["resumo"]["total"],
            },
            "cenarios": [
                {
                    "nome": "Atual",
                    "custo_estimado": round(total_atual, 2),
                    "risco_estimado": round(passivo, 2),
                    "impacto": "Base operacional atual",
                    "recomendacao": "Manter monitoramento e decisões manuais documentadas.",
                },
                {
                    "nome": "Jornada 40h",
                    "custo_estimado": round(total_atual + impacto_40h, 2),
                    "risco_estimado": round(max(0, passivo - impacto_40h * 0.2), 2),
                    "impacto": f"Incremento previsto de R$ {impacto_40h:.2f}",
                    "recomendacao": "Avaliar setores com maior impacto antes de alterar política.",
                },
                {
                    "nome": "Regularização dirigida",
                    "custo_estimado": round(total_atual + custo_regularizacao, 2),
                    "risco_estimado": round(passivo * 0.55, 2),
                    "impacto": "Prioriza vínculos e pendências de maior valor provável.",
                    "recomendacao": "Usar como simulação de gestão; não altera vínculo automaticamente.",
                },
            ],
            "premissas": [
                "Funcionários por hora e PJs são tratados como contratuais nos indicadores trabalhistas.",
                "Os valores são estimativas gerenciais e não substituem análise jurídica ou contábil.",
                "Nenhum cenário altera ponto, contrato, assinatura ou fechamento.",
            ],
        }

    def obter_assistente_implantacao(
        self, mes: int | None = None, ano: int | None = None, filters: Filters = None
    ) -> AnalyticsResult:
        onboarding = self.obter_onboarding_guiado(mes, ano, filters)
        grupos: dict[Any, dict[str, Any]] = {}
        for item in onboarding["itens"]:
            categoria = item["categoria"]
            grupo = grupos.setdefault(
                categoria,
                {
                    "categoria": categoria,
                    "total": 0,
                    "concluidos": 0,
                    "pendentes": 0,
                    "itens": [],
                },
            )
            grupo["total"] += 1
            if item["status"] == "concluido":
                grupo["concluidos"] += 1
            else:
                grupo["pendentes"] += 1
            grupo["itens"].append(item)
        etapas: AnalyticsRows = []
        for grupo in grupos.values():
            progresso = round(grupo["concluidos"] / max(1, grupo["total"]) * 100, 1)
            grupo["progresso"] = progresso
            grupo["status"] = (
                "Concluído"
                if progresso == 100
                else "Em andamento" if progresso else "Pendente"
            )
            etapas.append(grupo)
        return {
            "progresso_geral": onboarding["resumo"]["percentual"],
            "etapas": etapas,
            "proximas_acoes": [
                item for item in onboarding["itens"] if item["status"] != "concluido"
            ][:8],
        }

    def obter_centro_evidencias(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        alertas = self.obter_central_alertas_inteligentes(mes, ano, filters)
        documentos = self.obter_central_documentos_pendentes(mes, ano, filters)
        auditoria = self.obter_auditoria_visual(mes, ano, filters, limite=25)
        decisoes = self.listar_decisoes_alertas(mes, ano)
        evidencias: AnalyticsRows = []
        for item in alertas["alertas"][:20]:
            evidencias.append(
                {
                    "origem": "Alerta",
                    "titulo": item["titulo"],
                    "funcionario": item.get("funcionario") or "-",
                    "status": item.get("decisao", {}).get("status", "pendente"),
                    "valor": item.get("valor") or 0,
                    "atalho": f"/analytics/gestao-avancada?mes={mes}&ano={ano}",
                }
            )
        for item in documentos["itens"][:20]:
            evidencias.append(
                {
                    "origem": "Documento",
                    "titulo": item["tipo"],
                    "funcionario": item["funcionario"],
                    "status": item["status"],
                    "valor": 0,
                    "atalho": f"/analytics/impactos?mes={mes}&ano={ano}",
                }
            )
        for item in auditoria[:20]:
            evidencias.append(
                {
                    "origem": "Auditoria",
                    "titulo": item["acao"],
                    "funcionario": item.get("funcionario") or "-",
                    "status": item.get("status") or "registrado",
                    "valor": 0,
                    "atalho": "/auditoria",
                }
            )
        return {
            "resumo": {
                "alertas": alertas["resumo"]["total"],
                "documentos": documentos["resumo"]["pendencias"],
                "alteracoes": len(auditoria),
                "decisoes": len(decisoes),
            },
            "evidencias": evidencias[:50],
        }

    def obter_mapa_dependencias_operacionais(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        rows = self._listar_registros_ponto_periodo(mes, ano, filters)
        setores: dict[str, dict[str, Any]] = {}
        funcionarios: dict[Any, dict[str, Any]] = {}
        for row in rows:
            setor = row["departamento"] or "Sem setor"
            horas = float(row["total_horas"] or 0)
            custo = horas * self._valor_hora_funcionario(row)
            setor_item = setores.setdefault(
                setor,
                {"setor": setor, "funcionarios": set(), "horas": 0.0, "custo": 0.0},
            )
            setor_item["funcionarios"].add(row["funcionario_id"])
            setor_item["horas"] += horas
            setor_item["custo"] += custo
            func = funcionarios.setdefault(
                row["funcionario_id"],
                {
                    "funcionario_id": row["funcionario_id"],
                    "nome": decrypt_text(row["nome"]),
                    "setor": setor,
                    "categoria": "PJ/Horista" if self._is_pj_row(row) else "CLT",
                    "horas": 0.0,
                    "custo": 0.0,
                },
            )
            func["horas"] += horas
            func["custo"] += custo
        total_horas = sum(item["horas"] for item in setores.values())
        total_custo = sum(item["custo"] for item in setores.values())
        setores_saida: AnalyticsRows = []
        for item in setores.values():
            setores_saida.append(
                {
                    "setor": item["setor"],
                    "funcionarios": len(item["funcionarios"]),
                    "horas": round(item["horas"], 2),
                    "custo": round(item["custo"], 2),
                    "participacao_horas": round(
                        item["horas"] / max(1, total_horas) * 100, 1
                    ),
                    "participacao_custo": round(
                        item["custo"] / max(1, total_custo) * 100, 1
                    ),
                }
            )
        setores_saida.sort(key=lambda item: item["participacao_horas"], reverse=True)
        pessoas_chave = sorted(
            funcionarios.values(), key=lambda item: item["horas"], reverse=True
        )[:12]
        for item in pessoas_chave:
            item["horas"] = round(item["horas"], 2)
            item["custo"] = round(item["custo"], 2)
            item["participacao_horas"] = round(
                item["horas"] / max(1, total_horas) * 100, 1
            )
        return {
            "resumo": {
                "setores": len(setores_saida),
                "pessoas_chave": len(pessoas_chave),
                "horas_monitoradas": round(total_horas, 2),
                "custo_monitorado": round(total_custo, 2),
            },
            "setores": setores_saida,
            "pessoas_chave": pessoas_chave,
        }

    def obter_painel_qualidade_dados(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        complementares = self.obter_analytics_complementares(mes, ano, filters)
        qualidade_base = complementares["qualidade_dados"]
        filtros = self._normalize_filters(filters)
        db = get_db()
        where_func, params_func = _build_funcionario_filter_sql(
            filtros, alias="f"
        )
        funcionarios = db.execute(
            f"""
            SELECT id, nome, cargo, departamento, tipo_pagamento, valor_hora, salario_mensal,
                   carga_horaria_mensal, cpf_hash, cnpj_terceirizado_hash, data_admissao
            FROM funcionarios f
            WHERE {where_func}
            """,
            params_func,
        ).fetchall()
        problemas: AnalyticsRows = []
        for row in funcionarios:
            nome = decrypt_text(row["nome"])
            if not row["departamento"]:
                problemas.append(
                    {
                        "tipo": "Cadastro",
                        "funcionario": nome,
                        "detalhe": "Setor sem preenchimento",
                        "severidade": "media",
                    }
                )
            if not row["cargo"]:
                problemas.append(
                    {
                        "tipo": "Cadastro",
                        "funcionario": nome,
                        "detalhe": "Cargo sem preenchimento",
                        "severidade": "media",
                    }
                )
            if row["tipo_pagamento"] == "mensal" and (
                float(row["salario_mensal"] or 0) <= 0
                or float(row["carga_horaria_mensal"] or 0) <= 0
            ):
                problemas.append(
                    {
                        "tipo": "Financeiro",
                        "funcionario": nome,
                        "detalhe": "Mensalista sem salário ou carga mensal válida",
                        "severidade": "alta",
                    }
                )
            if row["tipo_pagamento"] == "hora" and float(row["valor_hora"] or 0) <= 0:
                problemas.append(
                    {
                        "tipo": "Financeiro",
                        "funcionario": nome,
                        "detalhe": "Horista/PJ sem valor-hora válido",
                        "severidade": "alta",
                    }
                )
            if not row["cpf_hash"] and not row["cnpj_terceirizado_hash"]:
                problemas.append(
                    {
                        "tipo": "Documento",
                        "funcionario": nome,
                        "detalhe": "Sem CPF/CNPJ cadastrado",
                        "severidade": "baixa",
                    }
                )
            if not row["data_admissao"]:
                problemas.append(
                    {
                        "tipo": "Cadastro",
                        "funcionario": nome,
                        "detalhe": "Data de admissão ausente",
                        "severidade": "baixa",
                    }
                )
        score = max(
            0,
            qualidade_base["score"]
            - min(35, len([p for p in problemas if p["severidade"] == "alta"]) * 5),
        )
        return {
            "score": round(score, 1),
            "cobertura_funcionarios": qualidade_base["cobertura_funcionarios"],
            "registros_consolidados": qualidade_base["registros_consolidados"],
            "problemas": problemas[:60],
            "resumo": {
                "total": len(problemas),
                "alta": len([p for p in problemas if p["severidade"] == "alta"]),
                "media": len([p for p in problemas if p["severidade"] == "media"]),
                "baixa": len([p for p in problemas if p["severidade"] == "baixa"]),
            },
        }

    def obter_relatorio_valor_sistema(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        financeiro = self.obter_dashboard_financeiro(mes, ano, filters)
        risco = self.obter_risco_trabalhista_financeiro(mes, ano, filters)
        alertas = self.obter_central_alertas_inteligentes(mes, ano, filters)
        qualidade = self.obter_painel_qualidade_dados(mes, ano, filters)
        riscos_em_alertas = sum(
            float(item.get("valor") or 0) for item in alertas["alertas"]
        )
        riscos_tratados = sum(
            float(item.get("valor") or 0)
            for item in alertas["alertas"]
            if _as_mapping(item.get("decisao")).get("tratado_manualmente")
        )
        horas_extras = _as_mapping(financeiro.get("horas_extras"))
        indicadores = _as_mapping(financeiro.get("indicadores"))
        custo_total = _as_float(indicadores.get("custo_total_periodo"))
        risco_total = _as_float(risco.get("valor_total_estimado"))
        passivo_evitado = round(
            riscos_tratados
            + (risco_total * 0.15 if alertas["resumo"]["tratados"] else 0),
            2,
        )
        return {
            "resumo": {
                "passivo_evitado": passivo_evitado,
                "horas_extras_monitoradas": round(
                    _as_float(horas_extras.get("total")), 2
                ),
                "custo_horas_extras_monitorado": round(
                    _as_float(horas_extras.get("custo_estimado")), 2
                ),
                "inconsistencias_encontradas": qualidade["resumo"]["total"]
                + alertas["resumo"]["criticos"],
                "riscos_acompanhados_reais": round(
                    max(risco_total, riscos_em_alertas), 2
                ),
                "custo_total_monitorado": round(custo_total, 2),
            },
            "detalhes": [
                {
                    "indicador": "Passivo evitado",
                    "valor": passivo_evitado,
                    "leitura": "Valor de risco com tratamento manual registrado ou mitigacao documentada.",
                },
                {
                    "indicador": "Horas extras monitoradas",
                    "valor": round(_as_float(horas_extras.get("total")), 2),
                    "leitura": f"Custo estimado de R$ {_as_float(horas_extras.get('custo_estimado')):.2f}.",
                },
                {
                    "indicador": "Inconsistencias encontradas",
                    "valor": qualidade["resumo"]["total"]
                    + alertas["resumo"]["criticos"],
                    "leitura": "Soma de problemas de dados e alertas criticos do periodo.",
                },
                {
                    "indicador": "Riscos acompanhados em reais",
                    "valor": round(max(risco_total, riscos_em_alertas), 2),
                    "leitura": "Estimativa gerencial para acompanhamento, sem substituir analise juridica ou contabil.",
                },
            ],
            "premissas": [
                "Passivo evitado depende de decisao manual registrada nos alertas.",
                "Riscos PJ/Horista permanecem como monitoramento contratual, fora do passivo CLT automatico.",
                "Os valores ajudam a demonstrar o valor do sistema, mas nao geram lancamentos financeiros.",
            ],
        }

    def obter_linha_tempo_executiva_mensal(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        db = get_db()
        inicio = f"{ano}-{mes:02d}-01"
        fim = f"{ano}-{mes:02d}-{calendar.monthrange(ano, mes)[1]:02d}"
        eventos: AnalyticsRows = []

        def add_evento(
            data: str,
            categoria: str,
            titulo: str,
            detalhe: str = "",
            severidade: str = "info",
            valor: float = 0,
            origem: str = "sistema",
        ) -> None:
            eventos.append(
                {
                    "data": (data or inicio)[:10],
                    "categoria": categoria,
                    "titulo": titulo,
                    "detalhe": detalhe,
                    "severidade": severidade,
                    "valor": round(float(valor or 0), 2),
                    "origem": origem,
                }
            )

        for alerta in self.obter_central_alertas_inteligentes(mes, ano, filtros)[
            "alertas"
        ]:
            if alerta.get("severidade") == "critical":
                add_evento(
                    alerta.get("data") or inicio,
                    "Alerta critico",
                    alerta.get("titulo") or "Alerta critico",
                    alerta.get("descricao") or "",
                    "critical",
                    alerta.get("valor") or 0,
                    "analytics",
                )

        for decisao in self.listar_decisoes_alertas(mes, ano):
            add_evento(
                decisao.get("atualizado_em") or decisao.get("criado_em") or inicio,
                "Decisao",
                decisao.get("titulo") or decisao.get("tipo") or "Decisao de alerta",
                decisao.get("comentario") or decisao.get("status") or "",
                "success" if decisao.get("tratado_manualmente") else "info",
                0,
                decisao.get("criado_por") or "analytics",
            )

        fechamento_params: SqlParams = [mes, ano]
        fechamento_where = ["fm.mes = ?", "fm.ano = ?"]
        if filtros.get("funcionario_id"):
            fechamento_where.append("fm.funcionario_id = ?")
            fechamento_params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            fechamento_where.append("f.departamento = ?")
            fechamento_params.append(filtros["departamento"])
        for row in db.execute(
            f"""
            SELECT fm.*, f.nome
            FROM fechamentos_mensais fm
            JOIN funcionarios f ON f.id = fm.funcionario_id
            WHERE {" AND ".join(fechamento_where)}
            ORDER BY fm.atualizado_em DESC
            """,
            fechamento_params,
        ).fetchall():
            nome = decrypt_text(row["nome"])
            add_evento(
                row["atualizado_em"] or row["criado_em"],
                "Fechamento",
                f"Fechamento {row['status']}: {nome}",
                row["observacao"]
                or f"Valor liquido R$ {float(row['valor_liquido'] or 0):.2f}",
                "success" if row["status"] in ("pago", "transferido") else "warning",
                row["valor_liquido"] or 0,
                row["criado_por"] or "relatorio",
            )

        ajuste_params: list[object] = [inicio, fim]
        ajuste_where = ["date(af.criado_em) BETWEEN ? AND ?"]
        if filtros.get("funcionario_id"):
            ajuste_where.append("af.funcionario_id = ?")
            ajuste_params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            ajuste_where.append("f.departamento = ?")
            ajuste_params.append(filtros["departamento"])
        for row in db.execute(
            f"""
            SELECT af.*, f.nome
            FROM ajustes_financeiros af
            JOIN funcionarios f ON f.id = af.funcionario_id
            WHERE {" AND ".join(ajuste_where)}
            ORDER BY af.criado_em DESC
            """,
            ajuste_params,
        ).fetchall():
            add_evento(
                row["criado_em"],
                "Ajuste",
                f"Ajuste {row['tipo']}: {decrypt_text(row['nome'])}",
                row["descricao"] or "",
                "warning",
                row["valor"] or 0,
                row["criado_por"] or "financeiro",
            )

        for row in db.execute(
            """
            SELECT *
            FROM backup_eventos
            WHERE date(criado_em) BETWEEN ? AND ?
            ORDER BY criado_em DESC
            LIMIT 20
            """,
            (inicio, fim),
        ).fetchall():
            add_evento(
                row["criado_em"],
                "Backup",
                f"Backup {row['status']}",
                row["arquivo"] or row["tipo"],
                "success" if row["status"] == "ok" else "warning",
                0,
                row["origem"] or "backup",
            )

        auditoria_params: list[object] = [inicio, fim]
        auditoria_where = ["date(data_hora) BETWEEN ? AND ?"]
        if filtros.get("funcionario_id"):
            auditoria_where.append("registro_id = ?")
            auditoria_params.append(filtros["funcionario_id"])
        for row in db.execute(
            f"""
            SELECT usuario, acao, tabela, registro_id, data_hora
            FROM auditoria_log
            WHERE {" AND ".join(auditoria_where)}
            ORDER BY data_hora DESC
            LIMIT 25
            """,
            auditoria_params,
        ).fetchall():
            add_evento(
                row["data_hora"],
                "Mudanca relevante",
                row["acao"],
                f"{row['tabela'] or '-'} #{row['registro_id'] or '-'}",
                "info",
                0,
                row["usuario"],
            )

        eventos.sort(key=lambda item: (item["data"], item["categoria"], item["titulo"]))
        return {
            "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
            "resumo": {
                "total": len(eventos),
                "alertas_criticos": len(
                    [e for e in eventos if e["categoria"] == "Alerta critico"]
                ),
                "decisoes": len([e for e in eventos if e["categoria"] == "Decisao"]),
                "fechamentos": len(
                    [e for e in eventos if e["categoria"] == "Fechamento"]
                ),
                "backups": len([e for e in eventos if e["categoria"] == "Backup"]),
            },
            "eventos": eventos[:120],
        }

    def obter_biblioteca_observacoes_padronizadas(self) -> AnalyticsResult:
        return {
            "categorias": [
                {
                    "categoria": "alertas",
                    "titulo": "Alertas e riscos",
                    "observacoes": [
                        "Alerta revisado pela gestao; manter acompanhamento no proximo fechamento.",
                        "Evidencia conferida manualmente e pendencia encaminhada ao responsavel interno.",
                        "Risco conhecido e aceito temporariamente, com nova revisao prevista no proximo ciclo.",
                        "Necessaria validacao documental antes de considerar o item tratado.",
                    ],
                },
                {
                    "categoria": "auditoria",
                    "titulo": "Auditoria",
                    "observacoes": [
                        "Alteracao conferida contra documento ou solicitacao interna registrada.",
                        "Lancamento manual realizado para corrigir inconsistencia identificada na importacao.",
                        "Registro mantido para rastreabilidade; sem impacto financeiro automatico.",
                        "Revisao feita por amostragem, com pontos criticos preservados para acompanhamento.",
                    ],
                },
                {
                    "categoria": "fechamento",
                    "titulo": "Fechamento manual",
                    "observacoes": [
                        "Fechamento conferido manualmente antes da marcacao como pago.",
                        "Saldo transferido para o proximo mes por decisao operacional registrada.",
                        "Pendencia documental nao bloqueia o fechamento, mas permanece em acompanhamento.",
                        "Valores revisados em conjunto com ponto, vales e ajustes do periodo.",
                    ],
                },
            ],
            "uso_recomendado": [
                "Usar como comentario inicial e complementar com responsavel, data e documento quando existir.",
                "Evitar texto que prometa regularizacao automatica de contrato, assinatura, ponto ou folha.",
                "Registrar decisao humana quando o item envolver risco financeiro ou trabalhista.",
            ],
        }

    def obter_comparacao_previsoes_cenarios(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        base = self.prever_absenteismo_e_custos_sazonal(mes, ano, filters)
        configuracao = [
            item for item in self.listar_premissas_forecast() if item.get("ativo", True)
        ]
        cenarios: AnalyticsRows = []
        for item in configuracao:
            fator_abs = float(item.get("fator_absenteismo") or 1)
            fator_custo = float(item.get("fator_custo") or 1)
            fator_ampliado = float(item.get("fator_custo_ampliado") or fator_custo)
            cenarios.append(
                {
                    "chave": item["chave"],
                    "nome": item["nome"],
                    "fator": fator_custo,
                    "fatores": {
                        "absenteismo": fator_abs,
                        "custo": fator_custo,
                        "custo_ampliado": fator_ampliado,
                    },
                    "absenteismo_previsto": round(
                        float(base.get("forecast_absenteismo") or 0) * fator_abs, 2
                    ),
                    "custo_previsto": round(
                        float(base.get("forecast_custo_total") or 0) * fator_custo, 2
                    ),
                    "custo_ampliado_previsto": round(
                        float(
                            base.get("forecast_custo_total_ampliado")
                            or base.get("forecast_custo_total")
                            or 0
                        )
                        * fator_ampliado,
                        2,
                    ),
                    "leitura": item.get("descricao", ""),
                }
            )
        return {
            "metodo": base.get("metodo", "media_ponderada"),
            "sazonalidade": base.get("sazonalidade", {}),
            "confianca": base.get("confianca", {}),
            "faixas": base.get("faixas", {}),
            "validacao_historica": base.get("validacao_historica", {}),
            "desempenho_snapshots": base.get("desempenho_snapshots", {}),
            "premissas_configuraveis": configuracao,
            "cenarios": cenarios,
        }

    def obter_central_estrategica(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"estrategico:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached
        dados = {
            "comparador_cenarios": self.obter_comparador_cenarios_estrategicos(
                mes, ano, filtros
            ),
            "assistente_implantacao": self.obter_assistente_implantacao(
                mes, ano, filters
            ),
            "centro_evidencias": self.obter_centro_evidencias(mes, ano, filtros),
            "mapa_dependencias": self.obter_mapa_dependencias_operacionais(
                mes, ano, filtros
            ),
            "qualidade_dados": self.obter_painel_qualidade_dados(mes, ano, filtros),
            "relatorio_valor_sistema": self.obter_relatorio_valor_sistema(
                mes, ano, filtros
            ),
            "linha_tempo_executiva": self.obter_linha_tempo_executiva_mensal(
                mes, ano, filtros
            ),
            "biblioteca_observacoes": self.obter_biblioteca_observacoes_padronizadas(),
            "previsoes_cenarios": self.obter_comparacao_previsoes_cenarios(
                mes, ano, filtros
            ),
            "frescor_dados": self.obter_frescor_analytics(),
        }
        self.cache.set(cache_key, dados, 300)
        return dados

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

    def obter_dashboard_dono(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        db = get_db()
        funcionarios = (
            db.execute("SELECT COUNT(*) FROM funcionarios WHERE ativo=1").fetchone()[0]
            or 0
        )
        usuarios = db.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] or 0
        registros = (
            db.execute("SELECT COUNT(*) FROM registros_ponto").fetchone()[0] or 0
        )
        backups = db.execute("SELECT COUNT(*) FROM backup_eventos").fetchone()[0] or 0
        inteligencia = self.obter_central_alertas_inteligentes(mes, ano, filters)
        lucro = self.obter_painel_lucratividade_contratos(mes, ano, filters)
        return {
            "resumo": {
                "empresas": 1,
                "usuarios": usuarios,
                "funcionarios_ativos": funcionarios,
                "registros_ponto": registros,
                "backups": backups,
                "alertas_inteligentes": inteligencia["resumo"]["total"],
                "custo_total_monitorado": lucro["resumo"]["custo_total"],
            },
            "modulos": [
                {"nome": "Folha/Ponto", "status": "ativo", "href": "/ponto"},
                {
                    "nome": "Analytics",
                    "status": "ativo",
                    "href": "/analytics/executivo",
                },
                {
                    "nome": "Impactos e Dossies",
                    "status": "ativo",
                    "href": "/analytics/impactos",
                },
                {
                    "nome": "Rentabilidade",
                    "status": "ativo",
                    "href": "/analytics/gestao-avancada",
                },
            ],
        }

    def obter_suite_gestao_avancada(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"gestao_avancada:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached
        resultado: AnalyticsResult = {
            "mes": mes,
            "ano": ano,
            "lucratividade": self.obter_painel_lucratividade_contratos(
                mes, ano, filters
            ),
            "anomalias": self.obter_analise_anomalias(mes, ano, filters),
            "ranking_setores": self.obter_ranking_eficiencia_setores(mes, ano, filters),
            "calendario_risco": self.obter_calendario_risco(mes, ano, filters),
            "comparador_mensal": self.obter_comparador_mensal_automatico(
                mes, ano, filters
            ),
            "alertas_inteligentes": self.obter_central_alertas_inteligentes(
                mes, ano, filters
            ),
            "dashboard_dono": self.obter_dashboard_dono(mes, ano, filters),
        }
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado

    def obter_resumo_comercial_sistema(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"resumo_sistema:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached
        impactos = self.obter_central_impacto_jornada(mes, ano, filtros)
        gestao = self.obter_suite_gestao_avancada(mes, ano, filtros)
        db = get_db()
        resumo: AnalyticsResult = {
            "funcionarios_ativos": db.execute(
                "SELECT COUNT(*) FROM funcionarios WHERE ativo=1"
            ).fetchone()[0]
            or 0,
            "usuarios": db.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] or 0,
            "registros_ponto": db.execute(
                "SELECT COUNT(*) FROM registros_ponto"
            ).fetchone()[0]
            or 0,
            "setores": db.execute(
                "SELECT COUNT(DISTINCT departamento) FROM funcionarios WHERE ativo=1"
            ).fetchone()[0]
            or 0,
            "passivo_clt_estimado": impactos["risco_trabalhista_financeiro"][
                "valor_total_estimado"
            ],
            "alertas_inteligentes": gestao["alertas_inteligentes"]["resumo"]["total"],
            "alertas_tratados": gestao["alertas_inteligentes"]["resumo"]["tratados"],
            "documentos_pendentes": impactos["documentos_pendentes"]["resumo"][
                "pendencias"
            ],
            "anomalias": gestao["anomalias"]["resumo"]["total"],
            "custo_monitorado": gestao["lucratividade"]["resumo"]["custo_total"],
        }
        modulos: list[dict[str, Any]] = [
            {
                "nome": "Ponto e folha operacional",
                "valor": "Controle manual com cálculos, vales, fechamento e relatórios.",
                "href": "/ponto",
            },
            {
                "nome": "Analytics executivo",
                "valor": "Visão financeira, operacional e de risco por período, setor e funcionário.",
                "href": "/analytics/executivo",
            },
            {
                "nome": "Gestão trabalhista preventiva",
                "valor": "Risco CLT estimado, matriz CLT/PJ/Horista e mapa de intervalos.",
                "href": "/analytics/impactos",
            },
            {
                "nome": "Dossiês e auditoria",
                "valor": "Dossiê mensal, alterações do ponto e documentos pendentes.",
                "href": "/analytics/impactos",
                "fragment": "tab-dossie",
            },
            {
                "nome": "Gestão avançada",
                "valor": "Lucratividade, anomalias, calendário de risco, alertas e dashboard de dono.",
                "href": "/analytics/gestao-avancada",
            },
        ]
        diferenciais = [
            "Funcionário por hora é tratado como PJ/contratual nos indicadores trabalhistas.",
            "Assinaturas, documentos e fechamento continuam manuais por decisão operacional.",
            "As estimativas financeiras são apoio de decisão, não lançamento automático na folha.",
            "SQLite mantém implantação simples para equipes pequenas e uso local.",
        ]
        resultado: AnalyticsResult = {
            "mes": mes,
            "ano": ano,
            "resumo": resumo,
            "modulos": modulos,
            "diferenciais": diferenciais,
        }
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado

    def obter_relatorio_executivo_comercial(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"relatorio_comercial:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        resumo_sistema = self.obter_resumo_comercial_sistema(mes, ano, filtros)
        central = self.obter_central_estrategica(mes, ano, filtros)
        inteligencia = self.obter_inteligencia_operacional(mes, ano, filtros)
        valor = central["relatorio_valor_sistema"]
        qualidade = central["qualidade_dados"]
        alertas = self.obter_central_alertas_inteligentes(mes, ano, filtros)
        riscos = inteligencia["risco_trabalhista_financeiro"]
        checklist = inteligencia["checklist_fechamento"]
        timeline = central["linha_tempo_executiva"]

        resumo_mes = {
            "funcionarios_ativos": resumo_sistema["resumo"]["funcionarios_ativos"],
            "setores": resumo_sistema["resumo"]["setores"],
            "registros_ponto": resumo_sistema["resumo"]["registros_ponto"],
            "custo_monitorado": resumo_sistema["resumo"]["custo_monitorado"],
            "passivo_clt_estimado": resumo_sistema["resumo"]["passivo_clt_estimado"],
        }
        valor_entregue: AnalyticsResult = {
            **valor["resumo"],
            "alertas_tratados": alertas["resumo"]["tratados"],
            "pendencias_fechamento": checklist["pendencias"],
        }
        riscos_resumo = {
            "classificacao": inteligencia["risco_trabalhista"]["classificacao"],
            "score": inteligencia["risco_trabalhista"]["score"],
            "valor_estimado": riscos["valor_total_estimado"],
            "ocorrencias": riscos["ocorrencias"],
            "top_categorias": riscos["por_categoria"][:5],
            "top_funcionarios": riscos["por_funcionario"][:5],
        }
        alertas_resumo = {
            "total": alertas["resumo"]["total"],
            "criticos": alertas["resumo"]["criticos"],
            "atencao": alertas["resumo"]["atencao"],
            "tratados": alertas["resumo"]["tratados"],
            "principais": alertas["alertas"][:10],
        }
        qualidade_resumo = {
            "score": qualidade["score"],
            "cobertura_funcionarios": qualidade["cobertura_funcionarios"],
            "registros_consolidados": qualidade["registros_consolidados"],
            "problemas_total": qualidade["resumo"]["total"],
            "problemas_alta": qualidade["resumo"]["alta"],
            "problemas_media": qualidade["resumo"]["media"],
            "problemas": qualidade["problemas"][:10],
        }

        entregas = [
            {
                "titulo": "Controle operacional mensal",
                "descricao": f"{resumo_mes['registros_ponto']} registro(s) de ponto monitorados no ciclo.",
            },
            {
                "titulo": "Gestao preventiva de risco",
                "descricao": f"R$ {float(riscos_resumo['valor_estimado'] or 0):.2f} em riscos acompanhados para decisao gerencial.",
            },
            {
                "titulo": "Qualidade e rastreabilidade",
                "descricao": f"{qualidade_resumo['score']}% de qualidade com {qualidade_resumo['problemas_total']} ponto(s) de dados para revisao.",
            },
            {
                "titulo": "Alertas tratados",
                "descricao": f"{alertas_resumo['tratados']} alerta(s) com decisao manual registrada.",
            },
        ]
        proximos_passos = [
            "Revisar alertas criticos e pendencias de fechamento antes da apresentacao ao cliente.",
            "Conferir problemas de qualidade de dados para reduzir retrabalho no proximo ciclo.",
            "Apresentar o valor monitorado como estimativa gerencial, sem promessa de automacao juridica ou contabil.",
        ]

        resultado: AnalyticsResult = {
            "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
            "resumo_mes": resumo_mes,
            "valor_entregue": valor_entregue,
            "riscos": riscos_resumo,
            "alertas": alertas_resumo,
            "qualidade_dados": qualidade_resumo,
            "entregas": entregas,
            "modulos": resumo_sistema["modulos"],
            "diferenciais": resumo_sistema["diferenciais"],
            "linha_tempo": timeline["eventos"][:12],
            "proximos_passos": proximos_passos,
            "premissas": valor["premissas"],
        }
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado

    def obter_painel_precificacao_comercial(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"precificacao_comercial:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        resumo = self.obter_resumo_comercial_sistema(mes, ano, filtros)["resumo"]
        auditoria_resumo = self._obter_resumo_auditoria_comercial(
            mes, ano, filtros, resumo
        )
        funcionarios = int(resumo["funcionarios_ativos"] or 0)
        usuarios = int(resumo["usuarios"] or 0)
        setores = int(resumo["setores"] or 0)
        documentos = int(resumo["documentos_pendentes"] or 0)
        alertas = int(resumo["alertas_inteligentes"] or 0)
        registros = int(resumo["registros_ponto"] or 0)

        modulos: list[dict[str, Any]] = [
            {
                "codigo": "ponto_folha",
                "nome": "Ponto e folha operacional",
                "ativo": True,
                "valor_base": 180.0,
                "descricao": "Cadastro, registro de ponto, vales, fechamento e relatórios.",
            },
            {
                "codigo": "analytics",
                "nome": "Analytics executivo",
                "ativo": True,
                "valor_base": 140.0,
                "descricao": "Painéis financeiros, operacionais e comparativos mensais.",
            },
            {
                "codigo": "risco_trabalhista",
                "nome": "Gestão trabalhista preventiva",
                "ativo": True,
                "valor_base": 160.0,
                "descricao": "Risco CLT/PJ, mapa de intervalos e qualidade de dados.",
            },
            {
                "codigo": "auditoria_dossies",
                "nome": "Dossiês e auditoria",
                "ativo": True,
                "valor_base": 130.0,
                "descricao": "Pacote mensal, trilha de decisões e documentos pendentes.",
            },
            {
                "codigo": "gestao_avancada",
                "nome": "Gestão avançada",
                "ativo": alertas > 0 or registros > 0,
                "valor_base": 120.0,
                "descricao": "Anomalias, calendário de risco, lucratividade e visão de dono.",
            },
        ]
        modulos_ativos = [item for item in modulos if item["ativo"]]
        valor_modulos = round(sum(item["valor_base"] for item in modulos_ativos), 2)

        valor_por_funcionario = self._valor_unitario_precificacao(funcionarios)
        valor_funcionarios = round(funcionarios * valor_por_funcionario, 2)
        fator_complexidade = self._fator_complexidade_precificacao(
            funcionarios=funcionarios,
            usuarios=usuarios,
            setores=setores,
            documentos=documentos,
            alertas=alertas,
        )
        suporte = self._suporte_precificacao(funcionarios, alertas, documentos)
        implantacao = self._implantacao_precificacao(
            funcionarios, setores, len(modulos_ativos)
        )
        mensal_base = valor_modulos + valor_funcionarios + suporte["valor"]
        valor_mensal_sugerido = round(mensal_base * fator_complexidade, 2)

        faixas: AnalyticsRows = [
            {
                "nome": "Entrada",
                "limite": "até 10 funcionários",
                "mensal": 490.0,
                "perfil": "Operação simples, poucas rotinas manuais.",
            },
            {
                "nome": "Crescimento",
                "limite": "11 a 30 funcionários",
                "mensal": 790.0,
                "perfil": "Gestão mensal com analytics e dossiês.",
            },
            {
                "nome": "Profissional",
                "limite": "31 a 80 funcionários",
                "mensal": 1290.0,
                "perfil": "Múltiplos setores, auditoria recorrente e suporte ativo.",
            },
            {
                "nome": "Custom",
                "limite": "acima de 80 funcionários",
                "mensal": valor_mensal_sugerido,
                "perfil": "Precificação consultiva por volume e suporte.",
            },
        ]
        recomendacao = self._plano_recomendado_precificacao(
            funcionarios, valor_mensal_sugerido
        )
        resultado: AnalyticsResult = {
            "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
            "empresa": {
                "funcionarios": funcionarios,
                "usuarios": usuarios,
                "setores": setores,
                "registros_ponto": registros,
                "documentos_pendentes": documentos,
                "alertas": alertas,
            },
            "modulos": modulos,
            "modulos_ativos": len(modulos_ativos),
            "componentes": {
                "valor_modulos": valor_modulos,
                "valor_funcionarios": valor_funcionarios,
                "valor_por_funcionario": valor_por_funcionario,
                "suporte": suporte,
                "fator_complexidade": fator_complexidade,
                "implantacao": implantacao,
            },
            "precos": {
                "valor_mensal_sugerido": valor_mensal_sugerido,
                "valor_implantacao_sugerido": implantacao["valor"],
                "ticket_primeiro_mes": round(
                    valor_mensal_sugerido + implantacao["valor"], 2
                ),
                "valor_anual_estimado": round(valor_mensal_sugerido * 12, 2),
            },
            "faixas": faixas,
            "recomendacao": recomendacao,
            "argumentos": [
                f"{funcionarios} funcionário(s) ativos e {setores} setor(es) monitorados.",
                f"{len(modulos_ativos)} módulo(s) ativos com valor comercial demonstrável.",
                f"{auditoria_resumo['alteracoes_auditadas']} alteração(ões) auditadas e {auditoria_resumo['documentos_pendentes']} pendência(s) documentais.",
                f"{auditoria_resumo['alertas_tratados']} alerta(s) tratado(s) no ciclo.",
            ],
            "premissas": [
                "Valores são sugestão comercial interna e podem ser ajustados por negociação.",
                "Implantação considera configuração, treinamento e conferência inicial.",
                "Suporte aumenta conforme volume, alertas e pendências mensais.",
            ],
        }
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado

    @staticmethod
    def _valor_unitario_precificacao(funcionarios: int) -> float:
        return valor_unitario_precificacao(funcionarios)

    @staticmethod
    def _fator_complexidade_precificacao(
        funcionarios: int,
        usuarios: int,
        setores: int,
        documentos: int,
        alertas: int,
    ) -> float:
        return fator_complexidade_precificacao(
            funcionarios,
            usuarios,
            setores,
            documentos,
            alertas,
        )

    @staticmethod
    def _suporte_precificacao(
        funcionarios: int, alertas: int, documentos: int
    ) -> SuportePrecificacao:
        return suporte_precificacao(funcionarios, alertas, documentos)

    @staticmethod
    def _implantacao_precificacao(
        funcionarios: int, setores: int, modulos_ativos: int
    ) -> ImplantacaoPrecificacao:
        return implantacao_precificacao(funcionarios, setores, modulos_ativos)

    @staticmethod
    def _plano_recomendado_precificacao(
        funcionarios: int, valor_mensal: float
    ) -> PlanoPrecificacao:
        return plano_recomendado_precificacao(funcionarios, valor_mensal)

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
                    else ("Horista/PJ" if self._is_pj_row(func) else "CLT")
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
            ORDER BY nome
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
            atual_mes, atual_ano = self._periodo_anterior(atual_mes, atual_ano)
        consolidado.reverse()
        return {"funcionario_id": funcionario_id, "linha_tempo": consolidado}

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

    def obter_alertas_inteligentes(
        self, mes: int, ano: int, filters: Filters = None, limite: int = 30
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
        alertas: AnalyticsRows = []

        rows = cursor.execute(
            f"""
            SELECT
                fp.funcionario_id,
                f.nome,
                COUNT(*) AS dias,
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
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN COALESCE(fp.atraso_minutos, 0) ELSE 0 END
                ) AS minutos_atraso,
                SUM(COALESCE(fp.horas_extras, 0)) AS horas_extras,
                SUM(CASE WHEN COALESCE(fp.duracao_horas, 0) > 10 THEN 1 ELSE 0 END) AS jornadas_longas,
                SUM(CASE WHEN fp.saida_antecipada > 0 THEN 1 ELSE 0 END) AS saidas_antecipadas
            FROM fato_ponto_dia fp
            {join_sql}
            JOIN funcionarios f ON fp.funcionario_id = f.id
            WHERE {where_sql}
              AND f.tipo_pagamento = 'mensal'
            GROUP BY fp.funcionario_id, f.nome
            """,
            params,
        ).fetchall()

        for row in rows:
            nome = decrypt_text(row["nome"])
            if (row["faltas"] or 0) >= 3:
                alertas.append(
                    self._risco_item(
                        "faltas_recorrentes",
                        f"Faltas recorrentes: {nome}",
                        f"{row['faltas']} falta(s) normal(is) no período.",
                        min(90, 25 + int(row["faltas"] or 0) * 12),
                        row["funcionario_id"],
                        nome,
                        valor=row["faltas"],
                    )
                )
            if (row["horas_extras"] or 0) >= 20:
                alertas.append(
                    self._risco_item(
                        "horas_extras_altas",
                        f"Horas extras altas: {nome}",
                        f"{round(row['horas_extras'] or 0, 2)}h extras acumuladas.",
                        min(85, 25 + int(row["horas_extras"] or 0) * 2),
                        row["funcionario_id"],
                        nome,
                        valor=round(row["horas_extras"] or 0, 2),
                    )
                )
            if (row["jornadas_longas"] or 0) > 0:
                alertas.append(
                    self._risco_item(
                        "jornada_longa",
                        f"Jornada acima de 10h: {nome}",
                        f"{row['jornadas_longas']} dia(s) com duração superior a 10h.",
                        min(80, 35 + int(row["jornadas_longas"] or 0) * 15),
                        row["funcionario_id"],
                        nome,
                        valor=row["jornadas_longas"],
                    )
                )
            if (row["atrasos"] or 0) >= 5:
                alertas.append(
                    self._risco_item(
                        "atrasos_recorrentes",
                        f"Atrasos recorrentes: {nome}",
                        f"{row['atrasos']} atraso(s), totalizando {row['minutos_atraso'] or 0} min.",
                        min(70, 15 + int(row["atrasos"] or 0) * 8),
                        row["funcionario_id"],
                        nome,
                        valor=row["atrasos"],
                    )
                )

        reg_where = [
            "CAST(strftime('%m', rp.data) AS INTEGER) = ?",
            "CAST(strftime('%Y', rp.data) AS INTEGER) = ?",
            "f.ativo = 1",
        ]
        reg_params: SqlParams = [mes, ano]
        data_limite = KPIService.data_limite_referencia(mes, ano)
        if data_limite:
            reg_where.append("date(rp.data) <= ?")
            reg_params.append(data_limite.isoformat())
        else:
            reg_where.append("1 = 0")
        if filtros.get("funcionario_id"):
            reg_where.append("rp.funcionario_id = ?")
            reg_params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            reg_where.append("f.departamento = ?")
            reg_params.append(filtros["departamento"])

        incompletos = cursor.execute(
            f"""
            SELECT
                rp.funcionario_id,
                f.nome,
                COUNT(*) AS total,
                MAX(rp.data) AS ultima_data
            FROM registros_ponto rp
            JOIN funcionarios f ON f.id = rp.funcionario_id
            WHERE {" AND ".join(reg_where)}
              AND COALESCE(rp.status_dia, 'Trabalho') = 'Trabalho'
              AND (
                    (COALESCE(rp.entrada1, '') != '' AND COALESCE(rp.saida1, '') = '')
                 OR (COALESCE(rp.entrada1, '') = '' AND COALESCE(rp.saida1, '') != '')
                 OR (COALESCE(rp.entrada2, '') != '' AND COALESCE(rp.saida2, '') = '')
                 OR (COALESCE(rp.entrada2, '') = '' AND COALESCE(rp.saida2, '') != '')
                 OR (COALESCE(rp.entrada3, '') != '' AND COALESCE(rp.saida3, '') = '')
                 OR (COALESCE(rp.entrada3, '') = '' AND COALESCE(rp.saida3, '') != '')
              )
            GROUP BY rp.funcionario_id, f.nome
            ORDER BY total DESC, ultima_data DESC
            """,
            reg_params,
        ).fetchall()
        for row in incompletos:
            nome = decrypt_text(row["nome"])
            alertas.append(
                self._risco_item(
                    "registro_incompleto",
                    f"Registro incompleto: {nome}",
                    (
                        f"{row['total']} registro(s) com entrada ou saída pendente; "
                        f"mais recente em {row['ultima_data']}."
                    ),
                    min(75, 45 + int(row["total"] or 0) * 5),
                    row["funcionario_id"],
                    nome,
                    data=row["ultima_data"],
                    valor=row["total"],
                )
            )

        vales = self._listar_vales_por_funcionario(mes, ano, filtros)
        for item in vales.values():
            salario_ref = item.get("salario_ref") or 0
            if salario_ref > 0 and item["vales"] / salario_ref >= 0.3:
                alertas.append(
                    self._risco_item(
                        "vale_alto",
                        f"Vale acima de 30%: {item['nome']}",
                        f"Vales de R$ {item['vales']:.2f} sobre referência de R$ {salario_ref:.2f}.",
                        45,
                        item["funcionario_id"],
                        item["nome"],
                        valor=round(item["vales"], 2),
                    )
                )

        ajustes = self.obter_auditoria_visual(
            mes,
            ano,
            filtros,
            limite=None,
            apenas_ajustes_manuais=True,
        )
        contagem_ajustes: dict[Any, dict[str, Any]] = {}
        for item in ajustes:
            fid = item.get("funcionario_id")
            if not fid:
                continue
            contagem_ajustes[fid] = contagem_ajustes.get(
                fid,
                {"nome": item.get("funcionario"), "total": 0},
            )
            contagem_ajustes[fid]["total"] += 1
        for fid, item in contagem_ajustes.items():
            total = item["total"]
            if total >= 8:
                alertas.append(
                    self._risco_item(
                        "muitos_ajustes_manuais",
                        f"Muitos ajustes manuais: {item['nome'] or 'funcionario'}",
                        f"{total} alteração(ões) manual(is) justificadas no período.",
                        min(75, 20 + total * 6),
                        fid,
                        item.get("nome"),
                        valor=total,
                    )
                )

        alertas.sort(key=lambda item: (item["pontos"], item["titulo"]), reverse=True)
        return alertas[:limite]

    def _listar_vales_por_funcionario(
        self, mes: int, ano: int, filtros: Filters = None
    ) -> dict[int, AnalyticsResult]:
        db = get_db()
        cursor = db.cursor()
        vale_join_sql, vale_where_sql, vale_params = self._build_vales_filter_sql(
            mes, ano, filtros, alias="fv"
        )
        rows = cursor.execute(
            f"""
            SELECT
                fv.funcionario_id,
                f.nome,
                f.tipo_pagamento,
                f.salario_mensal,
                f.valor_hora,
                f.carga_horaria_mensal,
                fv.valor_utilizado
            FROM fato_vales fv
            {vale_join_sql}
            JOIN funcionarios f ON f.id = fv.funcionario_id
            WHERE {vale_where_sql}
            """,
            vale_params,
        ).fetchall()
        vales: dict[Any, dict[str, Any]] = {}
        for row in rows:
            nome = decrypt_text(row["nome"])
            salario_ref = float(row["salario_mensal"] or 0)
            if row["tipo_pagamento"] != "mensal":
                salario_ref = float(row["valor_hora"] or 0) * float(
                    row["carga_horaria_mensal"] or 220
                )
            item = vales.setdefault(
                row["funcionario_id"],
                {
                    "funcionario_id": row["funcionario_id"],
                    "nome": nome,
                    "vales": 0.0,
                    "salario_ref": salario_ref,
                },
            )
            item["vales"] += decrypt_decimal(row["valor_utilizado"])
        return vales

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

    def obter_previsao_folha_mes_atual(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        as_of_date: date | datetime | None = None,
    ) -> AnalyticsResult:
        referencia = self._normalizar_data_base(as_of_date)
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
        mes_ant, ano_ant = self._periodo_anterior(mes, ano)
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

    def obter_auditoria_visual(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        *,
        limite: int | None = 20,
        apenas_ajustes_manuais: bool = False,
    ) -> AnalyticsRows:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        clauses = [
            "tabela = 'registros_ponto'",
            "registro_id GLOB ?",
        ]
        params = [f"*_{ano}-{mes:02d}-*"]
        if apenas_ajustes_manuais:
            clauses.append("acao = 'AJUSTE_MANUAL'")
        inicio = f"{ano}-{mes:02d}-01"
        ultimo = calendar.monthrange(ano, mes)[1]
        fim = f"{ano}-{mes:02d}-{ultimo:02d}"

        rows = cursor.execute(
            f"""
            SELECT id, usuario, acao, registro_id, detalhes, data_hora
            FROM auditoria_log
            WHERE {" AND ".join(clauses)}
            ORDER BY data_hora DESC
            """,
            params,
        ).fetchall()
        eventos: AnalyticsRows = []
        for row in rows:
            try:
                raw_detalhes: object = (
                    json.loads(decrypt_text(row["detalhes"])) if row["detalhes"] else {}
                )
            except Exception:
                try:
                    raw_detalhes = (
                        decrypt_json_text(row["detalhes"]) if row["detalhes"] else {}
                    )
                except Exception:
                    raw_detalhes = {}
            detalhes = (
                cast(AnalyticsResult, raw_detalhes)
                if isinstance(raw_detalhes, dict)
                else {}
            )
            registro_id = str(row["registro_id"] or "")
            data_registro_extraida = registro_id.rsplit("_", 1)[-1]
            data_registro_id: str | None = (
                data_registro_extraida
                if inicio <= data_registro_extraida <= fim
                else None
            )
            data = str(detalhes.get("data") or data_registro_id or "")
            if not data or not (inicio <= data <= fim):
                continue
            funcionario_id = detalhes.get("funcionario_id")
            if funcionario_id in (None, ""):
                prefixo = registro_id.split("_", 1)[0]
                funcionario_id = int(prefixo) if prefixo.isdigit() else None
            elif str(funcionario_id).isdigit():
                funcionario_id = int(funcionario_id)
            if (
                filtros.get("funcionario_id")
                and funcionario_id != filtros["funcionario_id"]
            ):
                continue
            nome = None
            departamento = None
            if funcionario_id:
                func = cursor.execute(
                    "SELECT nome, departamento FROM funcionarios WHERE id = ?",
                    (funcionario_id,),
                ).fetchone()
                if func:
                    if (
                        filtros.get("departamento")
                        and func["departamento"] != filtros["departamento"]
                    ):
                        continue
                    nome = decrypt_text(func["nome"])
                    departamento = func["departamento"] or "Sem setor"
                elif filtros.get("departamento"):
                    continue
            elif filtros.get("departamento"):
                continue
            raw_alteracoes = detalhes.get("alteracoes")
            alteracoes = (
                cast(list[object], raw_alteracoes)
                if isinstance(raw_alteracoes, list)
                else []
            )
            tipo_evento = str(detalhes.get("tipo_evento") or "")
            justificativa_alteracao = str(
                detalhes.get("justificativa_alteracao") or ""
            ).strip()
            ajuste_manual = bool(
                alteracoes
                and justificativa_alteracao
                and row["acao"] == "AJUSTE_MANUAL"
                and tipo_evento == "ajuste_manual"
            )
            if apenas_ajustes_manuais and not ajuste_manual:
                continue
            eventos.append(
                {
                    "id": row["id"],
                    "usuario": row["usuario"],
                    "acao": row["acao"],
                    "data_hora": row["data_hora"],
                    "registro_id": row["registro_id"],
                    "funcionario_id": funcionario_id,
                    "funcionario": nome,
                    "departamento": departamento,
                    "data": data,
                    "status": detalhes.get("status"),
                    "tipo_evento": tipo_evento,
                    "origem": detalhes.get("origem"),
                    "alteracoes": alteracoes,
                    "ajuste_manual": ajuste_manual,
                    "justificativa_alteracao": justificativa_alteracao or None,
                    "campos": {
                        key: value
                        for key, value in detalhes.items()
                        if key
                        in {
                            "entrada1",
                            "saida1",
                            "entrada2",
                            "saida2",
                            "entrada3",
                            "saida3",
                            "status",
                        }
                    },
                    "antes": detalhes.get("antes"),
                    "depois": detalhes.get("depois") or detalhes,
                }
            )
            if limite is not None and len(eventos) >= limite:
                break
        return eventos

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

        periodo_anterior_mes, periodo_anterior_ano = self._periodo_anterior(mes, ano)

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

    def reconstruir_analytics_operacionais(self) -> AnalyticsResult:
        iniciado_em = registrar_inicio_sincronizacao()
        try:
            resumo = _model_rebuild()
        except Exception as exc:
            registrar_fim_sincronizacao(iniciado_em, erro=exc)
            raise
        registrar_fim_sincronizacao(iniciado_em, resultado=resumo)
        self.invalidar_cache_analytics()
        return {**resumo, "frescor_dados": self.obter_frescor_analytics()}

    def sincronizar_funcionario_periodo(
        self, funcionario_id: int, mes: int, ano: int
    ) -> AnalyticsResult:
        resumo = _model_sync_funcionario_periodo(
            funcionario_id,
            mes,
            ano,
        )
        self.invalidar_cache_analytics()
        return resumo

    def sincronizar_funcionarios_periodos(
        self, periodos: Sequence[tuple[int, int, int]]
    ) -> AnalyticsResult:
        chaves = {
            (int(funcionario_id), int(mes), int(ano))
            for funcionario_id, mes, ano in periodos
        }
        resultados = [
            _model_sync_funcionario_periodo(
                funcionario_id,
                mes,
                ano,
            )
            for funcionario_id, mes, ano in sorted(chaves)
        ]
        self.invalidar_cache_analytics()
        return {
            "periodos": len(resultados),
            "fatos_ponto": sum(item["fatos_ponto"] for item in resultados),
            "fatos_vales": sum(item["fatos_vales"] for item in resultados),
            "modo": "incremental",
        }

    def sincronizar_funcionario(self, funcionario_id: int) -> AnalyticsResult:
        resumo = _model_sync_funcionario(funcionario_id)
        self.invalidar_cache_analytics()
        return resumo

    def sincronizar_periodo(self, mes: int, ano: int) -> AnalyticsResult:
        resumo = _model_sync_periodo(mes, ano)
        self.invalidar_cache_analytics()
        return resumo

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

    def invalidar_cache_analytics(self) -> int:
        """Limpar cache de analytics"""
        return invalidar_caches_derivados(self.cache)
