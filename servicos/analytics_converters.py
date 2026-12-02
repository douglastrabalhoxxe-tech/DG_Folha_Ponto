"""
Analytics Converters - helpers puros de conversao/normalizacao do analytics.

Extraidos de ``servicos/analytics_service.py`` (Lote G, 2026-12-02) sem alterar
nenhum comportamento: sao funcoes puras, sem estado e sem dependencias de banco.
``servicos/analytics_service.py`` reexporta estes nomes, preservando todos os
consumidores (incluindo ``analytics_service._as_float`` etc.).
"""

from collections.abc import Mapping
from typing import cast


def _as_mapping(value: object) -> Mapping[str, object]:
    if isinstance(value, Mapping):
        return cast(Mapping[str, object], value)
    return {}


def _as_mapping_list(value: object) -> list[Mapping[str, object]]:
    if not isinstance(value, list):
        return []
    return [
        cast(Mapping[str, object], item)
        for item in cast(list[object], value)
        if isinstance(item, Mapping)
    ]


def _as_float(value: object) -> float:
    try:
        return float(str(value or 0))
    except (TypeError, ValueError):
        return 0.0


def _as_int(value: object, default: int = 0) -> int:
    if value in (None, ""):
        return default
    if isinstance(value, (str, bytes, bytearray, int, float)):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
    return default
