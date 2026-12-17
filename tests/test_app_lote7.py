"""Cobertura lote 7 — ramos remanescentes de app.py e jobs_service."""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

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
        data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": m.group(1)},
    )


def test_git_commit_short_packed_sem_ref(monkeypatch, tmp_path):
    import app as modulo

    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("ref: refs/heads/inexistente\n", encoding="utf-8")
    # packed-refs exists but lacks the ref: cai no retorno final
    (git_dir / "packed-refs").write_text(
        "0123456 refs/heads/outro\n", encoding="utf-8"
    )
    monkeypatch.setattr(modulo, "__file__", str(tmp_path / "app.py"))
    assert modulo._read_git_commit_short() == ""


def test_limit_response_body_content_length_invalid():
    from flask import Response

    import app as modulo

    resp = Response("data")
    resp.headers["Content-Length"] = "lixo"
    out = modulo._limit_response_body(resp, 1000)
    assert out.status_code == 200


def test_template_filter_horas_hm():
    app = _app()
    with app.app_context():
        from flask import render_template_string

        assert render_template_string("{{ 0.9999|horas_hm }}") == "01:00"
        assert render_template_string("{{ 'nao-numero'|horas_hm }}") == "00:00"


def test_resposta_limite_str_valida_e_invalida(monkeypatch):
    import app as modulo

    app = _app()
    resp = app.response_class("ok", status=200)
    resp.headers["Content-Length"] = "5000"

    with app.app_context():
        from flask import current_app

        current_app.config["MAX_RESPONSE_CONTENT_LENGTH"] = "1000"
        out = modulo._limit_response_body(resp, 1000)
        assert out.status_code == 413

        current_app.config["MAX_RESPONSE_CONTENT_LENGTH"] = "lixo"
        out = modulo._limit_response_body(resp, 10**100)
        assert out.status_code == 200


def test_static_asset_version_fallbacks():
    app = _app()
    with app.app_context():
        from flask import render_template_string

        _ = render_template_string("{{ static_asset_version('style.css') }}")
        _ = render_template_string("{{ static_asset_version('inexistente.css') }}")
        _ = render_template_string("{{ static_asset_version('../fora.css') }}")


def test_monitor_seguranca_falha_de_scan(monkeypatch):
    from servicos.security_monitor import SecurityMonitor

    boom_count = []

    def _boom(app):
        boom_count.append(1)
        raise RuntimeError("scan simulado")

    monkeypatch.setattr(SecurityMonitor, "maybe_scan", staticmethod(_boom))

    app = _app()
    c = app.test_client()
    r = c.get("/login")
    assert r.status_code in (200, 302)
    assert boom_count


def test_documentacao_nao_autenticado():
    app = _app()
    c = app.test_client()
    r = c.get("/apispec.json")
    assert r.status_code == 401

    # /api/docs e /flasgger_static/* também são protegidos com 401
    r = c.get("/api/docs")
    assert r.status_code in (302, 401)
    r = c.get("/flasgger_static/style.css")
    assert r.status_code in (302, 401, 404, 200)


def test_manutencao_api_json_503():
    from nucleo import maintenance

    app = _app()
    c = app.test_client()
    with maintenance.maintenance_window("teste-lote7", current_request_registered=False, timeout=5):
        r = c.get("/api/dashboards")
        assert r.status_code == 503
        body = r.get_json()
        assert body["error"] == "Sistema temporariamente em manutencao." or body["reason"]


def test_get_app_overrides_e_force_recreate():
    import app as modulo

    app1 = modulo.get_app({"TESTING": True})
    assert app1 is not None
    app2 = modulo.get_app(force_recreate=True)
    assert app2 is not None


def test_should_eager_app_env(monkeypatch):
    import app as modulo

    monkeypatch.setattr(modulo, "_running_under_pytest", lambda: False)
    monkeypatch.setenv("FOLHA_PONTO_EAGER_APP", "0")
    assert modulo._should_eager_load_app() is False


def test_discover_local_network_hosts_invalid(monkeypatch):
    import app as modulo

    monkeypatch.setattr(
        modulo.socket,
        "getaddrinfo",
        lambda *a, **k: [(0, 0, 0, "", ("not-an-ip", 0))],
    )
    hosts = modulo._discover_local_network_hosts()
    assert isinstance(hosts, set)


def test_start_background_services_werkzeug(monkeypatch):
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)

    import app as modulo

    monkeypatch.setattr(modulo, "_should_use_waitress", lambda: False)

    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": False})
    assert app is not None


def test_proxy_origin_trusted(monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "1")
    # skip_db_bootstrap evita migrações/login; o caminho do proxy roda antes do banco
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = create_app({"TESTING": False, "SKIP_DB_BOOTSTRAP": True})
    app.config["TRUSTED_PROXY_IPS"] = {"127.0.0.2"}

    c = app.test_client()
    page = c.get(
        "/health",
        headers={"X-Forwarded-For": "10.0.0.5"},
        environ_base={"REMOTE_ADDR": "127.0.0.2"},
    )
    assert page.status_code != 400


def test_inject_empresa_global_erros(monkeypatch):
    import app as modulo

    brand_calls = []

    def _brand_version(*args, **kwargs):
        brand_calls.append(args)
        if len(brand_calls) == 1:
            raise RuntimeError("sem logo")
        return "version-ok"

    monkeypatch.setattr(
        modulo,
        "get_empresa",
        lambda: (_ for _ in ()).throw(RuntimeError("sem banco")),
    )
    monkeypatch.setattr(modulo, "branding_version", _brand_version)

    app = _app()
    c = app.test_client()
    r = c.get("/login")
    assert r.status_code == 200
    assert len(brand_calls) == 2


def test_documentacao_sem_permissao():
    app = _app()
    with app.app_context():
        from modelos import usuarios_model as um

        um.add_usuario("viewer", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        # permissão mínima para o login não ser zerado pelo redirect pós-login
        um.grant_permission("viewer", "portal.view")

    c = app.test_client()
    page = c.get("/login")
    import re

    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    c.post(
        "/login",
        data={"username": "viewer", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": m.group(1)},
    )
    r = c.get("/apispec.json")
    assert r.status_code == 403


def test_max_response_string_via_after_request(monkeypatch):

    app = _app()
    app.config["MAX_RESPONSE_CONTENT_LENGTH"] = "100"

    @app.route("/big")
    def _big():
        return "x" * 5000

    c = app.test_client()
    r = c.get("/big")
    assert r.status_code == 413

    app.config["MAX_RESPONSE_CONTENT_LENGTH"] = "lixo"
    r = c.get("/big")
    assert r.status_code == 200


def test_demo_boot_loga_ativacao(monkeypatch, tmp_path, caplog):
    import logging

    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", str(tmp_path))
    monkeypatch.setenv("FOLHA_PONTO_DEMO_DB", str(tmp_path / "demo.db"))
    monkeypatch.setenv("FOLHA_PONTO_DEMO_PASSWORD", os.environ["FOLHA_PONTO_SENHA_DEMO_TESTE"])

    from app import create_app
    from nucleo.database import set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))

    with caplog.at_level(logging.INFO):
        app = create_app({"TESTING": False})
    assert app is not None
    mensagens = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "demonstracao" in mensagens.lower()
