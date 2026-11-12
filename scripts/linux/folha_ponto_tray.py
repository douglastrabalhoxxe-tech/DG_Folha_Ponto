"""Tray opcional do Folha Ponto para Linux com ambiente gráfico.

Requisitos: DISPLAY/WAYLAND_DISPLAY, pystray e Pillow.
Use `.venv/bin/pip install pystray Pillow` para habilitá-lo.
Sem ambiente gráfico, exibe mensagem clara e sai com código 0.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
SERVERD_PORT = 5000
APP_URL = f"http://127.0.0.1:{SERVERD_PORT}"


def has_display() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def systemctl(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["systemctl", *args], capture_output=True, text=True, check=False)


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


def build_icon():
    import pystray

    color_ok = (34, 197, 94)
    color_down = (239, 68, 68)
    icon = pystray.Icon("folha-ponto", make_image(color_down), "Folha Ponto")

    def status_label(item: object) -> str:
        return "Status: ativo" if is_port_open() else "Status: parado"

    def refresh_icon(_: object = None) -> None:
        icon.icon = make_image(color_ok if is_port_open() else color_down)

    def open_panel(_: object = None) -> None:
        open_browser()

    def start(_: object = None) -> None:
        systemctl("start", "folha-ponto.service")
        refresh_icon()

    def stop(_: object = None) -> None:
        systemctl("stop", "folha-ponto.service")
        refresh_icon()

    def restart(_: object = None) -> None:
        systemctl("restart", "folha-ponto.service")
        refresh_icon()

    def quit_tray(_: object = None) -> None:
        icon.stop()

    icon.menu = pystray.Menu(
        pystray.MenuItem(status_label, None, enabled=False),
        pystray.MenuItem("Abrir no navegador", open_panel),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Iniciar", start),
        pystray.MenuItem("Parar", stop),
        pystray.MenuItem("Reiniciar", restart),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Sair", quit_tray),
    )
    return icon, refresh_icon


def main() -> int:
    if not has_display():
        print("Ambiente gráfico não detectado (DISPLAY/WAYLAND_DISPLAY).")
        print("Use: scripts/linux/folha_ponto_ctl.py status|start|stop|restart|logs|health")
        return 0
    try:
        icon, _refresh = build_icon()
    except ImportError as exc:
        print(f"Dependências do tray ausentes ({exc}).")
        print("Instale: .venv/bin/pip install pystray Pillow")
        return 1
    icon.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
