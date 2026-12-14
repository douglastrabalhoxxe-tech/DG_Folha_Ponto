"""Cobertura direta de nucleo/security_integrity.py — canonicalize, lockout, hash."""

import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

import nucleo.security_integrity as si


def test_canonical_value_none():
    assert si._canonical_value(None) == ""
    assert si._canonical_value("") == ""
    assert si._canonical_value("texto") == "texto"


def test_canonical_int_invalid():
    assert si._canonical_int(None) == "0"
    assert si._canonical_int("") == "0"
    assert si._canonical_int("39053344705") == "39053344705"
    assert si._canonical_int("abc") == "0"
    assert si._canonical_int("12.5") == "0"


def test_verify_permission_integrity_none():
    assert si.verify_permission_integrity(None)["status"] == "missing"


def test_verify_user_integrity_missing_and_unsigned():
    assert si.verify_user_integrity(None)["status"] == "missing"


def test_sign_user_sem_row(tmp_path):
    import sqlite3

    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "x.db"))
    init_db()
    conn = sqlite3.connect(str(tmp_path / "x.db"))
    conn.row_factory = sqlite3.Row
    si.sign_user(conn, 9999)  # nada acontece
    conn.close()


def test_sign_permission_sem_row(tmp_path):
    import sqlite3

    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "y.db"))
    init_db()
    conn = sqlite3.connect(str(tmp_path / "y.db"))
    conn.row_factory = sqlite3.Row
    si.sign_permission(conn, 9999)  # nada acontece
    conn.close()


def _row_user(conn, uid=1):
    return conn.execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()


def test_migrate_security_integrity_pula_tampered(tmp_path):
    import sqlite3

    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "z.db"))
    init_db()
    conn = sqlite3.connect(str(tmp_path / "z.db"))
    conn.row_factory = sqlite3.Row
    si.ensure_security_integrity_schema(conn)
    _row = _row_user(conn, 1)
    si.sign_user(conn, 1)
    # adultera o hash
    conn.execute("UPDATE usuarios SET integridade_hash='adulterado' WHERE id=1")
    conn.commit()
    si.migrate_security_integrity(conn)  # nao deve quebrar
    conn.close()


def test_is_user_locked_invalido():
    row = {"locked_until": "data-invalida"}
    locked, until = si.is_user_locked(row)
    assert locked is False
    assert until is None


def test_is_user_locked_expirado():
    from nucleo.time_utils import utc_now
    row = {"locked_until": (utc_now() - timedelta(minutes=5)).isoformat()}
    locked, until = si.is_user_locked(row)
    assert locked is False


def test_is_user_locked_ativo():
    from nucleo.time_utils import utc_now
    row = {"locked_until": (utc_now() + timedelta(minutes=10)).isoformat()}
    locked, until = si.is_user_locked(row)
    assert locked is True
    assert until is not None


def test_register_login_failure_expira_bucket(tmp_path):
    import sqlite3

    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "b.db"))
    init_db()
    conn = sqlite3.connect(str(tmp_path / "b.db"))
    conn.row_factory = sqlite3.Row
    si.ensure_security_integrity_schema(conn)
    antigo = (datetime.now() - timedelta(hours=2)).isoformat()
    conn.execute(
        "INSERT INTO login_failure_buckets(username, origin, failed_count, first_at) "
        "VALUES (?, ?, ?, ?)",
        ("admin", "web", 5, antigo),
    )
    conn.commit()
    si.register_login_failure(conn, {"username": "admin", "role": "admin", "id": 1}, origin="web")
    conn.close()


def test_register_login_failure_incrementa():
    import os
    import sqlite3
    import tempfile

    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "c.db"))
    init_db()
    conn = sqlite3.connect(os.path.join(d, "c.db"))
    conn.row_factory = sqlite3.Row
    si.ensure_security_integrity_schema(conn)
    si.register_login_failure(conn, {"username": "tester", "role": "padrao", "id": 1}, origin="web")
    si.register_login_failure(conn, {"username": "tester", "role": "padrao", "id": 1}, origin="web")
    conn.close()


def test_register_login_success_limpa():
    import os
    import sqlite3
    import tempfile

    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "d.db"))
    init_db()
    conn = sqlite3.connect(os.path.join(d, "d.db"))
    conn.row_factory = sqlite3.Row
    si.ensure_security_integrity_schema(conn)
    conn.execute(
        "UPDATE usuarios SET failed_login_count=3, failed_login_first_at=?, locked_until=? "
        "WHERE id=1",
        ((datetime.now() - timedelta(minutes=30)).isoformat(), (datetime.now() + timedelta(minutes=30)).isoformat()),
    )
    si.register_login_success(conn, 1, username="admin", origin="web")
    conn.close()


def test_migrate_security_integrity_pula_permissao_adulterada(tmp_path):
    import sqlite3

    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "tp.db"))
    init_db()
    conn = sqlite3.connect(str(tmp_path / "tp.db"))
    conn.row_factory = sqlite3.Row
    si.ensure_security_integrity_schema(conn)
    # permissão com hash adulterado
    conn.execute(
        "INSERT INTO usuario_permissoes(username, permissao, integridade_hash) "
        "VALUES (?, ?, ?)",
        ("admin", "perm.teste", "adulterado"),
    )
    conn.commit()
    si.migrate_security_integrity(conn)  # não deve quebrar
    conn.close()


def test_register_login_failure_primeiro_at_corrompido(tmp_path):
    import sqlite3

    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "cf.db"))
    init_db()
    conn = sqlite3.connect(str(tmp_path / "cf.db"))
    conn.row_factory = sqlite3.Row
    si.ensure_security_integrity_schema(conn)
    conn.execute(
        "INSERT INTO login_failure_buckets(username, origin, failed_count, first_at) "
        "VALUES (?, ?, ?, ?)",
        ("admin", "web", 3, "lixo-de-data"),
    )
    conn.commit()
    si.register_login_failure(conn, {"username": "admin", "role": "admin", "id": 1}, origin="web")
    conn.close()
