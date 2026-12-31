"""Analytics Routes - Rotas para dashboards de BI
Todas as rotas requerem autenticação e acesso administrativo

Este arquivo é o ponto de entrada. O código fica em ``rotas/analytics/``,
um arquivo por assunto.
"""

from typing import Any

from rotas.analytics.alertas import registrar_alertas
from rotas.analytics.comercial import registrar_comercial
from rotas.analytics.dados import registrar_dados
from rotas.analytics.documentos import registrar_documentos
from rotas.analytics.exportacoes import registrar_exportacoes
from rotas.analytics.paginas import registrar_paginas
from servicos.analytics_service import AnalyticsService


def init_analytics_routes(app: Any):
    """Registrar rotas de analytics"""
    analytics_service = AnalyticsService()
    registrar_paginas(app, analytics_service)
    registrar_dados(app, analytics_service)
    registrar_alertas(app, analytics_service)
    registrar_comercial(app, analytics_service)
    registrar_documentos(app, analytics_service)
    registrar_exportacoes(app, analytics_service)
    return app
