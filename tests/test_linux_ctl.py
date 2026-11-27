"""Contratos do controle Linux (CLI + tray): graceful degradation e formato."""

import importlib.util
import sys
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parents[1]
CTL = BASE / "scripts" / "linux" / "folha_ponto_ctl.py"
TRAY = BASE / "scripts" / "linux" / "folha_ponto_tray.py"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def ctl():
    return _load("folha_ponto_ctl_test_fixture", CTL)


@pytest.fixture()
def tray():
    return _load("folha_ponto_tray_test_fixture", TRAY)


def test_module_expoe_comandos(ctl):
    for nome in ("cmd_status", "cmd_service", "cmd_open", "cmd_logs", "cmd_health", "cmd_cloudflared", "cmd_tray", "main"):
        assert callable(getattr(ctl, nome))


def test_status_imprime_servico_e_porta(ctl, monkeypatch, capsys):
    import subprocess

    def _run_systemctl(*args, **kwargs):
        return subprocess.CompletedProcess(args, 0, stdout="active\n", stderr="")

    monkeypatch.setattr(ctl, "run_systemctl", _run_systemctl)
    monkeypatch.setattr(ctl, "is_port_open", lambda *a, **k: False)
    assert ctl.cmd_status("all") == 0
    out = capsys.readouterr().out
    assert "active" in out
    assert "folha-ponto" in out


def test_health_indisponivel(ctl, monkeypatch, capsys):
    import urllib.request

    def _urlopen(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    assert ctl.cmd_health() == 0
    assert "indisponível" in capsys.readouterr().out


def test_health_ok(ctl, monkeypatch, capsys):
    import urllib.request

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: FakeResponse())
    assert ctl.cmd_health() == 0
    assert "liveness: HTTP 200" in capsys.readouterr().out


def test_tray_sem_display_encerra_zero(tray, monkeypatch, capsys):
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert tray.main() == 0
    assert "Ambiente gráfico" in capsys.readouterr().out


def test_ctl_help_mostra_ajuda(ctl, capsys):

    with pytest.raises(SystemExit) as excinfo:
        sys.argv = ["folha_ponto_ctl", "--help"]
        ctl.main()
    assert excinfo.value.code == 0
    assert "status" in capsys.readouterr().out
