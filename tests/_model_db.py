"""Banco-modelo migrado 1x por sessao para acelerar testes >5s.

Cada teste mantem set_db_path_for_testing + init_db, mas em vez de criar o
banco do zero, copia um modelo ja migrado. Isso reduz o tempo de preparacao
de cada teste sem alterar regras de negocio, asserts ou integridade.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Chave de campo sintética para testes
_FIELD_KEY = "synthetic-pytest-field-key-2026-valid-32chars"

# Modelo construído uma vez por sessão
_model_db_path: str | None = None
_model_migrations: int = 0


def _build_model_db() -> str:
    """Constrói o banco-modelo uma vez por sessão.

    Cria um banco temporário, executa init_db() completo (todas as migrações)
    e retorna o caminho. Os testes posteriores copiam este arquivo em vez de
    rodar init_db do zero.
    """
    import os as _os

    os.environ.setdefault("FOLHA_PONTO_TESTING", "1")
    os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
    os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", _FIELD_KEY)
    os.environ.setdefault("FOLHA_PONTO_SECRET", "synthetic-pytest-session-secret-2026")
    os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
    os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
    os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

    from nucleo.database import get_conn, init_db, set_db_path_for_testing

    tmpdir = tempfile.mkdtemp(prefix="folha-model-")
    model_path = os.path.join(tmpdir, "model.db")

    set_db_path_for_testing(model_path)
    init_db()

    # O SQLite usa WAL por padrão; as mudanças podem estar no WAL, não no
    # arquivo principal. Faz checkpoint para garantir que o arquivo copiado
    # contenha todas as tabelas e dados.
    from nucleo.database import close_all_connections, get_conn
    close_all_connections()
    with get_conn() as conn:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    global _model_db_path, _model_migrations
    _model_db_path = model_path
    _model_migrations = 23  # número de migrações versão

    return model_path


def get_model_db() -> str:
    """Retorna o caminho do banco-modelo, construindo se necessário."""
    global _model_db_path
    if _model_db_path is None:
        _build_model_db()
    return _model_db_path


def copy_model_to(dst_path: str) -> str:
    """Copia o banco-modelo para dst_path.

    O destino deve ser um arquivo novo (não existir). Após a cópia, o teste
    deve chamar set_db_path_for_testing(dst_path) e pode usar o banco
    diretamente sem rodar init_db.
    """
    import shutil as _shutil

    src = get_model_db()
    _shutil.copy2(src, dst_path)
    return dst_path


def expected_migrations() -> int:
    """Número de migrações esperadas no modelo."""
    return _model_migrations
