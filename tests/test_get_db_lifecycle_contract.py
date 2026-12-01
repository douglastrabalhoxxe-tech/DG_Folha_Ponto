"""Contrato atual de A-04: get_db compartilha o ciclo de vida de get_conn."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator

import pytest
from flask import has_app_context

import nucleo.database as database
from app import create_app


@pytest.fixture
def synthetic_db(tmp_path) -> Iterator[str]:
    path = str(tmp_path / "get-db-lifecycle.db")
    database.set_db_path_for_testing(path)
    database.init_db()
    try:
        yield path
    finally:
        database.close_all_connections()


def test_get_db_fora_do_flask_reutiliza_pool_e_fecha_explicitamente(
    synthetic_db: str,
) -> None:
    primeira = database.get_db()
    segunda = database.get_db()

    assert primeira is segunda
    assert primeira is database.get_conn()
    assert database.get_current_db_path() == synthetic_db
    assert not has_app_context()
    assert not primeira.closed
    owner = threading.current_thread()
    assert database._thread_local_connections[owner][1] is primeira

    database.close_all_connections()
    assert owner not in database._thread_local_connections
    assert primeira.closed

    terceira = database.get_db()
    assert terceira is not primeira
    assert not terceira.closed


def test_get_db_no_flask_fecha_no_teardown_e_nao_reutiliza_conexao_fechada(
    synthetic_db: str,
) -> None:
    app = create_app({"TESTING": True})

    with app.app_context():
        primeira = database.get_db()
        assert primeira is database.get_db()
        assert primeira is database.get_conn()
        assert not primeira.closed

    assert primeira.closed

    with app.app_context():
        segunda = database.get_db()
        assert segunda is not primeira
        assert not segunda.closed
        segunda.execute("SELECT 1").fetchone()

    assert segunda.closed
    with pytest.raises(sqlite3.ProgrammingError):
        segunda.execute("SELECT 1")
