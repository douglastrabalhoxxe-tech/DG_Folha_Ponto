"""Teste específico para alerta de lockout repetido (OBS-04)."""

import os

import pytest

from nucleo.database import get_conn, init_db, set_db_path_for_testing
from nucleo.security_integrity import register_login_failure


def test_alerta_lockout_repetido_criado(tmp_path):
    """Verifica se alerta é criado quando conta é bloqueada."""
    db = os.path.join(tmp_path, "t.db")
    set_db_path_for_testing(db)
    init_db()

    with get_conn() as conn:
        # Verifica se tabela security_alerts existe
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='security_alerts'"
        ).fetchall()
        assert tables, "Tabela security_alerts deve existir"

    with get_conn() as conn:
        # Usuário de teste
        conn.execute(
            """
            INSERT INTO usuarios (username, password, role, must_change_password)
            VALUES ('lockout.teste', 'hash', 'padrao', 0)
            """
        )
        conn.commit()

    for _i in range(6):  # 5 falhas + 1 = lockout
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM usuarios WHERE username='lockout.teste'"
            ).fetchone()
            count, locked = register_login_failure(conn, row, origin="test")
            conn.commit()

    # Verifica se lockout ocorreu
    assert locked, "Deveria ter lockout na 6ª tentativa"

    # Verifica se alerta foi criado
    with get_conn() as conn:
        alert = conn.execute(
            "SELECT * FROM security_alerts WHERE username='lockout.teste'"
        ).fetchone()
        assert alert is not None, "Alerta deveria ter sido criado"
        assert alert["tipo"] == "lockout_repetido"
        assert alert["username"] == "lockout.teste"
        assert "5 tentativas" in alert["detalhes"]
        assert alert["severidade"] in ("alta", "media")
        assert alert["detalhes"] != ""


def test_alerta_lockout_multiplas_origens(tmp_path):
    """Alerta criado por origem (IP) diferente."""
    db = os.path.join(tmp_path, "t2.db")
    set_db_path_for_testing(db)
    init_db()

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO usuarios (username, password, role) VALUES ('lockout.origem', 'hash', 'padrao')"
        )
        conn.commit()

    # 6 falhas da mesma origem -> lockout
    for _i in range(6):
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM usuarios WHERE username='lockout.origem'"
            ).fetchone()
            register_login_failure(conn, row, origin="192.168.1.1")
            conn.commit()

    with get_conn() as conn:
        alert = conn.execute(
            "SELECT * FROM security_alerts WHERE username='lockout.origem'"
        ).fetchone()
        assert alert is not None
        assert alert["origem"] == "192.168.1.1"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
