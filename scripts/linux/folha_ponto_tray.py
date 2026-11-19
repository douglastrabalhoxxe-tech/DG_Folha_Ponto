"""Tray opcional do Folha Ponto para Linux com ambiente gráfico.

Requisitos: DISPLAY/WAYLAND_DISPLAY, pystray e Pillow.
Use `.venv/bin/pip install pystray Pillow` para habilitá-lo.
Sem ambiente gráfico, exibe mensagem clara e sai com código 0.

Notas de backends do pystray:
- Com AyatanaAppIndicator3 disponível (via gi), o menu completo funciona na
  bandeja/notificador do XFCE. Execute com o path do sistema no PYTHONPATH:
  `PYTHONPATH=/usr/lib/python3/dist-packages .venv/bin/python scripts/linux/folha_ponto_tray.py`
- No backend xorg clássico, menus não são suportados; apenas o item
  `default=True` do menu responde a cliques (botão esquerdo). Por isso
  "Abrir no navegador" está marcado como default.

Comportamento:
- O ícone inicia com a cor correta do estado atual do servidor.
- Um thread em segundo plano atualiza a cor a cada 3 segundos.
- Botão esquerdo abre o navegador (item default do menu).
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
SERVERD_PORT = 5000
APP_URL = f"http://127.0.0.1:{SERVERD_PORT}"
REFRESH_SECONDS = 3.0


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


def _make_image(rgb: tuple[int, int, int]):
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
    image_ok = _make_image(color_ok)
    image_down = _make_image(color_down)
    initial = image_ok if is_port_open() else image_down
    icon = pystray.Icon("folha-ponto", initial, "Folha Ponto")

    def status_label(item: object) -> str:
        return "Status: ativo" if is_port_open() else "Status: parado"

    def refresh_icon(_: object = None) -> None:
        icon.icon = image_ok if is_port_open() else image_down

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
        # Item default: único comando que o backend xorg consegue acionar
        # (botão esquerdo). No AppIndicator, abre o menu completo e o
        # botão esquerdo aciona este item.
        pystray.MenuItem("Abrir no navegador", open_panel, default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Iniciar", start),
        pystray.MenuItem("Parar", stop),
        pystray.MenuItem("Reiniciar", restart),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Sair", quit_tray),
    )

    def _refresh_loop() -> None:
        while True:
            time.sleep(REFRESH_SECONDS)
            try:
                refresh_icon()
            except Exception as exc:  # nunca derruba o thread de refresh
                print(f"[tray] falha ao atualizar ícone: {exc}", flush=True)

    threading.Thread(target=_refresh_loop, daemon=True, name="folha-ponto-tray-refresh").start()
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

    import pystray

    print(f"[tray] backend: {pystray.Icon.__module__}", flush=True)
    icon.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
