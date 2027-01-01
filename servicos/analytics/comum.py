"""Tipos e adaptadores compartilhados pelas partes do analytics."""

from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any, Protocol, cast

from nucleo import field_crypto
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
decrypt_decimal = cast(
    Callable[[object], float], field_crypto.decrypt_decimal
)
decrypt_json_text = cast(
    Callable[[object], str | None], field_crypto.decrypt_json_text
)
