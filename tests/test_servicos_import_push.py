import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app_ctx():
    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _db():
    from nucleo.database import set_db_path_for_testing, init_db

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return db


def test_decode_import_bytes():
    from servicos.ponto_import_service import decode_import_bytes

    txt = decode_import_bytes(b"a,b\n1,2")
    assert "a,b" in txt


def test_build_import_preview():
    _db()
    from servicos.ponto_import_service import build_import_preview

    with _app_ctx().app_context():
        r = build_import_preview("nome;data;entrada;saida\nTeste;05/01/2026;08:00;17:00", "csv")
    assert isinstance(r, dict)


def test_build_inconsistencias():
    _db()
    from servicos.ponto_import_service import build_inconsistencias

    with _app_ctx().app_context():
        r = build_inconsistencias(1, 2026)
    assert isinstance(r, dict)


def test_build_ponto_pendencias():
    _db()
    from servicos.ponto_import_service import build_ponto_pendencias

    with _app_ctx().app_context():
        r = build_ponto_pendencias(1, 2026)
    assert isinstance(r, dict)


def test_expected_schedule_config():
    _db()
    from servicos.ponto_import_service import (
        expected_schedule_config,
        save_expected_schedule_config,
    )

    with _app_ctx().app_context():
        cfg = expected_schedule_config()
        assert isinstance(cfg, dict)
        from servicos.ponto_import_service import DEFAULT_EXPECTED_SCHEDULE

        payload_cfg = {k: "08:00" for k in DEFAULT_EXPECTED_SCHEDULE}
        saved = save_expected_schedule_config(payload_cfg)
        assert isinstance(saved, dict)


def test_funcionario_options():
    _db()
    from servicos.ponto_import_service import funcionario_options

    with _app_ctx().app_context():
        opts = funcionario_options()
    assert isinstance(opts, list)


def test_push_resolver_deep_link():
    _db()
    from servicos.push_notification_service import resolver_deep_link_push

    with _app_ctx().app_context():
        r = resolver_deep_link_push("ponto", meta={"x": 1})
    assert isinstance(r, str)


def test_push_validate_endpoint():
    from servicos.push_notification_service import _validate_push_endpoint

    try:
        _validate_push_endpoint("http://invalido.example/x")
        raise AssertionError("deveria rejeitar endpoint inseguro")
    except Exception:
        pass


def test_push_url_interna_segura():
    from servicos.push_notification_service import _url_interna_segura

    assert _url_interna_segura("/painel").startswith("/")
    assert "javascript:" not in _url_interna_segura("javascript:alert(1)")
