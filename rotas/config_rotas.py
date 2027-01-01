"""Rotas de configuração do sistema.

Este arquivo é o ponto de entrada. O código fica em ``rotas/config/``, um
arquivo por assunto.
"""

import configparser as _cp  # noqa: F401 - reexportado para quem importa daqui
import platform  # noqa: F401 - reexportado para quem importa daqui
import subprocess  # noqa: F401 - reexportado para quem importa daqui
from typing import Any

from nucleo import paths  # noqa: F401 - reexportado para quem importa daqui
from rotas.config.backup import registrar_backup
from rotas.config.comum import (  # noqa: F401 - reexportado para quem importa daqui
    CONFIG_PATH,
    DB_BACKUP_SUFFIXES,
    _allowed_logo,
    _config_value,
    _desktop_dir,
    _full_backup_dir,
    _list_uploaded_backups,
    _resolve_backup_restore_path,
    _resolve_full_backup_package,
    _resolve_uploaded_backup,
    _run_windows_script,
    _runtime_paths_payload,
    _sniff_logo_mimetype,
    _startup_dir,
    _store_restore_file,
    _taskbar_dir,
    _tray_startup_task_enabled,
    _write_config_values,
)
from rotas.config.empresa import registrar_empresa
from rotas.config.sistema import registrar_sistema
from servicos.jobs_service import jobs_service  # noqa: F401 - reexportado para quem importa daqui


def init_config_routes(app: Any):
    """Registrar as rotas de configuração."""
    registrar_empresa(app)
    registrar_backup(app)
    registrar_sistema(app)
