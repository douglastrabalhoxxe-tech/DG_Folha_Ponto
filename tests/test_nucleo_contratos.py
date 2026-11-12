import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")


def test_api_retirement_paths():
    from nucleo.api_retirement import is_retired_api_path

    assert is_retired_api_path("/api/v1/ponto") is False
    assert is_retired_api_path("/api/docs") is False
    assert is_retired_api_path("/api/docs/xyz") is False
    assert is_retired_api_path("/api/old/thing") is True
    assert is_retired_api_path("/tablet/apk/android/download") is True
    assert is_retired_api_path("/painel") is False


def test_retire_legacy_api_routes():
    from flask import Flask

    from nucleo.api_retirement import retire_legacy_api_routes

    app = Flask(__name__)
    app.add_url_rule("/api/velho", "velho", lambda: "x")
    app.add_url_rule("/api/v1/novo", "novo", lambda: "y")
    retired = retire_legacy_api_routes(app)
    assert "/api/velho" in retired
    assert app.extensions.get("retired_api_routes") is not None


def test_retire_legacy_api_routes_testing_bypass():
    from flask import Flask

    from nucleo.api_retirement import retire_legacy_api_routes

    app = Flask(__name__)
    app.config["TESTING"] = True
    app.config["ENABLE_RETIRED_API_INTERNAL_ROUTES"] = True
    assert retire_legacy_api_routes(app) == ()


def test_api_contract_publish():
    from flask import Flask, jsonify

    from nucleo.api_contract import publish_handler_result

    app = Flask(__name__)
    with app.test_request_context("/"):
        def handler():
            return jsonify({"ok": True, "data": {"x": 1}})

        r = publish_handler_result(handler, "recurso")
        assert r.status_code == 200
        assert r.headers.get("X-API-Version") == "1"


def test_application_handlers():
    from flask import Flask

    from nucleo.application_handlers import freeze_application_handlers, application_handler

    app = Flask(__name__)
    app.add_url_rule("/api/v1/x", "x", lambda: "y")
    freeze_application_handlers(app)
    handler = application_handler(app, "x")
    assert handler is not None


def test_maintenance_window():
    from nucleo.maintenance import maintenance_window, status

    assert status()["active"] is False
    with maintenance_window("teste"):
        assert status()["active"] is True
    assert status()["active"] is False


def test_openapi_inventory():
    from flasgger import Flasgger
    from flask import Flask

    from nucleo.openapi_inventory import install_v1_openapi_inventory

    app = Flask(__name__)
    app.config["TESTING"] = True
    Flasgger(
        app,
        config={
            "headers": [],
            "specs": [{"endpoint": "apispec", "route": "/apispec.json", "rule_filter": lambda _: True}],
            "static_url_path": "/flasgger_static",
            "swagger_ui": False,
            "specs_route": "/api/docs",
        },
        template={"swagger": "2.0", "info": {"title": "t", "version": "1"}, "paths": {}},
    )
    install_v1_openapi_inventory(app)
    spec = app.test_client().get("/apispec.json")
    assert spec.status_code in (200, 404)
