"""Dados dos painéis, previsões, indicadores e análises."""

from datetime import datetime
from typing import Any

from flask import jsonify, request, session

from nucleo.api_response import api_v1_error, api_v1_ok
from rotas.analytics.comum import _analytics_json, _build_response, _parse_filters, analytics_required
from servicos.analytics_service import AnalyticsService
from servicos.jobs_service import jobs_service


def registrar_dados(
    app: Any,
    analytics_service: AnalyticsService,
) -> None:
    """Dados dos painéis, previsões, indicadores e análises."""

    @app.route("/api/analytics/principal", methods=["GET"])
    @analytics_required
    def api_analytics_principal():
        """
        API: Dashboard Principal
        ---
        tags:
          - Analytics
        parameters:
          - in: query
            name: mes
            type: integer
            default: mes atual
          - in: query
            name: ano
            type: integer
            default: ano atual
        responses:
          200:
            description: Dados do dashboard principal
        """
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_dashboard_principal(mes, ano, filters)
        return jsonify(dados)

    @app.route("/api/analytics/rh", methods=["GET"])
    @analytics_required
    def api_analytics_rh():
        """
        API: Dashboard RH
        ---
        tags:
          - Analytics
        responses:
          200:
            description: Dados do dashboard de RH
        """
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_dashboard_rh(mes, ano, filters)
        return jsonify(dados)

    @app.route("/api/analytics/financeiro", methods=["GET"])
    @analytics_required
    def api_analytics_financeiro():
        """
        API: Dashboard Financeiro
        ---
        tags:
          - Analytics
        responses:
          200:
            description: Dados do dashboard financeiro
        """
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_dashboard_financeiro(mes, ano, filters)
        return jsonify(dados)

    @app.route("/api/analytics/operacional", methods=["GET"])
    @analytics_required
    def api_analytics_operacional():
        """
        API: Dashboard Operacional
        ---
        tags:
          - Analytics
        responses:
          200:
            description: Dados do dashboard operacional
        """
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_dashboard_operacional(mes, ano, filters)
        return jsonify(dados)

    @app.route("/api/analytics/comparar", methods=["GET"])
    @analytics_required
    def api_analytics_comparar():
        """
        API: Comparar dois períodos
        ---
        tags:
          - Analytics
        parameters:
          - in: query
            name: mes1
            type: integer
          - in: query
            name: ano1
            type: integer
          - in: query
            name: mes2
            type: integer
          - in: query
            name: ano2
            type: integer
        responses:
          200:
            description: Comparação de períodos
        """
        mes1 = request.args.get("mes1", type=int)
        ano1 = request.args.get("ano1", type=int)
        mes2 = request.args.get("mes2", type=int)
        ano2 = request.args.get("ano2", type=int)

        if mes1 is None or ano1 is None or mes2 is None or ano2 is None:
            return (
                jsonify({"error": "Parâmetros obrigatórios: mes1, ano1, mes2, ano2"}),
                400,
            )

        dados = analytics_service.comparar_periodos(
            int(mes1), int(ano1), int(mes2), int(ano2), _parse_filters()
        )
        return jsonify(dados)

    @app.route("/api/analytics/recalcular", methods=["POST"])
    @analytics_required
    def api_recalcular_analytics():
        """
        API: Forçar recálculo de analytics
        ---
        tags:
          - Analytics
        responses:
          200:
            description: Recálculo iniciado
        """
        return jsonify(
            {
                "status": "success",
                "message": "Job de recálculo enfileirado. Os fatos analíticos serão reconstruídos em background.",
                "job_id": jobs_service.enqueue_analytics_refresh(
                    created_by=request.remote_addr or "admin",
                    source="api",
                ),
            }
        )

    @app.route("/api/analytics/executivo", methods=["GET"])
    @app.route("/api/v1/analytics/executive", methods=["GET"])
    @analytics_required
    def api_analytics_executivo():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_dashboard_executivo(mes, ano, filters)
        return _analytics_json("analytics.executive", dados, mes, ano, filters)

    @app.route("/api/analytics/previsao", methods=["GET"])
    @analytics_required
    def api_analytics_previsao():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        meses_historico = request.args.get("meses_historico", 6, type=int)
        filters = _parse_filters()

        dados = analytics_service.prever_absenteismo_e_custos(
            mes,
            ano,
            filters=filters,
            meses_historico=max(1, min(meses_historico, 12)),
        )
        return jsonify(dados)

    @app.route("/api/analytics/previsao-sazonal", methods=["GET"])
    @analytics_required
    def api_analytics_previsao_sazonal():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        meses_historico = request.args.get("meses_historico", 12, type=int)
        return jsonify(
            analytics_service.prever_absenteismo_e_custos_sazonal(
                mes,
                ano,
                filters=_parse_filters(),
                meses_historico=max(6, min(meses_historico, 24)),
            )
        )

    @app.route("/api/analytics/inteligencia", methods=["GET"])
    @analytics_required
    def api_analytics_inteligencia():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_inteligencia_operacional(mes, ano, filters)
        return jsonify(dados)

    @app.route("/api/analytics/impactos", methods=["GET"])
    @analytics_required
    def api_analytics_impactos():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_central_impacto_jornada(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/gestao-avancada", methods=["GET"])
    @analytics_required
    def api_analytics_gestao_avancada():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_suite_gestao_avancada(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/anomalias", methods=["GET"])
    @analytics_required
    def api_analytics_anomalias():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_analise_anomalias(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/ranking-setores", methods=["GET"])
    @analytics_required
    def api_analytics_ranking_setores():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_ranking_eficiencia_setores(
                mes, ano, _parse_filters()
            )
        )

    @app.route("/api/analytics/calendario-risco", methods=["GET"])
    @analytics_required
    def api_analytics_calendario_risco():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_calendario_risco(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/comparador-automatico", methods=["GET"])
    @analytics_required
    def api_analytics_comparador_automatico():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_comparador_mensal_automatico(
                mes, ano, _parse_filters()
            )
        )

    @app.route("/api/analytics/estrategico", methods=["GET"])
    @app.route("/api/v1/analytics/strategic", methods=["GET"])
    @analytics_required
    def api_analytics_estrategico():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        dados = analytics_service.obter_central_estrategica(mes, ano, filters)
        return _analytics_json("analytics.strategic", dados, mes, ano, filters)

    @app.route("/api/analytics/dashboard-dono", methods=["GET"])
    @analytics_required
    def api_analytics_dashboard_dono():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_dashboard_dono(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/matriz-clt-pj-horista", methods=["GET"])
    @analytics_required
    def api_analytics_matriz_clt_pj_horista():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_matriz_clt_pj_horista(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/mapa-intervalos", methods=["GET"])
    @analytics_required
    def api_analytics_mapa_intervalos():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_mapa_intervalos(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/setores", methods=["GET"])
    @analytics_required
    def api_analytics_setores():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_analise_setores(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/tendencias", methods=["GET"])
    @analytics_required
    def api_analytics_tendencias():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_tendencias_preditivas(mes, ano, _parse_filters())
        )

    @app.route("/api/v1/analytics/dashboards/<string:nome>", methods=["GET"])
    @analytics_required
    def api_v1_analytics_dashboards(nome: Any):
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        loaders: dict[str, Any] = {
            "principal": analytics_service.obter_dashboard_principal,
            "rh": analytics_service.obter_dashboard_rh,
            "financeiro": analytics_service.obter_dashboard_financeiro,
            "operacional": analytics_service.obter_dashboard_operacional,
            "executivo": analytics_service.obter_dashboard_executivo,
            "inteligencia": analytics_service.obter_inteligencia_operacional,
        }
        loader = loaders.get(nome)
        if loader is None:
            return api_v1_error(
                "dashboard_invalido",
                f"Dashboard inválido: {nome}",
                status=404,
            )

        return _build_response(
            resource=f"analytics.dashboard.{nome}",
            data=loader(mes, ano, filters),
            mes=mes,
            ano=ano,
            filters=filters,
        )

    @app.route("/api/v1/analytics/kpis", methods=["GET"])
    @analytics_required
    def api_v1_analytics_kpis():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        data = analytics_service.obter_dashboard_principal(mes, ano, filters)["kpis"]
        return _build_response("analytics.kpis", data, mes, ano, filters)

    @app.route("/api/v1/analytics/forecast", methods=["GET"])
    @analytics_required
    def api_v1_analytics_forecast():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        meses_historico = request.args.get("meses_historico", 6, type=int)
        filters = _parse_filters()
        data = analytics_service.prever_absenteismo_e_custos(
            mes,
            ano,
            filters=filters,
            meses_historico=max(1, min(meses_historico, 12)),
        )
        return _build_response("analytics.forecast", data, mes, ano, filters)

    @app.route("/api/v1/analytics/forecast/evaluation", methods=["GET"])
    @analytics_required
    def api_v1_analytics_forecast_evaluation():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        meses_historico = request.args.get("meses_historico", 12, type=int)
        filters = _parse_filters()
        forecast = analytics_service.prever_absenteismo_e_custos_sazonal(
            mes,
            ano,
            filters=filters,
            meses_historico=max(6, min(meses_historico, 24)),
        )
        data: dict[str, object] = {
            "metodo": forecast.get("metodo"),
            "meses_historico": forecast.get("meses_historico", 0),
            "dados_suficientes": forecast.get("dados_suficientes", False),
            "confianca": forecast.get("confianca", {}),
            "faixas": forecast.get("faixas", {}),
            "validacao_historica": forecast.get("validacao_historica", {}),
            "desempenho_snapshots": forecast.get("desempenho_snapshots", {}),
            "premissas_cenarios": forecast.get("premissas_cenarios", []),
            "snapshots": analytics_service.listar_snapshots_forecast(
                filters,
                request.args.get("limite", 24, type=int),
            ),
            "snapshot_id": forecast.get("snapshot_id"),
            "frescor_dados": forecast.get("frescor_dados", {}),
        }
        return _build_response("analytics.forecast_evaluation", data, mes, ano, filters)

    @app.route(
        "/api/v1/analytics/forecast/scenario-assumptions", methods=["GET", "PUT"]
    )
    @analytics_required
    def api_v1_analytics_forecast_scenario_assumptions():
        if request.method == "PUT":
            try:
                data = analytics_service.salvar_premissas_forecast(
                    request.get_json(silent=True) or {},
                    usuario=session.get("username", "admin"),
                )
            except (TypeError, ValueError) as exc:
                return api_v1_error(
                    "premissas_forecast_invalidas",
                    str(exc),
                    status=400,
                )
            return api_v1_ok(
                data,
                meta={"resource": "analytics.forecast_scenario_assumptions"},
                message="Premissas de forecast atualizadas.",
            )
        return api_v1_ok(
            analytics_service.listar_premissas_forecast(),
            meta={"resource": "analytics.forecast_scenario_assumptions"},
        )

    @app.route("/api/v1/analytics/freshness", methods=["GET"])
    @analytics_required
    def api_v1_analytics_freshness():
        return api_v1_ok(
            analytics_service.obter_frescor_analytics(),
            meta={"resource": "analytics.freshness"},
        )

    @app.route("/api/v1/analytics/monthly-consolidated", methods=["GET"])
    @analytics_required
    def api_v1_analytics_monthly_consolidated():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        limite = request.args.get("limite", 6, type=int)
        filters = _parse_filters()
        data = analytics_service.obter_consolidado_mensal(
            referencia_mes=mes,
            referencia_ano=ano,
            limite_meses=max(1, min(limite, 12)),
            filters=filters,
        )
        return _build_response(
            "analytics.monthly_consolidated", data, mes, ano, filters
        )

    @app.route("/api/v1/analytics/insights/<string:nome>", methods=["GET"])
    @analytics_required
    def api_v1_analytics_insights(nome: Any):
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        meses_historico = request.args.get("meses_historico", 12, type=int)
        loaders = {
            "seasonal-forecast": lambda: analytics_service.prever_absenteismo_e_custos_sazonal(
                mes,
                ano,
                filters=filters,
                meses_historico=max(6, min(meses_historico, 24)),
            ),
            "operational-intelligence": lambda: analytics_service.obter_inteligencia_operacional(
                mes, ano, filters
            ),
            "workday-impacts": lambda: analytics_service.obter_central_impacto_jornada(
                mes, ano, filters
            ),
            "advanced-management": lambda: analytics_service.obter_suite_gestao_avancada(
                mes, ano, filters
            ),
            "profitability": lambda: analytics_service.obter_painel_lucratividade_contratos(
                mes, ano, filters
            ),
            "anomalies": lambda: analytics_service.obter_analise_anomalias(
                mes, ano, filters
            ),
            "department-ranking": lambda: analytics_service.obter_ranking_eficiencia_setores(
                mes, ano, filters
            ),
            "risk-calendar": lambda: analytics_service.obter_calendario_risco(
                mes, ano, filters
            ),
            "automatic-comparison": lambda: analytics_service.obter_comparador_mensal_automatico(
                mes, ano, filters
            ),
            "intelligent-alerts": lambda: analytics_service.obter_central_alertas_inteligentes(
                mes, ano, filters
            ),
            "owner-dashboard": lambda: analytics_service.obter_dashboard_dono(
                mes, ano, filters
            ),
            "workforce-matrix": lambda: analytics_service.obter_matriz_clt_pj_horista(
                mes, ano, filters
            ),
            "interval-map": lambda: analytics_service.obter_mapa_intervalos(
                mes, ano, filters
            ),
            "departments": lambda: analytics_service.obter_analise_setores(
                mes, ano, filters
            ),
            "trends": lambda: analytics_service.obter_tendencias_preditivas(
                mes, ano, filters
            ),
        }
        loader = loaders.get(nome)
        if loader is None:
            return api_v1_error(
                "insight_invalido",
                f"Insight inválido: {nome}",
                status=404,
            )
        return _build_response(
            f"analytics.insight.{nome}",
            loader(),
            mes,
            ano,
            filters,
        )
