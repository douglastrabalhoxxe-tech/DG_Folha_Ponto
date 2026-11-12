"""Politica central de invalidacao dos caches derivados de Analytics."""

from __future__ import annotations

from typing import Protocol


class PatternCache(Protocol):
    def invalidate_pattern(self, pattern: str) -> int: ...


ANALYTICS_CACHE_PATTERNS = (
    "dashboard_*",
    "projection_*",
    "impactos:*",
    "gestao_avancada:*",
    "resumo_sistema:*",
    "relatorio_comercial:*",
    "precificacao_comercial:*",
    "estrategico:*",
)


def invalidar_cache_analytics(cache: PatternCache) -> int:
    """Invalida todo resultado que depende dos fatos operacionais."""
    return sum(
        int(cache.invalidate_pattern(pattern) or 0)
        for pattern in ANALYTICS_CACHE_PATTERNS
    )
