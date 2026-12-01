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
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return db


def test_float_or_none():
    from servicos.tablet_piloto_service import _float_or_none

    assert _float_or_none("1.5") == 1.5
    assert _float_or_none(None) is None
    assert _float_or_none("abc") is None


def test_normalizar_gps_modo():
    from servicos.tablet_piloto_service import _normalizar_gps_modo

    assert _normalizar_gps_modo("sempre") == "sempre"
    assert _normalizar_gps_modo("fixo") == "fixo"
    try:
        _normalizar_gps_modo("invalido")
        raise AssertionError("modo invalido deveria falhar")
    except ValueError:
        pass


def test_normalizar_apk_tipo():
    from servicos.tablet_piloto_service import _normalizar_apk_tipo

    r = _normalizar_apk_tipo("oficial")
    assert r is not None


def test_apk_versao_payload():
    from servicos.tablet_piloto_service import _apk_versao_payload

    r = _apk_versao_payload({"versao": "1.2.3"})
    assert r is not None


def test_apk_publicado_info():
    from servicos.tablet_piloto_service import _apk_publicado_info

    r = _apk_publicado_info("oficial")
    assert isinstance(r, dict)


def test_mapping_or_empty():
    from servicos.tablet_piloto_service import _mapping_or_empty

    assert _mapping_or_empty(None) == {}
    assert _mapping_or_empty({"a": 1}) == {"a": 1}
    assert _mapping_or_empty("x") == {}


def test_sha256_e_now():
    from servicos.tablet_piloto_service import _now_iso, _sha256

    assert isinstance(_now_iso(), str)
    assert len(_sha256("x")) == 64


def test_validacao_facial_aprovada():
    from servicos.tablet_piloto_service import _validacao_facial_aprovada

    # Contrato real: aceita apenas os STATUS de texto aprovados.
    assert _validacao_facial_aprovada("aprovado") is True
    assert _validacao_facial_aprovada("aprovado_offline") is True
    assert _validacao_facial_aprovada("rejeitado") is False
    assert _validacao_facial_aprovada(None) is False
    # Um dict NAO e' um status de texto valido (era a tautologia original).
    assert _validacao_facial_aprovada({"aprovado": True}) is False


def test_prova_vida_desativada():
    from servicos.tablet_piloto_service import _prova_vida_desativada

    r = _prova_vida_desativada()
    assert r is not None


def test_normalizar_prova_vida_info():
    from servicos.tablet_piloto_service import _normalizar_prova_vida_info

    r = _normalizar_prova_vida_info({"a": 1})
    assert r is not None


def test_row_dict_helpers():
    from servicos.tablet_piloto_service import _required_row_dict, _row_dict

    assert _row_dict(None) is None
    assert _row_dict({"a": 1})["a"] == 1
    with __import__("pytest").raises(Exception):
        _required_row_dict(None)


def test_sqlite_esta_ocupado():
    import sqlite3

    from servicos.tablet_piloto_service import _sqlite_esta_ocupado

    assert _sqlite_esta_ocupado(sqlite3.OperationalError("database is locked")) is True
    assert _sqlite_esta_ocupado(ValueError("x")) is False


def test_token_reconhecimento():
    _db()
    from servicos.tablet_piloto_service import (
        _emitir_token_reconhecimento,
        _validar_token_reconhecimento,
    )

    with _app_ctx().app_context():
        token = _emitir_token_reconhecimento("browser-1", 1)
        assert isinstance(token, str) and token
        r = _validar_token_reconhecimento(token, "browser-1", 1)
        assert r is not None


def test_pairing_rate_helpers():
    _db()
    from servicos.tablet_piloto_service import (
        _pairing_attempt_keys,
        _pairing_rate_check,
        _pairing_rate_failure,
        _pairing_rate_success,
    )

    with _app_ctx().app_context():
        keys = _pairing_attempt_keys("ident", "1.2.3.4")
        assert keys is not None
        _pairing_rate_check("ident", "1.2.3.4")
        _pairing_rate_failure("ident", "1.2.3.4")
        _pairing_rate_success("ident", "1.2.3.4")
