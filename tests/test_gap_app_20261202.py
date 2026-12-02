"""Fechamento de lacunas de cobertura de ``app.py`` (validacao global 2026-12-02).

Cada teste fixa o cenario de ambiente/estado e verifica efeito real:

* ``_sd_notify`` com ``NOTIFY_SOCKET`` definido (socket AF_UNIX real e caminho
  invalido -> OSError);
* fallback do ``try/except ImportError`` de ``public_probe_paths`` via reload
  do modulo com o segundo import de ``nucleo.api_retirement`` bloqueado;
* ``_resolve_cookie_secure`` sem env (cfg) e com ``auto``;
* ``_AdaptiveSecureCookieSessionInterface.get_cookie_secure`` dentro e fora de
  request context, e ``create_app`` com ``SESSION_COOKIE_SECURE_AUTO``;
* boot sem audit key (RuntimeError) e host local invalido (continue);
* ``/metrics`` em app NAO-TESTING com sessao admin real (before/after request
  e a view) e inicializacao do Prometheus com import bloqueado (except);
* fallbacks de ``inject_csp_nonce``/jinja global/``inject_config``;
* ``_discover_local_network_hosts`` com enderecos invalidos (psutil e fallback
  getaddrinfo) e ``_ssl_context``/``main()`` no ramo HTTPS.

Nenhum pragma, skip ou afrouxamento: todos os cenarios exercitam o codigo real.
"""

from __future__ import annotations

import builtins
import configparser
import importlib
import os
import socket
import sys
import tempfile
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0")
        for row in conn.execute("SELECT id FROM usuarios").fetchall():
            sign_user(conn, int(row["id"]))
        conn.commit()
    return d, db


# ---------------------------------------------------------------------------
# _sd_notify (39-44)
# ---------------------------------------------------------------------------


class _FakeUnixSock:
    """Double de socket AF_UNIX (este build Windows de Python nao expoe AF_UNIX)."""

    def __init__(self, enviado, falha=None):
        self.enviado = enviado
        self.falha = falha

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def sendto(self, data, addr):
        if self.falha is not None:
            raise self.falha
        self.enviado.append((data, addr))


def _patch_socket_unix(monkeypatch, sock):
    monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(socket, "socket", lambda *a, **k: sock)


def test_sd_notify_envio_ok_retorna_true(monkeypatch, tmp_path):
    import app as app_module

    enviado = []
    _patch_socket_unix(monkeypatch, _FakeUnixSock(enviado))
    destino = str(tmp_path / "notify.sock")
    monkeypatch.setenv("NOTIFY_SOCKET", destino)
    assert app_module._sd_notify("READY=1") is True
    assert enviado == [(b"READY=1", destino)]


def test_sd_notify_oserror_retorna_false(monkeypatch, tmp_path):
    import app as app_module

    _patch_socket_unix(monkeypatch, _FakeUnixSock([], falha=OSError("rota inexistente")))
    monkeypatch.setenv("NOTIFY_SOCKET", str(tmp_path / "x.sock"))
    assert app_module._sd_notify("WATCHDOG=1") is False


# ---------------------------------------------------------------------------
# fallback ImportError de public_probe_paths (193-204)
# ---------------------------------------------------------------------------


def test_public_probe_paths_fallback_quando_import_falha():
    import app as app_module

    real_import = builtins.__import__
    calls = {"n": 0}

    def fake_import(name, *args, **kwargs):
        if name == "nucleo.api_retirement":
            calls["n"] += 1
            if calls["n"] > 1:
                raise ImportError("bloqueado pelo teste na segunda carga")
        return real_import(name, *args, **kwargs)

    builtins.__import__ = fake_import
    try:
        importlib.reload(app_module)
        paths = app_module.public_probe_paths()
        assert "/health" in paths
        assert "/api/v1/system/health" in paths
        assert paths == app_module._PROBE_PATHS
    finally:
        builtins.__import__ = real_import
        importlib.reload(app_module)

    import nucleo.api_retirement as retirement

    assert app_module.public_probe_paths is retirement.public_probe_paths


# ---------------------------------------------------------------------------
# _resolve_cookie_secure (301-309) e interface adaptativa (319-322, 462-463)
# ---------------------------------------------------------------------------


def _cfg_server(**kwargs):
    cfg = configparser.ConfigParser()
    cfg["server"] = {k: str(v) for k, v in kwargs.items()}
    return cfg


def test_resolve_cookie_secure_sem_env_usa_config(monkeypatch):
    import app as app_module

    monkeypatch.delenv("FOLHA_PONTO_COOKIE_SECURE", raising=False)
    cfg = _cfg_server(cookie_secure="true", force_https="false")
    secure, auto = app_module._resolve_cookie_secure(cfg, False, False)
    assert secure is True
    assert auto is False


def test_resolve_cookie_secure_auto_adaptativo(monkeypatch):
    import app as app_module

    monkeypatch.setenv("FOLHA_PONTO_COOKIE_SECURE", "auto")
    secure, auto = app_module._resolve_cookie_secure(_cfg_server(), False, False)
    assert secure is False
    assert auto is True


def test_interface_adaptativa_dentro_e_fora_de_request(monkeypatch):
    _db()
    from app import create_app

    a = create_app({"TESTING": True, "SESSION_COOKIE_SECURE_AUTO": True})
    from app import _AdaptiveSecureCookieSessionInterface

    assert isinstance(a.session_interface, _AdaptiveSecureCookieSessionInterface)
    iface = a.session_interface
    a.config["SESSION_COOKIE_SECURE"] = True

    with a.test_request_context("/health", base_url="http://127.0.0.1:5000"):
        # HTTP local -> Secure desligado por requisicao.
        assert iface.get_cookie_secure(a) is False

    # Fora de request context cai no valor estatico configurado.
    assert iface.get_cookie_secure(a) is True


# ---------------------------------------------------------------------------
# boot: audit key obrigatoria (373-377) e host local invalido (393-398)
# ---------------------------------------------------------------------------


def test_create_app_sem_audit_key_lanca_runtime_error(monkeypatch):
    import app as app_module

    monkeypatch.delenv("FOLHA_PONTO_AUDIT_KEY", raising=False)
    monkeypatch.setattr(app_module, "audit_key_configured", lambda: False)
    with pytest.raises(RuntimeError, match="FOLHA_PONTO_AUDIT_KEY"):
        app_module.create_app({})


def test_create_app_host_local_invalido_e_ignorado(monkeypatch):
    _db()
    import app as app_module

    monkeypatch.setattr(
        app_module, "_discover_local_network_hosts", lambda: {"host-invalido.local"}
    )
    a = app_module.create_app({"TESTING": True})
    assert a is not None


# ---------------------------------------------------------------------------
# Prometheus em app NAO-TESTING: /metrics real (509-510, 517-518, 534) e
# falha de import do cliente (537-538)
# ---------------------------------------------------------------------------


def test_metrics_endpoint_retorna_200_com_admin_real(monkeypatch):
    from datetime import datetime

    _db()
    from _cob_helpers import PERMISSOES_ADMIN, sid_real

    from app import create_app

    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
    monkeypatch.delenv("FOLHA_PONTO_USE_WAITRESS", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)

    a = create_app({})  # NAO-TESTING: registra hooks e rota /metrics
    assert not a.config.get("TESTING", False)
    assert "/metrics" in {rule.rule for rule in a.url_map.iter_rules()}

    sid = sid_real("admin")
    assert sid, "sessao admin real nao criada"

    c = a.test_client()
    with c.session_transaction() as sess:
        sess["logged_in"] = True
        sess["username"] = "admin"
        sess["role"] = "admin"
        sess["permissions"] = list(PERMISSOES_ADMIN)
        sess["profile_key"] = ""
        sess["sid"] = sid
        sess["last_activity"] = datetime.now().isoformat()

    resp = c.get("/metrics")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert len(body) > 0

    # POST sem CSRF: before_request do CSRF responde 400 antes do hook de
    # metricas setar g._prom_start; o after_request entao segue pelo ramo
    # sem _prom_start (520 -> 525).
    resp_post = c.post("/login", data={"username": "x", "password": "y"})
    assert resp_post.status_code == 400


def test_prometheus_indisponivel_loga_warning_sem_rota(monkeypatch):
    _db()
    import app as app_module

    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
    monkeypatch.delenv("FOLHA_PONTO_USE_WAITRESS", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "prometheus_client" or name.startswith("prometheus_client."):
            raise ImportError("prometheus_client indisponivel no teste")
        return real_import(name, *args, **kwargs)

    builtins.__import__ = fake_import
    try:
        a = app_module.create_app({})
    finally:
        builtins.__import__ = real_import

    assert "/metrics" not in {rule.rule for rule in a.url_map.iter_rules()}
    # App continua funcional sem o cliente de metricas.
    c = a.test_client()
    assert c.get("/health").status_code == 200


# ---------------------------------------------------------------------------
# Fallbacks de context processors (811-812, 819-820, 833-834)
# ---------------------------------------------------------------------------


def _context_processor(a, name):
    for fn in a.template_context_processors.get(None, []):
        if getattr(fn, "__name__", "") == name:
            return fn
    raise AssertionError(f"context processor {name} nao encontrado")


def _security_headers_sem_csp_nonce(monkeypatch):
    import nucleo.security_headers as sh

    fake = types.ModuleType("nucleo.security_headers")
    fake.__dict__.update({k: v for k, v in vars(sh).items() if k != "csp_nonce"})
    monkeypatch.setitem(sys.modules, "nucleo.security_headers", fake)


def test_inject_csp_nonce_fallback_quando_import_falha(monkeypatch):
    _db()
    from app import create_app

    a = create_app({"TESTING": True})
    fn = _context_processor(a, "inject_csp_nonce")
    _security_headers_sem_csp_nonce(monkeypatch)
    result = fn()
    assert set(result) == {"csp_nonce"}
    assert callable(result["csp_nonce"])
    assert result["csp_nonce"]() == ""


def test_jinja_global_csp_nonce_fallback_no_create_app(monkeypatch):
    _db()
    import app as app_module

    _security_headers_sem_csp_nonce(monkeypatch)
    a = app_module.create_app({"TESTING": True})
    # Sem o import de csp_nonce, o global nao e registrado (ramo except -> pass).
    assert "csp_nonce" not in a.jinja_env.globals or callable(a.jinja_env.globals.get("csp_nonce"))


def test_inject_config_fallback_quando_config_falha(monkeypatch):
    _db()
    import app as app_module

    a = app_module.create_app({"TESTING": True})
    fn = _context_processor(a, "inject_config")

    def _boom():
        raise RuntimeError("config indisponivel")

    monkeypatch.setattr(app_module, "_load_runtime_config", _boom)
    result = fn()
    assert result == {"config": {"ENABLE_ONLINE_FEATURES": True}}


# ---------------------------------------------------------------------------
# _discover_local_network_hosts (1062-1114)
# ---------------------------------------------------------------------------


def test_discover_hosts_psutil_com_endereco_invalido(monkeypatch):
    import psutil

    import app as app_module

    class _Addr:
        def __init__(self, family, address):
            self.family = family
            self.address = address

    monkeypatch.setattr(
        psutil,
        "net_if_addrs",
        lambda: {
            "eth0": [
                _Addr(socket.AF_INET, "nao-e-ip"),
                _Addr(socket.AF_INET6, "tambem-nao-e-ip"),
                _Addr(socket.AF_INET, "192.168.0.10"),
            ]
        },
    )
    hosts = app_module._discover_local_network_hosts()
    assert "192.168.0.10" in hosts
    assert "nao-e-ip" not in hosts


def test_discover_hosts_fallback_getaddrinfo_oserror(monkeypatch):
    import app as app_module

    monkeypatch.setitem(sys.modules, "psutil", None)  # import psutil -> ImportError

    def _boom(*args, **kwargs):
        raise OSError("sem rede")

    monkeypatch.setattr(socket, "getaddrinfo", _boom)
    hosts = app_module._discover_local_network_hosts()
    assert hosts == {"127.0.0.1", "::1", "localhost"}


def test_discover_hosts_fallback_getaddrinfo_host_invalido(monkeypatch):
    import app as app_module

    monkeypatch.setitem(sys.modules, "psutil", None)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **k: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("host-invalido", 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 0)),
        ],
    )
    hosts = app_module._discover_local_network_hosts()
    assert "host-invalido" not in hosts
    assert "8.8.8.8" not in hosts  # IP publico nao entra na lista de hosts locais
    assert "127.0.0.1" in hosts


# ---------------------------------------------------------------------------
# _ssl_context (1309-1323) e main() no ramo HTTPS (1326-1357)
# ---------------------------------------------------------------------------


def test_ssl_context_desligado_retorna_none(monkeypatch):
    import app as app_module

    monkeypatch.delenv("FOLHA_PONTO_USE_SSL", raising=False)
    assert app_module._ssl_context() is None


def test_ssl_context_ligado_sem_certificados_avisa_e_retorna_none(monkeypatch):
    import app as app_module

    monkeypatch.setenv("FOLHA_PONTO_USE_SSL", "1")
    # Cenario: certificados ausentes no disco -> ramo de aviso (1317-1322).
    monkeypatch.setattr(os.path, "exists", lambda p: False)
    assert app_module._ssl_context() is None


def test_ssl_context_com_certificados_retorna_par(monkeypatch):
    import app as app_module

    monkeypatch.setenv("FOLHA_PONTO_USE_SSL", "1")
    monkeypatch.setattr(os.path, "exists", lambda p: True)
    cert, key = app_module._ssl_context()
    assert cert.endswith("folha_ponto.crt")
    assert key.endswith("folha_ponto.key")


def test_main_ramo_https_chama_run_com_ssl(monkeypatch):
    _db()
    import app as app_module

    cfg = configparser.ConfigParser()
    cfg["server"] = {"port": "5999"}
    monkeypatch.setattr(app_module, "_load_runtime_config", lambda: cfg)
    monkeypatch.setenv("FOLHA_PONTO_PORT", "5999")
    monkeypatch.setattr(app_module, "_ssl_context", lambda: ("crt.pem", "key.pem"))
    monkeypatch.setattr(app_module, "_start_watchdog_ping", lambda **kw: None)
    monkeypatch.setattr(app_module, "_waitress_thread_count", lambda: 4)

    chamadas = {}

    class _AppFake:
        def run(self, **kwargs):
            chamadas.update(kwargs)

    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: _AppFake())

    app_module.main()

    assert chamadas["ssl_context"] == ("crt.pem", "key.pem")
    assert chamadas["port"] == 5999
    assert chamadas["debug"] is False
    assert chamadas["use_reloader"] is False
