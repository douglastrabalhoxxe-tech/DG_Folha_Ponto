"""Páginas do analytics."""

from typing import Any

from rotas.analytics.comum import _period_context, _render_analytics, analytics_required
from servicos.alerts_service import AlertsService
from servicos.analytics_service import AnalyticsService


def registrar_paginas(
    app: Any,
    analytics_service: AnalyticsService,
) -> None:
    """Páginas do analytics."""

    @app.route("/analytics/principal")
    @analytics_required
    def analytics_principal():
        """Dashboard principal de analytics"""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_dashboard_principal(mes, ano, filters)
        alertas = AlertsService.obter_alertas_nao_resolvidos()
        return _render_analytics(
            "analytics/dashboard_principal.html",
            dados,
            mes,
            ano,
            filters,
            alertas=alertas,
        )

    @app.route("/analytics/rh")
    @analytics_required
    def analytics_rh():
        """Dashboard de RH"""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_dashboard_rh(mes, ano, filters)
        alertas = AlertsService.obter_alertas_nao_resolvidos()
        return _render_analytics(
            "analytics/dashboard_rh.html",
            dados,
            mes,
            ano,
            filters,
            alertas=alertas,
        )

    @app.route("/analytics/financeiro")
    @analytics_required
    def analytics_financeiro():
        """Dashboard financeiro"""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_dashboard_financeiro(mes, ano, filters)
        return _render_analytics(
            "analytics/dashboard_financeiro.html", dados, mes, ano, filters
        )

    @app.route("/analytics/operacional")
    @analytics_required
    def analytics_operacional():
        """Dashboard operacional"""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_dashboard_operacional(mes, ano, filters)
        return _render_analytics(
            "analytics/dashboard_operacional.html", dados, mes, ano, filters
        )

    @app.route("/analytics/executivo")
    @analytics_required
    def analytics_executivo():
        """Dashboard executivo consolidado"""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_dashboard_executivo(mes, ano, filters)
        return _render_analytics(
            "analytics/dashboard_executivo.html", dados, mes, ano, filters
        )

    @app.route("/analytics/gestao")
    @analytics_required
    def analytics_gestao():
        """Central operacional de analytics sem automações obrigatórias."""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_inteligencia_operacional(mes, ano, filters)
        return _render_analytics("analytics/gestao.html", dados, mes, ano, filters)

    @app.route("/analytics/impactos")
    @analytics_required
    def analytics_impactos():
        """Central de impacto de jornada, vinculo e fechamento."""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_central_impacto_jornada(mes, ano, filters)
        return _render_analytics("analytics/impactos.html", dados, mes, ano, filters)

    @app.route("/analytics/gestao-avancada")
    @analytics_required
    def analytics_gestao_avancada():
        """Suite avançada de analytics gerencial."""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_suite_gestao_avancada(mes, ano, filters)
        return _render_analytics(
            "analytics/gestao_avancada.html", dados, mes, ano, filters
        )

    @app.route("/analytics/resumo-sistema")
    @analytics_required
    def analytics_resumo_sistema():
        """Resumo comercial e executivo das capacidades do sistema."""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_resumo_comercial_sistema(mes, ano, filters)
        dados["precificacao"] = analytics_service.obter_painel_precificacao_comercial(
            mes, ano, filters
        )
        return _render_analytics(
            "analytics/resumo_sistema.html", dados, mes, ano, filters
        )

    @app.route("/analytics/onboarding")
    @analytics_required
    def analytics_onboarding():
        """Onboarding guiado para configurar o sistema."""
        mes, ano, filters = _period_context()
        return _render_analytics(
            "analytics/onboarding.html",
            analytics_service.obter_onboarding_guiado(mes, ano, filters),
            mes,
            ano,
            filters,
        )

    @app.route("/analytics/estrategico")
    @analytics_required
    def analytics_estrategico():
        """Central estratégica: cenários, evidências, implantação e qualidade."""
        mes, ano, filters = _period_context()
        return _render_analytics(
            "analytics/estrategico.html",
            analytics_service.obter_central_estrategica(mes, ano, filters),
            mes,
            ano,
            filters,
        )
