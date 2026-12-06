"""Testes focados para fechar gaps de app.py.

Cobertura alvo: controller + workers combinados (union_gaps.py).
"""

import os
import sys
import socket
import configparser
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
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
    import configparser
    import os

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
    import configparser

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
    import configparser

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
    import psutil
    from collections import namedtuple

    # Mock psutil to return synthetic Tailscale addresses
    # family=2 is AF_INET, family=23 is AF_INET6 on Windows
    Addr = namedtuple('Addr', ['family', 'address', 'netmask', 'broadcast'])

    mock_addrs = {
        "Tailscale": [
            Addr(23, "fd7a::1", None, None),
            Addr(23, "::1", None, None),
        ],
        "Ethernet": [
            Addr(2, "192.168.1.1", None, None),
        ],
    }
    monkeypatch.setattr(psutil, "net_if_addrs", lambda: mock_addrs)

    hosts = _discover_local_network_hosts()
    assert "fd7a::1" in hosts
    assert "::1" in hosts
    assert "192.168.1.1" in hosts


def test_request_is_direct_lan_true(tmp_path):
    _db(tmp_path)
    from app import _request_is_direct_lan
    from flask import Flask

    app = Flask(__name__)
    app.config["LOCAL_NETWORK_HOSTS"] = {"192.168.1.1", "10.0.0.1"}

    with app.test_request_context("/", headers={"Host": "192.168.1.1:5000"}, environ_base={"REMOTE_ADDR": "192.168.1.50"}):
        result = _request_is_direct_lan(app)
        assert result is True


def test_request_is_direct_lan_false_host_not_in_local(tmp_path):
    _db(tmp_path)
    from app import _request_is_direct_lan
    from flask import Flask

    app = Flask(__name__)
    app.config["LOCAL_NETWORK_HOSTS"] = {"192.168.1.1"}

    with app.test_request_context("/", headers={"Host": "example.com:5000"}, environ_base={"REMOTE_ADDR": "192.168.1.50"}):
        result = _request_is_direct_lan(app)
        assert result is False


def test_request_is_direct_lan_false_remote_public(tmp_path):
    _db(tmp_path)
    from app import _request_is_direct_lan
    from flask import Flask

    app = Flask(__name__)
    app.config["LOCAL_NETWORK_HOSTS"] = {"192.168.1.1"}

    with app.test_request_context("/", headers={"Host": "192.168.1.1:5000"}, environ_base={"REMOTE_ADDR": "8.8.8.8"}):
        result = _request_is_direct_lan(app)
        assert result is False
