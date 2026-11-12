"""A otimização de preparação nunca ressuscita uma sessão revogada."""

from flask import Flask

from modelos.sessoes_model import is_session_active, revoke_session
from nucleo.database import get_conn, init_db, set_db_path_for_testing
from nucleo.security_integrity import sign_user
from tests._cob_helpers import SessaoAdminReutilizavel


def test_reuso_revogacao_e_versao_de_autorizacao(tmp_path):
    set_db_path_for_testing(str(tmp_path / "sessions.db"))
    init_db()
    app = Flask(__name__)
    app.secret_key = "sintetico"
    prepare = SessaoAdminReutilizavel()
    with app.test_request_context("/"):
        first = prepare(app)["sid"]
    with app.test_request_context("/"):
        assert prepare(app)["sid"] == first
    with get_conn() as conn:
        assert conn.execute("SELECT count(*) FROM sessoes_ativas").fetchone()[0] == 1
    assert revoke_session(first)
    with app.test_request_context("/"):
        second = prepare(app)["sid"]
    assert second != first
    assert not is_session_active(first)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET authz_version=authz_version+1 WHERE username='admin'")
        uid = conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        sign_user(conn, uid)
    assert not is_session_active(second)
    with app.test_request_context("/"):
        third = prepare(app)["sid"]
    assert third not in {first, second}
    assert is_session_active(third)


def test_reuso_nao_atravessa_bancos(tmp_path):
    app = Flask(__name__)
    app.secret_key = "sintetico"
    prepare = SessaoAdminReutilizavel()
    set_db_path_for_testing(str(tmp_path / "first.db"))
    init_db()
    with app.test_request_context("/"):
        first = prepare(app)["sid"]
    set_db_path_for_testing(str(tmp_path / "second.db"))
    init_db()
    assert not is_session_active(first)
    with app.test_request_context("/"):
        second = prepare(app)["sid"]
    assert first != second
    assert is_session_active(second)
    with get_conn() as conn:
        assert conn.execute("SELECT count(*) FROM sessoes_ativas").fetchone()[0] == 1


def test_varredura_de_usuarios_preserva_a_conta_que_autentica():
    from app import create_app
    from tests.test_cob_todas_views import _ambiente, _chamar

    _ambiente()
    app = create_app({"TESTING": True})
    prepare = SessaoAdminReutilizavel()
    with get_conn() as conn:
        target = conn.execute("SELECT id FROM usuarios WHERE username='portal.cob'").fetchone()[0]
    for endpoint in ("api_usuarios_put", "api_usuarios_delete"):
        _chamar(app, app.view_functions[endpoint], "/", prepare)
        with get_conn() as conn:
            admin = conn.execute("SELECT username, role FROM usuarios WHERE id=1").fetchone()
            assert tuple(admin) == ("admin", "admin")
            other = conn.execute("SELECT username FROM usuarios WHERE id=?", (target,)).fetchone()
            if endpoint == "api_usuarios_put":
                assert other["username"] == "novo"
            else:
                assert other is None
    assert is_session_active(prepare.sid)
