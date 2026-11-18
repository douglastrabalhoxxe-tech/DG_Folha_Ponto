"""Janela de amostras do RuntimeMonitor com relógio controlado.

`RuntimeMonitor` guarda as últimas amostras por rota e descarta as que saíram
da janela (`window_seconds`, padrão 900s). Na suíte completa esses descartes
só aconteciam quando a execução durava mais que a janela: a rodada verde de
22min cobria, a rodada de 15min deixava `_recent_samples` (linha do `popleft`)
e o `continue` de rota sem amostras descobertos. Ou seja, cobertura dependia do
tempo de parede da suíte, não de comportamento testado.

Aqui o relógio do módulo é fixado explicitamente (`monotonic`), de modo que a
expiração é determinística e independente da duração da execução. As asserções
verificam efeitos reais: as amostras saem do deque, deixam de influenciar
métricas/erros/percentis da janela, a rota sem amostras não vira linha de
métrica e os contadores vitalícios permanecem intactos.
"""

from types import SimpleNamespace

import pytest

import servicos.monitoring_service as monitoring
from servicos.monitoring_service import RuntimeMonitor


@pytest.fixture()
def relogio(monkeypatch):
    """Substitui apenas o `time` de monitoring_service por um relógio manual."""

    instante = [1_000.0]
    monkeypatch.setattr(
        monitoring,
        "time",
        SimpleNamespace(
            monotonic=lambda: instante[0],
            time=lambda: instante[0],
        ),
    )
    return instante


def test_expira_amostras_fora_da_janela_e_omite_rota_sem_amostras(relogio):
    monitor = RuntimeMonitor(window_seconds=60, alert_min_samples=2)

    # t=1000: rota que vai expirar por inteiro (com erros 5xx) e rota mista.
    monitor.record_request("/api/velha", "GET", 500, 10.0)
    monitor.record_request("/api/velha", "GET", 503, 20.0)
    monitor.record_request("/api/mista", "GET", 200, 30.0)

    # t=1050: nova amostra de /api/mista, ainda dentro da janela no fim.
    relogio[0] = 1_050.0
    monitor.record_request("/api/mista", "GET", 200, 40.0)

    # t=1070 => cutoff 1010: a amostra de 1000 expira, a de 1050 fica.
    relogio[0] = 1_070.0
    linhas = monitor.get_route_metrics(limit=50)

    assert [linha["route"] for linha in linhas] == ["/api/mista"]
    mista = linhas[0]
    assert mista["count"] == 1
    assert mista["lifetime_count"] == 2
    assert mista["avg_ms"] == 40.0
    assert mista["p95_ms"] == 40.0
    assert mista["max_ms"] == 40.0
    assert mista["errors"] == 0
    assert mista["server_errors"] == 0
    assert mista["methods"] == ["GET"]
    assert mista["window_seconds"] == 60
    assert mista["sample_qualified"] is False

    # Efeito físico: a amostra velha saiu do deque; a nova permaneceu.
    assert [amostra[1] for amostra in monitor._routes["/api/mista"]["recent_samples"]] == [
        40.0
    ]
    # A rota sem amostras na janela continua registrada (vitalício), mas vazia.
    assert len(monitor._routes["/api/velha"]["recent_samples"]) == 0

    resumo = monitor.get_request_summary()
    assert resumo["total_requests"] == 1
    assert resumo["total_errors"] == 0
    assert resumo["client_errors"] == 0
    assert resumo["server_errors"] == 0
    assert resumo["error_rate"] == 0.0
    assert resumo["p95_ms"] == 40.0
    assert resumo["tracked_routes"] == 1
    assert resumo["lifetime_requests"] == 4
    assert resumo["lifetime_routes"] == 2
    assert resumo["window_seconds"] == 60
    assert resumo["window_minutes"] == 1.0

    # Filtro por prefixo descarta rotas que não casam, mesmo com amostras vivas.
    assert [linha["route"] for linha in monitor.get_route_metrics(prefix="/api/velha")] == []
    assert [linha["route"] for linha in monitor.get_route_metrics(prefix="/api")] == [
        "/api/mista"
    ]

    # Sem amostras na janela não há alarme falso de latência.
    avaliacao = monitor.get_latency_assessment(threshold_ms=5.0)
    assert avaliacao["status"] == "ok"
    assert avaliacao["route"] is not None
    assert avaliacao["route"]["route"] == "/api/mista"
    assert "Sem gargalo confirmado" in str(avaliacao["detail"])

    # Repetir a consulta não ressuscita amostras nem quebra a evicção.
    relogio[0] = 1_080.0
    repetido = monitor.get_route_metrics(limit=50)
    assert [linha["route"] for linha in repetido] == ["/api/mista"]
    assert repetido[0]["count"] == 1

    # Passada a janela também do segundo registro, nada sobra e nada quebra.
    relogio[0] = 1_200.0
    assert monitor.get_route_metrics(limit=50) == []
    assert len(monitor._routes["/api/mista"]["recent_samples"]) == 0
    assert monitor.get_request_summary()["total_requests"] == 0
    assert monitor.get_request_summary()["lifetime_requests"] == 4
    assert monitor.get_latency_assessment(threshold_ms=5.0)["route"] is None


@pytest.mark.parametrize("janela", [60, 900, 86400])
def test_eviccao_independe_do_valor_da_janela(relogio, janela):
    """A evicção e o `continue` valem para qualquer `window_seconds`.

    Cobre explicitamente os valores que a suíte já exercitou (60 por
    configuração, 900 padrão e 86400 por ambiente) e prova a fronteira: a
    amostra é descartada somente quando fica *estritamente* mais antiga que a
    janela, de modo que a cobertura de `_recent_samples`/`continue` não pode
    voltar a depender da duração real da execução.
    """

    monitor = RuntimeMonitor(window_seconds=janela, alert_min_samples=1)
    inicio = relogio[0]
    monitor.record_request("/api/janela", "GET", 200, 12.5)

    # Dentro da janela: nada é descartado.
    relogio[0] = inicio + janela - 1
    linhas = monitor.get_route_metrics(limit=50)
    assert [linha["route"] for linha in linhas] == ["/api/janela"]
    assert linhas[0]["count"] == 1
    assert linhas[0]["window_seconds"] == janela
    assert len(monitor._routes["/api/janela"]["recent_samples"]) == 1

    # Exatamente no limite: a comparação é estrita, então a amostra permanece.
    relogio[0] = inicio + janela
    linhas = monitor.get_route_metrics(limit=50)
    assert [linha["route"] for linha in linhas] == ["/api/janela"]
    assert len(monitor._routes["/api/janela"]["recent_samples"]) == 1

    # Um segundo além: a amostra sai fisicamente e a rota é omitida (continue).
    relogio[0] = inicio + janela + 1
    assert monitor.get_route_metrics(limit=50) == []
    assert len(monitor._routes["/api/janela"]["recent_samples"]) == 0
    # O contador vitalício da rota não é afetado pela evicção.
    resumo = monitor.get_request_summary()
    assert resumo["total_requests"] == 0
    assert resumo["lifetime_requests"] == 1
    assert resumo["window_seconds"] == janela
