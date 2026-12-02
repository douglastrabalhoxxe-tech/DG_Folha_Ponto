"""Lote G (2026-12-02) — extração mínima de helpers puros de analytics.

Prova que `_as_mapping`, `_as_mapping_list`, `_as_float` e `_as_int` foram
movidos de `servicos/analytics_service.py` para `servicos/analytics_converters.py`
sem mudar comportamento: o módulo antigo reexporta os MESMOS objetos
(identidade `is`) e a API `from servicos.analytics_service import _as_float`
continua funcionando. Dados 100% sintéticos; nenhum banco é aberto.
"""

import servicos.analytics_converters as converters
import servicos.analytics_service as analytics_service
from servicos.analytics_service import (
    AnalyticsService,
    _as_float,
    _as_int,
    _as_mapping,
    _as_mapping_list,
)


def test_modulo_novo_expoe_os_quatro_helpers():
    for nome in ("_as_mapping", "_as_mapping_list", "_as_float", "_as_int"):
        assert callable(getattr(converters, nome)), nome


def test_modulo_antigo_reexporta_os_mesmos_objetos():
    assert analytics_service._as_mapping is converters._as_mapping
    assert analytics_service._as_mapping_list is converters._as_mapping_list
    assert analytics_service._as_float is converters._as_float
    assert analytics_service._as_int is converters._as_int
    assert _as_mapping is converters._as_mapping
    assert _as_mapping_list is converters._as_mapping_list
    assert _as_float is converters._as_float
    assert _as_int is converters._as_int


def test_classe_principal_preservada():
    assert analytics_service.AnalyticsService is AnalyticsService


def test_as_mapping_comportamento():
    assert _as_mapping({"a": 1}) == {"a": 1}
    assert _as_mapping("nao") == {}
    assert _as_mapping(None) == {}
    assert _as_mapping([1, 2]) == {}
    m = {"x": 2}
    assert _as_mapping(m) is m


def test_as_mapping_list_comportamento():
    assert _as_mapping_list("nope") == []
    assert _as_mapping_list(None) == []
    assert _as_mapping_list({"a": 1}) == []
    assert _as_mapping_list([{"a": 1}, "nope", 3, None]) == [{"a": 1}]
    assert _as_mapping_list([]) == []


def test_as_float_comportamento():
    assert _as_float("2.5") == 2.5
    assert _as_float(7) == 7.0
    assert _as_float(None) == 0.0
    assert _as_float("") == 0.0
    assert _as_float(0) == 0.0
    assert _as_float("nope") == 0.0
    assert _as_float("abc") == 0.0
    assert _as_float(3.9) == 3.9


def test_as_int_comportamento():
    assert _as_int(None) == 0
    assert _as_int("") == 0
    assert _as_int("nope") == 0
    assert _as_int(object()) == 0
    assert _as_int("42") == 42
    assert _as_int(7) == 7
    assert _as_int(7.9) == 7
    assert _as_int(b"12") == 12
    assert _as_int(None, default=9) == 9
    assert _as_int("x", default=9) == 9
    assert _as_int("3.5", default=9) == 9  # int("3.5") levanta ValueError -> default
