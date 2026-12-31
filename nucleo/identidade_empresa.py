"""Identidade das empresas criadas pelo painel.

Cada empresa tem banco e chaves próprios. O banco guarda quem é o dono e uma
conferência da chave de campos; se a instância abrir o banco de outra empresa,
ou o próprio banco com outra chave, ela não sobe.

Na instalação principal (sem ``FOLHA_PONTO_TENANT``) nada é exigido.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from nucleo import paths


class IdentidadeEmpresaError(RuntimeError):
    """O banco aberto não pertence a esta empresa."""


def _conferencia_da_chave() -> str:
    chave = os.getenv("FOLHA_PONTO_FIELD_KEY", "").strip()
    if not chave:
        raise IdentidadeEmpresaError("Chave de campos da empresa ausente.")
    return hmac.new(chave.encode("utf-8"), b"identidade-empresa-v1", hashlib.sha256).hexdigest()


def gravar_identidade(conn: sqlite3.Connection, identificador: str) -> None:
    """Marca um banco recém-criado; nunca troca o dono de um banco já marcado."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS identidade_empresa (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            identificador TEXT NOT NULL,
            conferencia_chave TEXT NOT NULL,
            criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        "INSERT INTO identidade_empresa (id, identificador, conferencia_chave) VALUES (1, ?, ?)",
        (identificador, _conferencia_da_chave()),
    )


def conferir_identidade(caminho: str | os.PathLike[str] | None = None) -> None:
    """Recusa banco ausente, sem marca, de outra empresa ou com outra chave."""
    identificador = paths.empresa_isolada()
    if not identificador:
        return
    if caminho is None:
        from nucleo.database import get_current_db_path

        caminho = get_current_db_path()
    arquivo = Path(caminho)
    if not arquivo.is_file():
        raise IdentidadeEmpresaError(f"Banco da empresa '{identificador}' não encontrado.")
    try:
        with closing(sqlite3.connect(f"{arquivo.resolve().as_uri()}?mode=ro", uri=True)) as conn:
            linha = conn.execute(
                "SELECT identificador, conferencia_chave FROM identidade_empresa WHERE id = 1"
            ).fetchone()
    except sqlite3.Error as exc:
        raise IdentidadeEmpresaError("O banco não tem a identidade da empresa.") from exc
    if (
        not linha
        or linha[0] != identificador
        or not hmac.compare_digest(str(linha[1]), _conferencia_da_chave())
    ):
        raise IdentidadeEmpresaError(f"O banco não pertence à empresa '{identificador}'.")
