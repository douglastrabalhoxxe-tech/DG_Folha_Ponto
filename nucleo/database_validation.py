"""Validação de caminhos e identificadores para operações de banco de dados.

Este módulo contém funções puras de validação que podem ser testadas isoladamente
sem necessidade de inicializar o Flask ou abrir conexões SQLite.

Exported functions:
- validate_managed_path: Valida caminho local aprovado para banco/backup
- validate_sql_identifier: Valida identificador SQL (tabela/coluna) para prevenir SQL injection
"""

import os
import re
from pathlib import Path
from typing import Literal

from nucleo import paths

# Regex para identificadores SQL válidos
_SQL_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def validate_managed_path(path: str, *, kind: Literal["database", "backup"]) -> str:
    """Valida caminho local aprovado antes de qualquer criação ou escrita.

    Previne path traversal, caminhos UNC, dispositivos Windows e caminhos
    fora das raízes autorizadas pelo ambiente.

    Args:
        path: Caminho a validar (pode ser relativo ou absoluto)
        kind: Tipo de recurso - "database" ou "backup"

    Returns:
        Caminho absoluto resolvido

    Raises:
        ValueError: Se o caminho for inválido, não absoluto ou fora das raízes aprovadas

    Exemplos:
        >>> validate_managed_path("/tmp/test.db", kind="database")
        '/tmp/test.db'
        >>> validate_managed_path("../etc/passwd", kind="database")
        ValueError: Caminho UNC, device ou traversal nao permitido.
    """
    raw = str(path or "").strip()
    if kind == "database" and raw == ":memory:":
        return raw
    if not raw:
        raise ValueError("Caminho obrigatorio.")
    if (
        raw.startswith(("\\\\", "//", "\\\\?\\", "\\\\.\\"))
        or any(part == ".." for part in Path(raw).parts)
    ):
        raise ValueError("Caminho UNC, device ou traversal nao permitido.")
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute() or (
        len(raw) >= 2 and raw[1] == ":" and raw[2:3] not in {"\\", "/"}
    ):
        raise ValueError("O caminho deve ser absoluto.")
    candidate = candidate.resolve(strict=False)
    target = candidate.parent if kind == "database" else candidate
    from nucleo import database as _database_module

    approved_roots = _database_module._approved_path_roots()
    if not any(
        target == root or root in target.parents for root in approved_roots
    ):
        raise ValueError("Caminho fora das raizes locais aprovadas.")
    if kind == "database" and candidate.exists() and candidate.is_dir():
        raise ValueError("O caminho do banco deve apontar para um arquivo.")
    return str(candidate)


def validate_sql_identifier(name: str, *, kind: str = "identifier") -> str:
    """Valida identificador SQL (tabela/coluna) para evitar SQL injection dinamico.

    Aceita apenas identificadores que começam com letra ou underscore,
    seguidos por letras, números ou underscores.

    Args:
        name: Identificador a validar
        kind: Tipo descritivo para mensagem de erro (default: "identifier")

    Returns:
        O nome validado (string original)

    Raises:
        ValueError: Se o identificador for inválido

    Exemplos:
        >>> validate_sql_identifier("funcionarios")
        'funcionarios'
        >>> validate_sql_identifier("user; DROP TABLE users")
        ValueError: Identificador SQL invalido (identifier): 'user; DROP TABLE users'
        >>> validate_sql_identifier("123invalid")
        ValueError: Identificador SQL invalido (identifier): '123invalid'
    """
    raw = str(name or "").strip()
    if not raw or not _SQL_IDENTIFIER_RE.fullmatch(raw):
        raise ValueError(f"Identificador SQL invalido ({kind}): {raw!r}")
    return raw


def _approved_path_roots() -> tuple[Path, ...]:
    """Retorna as raízes de caminho aprovadas para bancos de dados e backups.

    A ordem de precedência:
    1. Caminhos em FOLHA_PONTO_ALLOWED_PATH_ROOTS (separados por os.pathsep)
    2. Raiz do tenant em FOLHA_PONTO_HOME, quando definida
    3. Diretório base do projeto (D:/DG_Folha_Ponto)

    Returns:
        Tupla de objetos Path aprovados
    """
    configured = os.getenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", "").strip()
    values = [item.strip() for item in configured.split(os.pathsep) if item.strip()]
    roots = [Path(item).expanduser().resolve(strict=False) for item in values]
    if not roots:
        home = paths.tenant_home()
        roots.append(home if home is not None else paths.project_root())
    return tuple(dict.fromkeys(roots))