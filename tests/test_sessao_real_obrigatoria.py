"""T-03/T-04/T-05: sessao real obrigatoria e separacao de bugs na varredura.

Prova que a autorizacao NAO confia no cookie do cliente (sessao forjada sem
sid nao entra), que o helper falha alto quando nao ha sessao persistida e que
a varredura distingue erros de negocio de bugs reais de codigo.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests._cob_helpers import sessao_admin, sid_real, sid_real_strict  # noqa: E402
from tests.test_cob_bastao_modulos import STATS, _chamar  # noqa: E402


def _app(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def test_sessao_forjada_sem_sid_nao_autoriza(tmp_path):
    """Cookie com logged_in/role/permissions, mas SEM sid: tem de ser recusado."""
    app = _app(tmp_path)
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["logged_in"] = True
        sess["username"] = "admin"
        sess["role"] = "admin"
        sess["permissions"] = ["*"]  # tudo que um atacante colocaria no cookie
        sess.pop("sid", None)

    resposta = client.get("/configuracoes")
    assert resposta.status_code != 200
    assert resposta.status_code in (302, 401, 403)


def test_sid_real_strict_falha_alto_sem_usuario_e_funciona_com_admin(tmp_path):
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    app = _app(tmp_path)
    with app.app_context():
        # Base sem o usuario admin: sid_real devolve "" e strict falha alto.
        assert sid_real("usuario.inexistente") == ""
        with pytest.raises(AssertionError, match="sid vazio"):
            sid_real_strict("usuario.inexistente")

        with get_conn() as conn:
            uid = int(
                conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
            )
            sign_user(conn, uid)
            conn.commit()
        sid = sid_real_strict("admin")
        assert sid
        from modelos.sessoes_model import is_session_active

        assert is_session_active(sid) is True


def test_sessao_admin_strict_false_documenta_optout(tmp_path):
    """O opt-out existe para testes que trocam o banco no meio do caminho."""
    app = _app(tmp_path)
    with app.test_request_context():
        sessao_admin(app, username="usuario.inexistente", strict=False)
        from flask import session

        assert session["sid"] == ""  # opt-out documentado, nao o padrao
        with pytest.raises(AssertionError):
            sessao_admin(app, username="usuario.inexistente", strict=True)


def test_chamar_separa_bug_de_negocio_e_aridade():
    from tests.test_cob_bastao_modulos import BUGS

    before = dict(STATS)
    bugs_antes = len(BUGS)

    def _ok():
        return 1

    def _bug():
        raise AssertionError("falha de codigo")

    def _negocio():
        raise ValueError("regra de negocio")

    def _aridade(a, b, c):
        return a

    assert _chamar(_ok) == 1
    assert _chamar(_negocio) is None
    assert _chamar(_bug) is None
    assert _chamar(_aridade) is None  # faltam argumentos: incompativel, nao bug

    assert len(BUGS) == bugs_antes + 1
    assert "AssertionError" in BUGS[-1]
    assert STATS["bug"] == before.get("bug", 0) + 1
    assert STATS["assinatura_incompativel"] == before.get("assinatura_incompativel", 0) + 1
    assert STATS["negocio:ValueError"] == before.get("negocio:ValueError", 0) + 1
