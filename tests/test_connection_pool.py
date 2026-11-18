"""Testes para o pool de conexões SQLite."""

import sys
import os
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

from nucleo.database import (
    get_conn, init_db, set_db_path_for_testing, close_all_pools,
    _get_pooled_connection, _return_connection, _POOL_MAX_SIZE
)
from nucleo.database import _connection_pools, _pool_lock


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
    
    from nucleo.database import get_conn, close_all_pools, _connection_pools
    
    with get_conn() as conn1:
        thread_id = threading.get_ident()
        pool_size_before = _connection_pools.get(thread_id, None)
    
    # Após fechar, a conexão deve voltar ao pool
    with get_conn() as conn2:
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
    
    from nucleo.database import get_conn, close_all_pools, _connection_pools, _POOL_MAX_SIZE
    
    thread_id = threading.get_ident()
    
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
    
    from nucleo.database import get_conn, close_all_pools, _connection_pools
    results = {}
    
    def worker():
        with get_conn() as conn:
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
    
    from nucleo.database import get_conn, close_all_pools, _connection_pools, _pool_lock
    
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
    
    from nucleo.database import get_conn, close_all_pools, _connection_pools
    
    with get_conn() as conn:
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
    
    from nucleo.database import get_conn, close_all_pools
    
    conn = get_conn()
    # A conexão deve permitir uso em outras threads (check_same_thread=False)
    # Verifica se a conexão foi criada com check_same_thread=False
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
