from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, cast

from PIL import Image
import win32api as _win32api
import win32con
import win32gui as _win32gui
import win32process
import winerror
import pywintypes

# As assinaturas publicadas pelo pywin32 para WNDCLASS, menus e dados do tray
# nao representam todas as formas aceitas pela API nativa em tempo de execucao.
# Centralizar a fronteira dinamica aqui evita espalhar casts pelas regras do app.
win32gui = cast(Any, _win32gui)
win32api = cast(Any, _win32api)


APP_NAME = "Folha Ponto Tray"
TRAY_CLASS_NAME = "FolhaPontoTrayWindow"
TRAY_MESSAGE_ID = win32con.WM_USER + 20
CLOUDFLARE_SERVICE_NAME = "cloudflared"
FOLHA_SERVICE_NAME = "FolhaPontoService"
FLUXO_SERVICE_NAME = "FluxoCaixaService"
SERVER_PORT = 5000
FLUXO_SERVER_PORT = 3000

ID_ALL_START = 1000
ID_SERVER_START = 1001
ID_SERVER_STOP = 1002
ID_SERVER_RESTART = 1003
ID_SERVERS_START = 1004
ID_SERVERS_STOP = 1005
ID_SERVERS_RESTART = 1006
ID_FLUXO_START = 1007
ID_FLUXO_STOP = 1008
ID_FLUXO_RESTART = 1009
ID_CLOUDFLARE_START = 1011
ID_CLOUDFLARE_STOP = 1012
ID_CLOUDFLARE_RESTART = 1013
ID_TOGGLE_STARTUP = 1021
ID_EXIT = 1099


def resolve_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        start_dir = Path(sys.executable).resolve().parent
    else:
        start_dir = Path(__file__).resolve().parents[2]

    candidates = [start_dir, *start_dir.parents]
    for candidate in candidates:
        if (candidate / "app.py").exists():
            return candidate
    return start_dir


BASE_DIR = resolve_base_dir()
RUNTIME_DIR = BASE_DIR / "runtime" / "tray"
LOG_PATH = RUNTIME_DIR / "folha_ponto_tray.log"
ICON_SOURCE = BASE_DIR / "static" / "ponto-512.png"
ICON_PATH = RUNTIME_DIR / "folha_ponto_tray.ico"
STARTUP_DIR = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
LEGACY_STARTUP_VBS = STARTUP_DIR / "Folha_Ponto_Tray.vbs"
STARTUP_SHORTCUT = STARTUP_DIR / "FolhaPontoTray.lnk"
STARTUP_TASK_NAME = "FolhaPontoTray"
TRAY_EXECUTABLE = BASE_DIR / "dist" / "FolhaPontoTray.exe"
TRAY_PID_FILE = BASE_DIR / "runtime" / "folha_ponto_tray.pid"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class CommandResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def ensure_runtime_dir() -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)


def setup_logger() -> logging.Logger:
    ensure_runtime_dir()
    logger = logging.getLogger("folha_ponto_tray")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(
        LOG_PATH, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    )
    logger.addHandler(handler)
    logger.propagate = False
    return logger


LOGGER = setup_logger()


def ensure_icon_file() -> Path:
    ensure_runtime_dir()
    if ICON_PATH.exists() and ICON_SOURCE.exists():
        try:
            if ICON_PATH.stat().st_mtime >= ICON_SOURCE.stat().st_mtime:
                return ICON_PATH
        except OSError:
            pass

    if not ICON_SOURCE.exists():
        raise FileNotFoundError(f"Icone nao encontrado em: {ICON_SOURCE}")

    image = Image.open(ICON_SOURCE).convert("RGBA")
    sizes = [16, 32, 48, 256]
    resized = [
        image.resize((size, size), Image.Resampling.LANCZOS) for size in sizes
    ]
    resized[-1].save(ICON_PATH, sizes=[(size, size) for size in sizes])
    return ICON_PATH


def run_command(args: list[str], *, shell: bool = False) -> CommandResult:
    LOGGER.info("Executando comando: %s", " ".join(args))
    completed = subprocess.run(
        args,
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        shell=shell,
        creationflags=CREATE_NO_WINDOW,
        check=False,
    )
    if completed.stdout:
        LOGGER.info("stdout: %s", completed.stdout.strip())
    if completed.stderr:
        LOGGER.info("stderr: %s", completed.stderr.strip())
    return CommandResult(
        returncode=int(completed.returncode),
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
    )


def wait_for_port(port: int, *, should_listen: bool, timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        listening = is_port_open(port)
        if listening == should_listen:
            return True
        time.sleep(0.5)
    return False


def is_port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def resolve_cloudflared_exe() -> Path | None:
    candidates = [
        BASE_DIR / "tools" / "cloudflared" / "cloudflared.exe",
        Path(r"C:\Program Files\cloudflared\cloudflared.exe"),
        Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def resolve_cloudflared_config() -> Path | None:
    candidates = [
        BASE_DIR / "config" / "cloudflared" / "config.yml",
        BASE_DIR / "config" / "cloudflared" / "config.yml.example",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def read_pid(path: Path) -> int | None:
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return int(raw) if raw.isdigit() else None


def write_pid(path: Path, pid: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(pid), encoding="utf-8")


def remove_pid(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def is_pid_running(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        handle = win32api.OpenProcess(win32con.SYNCHRONIZE, 0, pid)
    except pywintypes.error:
        return False

    try:
        exit_code = win32process.GetExitCodeProcess(handle)
        return exit_code == win32con.STILL_ACTIVE
    except pywintypes.error:
        return False
    finally:
        win32api.CloseHandle(handle)


def stop_pid_tree(pid: int | None, label: str) -> bool:
    if not is_pid_running(pid):
        return False
    LOGGER.info("Parando %s (PID %s)", label, pid)
    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            creationflags=CREATE_NO_WINDOW,
            check=False,
        )
        return True
    except Exception as exc:
        LOGGER.exception("Falha ao parar %s", label)
        raise RuntimeError(f"Falha ao parar {label}: {exc}") from exc


def query_windows_service(service_name: str) -> str:
    result = run_command(["sc.exe", "query", service_name])
    text = f"{result.stdout}\n{result.stderr}".upper()
    if "FAILED 1060" in text or "NOME DO SERVICO INVALIDO" in text:
        return "absent"
    if "RUNNING" in text:
        return "running"
    if "STOPPED" in text:
        return "stopped"
    return "unknown"


def query_cloudflared_service() -> str:
    return query_windows_service(CLOUDFLARE_SERVICE_NAME)


def is_cloudflared_process_running() -> bool:
    result = run_command(
        ["tasklist.exe", "/FI", "IMAGENAME eq cloudflared.exe", "/NH"]
    )
    return result.ok and "cloudflared.exe" in result.stdout.lower()


def startup_task_exists() -> bool:
    result = run_command(
        ["schtasks.exe", "/Query", "/TN", STARTUP_TASK_NAME]
    )
    return result.ok


def create_admin_startup_task() -> CommandResult:
    return run_command(
        [
            "schtasks.exe",
            "/Create",
            "/TN",
            STARTUP_TASK_NAME,
            "/TR",
            f'"{TRAY_EXECUTABLE}"',
            "/SC",
            "ONLOGON",
            "/RL",
            "HIGHEST",
            "/IT",
            "/F",
        ]
    )


def cloudflared_pid_file() -> Path:
    return BASE_DIR / "runtime" / "cloudflared.pid"


class TrayApp:
    def __init__(self) -> None:
        self._taskbar_restart = win32gui.RegisterWindowMessage("TaskbarCreated")
        self._message_map = {
            self._taskbar_restart: self.on_taskbar_restart,
            win32con.WM_DESTROY: self.on_destroy,
            win32con.WM_COMMAND: self.on_command,
            TRAY_MESSAGE_ID: self.on_tray_notify,
        }
        self._hwnd = None
        self._hicon = None
        self._nid = None
        self._status = "Pronto"
        self._launch_lock = threading.Lock()
        self._startup_enabled = self.is_startup_enabled()

    def run(self) -> None:
        ensure_runtime_dir()
        TRAY_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
        self._promote_startup_to_admin_task()
        self._create_window()
        self._add_tray_icon()
        self._launch_async("Inicializacao automatica", self.start_all)
        win32gui.PumpMessages()

    def _create_window(self) -> None:
        wc = win32gui.WNDCLASS()
        hinst = wc.hInstance = win32api.GetModuleHandle(None)
        wc.lpszClassName = TRAY_CLASS_NAME
        wc.lpfnWndProc = self._message_map
        wc.hCursor = win32api.LoadCursor(0, win32con.IDC_ARROW)
        wc.hbrBackground = win32con.COLOR_WINDOW
        try:
            class_atom = win32gui.RegisterClass(wc)
        except win32gui.error as err:
            if err.winerror != winerror.ERROR_CLASS_ALREADY_EXISTS:
                raise
            class_atom = wc.lpszClassName

        self._hwnd = win32gui.CreateWindow(
            class_atom,
            APP_NAME,
            win32con.WS_OVERLAPPED | win32con.WS_SYSMENU,
            0,
            0,
            win32con.CW_USEDEFAULT,
            win32con.CW_USEDEFAULT,
            0,
            0,
            hinst,
            None,
        )
        win32gui.UpdateWindow(self._hwnd)

    def _load_icon(self) -> int:
        icon_file = ensure_icon_file()
        return win32gui.LoadImage(
            0,
            str(icon_file),
            win32con.IMAGE_ICON,
            0,
            0,
            win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE,
        )

    def _tooltip_text(self) -> str:
        server_status = "ativo" if is_port_open(SERVER_PORT) else "parado"
        fluxo_status = "ativo" if is_port_open(FLUXO_SERVER_PORT) else "parado"
        cloudflared_status = self.cloudflared_status()
        return (
            f"Ponto: {server_status} | Fluxo: {fluxo_status} | "
            f"Cloudflare: {cloudflared_status}"
        )[:120]

    def _add_tray_icon(self) -> None:
        self._hicon = self._load_icon()
        flags = win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP
        self._nid = (
            self._hwnd,
            0,
            flags,
            TRAY_MESSAGE_ID,
            self._hicon,
            self._tooltip_text(),
        )
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, self._nid)
        except win32gui.error:
            LOGGER.exception("Falha ao criar icone da bandeja")

    def _refresh_tray_icon(self) -> None:
        if not self._nid:
            return
        flags = win32gui.NIF_TIP | win32gui.NIF_ICON
        self._nid = (
            self._hwnd,
            0,
            flags,
            TRAY_MESSAGE_ID,
            self._hicon,
            self._tooltip_text(),
        )
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, self._nid)
        except win32gui.error:
            self._add_tray_icon()

    def _popup_menu(self) -> None:
        menu = win32gui.CreatePopupMenu()
        server_running = is_port_open(SERVER_PORT)
        fluxo_running = is_port_open(FLUXO_SERVER_PORT)
        cloudflared_status = self.cloudflared_status()
        startup_checked = self.is_startup_enabled()

        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | win32con.MF_GRAYED,
            0,
            f"Folha Ponto: {'ativo' if server_running else 'parado'}",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | win32con.MF_GRAYED,
            0,
            f"Fluxo de Caixa: {'ativo' if fluxo_running else 'parado'}",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | win32con.MF_GRAYED,
            0,
            f"Cloudflare: {cloudflared_status}",
        )
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING,
            ID_ALL_START,
            "Iniciar tudo (2 servidores + Cloudflare)",
        )
        win32gui.AppendMenu(
            menu, win32con.MF_STRING, ID_SERVERS_START, "Iniciar os dois servidores"
        )
        win32gui.AppendMenu(
            menu, win32con.MF_STRING, ID_SERVERS_STOP, "Parar os dois servidores"
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING,
            ID_SERVERS_RESTART,
            "Reiniciar os dois servidores",
        )
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(menu, win32con.MF_STRING, ID_SERVER_START, "Folha Ponto - Iniciar")
        win32gui.AppendMenu(menu, win32con.MF_STRING, ID_SERVER_STOP, "Folha Ponto - Parar")
        win32gui.AppendMenu(
            menu, win32con.MF_STRING, ID_SERVER_RESTART, "Folha Ponto - Reiniciar"
        )
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(
            menu, win32con.MF_STRING, ID_FLUXO_START, "Fluxo de Caixa - Iniciar"
        )
        win32gui.AppendMenu(
            menu, win32con.MF_STRING, ID_FLUXO_STOP, "Fluxo de Caixa - Parar"
        )
        win32gui.AppendMenu(
            menu, win32con.MF_STRING, ID_FLUXO_RESTART, "Fluxo de Caixa - Reiniciar"
        )
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING,
            ID_CLOUDFLARE_START,
            "Iniciar Cloudflare",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING,
            ID_CLOUDFLARE_STOP,
            "Parar Cloudflare",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING,
            ID_CLOUDFLARE_RESTART,
            "Reiniciar Cloudflare",
        )
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        startup_flags = win32con.MF_STRING | (
            win32con.MF_CHECKED if startup_checked else win32con.MF_UNCHECKED
        )
        win32gui.AppendMenu(
            menu,
            startup_flags,
            ID_TOGGLE_STARTUP,
            "Iniciar junto com o Windows",
        )
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(menu, win32con.MF_STRING, ID_EXIT, "Sair")

        pos = win32gui.GetCursorPos()
        win32gui.SetForegroundWindow(self._hwnd)
        win32gui.TrackPopupMenu(menu, win32con.TPM_LEFTALIGN, pos[0], pos[1], 0, self._hwnd, None)
        win32gui.PostMessage(self._hwnd, win32con.WM_NULL, 0, 0)
        win32gui.DestroyMenu(menu)

    def _launch_async(self, label: str, worker: Any) -> None:
        def runner() -> None:
            with self._launch_lock:
                try:
                    self._set_status(f"{label}...")
                    message = worker()
                    self._set_status(message)
                except Exception as exc:
                    LOGGER.exception("%s falhou", label)
                    self._set_status(f"{label} falhou")
                    win32gui.MessageBox(
                        self._hwnd,
                        str(exc),
                        label,
                        win32con.MB_ICONERROR | win32con.MB_OK,
                    )
                finally:
                    self._refresh_tray_icon()

        threading.Thread(target=runner, daemon=True).start()

    def _set_status(self, text: str) -> None:
        self._status = text
        self._refresh_tray_icon()
        LOGGER.info(text)

    def on_taskbar_restart(self, hwnd: Any, msg: Any, wparam: Any, lparam: Any):  # noqa: ANN001
        self._add_tray_icon()
        return 0

    def on_destroy(self, hwnd: Any, msg: Any, wparam: Any, lparam: Any):  # noqa: ANN001
        try:
            if self._nid:
                win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, self._nid)
        finally:
            remove_pid(TRAY_PID_FILE)
            win32gui.PostQuitMessage(0)
        return 0

    def on_tray_notify(self, hwnd: Any, msg: Any, wparam: Any, lparam: Any):  # noqa: ANN001
        if lparam == win32con.WM_RBUTTONUP:
            self._popup_menu()
        elif lparam == win32con.WM_LBUTTONDBLCLK:
            self._launch_async("Servidor", self.start_server)
        return 1

    def on_command(self, hwnd: Any, msg: Any, wparam: Any, lparam: Any):  # noqa: ANN001
        command_id = win32api.LOWORD(wparam)
        if command_id == ID_ALL_START:
            self._launch_async("Servidor + Cloudflare", self.start_all)
        elif command_id == ID_SERVER_START:
            self._launch_async("Servidor", self.start_server)
        elif command_id == ID_SERVER_STOP:
            self._launch_async("Servidor", self.stop_server)
        elif command_id == ID_SERVER_RESTART:
            self._launch_async("Servidor", self.restart_server)
        elif command_id == ID_SERVERS_START:
            self._launch_async("Servidores", self.start_servers)
        elif command_id == ID_SERVERS_STOP:
            self._launch_async("Servidores", self.stop_servers)
        elif command_id == ID_SERVERS_RESTART:
            self._launch_async("Servidores", self.restart_servers)
        elif command_id == ID_FLUXO_START:
            self._launch_async("Fluxo de Caixa", self.start_fluxo_server)
        elif command_id == ID_FLUXO_STOP:
            self._launch_async("Fluxo de Caixa", self.stop_fluxo_server)
        elif command_id == ID_FLUXO_RESTART:
            self._launch_async("Fluxo de Caixa", self.restart_fluxo_server)
        elif command_id == ID_CLOUDFLARE_START:
            self._launch_async("Cloudflare", self.start_cloudflare)
        elif command_id == ID_CLOUDFLARE_STOP:
            self._launch_async("Cloudflare", self.stop_cloudflare)
        elif command_id == ID_CLOUDFLARE_RESTART:
            self._launch_async("Cloudflare", self.restart_cloudflare)
        elif command_id == ID_TOGGLE_STARTUP:
            try:
                self.toggle_startup()
            except Exception as exc:
                win32gui.MessageBox(
                    self._hwnd,
                    str(exc),
                    "Inicio automatico",
                    win32con.MB_ICONERROR | win32con.MB_OK,
                )
        elif command_id == ID_EXIT:
            win32gui.DestroyWindow(self._hwnd)
        return 0

    def server_status(self) -> str:
        return "ativo" if is_port_open(SERVER_PORT) else "parado"

    def cloudflared_status(self) -> str:
        pid = read_pid(cloudflared_pid_file())
        if is_pid_running(pid):
            return "ativo"
        service_status = query_cloudflared_service()
        if service_status == "running":
            return "ativo"
        if is_cloudflared_process_running():
            return "ativo"
        if service_status == "stopped":
            return "parado"
        if service_status == "absent":
            return "nao instalado"
        return "desconhecido"

    def is_startup_enabled(self) -> bool:
        return startup_task_exists() or STARTUP_SHORTCUT.exists()

    def _promote_startup_to_admin_task(self) -> None:
        if startup_task_exists() or not STARTUP_SHORTCUT.exists():
            return
        result = create_admin_startup_task()
        if not result.ok:
            LOGGER.warning(
                "Atalho de inicializacao ainda nao foi promovido para tarefa elevada: %s",
                (result.stderr or result.stdout).strip(),
            )
            return
        remove_pid(STARTUP_SHORTCUT)
        remove_pid(LEGACY_STARTUP_VBS)
        self._startup_enabled = True
        LOGGER.info("Inicio automatico promovido para tarefa administrativa.")
        try:
            self.restart_cloudflare()
        except Exception:
            LOGGER.exception("Falha ao recarregar o Cloudflare apos promover o inicio")

    def toggle_startup(self) -> None:
        if self.is_startup_enabled():
            if startup_task_exists():
                result = run_command(
                    ["schtasks.exe", "/Delete", "/TN", STARTUP_TASK_NAME, "/F"]
                )
                if not result.ok:
                    raise RuntimeError(
                        result.stderr
                        or result.stdout
                        or "Nao foi possivel remover a tarefa de inicio automatico."
                    )
            remove_pid(STARTUP_SHORTCUT)
            remove_pid(LEGACY_STARTUP_VBS)
            self._set_status("Inicio automatico removido")
        else:
            if not TRAY_EXECUTABLE.exists():
                raise RuntimeError(f"Executavel do tray nao encontrado: {TRAY_EXECUTABLE}")
            result = create_admin_startup_task()
            if not result.ok:
                raise RuntimeError(
                    result.stderr
                    or result.stdout
                    or "Nao foi possivel criar a tarefa administrativa."
                )
            self._set_status("Inicio automatico administrativo ativado")
        self._startup_enabled = self.is_startup_enabled()

    def start_server(self) -> str:
        if is_port_open(SERVER_PORT):
            return "Servidor ja esta ativo"
        service_status = query_windows_service(FOLHA_SERVICE_NAME)
        if service_status != "absent":
            if service_status != "running":
                result = run_command(["sc.exe", "start", FOLHA_SERVICE_NAME])
                if not result.ok:
                    raise RuntimeError(
                        result.stderr
                        or result.stdout
                        or "Falha ao iniciar o servico Folha Ponto."
                    )
            if not wait_for_port(SERVER_PORT, should_listen=True, timeout=90.0):
                raise RuntimeError("O servico Folha Ponto nao respondeu na porta 5000.")
            return "Servidor iniciado"
        raise RuntimeError(
            "Servico FolhaPontoService nao instalado. Reinstale o servico administrativo."
        )

    def _pause_cloudflare_for_server_change(self) -> bool:
        """Para o tunel antes de alterar um servico do qual ele depende."""
        was_active = self.cloudflared_status() == "ativo"
        if was_active:
            LOGGER.info(
                "Pausando Cloudflare antes de alterar os servidores dependentes."
            )
            self.stop_cloudflare()
        return was_active

    def _restore_cloudflare_after_server_change(
        self, was_active: bool, *, suppress_errors: bool = False
    ) -> None:
        if not was_active:
            return
        try:
            self.start_cloudflare()
        except Exception:
            LOGGER.exception(
                "Falha ao restaurar o Cloudflare apos alterar os servidores."
            )
            if not suppress_errors:
                raise

    def _stop_server_service(self) -> str:
        service_status = query_windows_service(FOLHA_SERVICE_NAME)
        if service_status != "absent":
            if service_status == "running":
                result = run_command(["sc.exe", "stop", FOLHA_SERVICE_NAME])
                if not result.ok:
                    raise RuntimeError(
                        result.stderr
                        or result.stdout
                        or "Falha ao parar o servico Folha Ponto."
                    )
            if not wait_for_port(SERVER_PORT, should_listen=False, timeout=45.0):
                raise RuntimeError("A porta 5000 continua ocupada.")
            return "Servidor parado"
        raise RuntimeError(
            "Servico FolhaPontoService nao instalado. Reinstale o servico administrativo."
        )

    def stop_server(self) -> str:
        cloudflare_was_active = self._pause_cloudflare_for_server_change()
        try:
            return self._stop_server_service()
        except Exception:
            self._restore_cloudflare_after_server_change(
                cloudflare_was_active, suppress_errors=True
            )
            raise

    def restart_server(self) -> str:
        cloudflare_was_active = self._pause_cloudflare_for_server_change()
        try:
            self._stop_server_service()
            time.sleep(1.5)
            result = self.start_server()
            self._restore_cloudflare_after_server_change(cloudflare_was_active)
            return result.replace("iniciado", "reiniciado")
        except Exception:
            self._restore_cloudflare_after_server_change(
                cloudflare_was_active, suppress_errors=True
            )
            raise

    def start_fluxo_server(self) -> str:
        if is_port_open(FLUXO_SERVER_PORT):
            return "Fluxo de Caixa ja esta ativo"
        service_status = query_windows_service(FLUXO_SERVICE_NAME)
        if service_status != "absent":
            if service_status != "running":
                result = run_command(["sc.exe", "start", FLUXO_SERVICE_NAME])
                if not result.ok:
                    raise RuntimeError(
                        result.stderr
                        or result.stdout
                        or "Falha ao iniciar o servico Fluxo de Caixa."
                    )
            if not wait_for_port(
                FLUXO_SERVER_PORT, should_listen=True, timeout=90.0
            ):
                raise RuntimeError("O servico Fluxo de Caixa nao respondeu na porta 3000.")
            return "Fluxo de Caixa iniciado"
        raise RuntimeError(
            "Servico FluxoCaixaService nao instalado. Reinstale o servico administrativo."
        )

    def _stop_fluxo_server_service(self) -> str:
        service_status = query_windows_service(FLUXO_SERVICE_NAME)
        if service_status != "absent":
            if service_status == "running":
                result = run_command(["sc.exe", "stop", FLUXO_SERVICE_NAME])
                if not result.ok:
                    raise RuntimeError(
                        result.stderr
                        or result.stdout
                        or "Falha ao parar o servico Fluxo de Caixa."
                    )
            if not wait_for_port(
                FLUXO_SERVER_PORT, should_listen=False, timeout=45.0
            ):
                raise RuntimeError("A porta 3000 continua ocupada.")
            return "Fluxo de Caixa parado"
        raise RuntimeError(
            "Servico FluxoCaixaService nao instalado. Reinstale o servico administrativo."
        )

    def stop_fluxo_server(self) -> str:
        cloudflare_was_active = self._pause_cloudflare_for_server_change()
        try:
            return self._stop_fluxo_server_service()
        except Exception:
            self._restore_cloudflare_after_server_change(
                cloudflare_was_active, suppress_errors=True
            )
            raise

    def restart_fluxo_server(self) -> str:
        cloudflare_was_active = self._pause_cloudflare_for_server_change()
        try:
            self._stop_fluxo_server_service()
            time.sleep(1.5)
            self.start_fluxo_server()
            self._restore_cloudflare_after_server_change(cloudflare_was_active)
            return "Fluxo de Caixa reiniciado"
        except Exception:
            self._restore_cloudflare_after_server_change(
                cloudflare_was_active, suppress_errors=True
            )
            raise

    def start_servers(self) -> str:
        self.start_server()
        self.start_fluxo_server()
        return "Dois servidores iniciados"

    def stop_servers(self) -> str:
        self._pause_cloudflare_for_server_change()
        errors: list[str] = []
        for label, action in (
            ("Folha Ponto", self._stop_server_service),
            ("Fluxo de Caixa", self._stop_fluxo_server_service),
        ):
            try:
                action()
            except Exception as exc:
                errors.append(f"{label}: {exc}")
        if errors:
            raise RuntimeError("\n".join(errors))
        return "Dois servidores parados"

    def restart_servers(self) -> str:
        cloudflare_was_active = self._pause_cloudflare_for_server_change()
        try:
            errors: list[str] = []
            for label, action in (
                ("Folha Ponto", self._stop_server_service),
                ("Fluxo de Caixa", self._stop_fluxo_server_service),
            ):
                try:
                    action()
                except Exception as exc:
                    errors.append(f"{label}: {exc}")
            if errors:
                raise RuntimeError("\n".join(errors))
            time.sleep(1.5)
            self.start_servers()
            self._restore_cloudflare_after_server_change(cloudflare_was_active)
            return "Dois servidores reiniciados"
        except Exception:
            self._restore_cloudflare_after_server_change(
                cloudflare_was_active, suppress_errors=True
            )
            raise

    def start_all(self) -> str:
        self.start_cloudflare()
        self.start_servers()
        if self.cloudflared_status() != "ativo":
            raise RuntimeError("O Cloudflare nao permaneceu ativo.")
        return "Dois servidores e Cloudflare iniciados"

    def _cloudflared_command(self) -> list[str]:
        exe = resolve_cloudflared_exe()
        config = resolve_cloudflared_config()
        if not exe:
            raise RuntimeError("cloudflared.exe nao encontrado.")
        if not config:
            raise RuntimeError(r"config\cloudflared\config.yml nao encontrado.")

        text = config.read_text(encoding="utf-8")
        tunnel_name = ""
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("tunnel:"):
                tunnel_name = stripped.split(":", 1)[1].strip()
                break
        if not tunnel_name or "COLE_AQUI" in tunnel_name:
            raise RuntimeError("Configure o tunnel em config\\cloudflared\\config.yml antes de iniciar.")

        return [
            str(exe),
            "tunnel",
            "--config",
            str(config),
            "run",
            tunnel_name,
        ]

    def start_cloudflare(self) -> str:
        pid = read_pid(cloudflared_pid_file())
        if is_pid_running(pid):
            return "Cloudflare ja esta ativo"

        service_status = query_cloudflared_service()
        if service_status == "running":
            return "Cloudflare ja esta ativo"
        if is_cloudflared_process_running():
            return "Cloudflare ja esta ativo"
        if service_status == "stopped":
            result = run_command(["sc.exe", "start", CLOUDFLARE_SERVICE_NAME])
            if result.ok:
                deadline = time.time() + 15.0
                while time.time() < deadline:
                    if query_cloudflared_service() == "running":
                        return "Cloudflare iniciado"
                    time.sleep(0.5)
            LOGGER.warning(
                "Nao foi possivel iniciar o servico cloudflared; "
                "tentando processo local."
            )

        command = self._cloudflared_command()
        ensure_runtime_dir()
        cloud_log_dir = BASE_DIR / "runtime" / "cloudflared"
        cloud_log_dir.mkdir(parents=True, exist_ok=True)
        stdout_log = cloud_log_dir / "tray-cloudflared.out.log"
        stderr_log = cloud_log_dir / "tray-cloudflared.err.log"
        with stdout_log.open("a", encoding="utf-8") as out_fh, stderr_log.open(
            "a", encoding="utf-8"
        ) as err_fh:
            process = subprocess.Popen(
                command,
                cwd=str(BASE_DIR),
                stdout=out_fh,
                stderr=err_fh,
                creationflags=CREATE_NO_WINDOW,
            )
        write_pid(cloudflared_pid_file(), process.pid)
        time.sleep(2)
        if not is_pid_running(process.pid):
            raise RuntimeError("cloudflared nao iniciou. Veja os logs em runtime\\cloudflared.")
        return "Cloudflare iniciado"

    def stop_cloudflare(self) -> str:
        pid_path = cloudflared_pid_file()
        pid = read_pid(pid_path)
        if is_pid_running(pid):
            stop_pid_tree(pid, "Cloudflare Tunnel")
            remove_pid(pid_path)
            return "Cloudflare parado"

        service_status = query_cloudflared_service()
        if service_status == "running":
            result = run_command(["sc.exe", "stop", CLOUDFLARE_SERVICE_NAME])
            if not result.ok:
                raise RuntimeError(
                    result.stderr or result.stdout or "Falha ao parar o servico cloudflared."
                )
            deadline = time.time() + 20.0
            while time.time() < deadline:
                if query_cloudflared_service() == "stopped":
                    return "Cloudflare parado"
                time.sleep(0.5)
            raise RuntimeError("O servico cloudflared nao parou dentro do prazo.")

        remove_pid(pid_path)
        return "Cloudflare ja estava parado"

    def restart_cloudflare(self) -> str:
        self.stop_cloudflare()
        time.sleep(1.5)
        return self.start_cloudflare()


def main() -> int:
    if "--configure-admin" in sys.argv:
        result = create_admin_startup_task()
        if not result.ok:
            LOGGER.error(
                "Falha ao criar tarefa administrativa: %s",
                (result.stderr or result.stdout).strip(),
            )
            return 1
        remove_pid(STARTUP_SHORTCUT)
        remove_pid(LEGACY_STARTUP_VBS)
        try:
            TrayApp().restart_cloudflare()
        except Exception:
            LOGGER.exception("Falha ao recarregar o Cloudflare na configuracao administrativa")
            return 1
        LOGGER.info("Configuracao administrativa concluida.")
        return 0

    existing_pid = read_pid(TRAY_PID_FILE)
    if existing_pid != os.getpid() and is_pid_running(existing_pid):
        LOGGER.info("Tray ja esta em execucao no PID %s", existing_pid)
        return 0

    try:
        ensure_icon_file()
    except Exception as exc:
        LOGGER.exception("Falha ao preparar icone")
        print(exc)
        return 1

    tray = TrayApp()
    tray.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
