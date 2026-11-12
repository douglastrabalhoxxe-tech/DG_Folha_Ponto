"""Controle do Folha Ponto no Linux via systemd.

Uso:
  .venv/bin/python scripts/linux/folha_ponto_ctl.py status
  .venv/bin/python scripts/linux/folha_ponto_ctl.py start|stop|restart
  .venv/bin/python scripts/linux/folha_ponto_ctl.py open
  .venv/bin/python scripts/linux/folha_ponto_ctl.py logs [LINHAS]
  .venv/bin/python scripts/linux/folha_ponto_ctl.py health
  .venv/bin/python scripts/linux/folha_ponto_ctl.py cloudflared status|start|stop|restart
  .venv/bin/python scripts/linux/folha_ponto_ctl.py tray

A unit systemd deve ser instalada antes (ver scripts/linux/install_service.sh):
  sudo bash scripts/linux/install_service.sh
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
SERVICE_NAME = "folha-ponto"
CLOUDFLARED_SERVICE = "cloudflared"
SERVERD_PORT = 5000
APP_URL = f"http://127.0.0.1:{SERVERD_PORT}"


def run_systemctl(*args: str) -> subprocess.CompletedProcess[str]:
    systemctl = shutil.which("systemctl")
    if not systemctl:
        raise RuntimeError("systemd não encontrado nesta máquina.")
    return subprocess.run(
        [systemctl, *args],
        capture_output=True,
        text=True,
        check=False,
    )


def service_state(name: str) -> str:
    result = run_systemctl("is-active", name)
    state = result.stdout.strip()
    if result.returncode == 0 and state == "active":
        return "active"
    if state in {"inactive", "failed", "deactivating"}:
        return state
    if result.returncode == 4:
        return "absent"  # unit not found
    return state or "unknown"


def is_port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    import socket

    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def cmd_status() -> int:
    state = service_state(SERVICE_NAME)
    port_open = is_port_open("127.0.0.1", SERVERD_PORT)
    contended = "ocupada" if port_open else "livre"
    print(f"Serviço {SERVICE_NAME}: {state}")
    print(f"Porta {SERVERD_PORT}: {contended}")
    return 0


def cmd_service(action: str) -> int:
    if action in {"start", "stop", "restart"}:
        result = run_systemctl(action, SERVICE_NAME)
    else:
        raise ValueError(f"ação inválida: {action}")
    if result.returncode != 0:
        print(result.stderr.strip() or result.stdout.strip() or f"Falha em {action}.")
        return result.returncode
    print(f"Serviço {SERVICE_NAME}: {action} concluído.")
    return 0


def cmd_open() -> int:
    opener = shutil.which("xdg-open") or shutil.which("gio")
    if not opener:
        print(f"URL: {APP_URL} (sem navegador gráfico nesta máquina)")
        return 0
    subprocess.run([opener, APP_URL], check=False)
    return 0


def cmd_logs(lines: int) -> int:
    journalctl = shutil.which("journalctl")
    if not journalctl:
        print("journalctl não encontrado.")
        return 1
    subprocess.run(
        [journalctl, "-u", SERVICE_NAME, "-n", str(lines), "--no-pager"],
        check=False,
    )
    return 0


def cmd_health() -> int:
    checks = {"/health": "liveness", "/ready": "readiness"}
    for path, label in checks.items():
        try:
            with urllib.request.urlopen(f"{APP_URL}{path}", timeout=3) as resp:
                print(f"{label}: HTTP {resp.status}")
        except Exception as exc:
            print(f"{label}: indisponível ({exc.__class__.__name__})")
    return 0


def cmd_cloudflared(action: str) -> int:
    state = service_state(CLOUDFLARED_SERVICE)
    if action == "status":
        print(f"cloudflared: {state}")
        return 0
    if state == "absent":
        print("cloudflared.service não está instalado; nada a controlar.")
        return 1
    result = run_systemctl(action, CLOUDFLARED_SERVICE)
    if result.returncode != 0:
        print(result.stderr.strip() or result.stdout.strip())
        return result.returncode
    print(f"cloudflared: {action} concluído.")
    return 0


def cmd_tray() -> int:
    tray = BASE_DIR / "scripts" / "linux" / "folha_ponto_tray.py"
    if not tray.exists():
        print("Tray não instalado neste repositório.")
        return 1
    return subprocess.run([sys.executable, str(tray)], check=False).returncode


def main() -> int:
    parser = argparse.ArgumentParser(prog="folha_ponto_ctl", description="Controle do Folha Ponto (systemd)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="mostra estado do serviço e da porta")
    sub.add_parser("start", help="inicia o serviço")
    sub.add_parser("stop", help="para o serviço")
    sub.add_parser("restart", help="reinicia o serviço")
    sub.add_parser("open", help="abre o painel no navegador")

    logs_parser = sub.add_parser("logs", help="mostra logs recentes (journalctl)")
    logs_parser.add_argument("lines", type=int, nargs="?", default=20)

    sub.add_parser("health", help="consulta /health e /ready")

    cloud = sub.add_parser("cloudflared", help="status/start/stop/restart do cloudflared")
    cloud.add_argument("action", choices=["status", "start", "stop", "restart"])

    sub.add_parser("tray", help="abre o tray (requer ambiente gráfico + pystray)")

    args = parser.parse_args()

    if args.command == "status":
        return cmd_status()
    if args.command in {"start", "stop", "restart"}:
        return cmd_service(args.command)
    if args.command == "open":
        return cmd_open()
    if args.command == "logs":
        return cmd_logs(args.lines)
    if args.command == "health":
        return cmd_health()
    if args.command == "cloudflared":
        return cmd_cloudflared(args.action)
    if args.command == "tray":
        return cmd_tray()
    parser.error("comando desconhecido")
    return 2


if __name__ == "__main__":
    sys.exit(main())
