"""app.py __main__ dispatch tests — roda main() com waitress/get_app mockados.

Nenhuma mudança de aplicação; somente testes com mocks de fronteira.
"""

import types


def test_main_waitress_production_defaults(monkeypatch):
    import waitress

    import app as app_module

    called = {}

    def fake_serve(application, host, port, threads, **kwargs):
        called.update(application=application, host=host, port=port, threads=threads)

    monkeypatch.setattr(waitress, "serve", fake_serve)
    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: True)
    monkeypatch.setattr(app_module, "is_demo_mode_enabled", lambda: False)
    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: types.SimpleNamespace())
    monkeypatch.setenv("FOLHA_PONTO_PORT", "5050")
    monkeypatch.setenv("FOLHA_PONTO_HOST", "10.0.0.7")
    monkeypatch.setenv("WAITRESS_THREADS", "8")

    app_module.main()

    assert called["host"] == "10.0.0.7"
    assert called["port"] == 5050
    assert called["threads"] == 8


def test_main_waitress_production_bad_waitress_threads(monkeypatch):
    import waitress

    import app as app_module

    called = {}

    def fake_serve(application, host, port, threads, **kwargs):
        called.update(threads=threads)

    monkeypatch.setattr(waitress, "serve", fake_serve)
    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: True)
    monkeypatch.setattr(app_module, "is_demo_mode_enabled", lambda: False)
    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: types.SimpleNamespace())
    monkeypatch.setenv("WAITRESS_THREADS", "not-a-number")
    monkeypatch.setenv("FOLHA_PONTO_PORT", "5050")

    app_module.main()

    assert called["threads"] == 4


def test_main_waitress_demo_lan(monkeypatch):
    import waitress

    import app as app_module

    called = {}

    def fake_serve(application, host, port, threads, **kwargs):
        called.update(host=host)

    monkeypatch.setattr(waitress, "serve", fake_serve)
    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: True)
    monkeypatch.setattr(app_module, "is_demo_mode_enabled", lambda: True)
    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: types.SimpleNamespace())
    monkeypatch.setenv("FOLHA_PONTO_DEMO_HOST", "192.0.2.99")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ALLOW_LAN", "true")
    monkeypatch.setenv("FOLHA_PONTO_PORT", "5050")

    app_module.main()

    assert called["host"] == "192.0.2.99"


def test_main_waitress_demo_default_localhost(monkeypatch):
    import waitress

    import app as app_module

    called = {}

    def fake_serve(application, host, port, threads, **kwargs):
        called.update(host=host)

    monkeypatch.setattr(waitress, "serve", fake_serve)
    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: True)
    monkeypatch.setattr(app_module, "is_demo_mode_enabled", lambda: True)
    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: types.SimpleNamespace())
    monkeypatch.delenv("FOLHA_PONTO_DEMO_ALLOW_LAN", raising=False)
    monkeypatch.delenv("FOLHA_PONTO_DEMO_HOST", raising=False)
    monkeypatch.setenv("FOLHA_PONTO_PORT", "5050")

    app_module.main()

    assert called["host"] == "127.0.0.1"


def test_main_waitress_trust_proxy_keeps_forwarded_headers(monkeypatch):
    """TRUST_PROXY=1: waitress nao pode descartar X-Forwarded-* (HSTS atras do tunnel)."""
    import waitress

    import app as app_module

    called = {}

    def fake_serve(application, host, port, threads, **kwargs):
        called.update(kwargs)

    monkeypatch.setattr(waitress, "serve", fake_serve)
    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: True)
    monkeypatch.setattr(app_module, "is_demo_mode_enabled", lambda: False)
    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: types.SimpleNamespace())
    monkeypatch.setenv("FOLHA_PONTO_PORT", "5050")
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "1")

    app_module.main()

    assert called.get("clear_untrusted_proxy_headers") is False


def test_main_waitress_without_trust_proxy_uses_defaults(monkeypatch):
    """Sem TRUST_PROXY o saneamento padrao do waitress e preservado."""
    import waitress

    import app as app_module

    called = {}

    def fake_serve(application, host, port, threads, **kwargs):
        called.update(kwargs)

    monkeypatch.setattr(waitress, "serve", fake_serve)
    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: True)
    monkeypatch.setattr(app_module, "is_demo_mode_enabled", lambda: False)
    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: types.SimpleNamespace())
    monkeypatch.setenv("FOLHA_PONTO_PORT", "5050")
    monkeypatch.delenv("FOLHA_PONTO_TRUST_PROXY", raising=False)

    app_module.main()

    assert "clear_untrusted_proxy_headers" not in called


def test_main_dev_server(monkeypatch):
    import app as app_module

    called = {}

    class FakeApp:
        def run(self, **kwargs):
            called.update(kwargs)

    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: False)
    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: FakeApp())
    monkeypatch.setenv("FOLHA_PONTO_PORT", "5050")
    monkeypatch.setenv("FOLHA_PONTO_DEV_HOST", "192.168.0.10")
    monkeypatch.setenv("FOLHA_PONTO_DEV_DEBUG", "yes")

    app_module.main()

    assert called["host"] == "192.168.0.10"
    assert called["port"] == 5050
    assert called["debug"] is True
    assert called["use_reloader"] is True


def test_canonical_ponto_payload_text_field_none():
    import nucleo.ponto_integrity as pi

    out = pi.canonical_ponto_payload({"funcionario_id": None, "data": None})
    assert isinstance(out, dict)
    for v in out.values():
        assert isinstance(v, str)


def test_alerts_kpi_falsy_skip(tmp_path, monkeypatch):
    """Departamento com payload KPI falsy é ignorado (alerts_service.py:372-373)."""
    import servicos.alerts_service as al
    from nucleo.database import get_conn, init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "alerts_falsy.db"))
    init_db()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO funcionarios (nome, cpf, cargo, valor_hora, data_admissao,
                status, tipo_pagamento) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("TestSkip3", "52998224727", "Op", 50, "2020-01-01", "Ativo", "hora"),
        )
        conn.commit()

    class FakeKPIService:
        @staticmethod
        def calcular_kpis_departamento(departamento, mes, ano):
            return None

    monkeypatch.setattr(al, "KPIService", FakeKPIService)
    out = al.AlertsService._verificar_departamentos_criticos(1, 2026)
    assert out == []
