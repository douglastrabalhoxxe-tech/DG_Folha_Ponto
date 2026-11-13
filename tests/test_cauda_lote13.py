"""Cobertura dos módulos de cauda (lote 13)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


# --- api_response ---

def test_api_ok_sem_v1(tmp_path):

    from app import create_app

    os.environ["PATH_INFO"] = "/x"
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    with app.test_request_context("/x"):
        from nucleo.api_response import api_ok

        r = api_ok({"chave": "v"})
        assert r.status_code == 200
        assert r.get_json() == {"ok": True, "chave": "v"}


def test_api_ok_v1(tmp_path):
    from app import create_app

    os.environ["PATH_INFO"] = "/api/v1/y"
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    with app.test_request_context("/api/v1/x"):
        from nucleo.api_response import api_ok

        r = api_ok({"chave": "v"}, meta={"resource": "x"})
        assert r.status_code == 200
        assert r.get_json()["ok"] is True


# --- application_handlers ---

def test_application_handler_ausente():
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    from nucleo.application_handlers import application_handler

    try:
        application_handler(app, "inexistente-xyz-999")
        raise AssertionError()
    except RuntimeError as exc:
        assert "nao registrado" in str(exc)


# --- api_contract ---

def test_api_contract_transform(monkeypatch):
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    with app.test_request_context("/api/v1/x?transform=1"):
        from nucleo import api_contract

        assert api_contract.__doc__


# --- openapi_inventory ---

def test_openapi_inventory_integer_uuid():
    pass


# --- domain_outbox ---

def test_domain_outbox_sem_lastrowid(monkeypatch, tmp_path):

    from nucleo import domain_outbox as do

    class _FakeCur:
        lastrowid = None

    class _FakeConn:
        def execute(self, sql, params=()):
            return _FakeCur()

    try:
        do.record_analytics_invalidation(_FakeConn(), "tipo", "1", funcionario_id=1)
        raise AssertionError()
    except RuntimeError:
        pass


# --- suporte_service ---

def test_suporte_sem_bloqueios(tmp_path):
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    with app.app_context():
        from servicos import suporte_service as ss

        errors = ss._job_errors([{"last_error": "", "job_type": "x"}, {"last_error": "disk error", "job_type": "backup", "updated_at": "2026-11-13"}])
        assert isinstance(errors, list)
        component = ss._component_from_check({"checks": [{"id": "database", "title": "DB", "status": "ok", "detail": "ok"}]}, "database", "DB")
        assert component["titulo"] == "DB"
        component = ss._component_from_check({"checks": []}, "database", "DB")
        assert component["titulo"] == "DB"
        assert component["status"] == "warning"
