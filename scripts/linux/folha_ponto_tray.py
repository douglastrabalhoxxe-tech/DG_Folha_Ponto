"""Tray opcional do Folha Ponto para Linux com ambiente gráfico.

Requisitos: DISPLAY/WAYLAND_DISPLAY, pystray e Pillow
(`.venv/bin/pip install pystray Pillow`).

No Linux o pystray escolhe o backend na importação. Este script prefere o
backend AppIndicator (StatusNotifierItem), que tem menu completo, quando o
PyGObject do sistema e um host StatusNotifier estão disponíveis; o PyGObject
é lido de `/usr/lib/python3/dist-packages` sem alterar o venv. Sem isso, cai
para o backend XEmbed (Xorg), que exibe o ícone mas **não** suporta menu —
nesse caso o clique esquerdo abre o navegador e o script avisa como habilitar
o menu. Sem ambiente gráfico, exibe mensagem clara e sai com código 0.

O escopo do systemd (usuário vs sistema) é detectado automaticamente, do mesmo
modo que em `folha_ponto_ctl.py`; falhas de `start`/`stop`/`restart` são
mostradas ao usuário em vez de descartadas.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
SERVICE_NAME = "folha-ponto"
SERVERD_PORT = 5000
APP_URL = f"http://127.0.0.1:{SERVERD_PORT}"
USER_UNIT_DIR = Path.home() / ".config" / "systemd" / "user"
SYSTEM_DIST_PACKAGES = Path("/usr/lib/python3/dist-packages")
REFRESH_SECONDS = 10.0


def has_display() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _systemctl_path() -> str:
    systemctl = shutil.which("systemctl")
    if not systemctl:
        raise RuntimeError("systemd não encontrado nesta máquina.")
    return systemctl


def _scope_args(scope: str) -> list[str]:
    return ["--user"] if scope == "user" else []


def run_systemctl(
    *args: str, scope: str = "system"
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_systemctl_path(), *_scope_args(scope), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _load_state(scope: str, name: str) -> str:
    result = run_systemctl("show", "-p", "LoadState", "--value", name, scope=scope)
    return result.stdout.strip()


def detect_scope(name: str, preferred: str = "auto") -> str:
    if preferred in {"user", "system"}:
        return preferred
    user_state = _load_state("user", name)
    if user_state and user_state != "not-found":
        return "user"
    system_state = _load_state("system", name)
    if system_state and system_state != "not-found":
        return "system"
    if (USER_UNIT_DIR / f"{name}.service").exists():
        return "user"
    return "system"


def is_port_open(timeout: float = 0.8) -> bool:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", SERVERD_PORT), timeout=timeout):
            return True
    except OSError:
        return False


def open_browser() -> None:
    opener = "xdg-open"
    try:
        subprocess.Popen([opener, APP_URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        print(f"Abra manualmente: {APP_URL}")


def make_image(rgb: tuple[int, int, int]):
    from PIL import Image

    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    for y in range(64):
        for x in range(64):
            if (x - 32) ** 2 + (y - 32) ** 2 < 26**2:
                image.putpixel((x, y), (*rgb, 255))
    return image


def service_action(action: str) -> tuple[bool, str]:
    """Executa start/stop/restart no escopo correto e devolve (ok, mensagem)."""
    scope = detect_scope(SERVICE_NAME)
    result = run_systemctl(action, SERVICE_NAME, scope=scope)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        return False, detail or f"Falha ao executar '{action}' (escopo: {scope})."
    return True, f"{action} concluído (escopo: {scope})."


def _ensure_gi_importable() -> bool:
    """Torna o PyGObject do sistema importável a partir do venv, sem editá-lo."""
    try:
        import gi  # noqa: F401
        return True
    except ImportError:
        pass
    if SYSTEM_DIST_PACKAGES.is_dir() and str(SYSTEM_DIST_PACKAGES) not in sys.path:
        sys.path.append(str(SYSTEM_DIST_PACKAGES))
    try:
        import gi  # noqa: F401
        return True
    except ImportError:
        return False


def _sni_host_available() -> bool:
    """Informa se a sessão tem um host StatusNotifier (necessário ao AppIndicator)."""
    try:
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        reply = bus.call_sync(
            "org.kde.StatusNotifierWatcher",
            "/StatusNotifierWatcher",
            "org.freedesktop.DBus.Properties",
            "Get",
            GLib.Variant(
                "(ss)",
                ("org.kde.StatusNotifierWatcher", "IsStatusNotifierHostRegistered"),
            ),
            GLib.VariantType("(v)"),
            Gio.DBusCallFlags.NONE,
            1000,
            None,
        )
        return bool(reply.unpack()[0])
    except Exception:  # noqa: BLE001 - ausência de host/DBus não é erro fatal
        return False


def _appindicator_available() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    if not _ensure_gi_importable():
        return False
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk  # noqa: F401
    except Exception:  # noqa: BLE001 - sem Gtk não há AppIndicator
        return False
    for name in ("AyatanaAppIndicator3", "AppIndicator3"):
        try:
            gi.require_version(name, "0.1")
            return _sni_host_available()
        except ValueError:
            continue
    return False


def select_backend() -> str:
    """Escolhe o backend do pystray antes da importação (a escolha é fixa)."""
    forced = os.environ.get("PYSTRAY_BACKEND")
    if forced:
        return forced
    if _appindicator_available():
        return "appindicator"
    return "xorg"


def _import_pystray(backend: str):
    os.environ["PYSTRAY_BACKEND"] = backend
    try:
        import pystray
        return pystray
    except ImportError:
        if backend == "appindicator":
            for name in [m for m in sys.modules if m == "pystray" or m.startswith("pystray.")]:
                del sys.modules[name]
            os.environ["PYSTRAY_BACKEND"] = "xorg"
            import pystray
            return pystray
        raise


def _notify(icon, message: str) -> None:
    try:
        icon.notify(message, "Folha Ponto")
        return
    except Exception:  # noqa: BLE001 - backend sem notify não deve quebrar
        pass
    notifier = shutil.which("notify-send")
    if notifier:
        subprocess.Popen(
            [notifier, "Folha Ponto", message],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        print(message)


def build_icon():
    backend = select_backend()
    pystray = _import_pystray(backend)

    color_ok = (34, 197, 94)
    color_down = (239, 68, 68)
    up = {"value": False}
    stop_event = threading.Event()
    icon = pystray.Icon("folha-ponto", make_image(color_down), "Folha Ponto")

    def status_label(_: object) -> str:
        return "Status: ativo" if up["value"] else "Status: parado"

    def _handle(action: str):
        def handler(_: object = None) -> None:
            ok, message = service_action(action)
            if not ok:
                _notify(icon, message)
            refresh(force=True)

        return handler

    def quit_tray(_: object = None) -> None:
        stop_event.set()
        icon.stop()

    def build_menu():
        return pystray.Menu(
            pystray.MenuItem(status_label, None, enabled=False),
            pystray.MenuItem("Abrir no navegador", lambda _=None: open_browser(), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Iniciar", _handle("start")),
            pystray.MenuItem("Parar", _handle("stop")),
            pystray.MenuItem("Reiniciar", _handle("restart")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Sair", quit_tray),
        )

    def refresh(force: bool = False) -> None:
        online = is_port_open()
        if not force and online == up["value"]:
            return
        up["value"] = online
        icon.icon = make_image(color_ok if online else color_down)
        icon.title = f"Folha Ponto — {'ativo' if online else 'parado'}"
        icon.menu = build_menu()

    def monitor() -> None:
        while not stop_event.wait(REFRESH_SECONDS):
            try:
                refresh()
            except Exception:  # noqa: BLE001 - tray encerrado durante a atualização
                return

    def setup(_: object = None) -> None:
        # `icon.run(setup=...)` substitui o setup padrão do pystray, que é
        # justamente quem torna o ícone visível (sem isso o AppIndicator fica
        # em Status=Passive e o host não desenha nada).
        icon.visible = True
        refresh(force=True)
        threading.Thread(target=monitor, name="folha-ponto-tray-monitor", daemon=True).start()

    icon.menu = build_menu()
    if not pystray.Icon.HAS_MENU:
        print(
            "Backend do tray sem suporte a menu (XEmbed). "
            "O clique esquerdo abre o navegador; use folha_ponto_ctl.py para "
            "start/stop/restart ou instale o AppIndicator (python3-gi + "
            "gir1.2-ayatanaappindicator3-0.1) para ter o menu completo."
        )
    return icon, setup


def main() -> int:
    if not has_display():
        print("Ambiente gráfico não detectado (DISPLAY/WAYLAND_DISPLAY).")
        print("Use: scripts/linux/folha_ponto_ctl.py status|start|stop|restart|logs|health")
        return 0
    try:
        icon, setup = build_icon()
    except ImportError as exc:
        print(f"Dependências do tray ausentes ({exc}).")
        print("Instale: .venv/bin/pip install pystray Pillow")
        return 1
    icon.run(setup=setup)
    return 0


if __name__ == "__main__":
    sys.exit(main())
