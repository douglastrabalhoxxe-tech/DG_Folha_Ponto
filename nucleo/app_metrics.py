"""Construção do registry Prometheus, sem mover os hooks de `create_app`."""

from __future__ import annotations

from dataclasses import dataclass

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

from nucleo.database import open_connection_count


@dataclass(frozen=True)
class PrometheusMetrics:
    """Objetos usados pelos hooks e pela rota `/metrics` de `create_app`."""

    registry: CollectorRegistry
    requests_total: Counter
    request_duration_seconds: Histogram
    active_requests: Gauge


def _register_sqlite_connections_gauge(registry: object) -> None:
    """Registra o gauge calculado a partir do snapshot atual a cada scrape."""

    gauge = Gauge(
        "folha_ponto_sqlite_connections",
        "Conexões SQLite registradas em threads vivas",
        registry=registry,
    )
    gauge.set_function(open_connection_count)


def build_prometheus_metrics() -> PrometheusMetrics:
    """Cria registry, contadores e gauges na mesma ordem do boot original."""

    registry = CollectorRegistry(auto_describe=True)
    requests_total = Counter(
        "http_requests_total",
        "Total de requisições HTTP",
        ["method", "endpoint", "status"],
        registry=registry,
    )
    request_duration_seconds = Histogram(
        "http_request_duration_seconds",
        "Duração das requisições HTTP em segundos",
        ["method", "endpoint"],
        buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
        registry=registry,
    )
    active_requests = Gauge(
        "http_active_requests",
        "Requisições ativas",
        ["method", "endpoint"],
        registry=registry,
    )
    _register_sqlite_connections_gauge(registry)
    return PrometheusMetrics(
        registry=registry,
        requests_total=requests_total,
        request_duration_seconds=request_duration_seconds,
        active_requests=active_requests,
    )
