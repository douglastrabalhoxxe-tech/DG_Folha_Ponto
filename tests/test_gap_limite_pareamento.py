"""Testes focados para fechar gaps de nucleo/limite_pareamento.py.

Cobertura alvo: controller + workers combinados (union_gaps.py).
"""

import os
import sys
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
# nucleo/limite_pareamento.py  L[174-181,233] B[(172,174),(176,177),(176,178),(229,233)]
# ============================================================================

def test_limite_pareamento_shared_get_sem_getter(tmp_path):
    _db(tmp_path)
    from nucleo.limite_pareamento import _shared_get

    class NoGet:
        pass

    assert _shared_get(NoGet(), "chave") is None


def test_limite_pareamento_shared_get_getter_retorna_none(tmp_path):
    _db(tmp_path)
    from nucleo.limite_pareamento import _shared_get

    class GetNone:
        def get(self, k):
            return None

    assert _shared_get(GetNone(), "chave") == 0


def test_limite_pareamento_shared_get_getter_exception(tmp_path):
    _db(tmp_path)
    from nucleo.limite_pareamento import _shared_get

    class GetExc:
        def get(self, k):
            raise RuntimeError("redis down")

    assert _shared_get(GetExc(), "chave") is None


def test_limite_pareamento_verificar_max_compartilhado_local(tmp_path):
    _db(tmp_path)
    from nucleo.limite_pareamento import verificar, LimitePareamentoExcedido, MAX_FAILURES

    class ClienteMock:
        def get(self, k):
            return MAX_FAILURES  # compartilhado >= MAX_FAILURES

    with patch("nucleo.limite_pareamento._redis", return_value=ClienteMock()):
        with patch("nucleo.limite_pareamento._shared_local_count", return_value=1):
            with pytest.raises(LimitePareamentoExcedido):
                verificar("ident", "127.0.0.1")
