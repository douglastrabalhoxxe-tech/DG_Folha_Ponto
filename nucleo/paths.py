"""Resolucao de caminhos de dados e configuracao por tenant.

O DG Folha Ponto opera com um banco SQLite por empresa (tenant). Cada
processo recebe ``FOLHA_PONTO_HOME`` apontando para a raiz do tenant e os
defaults de ``dados/`` e ``config/`` passam a ser derivados dela. Sem a
variavel, os caminhos historicos na raiz do projeto permanecem identicos.

Overrides especificos continuam tendo precedencia sobre a raiz do tenant:
``FOLHA_PONTO_CONFIG_FILE``, ``FOLHA_PONTO_VAPID_KEY_FILE``,
``FOLHA_PONTO_DB``, ``FOLHA_PONTO_BACKUP_DIR``,
``FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE``,
``FOLHA_PONTO_SIGNATURE_PHOTO_DIR`` e ``FOLHA_PONTO_TABLET_DATA_KEY_FILE``.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _env_path(name: str) -> Path | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    return Path(raw).expanduser().resolve(strict=False)


def project_root() -> Path:
    """Raiz do codigo do projeto (compartilhada por todos os tenants)."""
    return PROJECT_ROOT


def tenant_home() -> Path | None:
    """Raiz do tenant definida em ``FOLHA_PONTO_HOME``, se houver."""
    return _env_path("FOLHA_PONTO_HOME")


def data_dir() -> Path:
    """Diretorio de dados: ``$FOLHA_PONTO_HOME/dados`` ou ``<projeto>/dados``."""
    home = tenant_home()
    if home is not None:
        return home / "dados"
    return PROJECT_ROOT / "dados"


def config_dir() -> Path:
    """Diretorio de configuracao: ``$FOLHA_PONTO_HOME/config`` ou ``<projeto>/config``."""
    home = tenant_home()
    if home is not None:
        return home / "config"
    return PROJECT_ROOT / "config"


def data_path(*parts: str) -> Path:
    """Caminho dentro do diretorio de dados resolvido para o tenant."""
    return data_dir().joinpath(*parts)


def config_path(*parts: str) -> Path:
    """Caminho dentro do diretorio de configuracao resolvido para o tenant."""
    return config_dir().joinpath(*parts)


def config_file() -> Path:
    """Arquivo ``config.ini`` do tenant, com override explicito opcional."""
    override = _env_path("FOLHA_PONTO_CONFIG_FILE")
    if override is not None:
        return override
    home = tenant_home()
    if home is not None:
        return home / "config.ini"
    return PROJECT_ROOT / "config.ini"


def vapid_key_file() -> Path:
    """Arquivo de chaves VAPID do tenant, com override explicito opcional."""
    override = _env_path("FOLHA_PONTO_VAPID_KEY_FILE")
    if override is not None:
        return override
    return data_path("vapid_keys.json")
