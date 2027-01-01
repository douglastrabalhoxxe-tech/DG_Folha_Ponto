"""Clientes, contratos e lucratividade."""

from collections.abc import Callable
from typing import cast

import servicos.analytics_profitability as profitability
from servicos.analytics.base import AnalyticsBase
from servicos.analytics.comum import AnalyticsResult, AnalyticsRows, Filters, Payload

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


class AnalyticsReceitas(AnalyticsBase):
    """Clientes, contratos e lucratividade."""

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
