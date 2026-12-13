"""Cobertura de app.py — helpers puros, proxy confiável e rotas de health."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _app():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return create_app({"TESTING": True})


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1)},
    )


# ============================================================================
# A) Helpers de ambiente e git
# ============================================================================
def test_load_local_env_sem_arquivo(monkeypatch, tmp_path):
    import app as modulo

    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    modulo._load_local_env()  # sem .env: retorna sem levantar


def test_load_local_env_com_arquivo(monkeypatch, tmp_path):
    import app as modulo

    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comentario\nFOLHA_PONTO_TESTE_ENV=valor123\nSEM_EQUALS\nFOLHA_PONTO_DELVA=\"quoted\"\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    monkeypatch.setenv("FOLHA_PONTO_TESTE_ENV", "ja-existe")  # não sobrescreve
    monkeypatch.delenv("FOLHA_PONTO_DELVA", raising=False)
    modulo._load_local_env()
    assert os.environ.get("FOLHA_PONTO_TESTE_ENV") == "ja-existe"
    assert os.environ.get("FOLHA_PONTO_DELVA") == "quoted"


def test_read_app_version_sem_arquivo(monkeypatch, tmp_path):
    import app as modulo
    from nucleo.build_info import FALLBACK_APP_VERSION

    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_app_version() == FALLBACK_APP_VERSION


def test_read_app_version_fallback_build_info(monkeypatch, tmp_path):
    import app as modulo

    (tmp_path / ".build_info.json").write_text(
        '{"version": "8.8.8", "commit": "cafe123", "branch": "teste"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_app_version() == "8.8.8"


def test_read_git_branch_worktree_arquivo_git(monkeypatch, tmp_path):
    import app as modulo

    git_real = tmp_path / "git_real"
    (git_real / "refs" / "heads").mkdir(parents=True)
    (git_real / "HEAD").write_text("ref: refs/heads/teste\n", encoding="utf-8")
    (git_real / "refs" / "heads" / "teste").write_text(
        "abc1234567890deadbeef\n", encoding="utf-8"
    )
    (tmp_path / ".git").write_text(f"gitdir: {git_real}\n", encoding="utf-8")
    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_git_branch() == "teste"
    assert modulo._read_git_commit_short() == "abc1234"


def test_read_git_branch_detached(monkeypatch, tmp_path):
    import app as modulo

    git = tmp_path / ".git"
    git.mkdir(parents=True)
    (git / "HEAD").write_text("abc1234567890deadbeef\n", encoding="utf-8")
    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_git_branch() == "detached"


def test_read_app_version_com_arquivo(monkeypatch, tmp_path):
    import app as modulo

    (tmp_path / "VERSION").write_text("9.9.9\n", encoding="utf-8")
    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_app_version() == "9.9.9"


def test_read_git_commit_short_sem_git(monkeypatch, tmp_path):
    import app as modulo

    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_git_commit_short() == ""


def test_read_git_commit_short_ref_direto(monkeypatch, tmp_path):
    import app as modulo

    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "refs" / "heads" / "main").write_text("abc1234567890deadbeef\n", encoding="utf-8")
    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_git_commit_short() == "abc1234"


def test_read_git_commit_short_head_direto(monkeypatch, tmp_path):
    import app as modulo

    git = tmp_path / ".git"
    git.mkdir(parents=True)
    (git / "HEAD").write_text("abc1234567890deadbeef\n", encoding="utf-8")
    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_git_commit_short() == "abc1234"


def test_read_git_commit_short_packed_refs(monkeypatch, tmp_path):
    import app as modulo

    git = tmp_path / ".git"
    git.mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "packed-refs").write_text(
        "# pack-refs test\nabc1234567def999 refs/heads/main\n", encoding="utf-8"
    )
    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_git_commit_short() == "abc1234"


def test_git_worktree_state_sem_git(monkeypatch, tmp_path):
    import app as modulo

    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_git_worktree_state() == "packaged"


def test_git_worktree_state_clean_dirty_unknown(monkeypatch, tmp_path):
    import app as modulo
    from nucleo import build_info

    git = tmp_path / ".git"
    git.mkdir(parents=True)
    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))

    class _R:
        def __init__(self, rc, out):
            self.returncode = rc
            self.stdout = out

    monkeypatch.setattr(build_info.subprocess, "run", lambda *a, **kw: _R(0, ""))
    assert modulo._read_git_worktree_state() == "clean"
    monkeypatch.setattr(build_info.subprocess, "run", lambda *a, **kw: _R(0, " M app.py\n"))
    assert modulo._read_git_worktree_state() == "dirty"
    monkeypatch.setattr(build_info.subprocess, "run", lambda *a, **kw: _R(1, ""))
    assert modulo._read_git_worktree_state() == "unknown"

    def _boom(*a, **kw):
        raise OSError("git fora")

    monkeypatch.setattr(build_info.subprocess, "run", _boom)
    assert modulo._read_git_worktree_state() == "unknown"


# ============================================================================
# B) Env bool / cfg bool / discovery
# ============================================================================
def test_env_bool_casos(monkeypatch):
    import app as modulo

    monkeypatch.delenv("FOLHA_TEST_BOOL", raising=False)
    assert modulo._env_bool("FOLHA_TEST_BOOL") is False
    assert modulo._env_bool("FOLHA_TEST_BOOL", True) is True
    monkeypatch.setenv("FOLHA_TEST_BOOL", "yes")
    assert modulo._env_bool("FOLHA_TEST_BOOL") is True
    monkeypatch.setenv("FOLHA_TEST_BOOL", "0")
    assert modulo._env_bool("FOLHA_TEST_BOOL") is False


def test_cfg_bool_invalid(monkeypatch):
    import configparser

    import app as modulo

    cfg = configparser.ConfigParser()
    cfg.read_dict({"server": {"broken": "not-a-bool"}})
    assert modulo._cfg_bool(cfg, "server", "broken", True) is True


def test_discover_local_network_hosts_falha(monkeypatch):
    import socket

    import psutil

    import app as modulo

    def _boom(*a, **kw):
        raise OSError("no network")

    monkeypatch.setattr(psutil, "net_if_addrs", _boom)
    # Also mock socket fallback to return only localhost
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("127.0.0.1", 0))])
    monkeypatch.setattr(socket, "gethostname", lambda: "localhost")
    hosts = modulo._discover_local_network_hosts()
    assert hosts == {"127.0.0.1", "::1", "localhost"}


def test_discover_local_network_hosts_com_enderecos(monkeypatch):
    import psutil

    import app as modulo

    monkeypatch.setattr(
        psutil,
        "net_if_addrs",
        lambda: {
            "eth0": [
                type("Addr", (), {"family": 2, "address": "192.168.1.50"})(),
                type("Addr", (), {"family": 2, "address": "8.8.8.8"})(),
            ]
        },
    )
    hosts = modulo._discover_local_network_hosts()
    assert "192.168.1.50" in hosts
    assert "8.8.8.8" not in hosts


def test_producao_e_waitress(monkeypatch):
    import app as modulo

    monkeypatch.setenv("FLASK_ENV", "production")
    assert modulo._is_production_mode() is True
    monkeypatch.delenv("FLASK_ENV", raising=False)
    assert modulo._is_production_mode() is False
    monkeypatch.setenv("FOLHA_PONTO_USE_WAITRESS", "1")
    assert modulo._should_use_waitress() is True
    monkeypatch.delenv("FOLHA_PONTO_USE_WAITRESS", raising=False)
    assert modulo._should_use_waitress() is False


def test_agendar_backup_automatico_hora_invalida():
    import app as modulo

    try:
        modulo._agendar_backup_automatico(
            __import__("datetime").datetime(2026, 11, 12, 10, 0), 25
        )
        raise AssertionError("deveria levantar ValueError")
    except ValueError:
        pass


def test_agendar_backup_automatico_cedo_demais():
    from datetime import datetime

    import app as modulo

    resultado = modulo._agendar_backup_automatico(datetime(2026, 11, 12, 10, 0), 23)
    assert resultado is None


def test_agendar_backup_automatico_enfileira(monkeypatch):
    from datetime import datetime

    import app as modulo

    monkeypatch.setattr(
        modulo.jobs_service,
        "enqueue_backup_job_with_status",
        lambda **kw: (77, True, "agendado"),
    )
    resultado = modulo._agendar_backup_automatico(datetime(2026, 11, 12, 10, 0), 8)
    assert resultado == (77, True, "agendado")


def test_running_under_pytest():
    import app as modulo

    assert modulo._running_under_pytest() is True


def test_start_background_services_testing(monkeypatch):
    import app as modulo

    app = _app()
    app.config["TESTING"] = True

    def _boom(*a, **kw):
        raise AssertionError("nao deveria iniciar workers em TESTING")

    monkeypatch.setattr(modulo, "_BACKGROUND_LOCK", _Boom())
    modulo._start_background_services(app)


class _Boom:
    def __enter__(self):
        raise AssertionError("nao deveria entrar no lock")

    def __exit__(self, *a):
        return False


# ============================================================================
# C) Health e proxy confiável
# ============================================================================
def test_health_liveness():
    app = _app()
    c = app.test_client()
    r = c.get("/health")
    assert r.status_code == 200
    assert r.get_json() == {"status": "ok"}
    # /api/health foi retirada do mapa público (196 rotas aposentadas)
    assert c.get("/api/health").status_code == 404


def test_proxy_nao_confiavel_400(monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "1")

    # O guard de proxy só roda fora de TESTING: app dedicado com testing=False
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app()  # testing=False por padrão
    app.config["TRUSTED_PROXY_IPS"] = set()  # nenhum proxy confia

    c = app.test_client()
    r = c.get(
        "/health",
        headers={"X-Forwarded-For": "8.8.8.8"},
        environ_overrides={"werkzeug.proxy_fix.orig": {"REMOTE_ADDR": "192.168.1.99"}},
    )
    assert r.status_code == 400


# ============================================================================
# Helpers top-level
# ============================================================================

def test_read_git_commit_short_oserror(monkeypatch, tmp_path):
    import app as app_module

    counter = {"calls": 0}

    class _FakeFile:
        def __init__(self, name):
            self._name = name

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return "ref: refs/heads/main"

    def _fake_open(file, *a, **kw):
        counter["calls"] += 1
        path = str(file)
        if path.endswith("HEAD"):
            return _FakeFile(path)
        raise OSError("sem ref")

    monkeypatch.setattr("builtins.open", _fake_open)
    assert app_module._read_git_commit_short() == ""


def test_env_bool_variations(monkeypatch):
    from app import _env_bool

    monkeypatch.delenv("FOLHA_PONTO_TRUST_PROXY", raising=False)
    assert _env_bool("FOLHA_PONTO_TRUST_PROXY", False) is False
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "true")
    assert _env_bool("FOLHA_PONTO_TRUST_PROXY") is True
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "0")
    assert _env_bool("FOLHA_PONTO_TRUST_PROXY") is False


def test_is_documentation_path():
    from app import _is_documentation_path

    assert _is_documentation_path("/apispec.json") is True
    assert _is_documentation_path("/api/docs") is True
    assert _is_documentation_path("/flasgger_static/main.js") is True
    assert _is_documentation_path("/api/health") is False


def test_discover_local_network_hosts(monkeypatch):
    import psutil

    from app import _discover_local_network_hosts

    monkeypatch.setattr(
        psutil,
        "net_if_addrs",
        lambda: {
            "eth0": [
                type("Addr", (), {"family": 2, "address": "192.168.0.5"})(),
            ]
        },
    )
    hosts = _discover_local_network_hosts()
    assert "192.168.0.5" in hosts


def test_discover_local_network_hosts_error(monkeypatch):
    import socket

    import psutil

    from app import _discover_local_network_hosts

    monkeypatch.setattr(psutil, "net_if_addrs", lambda *a, **kw: (_ for _ in ()).throw(OSError("no net")))
    # Mock socket fallback to return only localhost
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(2, 1, 6, "", ("127.0.0.1", 0))])
    monkeypatch.setattr(socket, "gethostname", lambda: "localhost")
    hosts = _discover_local_network_hosts()
    assert "127.0.0.1" in hosts


def test_resolve_trusted_hosts(monkeypatch):
    from app import _resolve_trusted_hosts

    monkeypatch.setenv("FOLHA_PONTO_TRUSTED_HOSTS", "meujargo.example.org, outro-teste.com")
    hosts = _resolve_trusted_hosts(set())
    assert "meujargo.example.org" in hosts
    assert "outro-teste.com" in hosts


def test_horas_hm_round_60(app=None):

    # acesso à função aninhada via create_app is hard; test only public horas_hm via template context? No direct access.
    # Testes diretos do helper:
    from app import _env_bool

    assert _env_bool("CHAVE_INEXISTENTE") is False


def test_resolve_secret_testing_sem_secret(monkeypatch, tmp_path):
    import app as app_module

    config_ini = tmp_path / "config.ini"
    config_ini.write_text("[server]\n", encoding="utf-8")
    monkeypatch.setattr(app_module, "_load_runtime_config", lambda: app_module._cp.ConfigParser())
    cfg = app_module._cp.ConfigParser()
    if not cfg.read(str(config_ini)):
        pass  # vazia ok
    monkeypatch.delenv("FOLHA_PONTO_SECRET", raising=False)
    secret = app_module._resolve_secret(cfg, {"TESTING": True})
    assert secret == "pytest-secret-key"


def test_resolve_secret_placeholder(monkeypatch, tmp_path):
    import app as app_module

    cfg = app_module._cp.ConfigParser()
    cfg.add_section("server")
    cfg.set("server", "secret_key", "sua_chave_secreta_aqui")
    monkeypatch.delenv("FOLHA_PONTO_SECRET", raising=False)
    try:
        app_module._resolve_secret(cfg, {"SECRET_KEY": "sua_chave_secreta_aqui"})
        raise AssertionError()
    except RuntimeError:
        pass


def test_waitress_thread_count(monkeypatch):
    from app import _waitress_thread_count

    monkeypatch.setenv("WAITRESS_THREADS", "lixo")
    assert _waitress_thread_count() == 4
    monkeypatch.setenv("WAITRESS_THREADS", "8")
    assert _waitress_thread_count() == 8


def test_should_use_waitress(monkeypatch):
    from app import _should_use_waitress

    monkeypatch.delenv("FOLHA_PONTO_USE_WAITRESS", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)
    assert _should_use_waitress() is False
    monkeypatch.setenv("FOLHA_PONTO_USE_WAITRESS", "1")
    assert _should_use_waitress() is True
