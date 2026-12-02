"""Contratos do gauge de conexões SQLite por thread (F3 / PE-06 / AR-07)."""

from __future__ import annotations

import threading
from collections.abc import Iterator

import pytest
from prometheus_client import CollectorRegistry, generate_latest

import app as app_module
import nucleo.database as database

_METRIC_NAME = "folha_ponto_sqlite_connections"


@pytest.fixture
def synthetic_db(tmp_path, sqlite_test_directory) -> Iterator[str]:
    """Cria uma base real exclusivamente sintética e limpa só conexões elegíveis."""
    sqlite_test_directory(tmp_path)
    path = str(tmp_path / "f3-sqlite-connections.db")
    database.set_db_path_for_testing(path)
    database.init_db()
    database.close_all_connections()
    try:
        yield path
    finally:
        database.close_all_connections()


def _scrape(registry: CollectorRegistry) -> tuple[float, str]:
    """Executa um scrape Prometheus real e retorna o valor sem labels do gauge."""
    payload = generate_latest(registry).decode("utf-8")
    samples = [
        line
        for line in payload.splitlines()
        if line.startswith(f"{_METRIC_NAME} ")
    ]
    assert len(samples) == 1, payload
    return float(samples[0].rsplit(" ", 1)[1]), payload


def _registry_snapshot() -> dict[threading.Thread, tuple[str, object]]:
    with database._thread_local_lock:
        return dict(database._thread_local_connections)


def test_open_connection_count_apenas_observa_o_registro(synthetic_db: str) -> None:
    conn = database.get_conn()
    owner = threading.current_thread()
    before = _registry_snapshot()

    value = database.open_connection_count()

    after = _registry_snapshot()
    assert isinstance(value, int)
    assert before.keys() == after.keys()
    assert after[owner][0] == synthetic_db
    assert after[owner][1] is before[owner][1] is conn
    assert not conn.closed


def test_gauge_muda_a_cada_scrape_e_exclui_thread_morta(synthetic_db: str) -> None:
    registry = CollectorRegistry(auto_describe=True)
    app_module._register_sqlite_connections_gauge(registry)
    baseline, payload = _scrape(registry)
    assert synthetic_db not in payload
    assert "sqlite3.Connection" not in payload

    own_conn = database.get_conn()
    own_value, _ = _scrape(registry)
    assert own_value == baseline + 1

    opened = threading.Event()
    release = threading.Event()
    worker_connections: list[object] = []
    worker_errors: list[BaseException] = []

    def worker() -> None:
        try:
            conn = database.get_conn()
            conn.execute("SELECT 1").fetchone()
            worker_connections.append(conn)
            opened.set()
            if not release.wait(timeout=10):
                raise TimeoutError("thread sintética não foi liberada pelo teste")
        except BaseException as exc:  # preserva falhas da thread para o assert principal
            worker_errors.append(exc)
            opened.set()

    thread = threading.Thread(target=worker, name="f3-sqlite-worker")
    thread.start()
    try:
        assert opened.wait(timeout=5)
        assert not worker_errors
        assert len(worker_connections) == 1
        both_value, _ = _scrape(registry)
        assert both_value == baseline + 2
    finally:
        release.set()
        thread.join(timeout=5)

    assert not thread.is_alive()
    assert not worker_errors
    worker_conn = worker_connections[0]
    assert thread in _registry_snapshot()
    assert not worker_conn.closed

    after_death, payload = _scrape(registry)
    assert after_death == own_value
    assert thread in _registry_snapshot(), "o scrape não pode alterar o ciclo de vida"
    assert not worker_conn.closed
    assert synthetic_db not in payload
    assert repr(worker_conn) not in payload

    database.close_all_connections()
    final_value, _ = _scrape(registry)
    assert final_value == baseline
    assert own_conn.closed
    assert worker_conn.closed


def test_create_app_testing_preserva_teardown_das_conexoes(synthetic_db: str) -> None:
    app = app_module.create_app({"TESTING": True})
    database.close_all_connections()
    baseline = database.open_connection_count()

    with app.app_context():
        primeira = database.get_db()
        assert primeira is database.get_db()
        assert primeira is database.get_conn()
        primeira.execute("SELECT 1").fetchone()
        assert database.open_connection_count() == baseline + 1

    assert primeira.closed
    assert database.open_connection_count() == baseline

    with app.app_context():
        segunda = database.get_db()
        assert segunda is not primeira
        assert not segunda.closed

    assert segunda.closed
    assert database.open_connection_count() == baseline
