"""
Analytics Service - Serviço principal de analytics e inteligência de negócio
Integra KPIs, alertas e relatórios em um único lugar

Este arquivo é o ponto de entrada. O código fica em ``servicos/analytics/``,
um arquivo por assunto.
"""

from servicos.analytics.exportacoes_comerciais import AnalyticsExportacoesComerciais
from servicos.analytics.exportacoes_rh import AnalyticsExportacoesRh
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


class AnalyticsService(AnalyticsExportacoesComerciais, AnalyticsExportacoesRh):
    """Serviço de Analytics - BI e Inteligência de Negócio"""
