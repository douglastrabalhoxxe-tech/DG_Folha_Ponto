"""Atualização dos dados do analytics a partir dos registros de ponto."""

from collections.abc import Callable, Sequence
from typing import cast

import servicos.analytics_forecast_freshness as forecast_freshness
from modelos.analytics_model import AnalyticsModel
from servicos.analytics.base import AnalyticsBase
from servicos.analytics.comum import AnalyticsResult
from servicos.analytics_forecast_freshness import registrar_inicio_sincronizacao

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
obter_frescor_dados = cast(
    Callable[..., AnalyticsResult], forecast_freshness.obter_frescor_dados
)
registrar_fim_sincronizacao = cast(
    Callable[..., AnalyticsResult],
    forecast_freshness.registrar_fim_sincronizacao,
)


class AnalyticsSincronizacao(AnalyticsBase):
    """Atualização dos dados do analytics a partir dos registros de ponto."""

    def obter_frescor_analytics(self) -> AnalyticsResult:
        return obter_frescor_dados(self.cache)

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
