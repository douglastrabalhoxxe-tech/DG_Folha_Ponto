"""Testes focados para fechar gaps de nucleo/database.py.

Cobertura alvo: controller + workers combinados (union_gaps.py).
"""

import os
import sys
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "A" * 32)
os.environ.setdefault("FOLHA_PONTO_HMAC_KEY", "B" * 32)


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


# ============================================================================
# nucleo/database.py  L[311,312,396,399,401,524,525,622] B[(395,396),(428,430),(621,622),(630,-625)]
# ============================================================================

def test_get_security_pragmas_database_error(tmp_path):
    _db(tmp_path)
    from nucleo.database import get_security_pragmas
    import sqlite3

    class BadConn:
        def execute(self, *a, **k):
            raise sqlite3.DatabaseError("forcado")

    state = get_security_pragmas(BadConn())
    assert all(v is None for v in state.values())


def test_redact_slow_query_value_sem_redact_log_value(tmp_path):
    _db(tmp_path)
    from nucleo.database import _redact_slow_query_value

    # Remove atributo para forcar ImportError
    import nucleo.structured_logger as sl
    orig = getattr(sl, "_redact_log_value", None)
    if hasattr(sl, "_redact_log_value"):
        delattr(sl, "_redact_log_value")
    try:
        assert _redact_slow_query_value("secret", "password") == "[REDACTED]"
        assert _redact_slow_query_value(b"bytes", "key") == "<5 bytes>"
        assert _redact_slow_query_value(None, "key") is None
    finally:
        if orig is not None:
            sl._redact_log_value = orig


def test_logging_connection_executemany_typeerror_len(tmp_path):
    _db(tmp_path)
    from nucleo.database import _LoggingConnection
    import sqlite3

    conn = _LoggingConnection(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE t (c TEXT)")

    class NoLenButGetitem:
        def __len__(self):
            raise TypeError("no len")
        def __getitem__(self, i):
            if isinstance(i, slice):
                return [("v1",)]
            if i == 0:
                return ("v1",)
            raise IndexError
        def __iter__(self):
            yield ("v1",)

    # Use DML statement for executemany
    cur = conn.executemany("INSERT INTO t VALUES (?)", NoLenButGetitem())
    assert cur is not None


def test_prepare_connection_row_factory_set(tmp_path):
    _db(tmp_path)
    from nucleo.database import _prepare_connection, get_conn
    import sqlite3

    conn = get_conn()
    # Force row_factory to something else
    conn.row_factory = None
    _prepare_connection(conn)
    assert conn.row_factory == sqlite3.Row
