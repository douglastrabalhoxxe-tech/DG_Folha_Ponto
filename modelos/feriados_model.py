import threading
from typing import Any

from nucleo.database import get_conn, get_current_db_path

_feriados_cache = {}
_lock = threading.Lock()

def get_feriados(ano: Any):
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM feriados WHERE strftime('%Y', data) = ? ORDER BY data",
            (str(ano),)
        ).fetchall()

def add_feriado(data: Any, descricao: Any):
    with get_conn() as conn:
        conn.execute("INSERT OR REPLACE INTO feriados (data, descricao) VALUES (?, ?)", (data, descricao))
        conn.commit()
    with _lock:
        _feriados_cache.clear()

def delete_feriado(data: Any):
    with get_conn() as conn:
        conn.execute("DELETE FROM feriados WHERE data = ?", (data,))
        conn.commit()
    with _lock:
        _feriados_cache.clear()

def is_feriado(data_str: Any):
    ano = data_str.split('-')[0]
    cache_key = (get_current_db_path(), ano)
    with _lock:
        if cache_key not in _feriados_cache:
            _feriados_cache[cache_key] = {r['data'] for r in get_feriados(ano)}
        return data_str in _feriados_cache[cache_key]
