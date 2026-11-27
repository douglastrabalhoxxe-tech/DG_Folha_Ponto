"""Retirada física dos URLs legados.

Os contratos v1 usam o registro imutavel de handlers da aplicacao; as regras
antigas sao removidas do mapa publico antes da aplicacao iniciar.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from flask import Flask
from werkzeug.routing import Rule

_DOCUMENTATION_PATHS = {"/api/docs"}
_RETIRED_NON_API_PATHS = {"/tablet/apk/android/download"}

# Sondas leves de liveness/readiness: não consultam banco, auditoria ou serviços
# externos. ``/api/health`` fica fora de propósito — a rota legada é retirada e
# a sonda canônica é ``/health`` (v1 permanece disponível para compatibilidade).
_PUBLIC: frozenset[str] = frozenset({
    "/health",
    "/live",
    "/ready",
    "/api/v1/system/health",
    "/api/v1/system/live",
    "/api/v1/system/ready",
})

# Nunca expor como sonda pública, mesmo que uma allowlist seja alterada.
_NEVER_PUBLIC: frozenset[str] = frozenset({
    "/metrics",
    "/api/system/metrics",
    "/api/v1/system/metrics",
})


def public_probe_paths() -> frozenset[str]:
    """Caminhos de sonda leve que podem ser tratados como públicos."""
    return _PUBLIC


def is_public_runtime_path(path: str) -> bool:
    """Verifica allowlist pública respeitando a lista veto."""
    normalized = str(path or "")
    if normalized in _NEVER_PUBLIC:
        return False
    return normalized in _PUBLIC


def is_retired_api_path(path: str) -> bool:
    normalized = str(path or "")
    if normalized in _PUBLIC:
        return False
    if normalized in _RETIRED_NON_API_PATHS:
        return True
    if not normalized.startswith("/api/"):
        return False
    if normalized.startswith("/api/v1/"):
        return False
    return not any(
        normalized == documentation or normalized.startswith(f"{documentation}/")
        for documentation in _DOCUMENTATION_PATHS
    )


def retire_legacy_api_routes(app: Flask) -> tuple[str, ...]:
    """Reconstrói o mapa sem URLs antigos e retorna os caminhos retirados."""
    config = cast(Mapping[str, object], app.config)
    if config.get("TESTING") and config.get(
        "ENABLE_RETIRED_API_INTERNAL_ROUTES", False
    ):
        app.extensions["retired_api_routes"] = ()
        return ()

    current_map = app.url_map
    kept_rules: list[Rule] = []
    retired_paths: list[str] = []
    for rule in current_map.iter_rules():
        if is_retired_api_path(rule.rule):
            retired_paths.append(rule.rule)
        else:
            kept_rules.append(rule)

    new_map = type(current_map)(
        default_subdomain=current_map.default_subdomain,
        strict_slashes=current_map.strict_slashes,
        merge_slashes=current_map.merge_slashes,
        redirect_defaults=current_map.redirect_defaults,
        converters=current_map.converters,
        sort_parameters=current_map.sort_parameters,
        sort_key=current_map.sort_key,
        host_matching=current_map.host_matching,
    )
    for rule in kept_rules:
        new_map.add(rule.empty())

    app.url_map = new_map
    result = tuple(sorted(set(retired_paths)))
    app.extensions["retired_api_routes"] = result
    return result
