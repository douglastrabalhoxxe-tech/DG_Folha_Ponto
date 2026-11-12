import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")


def test_validate_sql_identifier_ok():
    from nucleo.database import validate_sql_identifier

    assert validate_sql_identifier("usuarios") == "usuarios"
    assert validate_sql_identifier("col_name") == "col_name"


def test_validate_sql_identifier_invalid():
    from nucleo.database import validate_sql_identifier

    for bad in ("", "1abc", "a;b", "a b", "drop table"):
        with pytest.raises(ValueError, match="Identificador SQL invalido"):
            validate_sql_identifier(bad)


def test_validate_managed_path_db(tmp_path, monkeypatch):
    from nucleo.database import validate_managed_path

    monkeypatch.setenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", str(tmp_path))
    destination = tmp_path / "dados" / "test.db"
    assert validate_managed_path(str(destination), kind="database") == str(destination)
    assert not destination.parent.exists()  # Validar não cria diretórios nem bases.
    with pytest.raises(ValueError, match="fora das raizes locais aprovadas"):
        validate_managed_path(str(tmp_path.parent / "outside.db"), kind="database")


def test_env_bool(monkeypatch):
    monkeypatch.setenv("TEST_BOOL_X", "1")
    # importar _env_bool de app? é privado; testar via security_headers
    from nucleo.security_headers import _env_bool

    assert _env_bool("TEST_BOOL_X") is True
    monkeypatch.setenv("TEST_BOOL_X", "false")
    assert _env_bool("TEST_BOOL_X") is False


def test_security_headers_apply():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing
    from nucleo.security_headers import apply_security_headers

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    app = create_app({"TESTING": True})
    with app.test_request_context("/"):
        from flask import Response

        r = Response("ok")
        r2 = apply_security_headers(r)
        assert "X-Content-Type-Options" in r2.headers
        assert r2.headers["X-Content-Type-Options"] == "nosniff"


def test_password_policy():
    from nucleo.security_integrity import PasswordPolicyError, validate_password_policy

    # senha forte
    validate_password_policy("StrongPass1")
    # senha fraca
    for bad in ("", "123", "password", "abc"):
        with pytest.raises(PasswordPolicyError, match="A senha deve ter"):
            validate_password_policy(bad)
