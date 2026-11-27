"""Controle do Folha Ponto no Linux via systemd.

Uso:
  .venv/bin/python scripts/linux/folha_ponto_ctl.py status
  .venv/bin/python scripts/linux/folha_ponto_ctl.py start|stop|restart
  .venv/bin/python scripts/linux/folha_ponto_ctl.py open
  .venv/bin/python scripts/linux/folha_ponto_ctl.py logs [LINHAS]
  .venv/bin/python scripts/linux/folha_ponto_ctl.py health
  .venv/bin/python scripts/linux/folha_ponto_ctl.py cloudflared status|start|stop|restart
  .venv/bin/python scripts/linux/folha_ponto_ctl.py tray

Escopo systemd:
  O script detecta automaticamente se a unit `folha-ponto.service` vive no
  gerenciador de usuario (`systemctl --user`) ou no sistema (`systemctl`).
  Para forcar, use `--scope user` ou `--scope system` (antes do subcomando).

Instalacao da unit (padrao = usuario, sem sudo):
  bash scripts/linux/install_service.sh
  # servidor dedicado (multi-usuario, boot sem login): --system
  sudo bash scripts/linux/install_service.sh --system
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
USER_UNIT_DIR = Path.home() / ".config" / "systemd" / "user"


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
    """Decide se a unit `name` pertence ao gerenciador de usuario ou de sistema.

    O app normalmente roda como unit de usuario (`systemctl --user`); o
    `cloudflared` costuma ser unit de sistema. A deteccao evita o erro classico
    de `sudo systemctl start` em uma unit que so existe no usuario.
    """
    if preferred in {"user", "system"}:
        return preferred
    user_state = _load_state("user", name)
    if user_state and user_state != "not-found":
        return "user"
    system_state = _load_state("system", name)
    if system_state and system_state != "not-found":
        return "system"
    # Nenhum dos dois carregou a unit: usa a presenca do arquivo como pista.
    if (USER_UNIT_DIR / f"{name}.service").exists():
        return "user"
    return "system"


def service_state(name: str, scope: str = "auto") -> str:
    resolved = detect_scope(name, scope)
    load_state = _load_state(resolved, name)
    if not load_state or load_state == "not-found":
        return "absent"
    if load_state == "masked":
        return "masked"
    result = run_systemctl("is-active", name, scope=resolved)
    state = result.stdout.strip()
    if result.returncode == 0 and state == "active":
        return "active"
    if state in {
        "inactive",
        "failed",
        "deactivating",
        "activating",
        "reloading",
        "maintenance",
    }:
        return state
    return state or "unknown"


def is_port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    import socket

    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def cmd_status(scope: str) -> int:
    resolved = detect_scope(SERVICE_NAME, scope)
    state = service_state(SERVICE_NAME, resolved)
    port_open = is_port_open("127.0.0.1", SERVERD_PORT)
    contended = "ocupada" if port_open else "livre"
    print(f"Serviço {SERVICE_NAME}: {state} (escopo: {resolved})")
    print(f"Porta {SERVERD_PORT}: {contended}")
    return 0


def cmd_service(action: str, scope: str) -> int:
    if action not in {"start", "stop", "restart"}:
        raise ValueError(f"ação inválida: {action}")
    resolved = detect_scope(SERVICE_NAME, scope)
    if service_state(SERVICE_NAME, resolved) == "absent":
        print(
            f"{SERVICE_NAME}.service não encontrada no escopo '{resolved}'.\n"
            "Instale antes: bash scripts/linux/install_service.sh"
            + (" --system (com sudo)" if resolved == "system" else "")
        )
        return 1
    result = run_systemctl(action, SERVICE_NAME, scope=resolved)
    if result.returncode != 0:
        print(result.stderr.strip() or result.stdout.strip() or f"Falha em {action}.")
        return result.returncode
    print(f"Serviço {SERVICE_NAME}: {action} concluído (escopo: {resolved}).")
    return 0


def cmd_open() -> int:
    opener = shutil.which("xdg-open") or shutil.which("gio")
    if not opener:
        print(f"URL: {APP_URL} (sem navegador gráfico nesta máquina)")
        return 0
    subprocess.run([opener, APP_URL], check=False)
    return 0


def cmd_logs(lines: int, scope: str) -> int:
    journalctl = shutil.which("journalctl")
    if not journalctl:
        print("journalctl não encontrado.")
        return 1
    resolved = detect_scope(SERVICE_NAME, scope)
    cmd = [journalctl]
    if resolved == "user":
        cmd.append("--user")
    cmd.extend(["-u", SERVICE_NAME, "-n", str(lines), "--no-pager"])
    subprocess.run(cmd, check=False)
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


def cmd_cloudflared(action: str, scope: str) -> int:
    resolved = detect_scope(CLOUDFLARED_SERVICE, scope)
    state = service_state(CLOUDFLARED_SERVICE, resolved)
    if action == "status":
        print(f"cloudflared: {state} (escopo: {resolved})")
        return 0
    if state == "absent":
        print("cloudflared.service não está instalado; nada a controlar.")
        return 1
    result = run_systemctl(action, CLOUDFLARED_SERVICE, scope=resolved)
    if result.returncode != 0:
        print(result.stderr.strip() or result.stdout.strip())
        return result.returncode
    print(f"cloudflared: {action} concluído (escopo: {resolved}).")
    return 0


def cmd_tray() -> int:
    tray = BASE_DIR / "scripts" / "linux" / "folha_ponto_tray.py"
    if not tray.exists():
        print("Tray não instalado neste repositório.")
        return 1
    return subprocess.run([sys.executable, str(tray)], check=False).returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="folha_ponto_ctl",
        description="Controle do Folha Ponto (systemd)",
    )
    parser.add_argument(
        "--scope",
        choices=["auto", "user", "system"],
        default="auto",
        help="escopo do systemd (padrao: detectar automaticamente)",
    )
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
    scope = args.scope

    if args.command == "status":
        return cmd_status(scope)
    if args.command in {"start", "stop", "restart"}:
        return cmd_service(args.command, scope)
    if args.command == "open":
        return cmd_open()
    if args.command == "logs":
        return cmd_logs(args.lines, scope)
    if args.command == "health":
        return cmd_health()
    if args.command == "cloudflared":
        return cmd_cloudflared(args.action, scope)
    if args.command == "tray":
        return cmd_tray()
    parser.error("comando desconhecido")
    return 2


if __name__ == "__main__":
    sys.exit(main())
