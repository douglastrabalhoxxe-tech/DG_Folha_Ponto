"""G6 — registry Prometheus extraído sem mover hooks de create_app."""

from prometheus_client import generate_latest

import app as app_module
import nucleo.app_metrics as app_metrics


def test_builder_preserva_objetos_e_metricas_funcionais():
    metrics = app_metrics.build_prometheus_metrics()
    metrics.active_requests.labels(method="GET", endpoint="/alvo").inc()
    metrics.requests_total.labels(
        method="GET", endpoint="/alvo", status="200"
    ).inc()
    metrics.request_duration_seconds.labels(method="GET", endpoint="/alvo").observe(0.01)

    payload = generate_latest(metrics.registry).decode("utf-8")
    active_lines = [
        line for line in payload.splitlines() if line.startswith("http_active_requests{")
    ]
    assert any(
        'method="GET"' in line and 'endpoint="/alvo"' in line and line.endswith(" 1.0")
        for line in active_lines
    ), payload
    assert "http_requests_total" in payload
    assert "http_request_duration_seconds" in payload
    assert "folha_ponto_sqlite_connections" in payload


def test_app_reexporta_registrador_sqlite_para_contrato_f3():
    assert app_module._register_sqlite_connections_gauge is (
        app_metrics._register_sqlite_connections_gauge
    )
