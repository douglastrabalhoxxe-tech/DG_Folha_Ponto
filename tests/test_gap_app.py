"""Testes focados para fechar gaps de app.py.

Cobertura alvo: controller + workers combinados (union_gaps.py).
"""

import configparser
import os
import socket
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "A" * 32)
os.environ.setdefault("FOLHA_PONTO_HMAC_KEY", "B" * 32)


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _app():
    from app import create_app
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


# ============================================================================
# app.py  L[310,390,696,1220,1223,1224,1229] B[(308,310),(389,390),(691,696),(1153,1127)]
# ============================================================================

def test_resolve_cookie_secure_auto(tmp_path, monkeypatch):
    _db(tmp_path)

    from app import _resolve_cookie_secure

    # Env var takes precedence over config - set it to 'auto' to test auto mode
    monkeypatch.setenv("FOLHA_PONTO_COOKIE_SECURE", "auto")

    cfg = configparser.ConfigParser()
    cfg.read_string("""
[server]
cookie_secure = true
""")
    secure, auto = _resolve_cookie_secure(cfg, production=False, force_https=False)
    assert secure is False  # auto mode means secure depends on request
    assert auto is True


def test_resolve_cookie_secure_true(tmp_path, monkeypatch):
    _db(tmp_path)
    from app import _resolve_cookie_secure

    monkeypatch.delenv("FOLHA_PONTO_COOKIE_SECURE", raising=False)

    cfg = configparser.ConfigParser()
    cfg.read_string("""
[server]
cookie_secure = true
""")
    secure, auto = _resolve_cookie_secure(cfg, production=False, force_https=False)
    assert secure is True
    assert auto is False


def test_resolve_cookie_secure_env_true(tmp_path, monkeypatch):
    _db(tmp_path)
    from app import _resolve_cookie_secure

    monkeypatch.setenv("FOLHA_PONTO_COOKIE_SECURE", "true")

    cfg = configparser.ConfigParser()
    cfg.read_string("""
[server]
cookie_secure = false
""")
    secure, auto = _resolve_cookie_secure(cfg, production=False, force_https=False)
    assert secure is True
    assert auto is False


def test_discover_local_network_hosts_ipv6_tailscale(tmp_path, monkeypatch):
    _db(tmp_path)
    from app import _discover_local_network_hosts

    # Use socket.getaddrinfo fallback instead of psutil
    with patch("psutil.net_if_addrs", side_effect=ImportError("mocked")), patch("socket.getaddrinfo", return_value=[
        (socket.AF_INET6, 0, 0, "", ("fd7a::1", 0, 0, 0)),
        (socket.AF_INET6, 0, 0, "", ("::1", 0, 0, 0)),
        (socket.AF_INET, 0, 0, "", ("192.168.1.1", 0)),
    ]):
        hosts = _discover_local_network_hosts()
        assert "fd7a::1" in hosts
        assert "::1" in hosts
        assert "192.168.1.1" in hosts


def test_discover_local_network_hosts_ipv6_da_placa(monkeypatch):
    """IPv6 lido das placas, sem depender de a maquina de teste ter IPv6."""
    from types import SimpleNamespace

    from app import _discover_local_network_hosts

    enderecos = [
        SimpleNamespace(family=socket.AF_INET6, address=valor)
        for valor in ("fe80::1%eth0", "fd7a::1", "2001:4860:4860::8888", "invalido")
    ]
    monkeypatch.setattr("psutil.net_if_addrs", lambda: {"eth0": enderecos})
    hosts = _discover_local_network_hosts()
    assert {"fe80::1", "fd7a::1"} <= hosts
    assert "2001:4860:4860::8888" not in hosts
    assert "invalido" not in hosts


def test_request_is_direct_lan_true(tmp_path):
    _db(tmp_path)
    from flask import Flask

    from app import _request_is_direct_lan

    app = Flask(__name__)
    app.config["LOCAL_NETWORK_HOSTS"] = {"192.168.1.1", "10.0.0.1"}

    with app.test_request_context("/", headers={"Host": "192.168.1.1:5000"}, environ_base={"REMOTE_ADDR": "192.168.1.50"}):
        result = _request_is_direct_lan(app)
        assert result is True


def test_request_is_direct_lan_false_host_not_in_local(tmp_path):
    _db(tmp_path)
    from flask import Flask

    from app import _request_is_direct_lan

    app = Flask(__name__)
    app.config["LOCAL_NETWORK_HOSTS"] = {"192.168.1.1"}

    with app.test_request_context("/", headers={"Host": "example.com:5000"}, environ_base={"REMOTE_ADDR": "192.168.1.50"}):
        result = _request_is_direct_lan(app)
        assert result is False


def test_request_is_direct_lan_false_remote_public(tmp_path):
    _db(tmp_path)
    from flask import Flask

    from app import _request_is_direct_lan

    app = Flask(__name__)
    app.config["LOCAL_NETWORK_HOSTS"] = {"192.168.1.1"}

    with app.test_request_context("/", headers={"Host": "192.168.1.1:5000"}, environ_base={"REMOTE_ADDR": "8.8.8.8"}):
        result = _request_is_direct_lan(app)
        assert result is False
