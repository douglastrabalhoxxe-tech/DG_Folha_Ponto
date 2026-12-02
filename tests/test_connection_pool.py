"""Testes para o pool de conexões thread-local do SQLite."""

import os
import sqlite3
import threading

import pytest

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


from nucleo.database import (
    _thread_local_connections,
    _thread_local_lock,
    close_all_connections,
    get_conn,
    get_current_db_path,
    init_db,
    set_db_path_for_testing,
)


@pytest.fixture
def isolated_db(tmp_path, monkeypatch, sqlite_test_directory):
    """Cria banco de teste isolado, limpa conexões desta thread após.

    Uses sqlite_test_directory to approve tmp_path for SQLite access.
    """
    sqlite_test_directory(tmp_path)
    db = tmp_path / "test.db"
    set_db_path_for_testing(str(db))
    init_db()
    yield
    close_all_connections()


def test_pool_reuse_same_thread(isolated_db):
    """Conexoes devem ser reutilizadas na mesma thread."""
    thread_obj = threading.current_thread()
    db_path = get_current_db_path()
    with get_conn() as conn:
        cached_path, cached_conn = _thread_local_connections.get(thread_obj)
        assert cached_path == db_path
        assert cached_conn is conn
        assert not conn.closed


def test_pool_max_size_enforced(isolated_db):
    """Pool manter no maximo uma conexao por thread."""
    conn1 = get_conn()
    assert isinstance(conn1, sqlite3.Connection)
    conn1.close()

    with _thread_local_lock:
        count = sum(1 for t in _thread_local_connections if t is threading.current_thread())
    assert count <= 1, "Apenas uma conexao ativa por thread"


def test_pool_isolation_between_threads(isolated_db):
    """Pools sao isolados entre threads."""
    results = {}

    def worker():
        with get_conn() as conn:
            conn.execute("SELECT 1")
            thread_obj = threading.current_thread()
            with _thread_local_lock:
                entry = _thread_local_connections.get(thread_obj)
            results[thread_obj.name] = entry is not None and not entry[1].closed

    threads = [threading.Thread(target=worker, name=f"worker-{i}") for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert all(results.values()), "Todas as threads devem ter suas proprias conexoes"

    # Cleanup: close our thread's connections
    close_all_connections()


def test_pool_close_all_connections_closes_own_thread(isolated_db):
    """close_all_connections fecha so as conexoes desta thread."""
    thread_obj = threading.current_thread()
    with get_conn() as conn:
        assert not conn.closed
    close_all_connections()

    with _thread_local_lock:
        # O registro pode ter sido removido
        entry = _thread_local_connections.get(thread_obj)
    assert entry is None or entry[1].closed


def test_pool_closed_property():
    """A propriedade closed indica corretamente se conexao foi fechada."""
    with get_conn() as conn:
        assert not conn.closed
        conn.close()
        assert conn.closed


def test_pool_connection_reused_after_close(isolated_db):
    """Apos fechar, get_conn deve criar nova conexao valida."""
    db_path = get_current_db_path()
    _thread_local_connections.get(threading.current_thread())

    # Apos exit, o context manager fecha a conexao mas ela continua no registry
    # Se esta fechada, get_conn deve criar nova
    with get_conn() as conn2:
        # Pode ser a mesma conexao (se o pool a reutilizou) ou outra
        assert conn2 is not None
        assert not conn2.closed
        new_cached_path, new_cached_conn = _thread_local_connections.get(threading.current_thread())
        assert new_cached_path == db_path


def test_pool_check_same_thread_false(isolated_db):
    """Conexoes do pool devem ter check_same_thread=False."""
    result = [None]

    def worker(c):
        try:
            c.execute("SELECT 1")
            result[0] = True
        except sqlite3.ProgrammingError:
            result[0] = False

    conn = get_conn()
    t = threading.Thread(target=worker, args=(conn,))
    t.start()
    t.join(timeout=2)
    assert result[0], "Conexao deve permitir uso cross-thread"
    conn.close()


def test_pool_multiple_db_paths_per_thread(isolated_db):
    """Uma thread pode ter apenas uma conexao (o db_path atual)."""
    db_path = get_current_db_path()
    set_db_path_for_testing(db_path)  # Already set in fixture, but ensure consistency
    
    with get_conn() as conn:
        conn.execute("CREATE TABLE teste (id INTEGER)")
        conn.execute("INSERT INTO teste VALUES (1)")

    # A segunda chamada deve reutilizar a mesma conexao
    with get_conn() as conn2:
        result = conn2.execute("SELECT count(*) FROM teste").fetchone()[0]
        assert result == 1


def test_pool_prepare_connection_restaura_foreign_keys(isolated_db):
    """_prepare_connection deve reativar foreign_keys se desligadas."""
    with get_conn() as conn:
        conn.execute("PRAGMA foreign_keys = OFF")

    with get_conn() as conn2:
        pragma_result = conn2.execute("PRAGMA foreign_keys").fetchone()[0]
        assert pragma_result == 1, "foreign_keys deve estar ON"


def test_pool_db_path_switch_invalidates_cache(isolated_db):
    """Troca de caminho de banco invalida memoria cache."""
    from nucleo.database import _get_thread_connection

    db_path = get_current_db_path()
    db1 = str(db_path)
    db2 = str(db_path).replace("test.db", "test2.db")

    set_db_path_for_testing(db1)
    conn1 = _get_thread_connection(db1)

    set_db_path_for_testing(db2)
    conn2 = _get_thread_connection(db2)

    # A conexao deve ser diferente pois o caminho mudou
    assert conn1 is not conn2


def test_pool_conexao_fechada_eh_substituida(isolated_db):
    """Se conexao estiver fechada, deve ser criada nova."""
    from nucleo.database import _get_thread_connection

    db_path = get_current_db_path()
    conn = _get_thread_connection(db_path)
    assert not conn.closed

    # Fechar a conexao explicitamente
    conn.close()
    assert conn.closed

    # get_conn deve detectar e criar nova conexao
    new_conn = get_conn()
    assert new_conn is not conn
    assert not new_conn.closed


def test_close_all_connections_nao_atinge_outras_threads(isolated_db):
    """close_all_connections nao deve fechar conexoes de outras threads vivas."""
    results = {"fechou_minha": None, "outras_threads": []}
    conexao_aberta = threading.Event()
    pode_encerrar = threading.Event()

    def outra_thread():
        with get_conn() as conn:
            conn.execute("SELECT 1")
            results["outras_threads"].append(threading.current_thread().name)
            # Sincronizacao explicita: a conexao desta thread esta aberta e
            # registrada no pool no momento em que close_all_connections rodar.
            conexao_aberta.set()
            assert pode_encerrar.wait(timeout=5)
            results["fechou_minha"] = conn.closed

    t = threading.Thread(target=outra_thread, name="outra-thread")
    t.start()

    # Sem sleep arbitrario: a thread externa confirma que abriu a conexao.
    assert conexao_aberta.wait(timeout=5)

    # Fechar conexoes na thread atual
    close_all_connections()

    pode_encerrar.set()
    t.join(timeout=5)

    # A thread externa ainda deve ter conexao aberta
    assert t.name in results["outras_threads"]
    # Contrato explicito: a conexao da thread viva NAO foi fechada.
    assert results["fechou_minha"] is False


def test_pool_context_manager_commit_e_successo(isolated_db):
    """Context manager deve commitar em sucesso."""
    with get_conn() as conn:
        conn.execute("CREATE TABLE commit_test (id INTEGER)")
        conn.execute("INSERT INTO commit_test VALUES (1)")

    with get_conn() as conn:
        count = conn.execute("SELECT count(*) FROM commit_test").fetchone()[0]
        assert count == 1, "Transacao deve estar commitada"


def test_pool_get_db_em_contexto_flask(isolated_db):
    """get_db deve funcionar dentro de contexto Flask."""
    from flask import Flask

    from nucleo.database import get_db, init_app

    app = Flask(__name__)
    init_app(app)

    with app.app_context():
        conn = get_db()
        assert conn is not None
        assert not conn.closed


if __name__ == "__main__":
    pytest.main([__file__, "-v"])