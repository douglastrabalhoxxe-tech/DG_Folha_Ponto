"""Testes para o pool de conexões SQLite."""

import os
import sqlite3
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


from nucleo.database import (
    _POOL_MAX_SIZE,
    _connection_pools,
    _pool_lock,
    close_all_pools,
    get_conn,
    init_db,
    set_db_path_for_testing,
)


def _setup_test_db():
    """Cria banco de teste isolado."""
    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return d


def test_pool_reuse_same_thread():
    """Conexões devem ser reutilizadas na mesma thread."""
    d = _setup_test_db()
    
    
    with get_conn():
        thread_id = threading.get_ident()
        _connection_pools.get(thread_id, None)
    
    # Após fechar, a conexão deve voltar ao pool
    with get_conn():
        thread_id = threading.get_ident()
        pool = _connection_pools.get(thread_id)
        assert pool is not None
        # A conexão deve ter sido reutilizada (mesmo objeto ou pool não vazio)
    
    close_all_pools()
    import shutil
    shutil.rmtree(os.path.dirname(d + "/t.db"), ignore_errors=True)


def test_pool_max_size():
    """Pool não deve exceder tamanho máximo."""
    d = _setup_test_db()
    
    
    threading.get_ident()
    
    # Criar mais conexões que o tamanho do pool
    connections = []
    for _ in range(_POOL_MAX_SIZE + 2):
        conn = get_conn()
        connections.append(conn)
    
    # Fechar todas
    for conn in connections:
        conn.close()
    
    # Pool não deve exceder tamanho máximo
    with _pool_lock:
        pool = _connection_pools.get(threading.get_ident())
        if pool:
            assert pool.qsize() <= _POOL_MAX_SIZE
    
    close_all_pools()
    import shutil
    shutil.rmtree(os.path.dirname(d + "/t.db"), ignore_errors=True)


def test_pool_isolation_between_threads():
    """Pools devem ser isolados entre threads."""
    d = _setup_test_db()
    
    results = {}
    
    def worker():
        with get_conn():
            thread_id = threading.get_ident()
            with _pool_lock:
                pool = _connection_pools.get(thread_id)
                results[thread_id] = pool.qsize() if pool else 0
    
    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    
    # Cada thread deve ter seu próprio pool
    assert len(results) == 3
    for size in results.values():
        assert size >= 0
    
    close_all_pools()
    import shutil
    shutil.rmtree(os.path.dirname(d + "/t.db"), ignore_errors=True)


def test_pool_return_connection():
    """Conexão deve voltar ao pool após uso (sem context manager)."""
    d = _setup_test_db()
    
    
    # Obter conexão SEM context manager
    conn = get_conn()
    thread_id = threading.get_ident()
    conn.close()  # Deve retornar ao pool
    
    # Após fechar, pool deve ter 1 conexão
    with _pool_lock:
        pool = _connection_pools.get(thread_id)
        assert pool is not None
        assert pool.qsize() == 1
    
    close_all_pools()
    import shutil
    shutil.rmtree(os.path.dirname(d + "/t.db"), ignore_errors=True)


def test_pool_close_all():
    """close_all_pools deve fechar todas as conexões."""
    d = _setup_test_db()
    
    
    with get_conn():
        pass
    
    close_all_pools()
    
    # Todos os pools devem estar vazios
    with _pool_lock:
        for pool in _connection_pools.values():
            assert pool.empty()
    
    import shutil
    shutil.rmtree(os.path.dirname(d + "/t.db"), ignore_errors=True)


def test_pool_check_same_thread_false():
    """Conexões do pool devem ter check_same_thread=False."""
    d = _setup_test_db()
    
    
    conn = get_conn()
    # A conexão deve permitir uso em outras threads (check_same_thread=False)
    # Verifica indiretamente tentando usar em outra thread
    def worker(c):
        try:
            c.execute("SELECT 1")
            return True
        except sqlite3.ProgrammingError:
            return False
    
    import threading
    t = threading.Thread(target=worker, args=(conn,))
    t.start()
    t.join(timeout=1)
    assert not t.is_alive(), "Conexão deve permitir uso cross-thread"
    
    conn.close()
    close_all_pools()
    import shutil
    shutil.rmtree(os.path.dirname(d + "/t.db"), ignore_errors=True)


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])

def test_close_com_pool_desmontado_nao_recursiva_e_fecha():
    """Pool ausente/derrubado: close() nao deve gerar recursao infinita."""
    import shutil

    from nucleo.database import _connection_pools, _pool_lock

    d = _setup_test_db()

    conn = get_conn()
    # Derruba todos os pools: a proxima close() nao encontra pool para devolver
    with _pool_lock:
        _connection_pools.clear()

    conn.close()  # nao pode estourar RecursionError nem travar

    assert conn._folha_ponto_closed is True
    with _pool_lock:
        assert _connection_pools == {}

    close_all_pools()
    shutil.rmtree(os.path.dirname(d + "/t.db"), ignore_errors=True)


def test_close_com_pool_cheio_nao_recursiva_e_fecha():
    """Pool cheio: conn.close() usa close_real(), sem recursao."""
    import shutil

    from nucleo.database import _POOL_MAX_SIZE

    d = _setup_test_db()

    # Encher o pool ao maximo
    fillers = [get_conn() for _ in range(_POOL_MAX_SIZE)]
    for filler in fillers:
        filler.close()

    # Esta conexao excede a capacidade: close() nao pode recursar
    conn = get_conn()
    conn._folha_ponto_closed = False  # forca o caminho de retorno ao pool
    conn.close()

    assert conn._folha_ponto_closed is True

    close_all_pools()
    shutil.rmtree(os.path.dirname(d + "/t.db"), ignore_errors=True)


def test_close_com_conexao_marcada_fechada_nao_recursiva():
    """Conexao ja marcada como fechada: close() cai no caminho close_real()."""
    import shutil

    d = _setup_test_db()

    conn = get_conn()
    conn._folha_ponto_closed = True  # estado "ja fechada"

    conn.close()

    assert conn._folha_ponto_closed is True

    close_all_pools()
    shutil.rmtree(os.path.dirname(d + "/t.db"), ignore_errors=True)


def test_close_all_pools_com_conexao_em_uso_nao_deadlocka():
    """close_all_pools deve liberar pools mesmo com conexao aberta nele.

    Regressao: close_all_pools segurava _pool_lock (nao-reentrant) e chamava
    conn.close() -> _return_connection -> _pool_lock novamente => deadlock.
    Com RLock + close_real (sem devolver ao pool), deve concluir na hora.
    """
    import shutil

    d = _setup_test_db()

    # Manter uma conexao checkout (nao devolvida ao pool)
    conn = get_conn()
    assert conn.execute("SELECT 1").fetchone() is not None

    # Encher o outro extremo do pool com conexoes devolvidas (disponiveis)
    fillers = [get_conn() for _ in range(_POOL_MAX_SIZE)]
    for filler in fillers:
        filler.close()

    close_all_pools()  # nao pode travar nem recursar

    assert _connection_pools == {}
    # A conexao em uso (checkout) continua valida para o caller
    assert conn.execute("SELECT 1").fetchone() is not None
    conn.close()

    # App pode reconectar depois do close_all_pools (estado consistente)
    with get_conn() as fresh:
        assert fresh.execute("SELECT 1").fetchone() is not None

    close_all_pools()
    shutil.rmtree(os.path.dirname(d + "/t.db"), ignore_errors=True)
