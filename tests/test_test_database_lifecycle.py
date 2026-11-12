"""Regressões para troca de base sintética e vazamento de contexto Flask."""

from flask import Flask, has_app_context, has_request_context

from nucleo.database import (
    get_conn,
    get_db,
    init_app,
    init_db,
    set_db_path_for_testing,
)


def test_troca_de_base_fecha_conexao_do_contexto_atual(tmp_path):
    app = Flask(__name__)
    init_app(app)
    first = tmp_path / "first.db"
    second = tmp_path / "second.db"
    set_db_path_for_testing(str(first))
    init_db()
    with get_conn() as conn:
        conn.execute("CREATE TABLE marcador (valor TEXT)")
        conn.execute("INSERT INTO marcador VALUES ('primeira')")

    with app.app_context():
        old = get_db()
        assert old.execute("SELECT valor FROM marcador").fetchone()[0] == "primeira"
        set_db_path_for_testing(str(second))
        init_db()
        assert old.closed
        new = get_db()
        assert new is not old
        assert new.execute("PRAGMA database_list").fetchone()[2] == str(second)
        assert new.execute("SELECT name FROM sqlite_master WHERE name='marcador'").fetchone() is None
    assert new.closed
    with get_conn() as conn:
        assert conn.execute("SELECT count(*) FROM funcionarios").fetchone()[0] == 0


def test_sem_contexto_flask_herdado_de_outros_testes():
    assert not has_app_context()
    assert not has_request_context()
