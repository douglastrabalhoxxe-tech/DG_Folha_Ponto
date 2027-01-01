"""Caminhos, arquivos de backup e auxiliares usados pelas rotas de configuração."""

import configparser as _cp
import contextlib
import logging
import os
import platform
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, TypedDict

from werkzeug.utils import secure_filename

from nucleo import paths
from nucleo.auth import has_permission
from nucleo.database import get_current_backup_dir, get_current_db_path, validate_managed_path
from servicos.backup_service import list_backups

logger = logging.getLogger("rotas.config_rotas")
ALLOWED_LOGO_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
MAX_LOGO_BYTES = 2 * 1024 * 1024
BASE_DIR = Path(__file__).resolve().parents[2]
CONFIG_PATH = paths.config_file()
WINDOWS_SCRIPTS_DIR = BASE_DIR / "scripts" / "windows"
TRAY_TASK_NAME = "FolhaPontoTray"
TASKBAR_SHORTCUT = "Folha Ponto - Painel dos Servidores.lnk"


class JobsResponse(TypedDict):
    stats: dict[str, object]
    items: list[dict[str, Any]]


def _tray_startup_task_enabled():
    if platform.system() != "Windows":
        return False
    result = subprocess.run(
        ["schtasks.exe", "/Query", "/TN", TRAY_TASK_NAME, "/XML"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and "<Enabled>true</Enabled>" in result.stdout


def _allowed_logo(filename: Any):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_LOGO_EXTENSIONS
    )


def _startup_dir():
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return None
    return (
        Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    )


def _taskbar_dir():
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return None
    return (
        Path(appdata)
        / "Microsoft"
        / "Internet Explorer"
        / "Quick Launch"
        / "User Pinned"
        / "TaskBar"
    )


def _desktop_dir():
    userprofile = os.environ.get("USERPROFILE", "")
    if not userprofile:
        return None
    return Path(userprofile) / "Desktop"


def _config_value(section: Any, option: Any, fallback: Any=""):
    cfg = _cp.ConfigParser()
    cfg.read(CONFIG_PATH, encoding="utf-8")
    return cfg.get(section, option, fallback=fallback).strip()


def _write_config_values(updates: Any):
    cfg = _cp.ConfigParser()
    cfg.read(CONFIG_PATH, encoding="utf-8")
    for section, values in updates.items():
        if section not in cfg:
            cfg[section] = {}
        for key, value in values.items():
            cfg[section][key] = str(value or "").strip()
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        cfg.write(f)


def _runtime_paths_payload() -> dict[str, object]:
    startup = _startup_dir()
    taskbar = _taskbar_dir()
    desktop = _desktop_dir()
    configured_db = _config_value("database", "path")
    configured_backup = _config_value("backup", "path")
    current_db_path = get_current_db_path()
    current_backup_dir = get_current_backup_dir()
    db_path = (
        Path(current_db_path).resolve()
        if current_db_path != ":memory:"
        else Path(":memory:")
    )
    backup_dir = Path(current_backup_dir).resolve()
    return {
        "base_dir": str(BASE_DIR),
        "config_path": str(CONFIG_PATH),
        "database": {
            "active_path": str(db_path),
            "configured_path": configured_db,
            "env_path": os.environ.get("FOLHA_PONTO_DB", ""),
            "exists": db_path.exists() if str(db_path) != ":memory:" else True,
            "restart_required_to_apply": bool(
                configured_db and Path(configured_db).resolve() != db_path
            ),
        },
        "backup": {
            "active_path": str(backup_dir),
            "configured_path": configured_backup,
            "env_path": os.environ.get("FOLHA_PONTO_BACKUP_DIR", ""),
            "exists": backup_dir.exists(),
            "restart_required_to_apply": bool(
                configured_backup and Path(configured_backup).resolve() != backup_dir
            ),
        },
        "shortcuts": {
            "platform": platform.system(),
            "startup_dir": str(startup) if startup else "",
            "startup_installed": _tray_startup_task_enabled(),
            "taskbar_dir": str(taskbar) if taskbar else "",
            "taskbar_shortcut_exists": bool(
                taskbar and (taskbar / TASKBAR_SHORTCUT).exists()
            ),
            "desktop_dir": str(desktop) if desktop else "",
            "desktop_shortcut_exists": bool(
                desktop and (desktop / TASKBAR_SHORTCUT).exists()
            ),
        },
        "scripts": {
            "install_startup": f"schtasks /Change /TN {TRAY_TASK_NAME} /ENABLE",
            "remove_startup": f"schtasks /Change /TN {TRAY_TASK_NAME} /DISABLE",
            "install_shortcuts": str(
                WINDOWS_SCRIPTS_DIR / "instalar_atalhos_usuario.ps1"
            ),
        },
    }


def _sniff_logo_mimetype(upload: Any) -> str | None:
    """Confere o tipo real do logo sem confiar na extensão declarada."""
    stream = getattr(upload, "stream", None)
    if stream is None:
        return None
    try:
        sample = stream.read(MAX_LOGO_BYTES + 1)
        stream.seek(0)
    except (OSError, ValueError):
        return None
    if len(sample) > MAX_LOGO_BYTES:
        return None
    if sample.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if sample.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if sample.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if sample.startswith(b"RIFF") and sample[8:12] == b"WEBP":
        return "image/webp"
    return None


def _run_windows_script(args: Any) -> tuple[dict[str, object], int]:
    if platform.system() != "Windows":
        return {"ok": False, "error": "Ação disponível apenas no Windows."}, 400
    result = subprocess.run(
        args,
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return {
        "ok": result.returncode == 0,
        "returncode": result.returncode,
        "stdout": result.stdout[-4000:],
        "stderr": result.stderr[-4000:],
        "paths": _runtime_paths_payload(),
    }, (200 if result.returncode == 0 else 500)


RESTORE_UPLOAD_DIRNAME = "restore_upload"
# O limite global de 16 MB do Flask impediria enviar um full backup real.
# Somente estas duas rotas de upload aceitam arquivos grandes.
RESTORE_UPLOAD_MAX_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB
DB_BACKUP_SUFFIXES = (".db", ".db.enc")
FULL_BACKUP_SUFFIXES = (".tar.gz.aesgcm", ".aesgcm")


def _restore_upload_dir() -> Path:
    directory = paths.runtime_dir(BASE_DIR) / RESTORE_UPLOAD_DIRNAME
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _full_backup_dir() -> Path:
    """Pacotes completos ficam junto dos demais dados, em dados/full_backups.

    Antes ficavam em runtime/full_backups; a migracao dos arquivos existentes
    e' feita na primeira chamada para nao perder pacotes ja gerados.
    """
    directory = paths.data_path("full_backups")
    directory.mkdir(parents=True, exist_ok=True)
    legacy = paths.runtime_dir(BASE_DIR) / "full_backups"
    if legacy.is_dir() and legacy.resolve() != directory.resolve():
        for item in legacy.glob("backup_sistema_*.tar.gz.aesgcm"):
            destino = directory / item.name
            if not destino.exists():
                with contextlib.suppress(OSError):
                    shutil.move(str(item), str(destino))
    return directory


def _resolve_uploaded_backup(filename: Any) -> Path | None:
    """Resolve um arquivo previamente enviado para restauracao (sem traversal)."""
    raw = str(filename or "").strip()
    if not raw or "/" in raw or "\\" in raw or raw != Path(raw).name:
        return None
    root = _restore_upload_dir().resolve()
    candidate = (root / raw).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _store_restore_file(source: Any, allowed_suffixes: tuple[str, ...]) -> Path:
    """Copia o backup escolhido (upload ou caminho do servidor) para staging.

    O arquivo original nunca e' modificado e nao entra na retencao automatica.
    """
    if hasattr(source, "save"):  # arquivo enviado pelo navegador
        original = secure_filename(source.filename or "")
        if not original:
            raise ValueError("Selecione um arquivo de backup.")
        if not original.lower().endswith(allowed_suffixes):
            raise ValueError(
                "Formato nao aceito. Envie " + " ou ".join(allowed_suffixes) + "."
            )
        name = original
        writer = source.save
    else:  # caminho ja existente no servidor
        raw = str(source or "").strip().strip('"')
        if not raw:
            raise ValueError("Informe o caminho do backup no servidor.")
        # SA-04/SA-08: so caminhos dentro das raizes aprovadas
        # (FOLHA_PONTO_ALLOWED_PATH_ROOTS/tenant) e sem ecoar o caminho.
        try:
            origin = Path(validate_managed_path(raw, kind="backup"))
        except ValueError as exc:
            logger.warning("Caminho de backup recusado: %s", exc)
            raise ValueError("Caminho fora das pastas permitidas para backup.") from exc
        if not origin.is_file():
            raise ValueError("Arquivo nao encontrado no servidor.")
        name = secure_filename(origin.name)
        if not name.lower().endswith(allowed_suffixes):
            raise ValueError(
                "Formato nao aceito. Informe " + " ou ".join(allowed_suffixes) + "."
            )

        def writer(target: Any) -> None:
            shutil.copy2(origin, target)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destination = _restore_upload_dir() / f"{stamp}_{os.urandom(4).hex()}_{name}"
    writer(str(destination))
    return destination


def _resolve_backup_restore_path(filename: Any):
    raw = str(filename or "").strip()
    if not raw or "/" in raw or "\\" in raw or raw != Path(raw).name:
        return None

    uploaded = _resolve_uploaded_backup(raw)
    if uploaded is not None and uploaded.name.lower().endswith(DB_BACKUP_SUFFIXES):
        return uploaded

    known_backups = {backup.get("filename") for backup in list_backups()}
    if raw not in known_backups:
        return None

    backup_dir = get_current_backup_dir()
    root = Path(backup_dir).resolve()
    candidate = (root / raw).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None

    name = candidate.name.lower()
    if not (name.endswith(".db") or name.endswith(".db.enc")):
        return None
    return candidate


def _list_uploaded_backups(suffixes: tuple[str, ...]) -> list[dict[str, Any]]:
    """Arquivos enviados pelo operador, fora da retencao automatica."""
    items: list[dict[str, Any]] = []
    for item in _restore_upload_dir().iterdir():
        if not item.is_file() or item.name.endswith(".manifest.json"):
            continue
        if not item.name.lower().endswith(suffixes):
            continue
        stat = item.stat()
        items.append(
            {
                "filename": item.name,
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "uploaded": True,
            }
        )
    items.sort(key=lambda entry: entry["mtime"], reverse=True)
    return items


def _resolve_full_backup_package(filename: Any) -> Path | None:
    """Localiza o pacote entre os gerados pelo sistema e os enviados.

    O nome precisa ser um basename simples e o caminho resolvido tem de ficar
    dentro de uma das duas pastas permitidas.
    """
    raw = str(filename or "").strip()
    if not raw or "/" in raw or "\\" in raw or raw != Path(raw).name:
        return None
    uploaded = _resolve_uploaded_backup(raw)
    if uploaded is not None and uploaded.name.lower().endswith(FULL_BACKUP_SUFFIXES):
        return uploaded
    root = _full_backup_dir().resolve()
    candidate = (root / raw).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    if not candidate.is_file() or not candidate.name.startswith("backup_sistema_"):
        return None
    return candidate if candidate.name.lower().endswith(FULL_BACKUP_SUFFIXES) else None


def _can_manage_config():
    return has_permission("config.manage")
