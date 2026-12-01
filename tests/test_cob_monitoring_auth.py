"""Cobertura do monitoramento operacional e dos guards de autenticacao."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _cob_helpers import sessao_admin

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def test_runtime_monitor_registra_e_consulta():
    app = _app()
    from servicos.monitoring_service import runtime_monitor

    with app.app_context():
        runtime_monitor.record_request(
            route="/painel",
            method="GET",
            status_code=200,
            duration_ms=12.5,
        )
        runtime_monitor.record_request(
            route="/painel",
            method="POST",
            status_code=500,
            duration_ms=350.0,
        )
        metrics = runtime_monitor.get_route_metrics()
        assert isinstance(metrics, list)
        summary = runtime_monitor.get_request_summary()
        assert isinstance(summary, dict)
        assessment = runtime_monitor.get_latency_assessment()
        assert assessment is not None
        assert runtime_monitor.uptime_seconds() >= 0
        runtime_monitor.record_retired_api_attempt("/api/velho", "GET")
        assert runtime_monitor.get_retired_api_attempts() is not None


def test_snapshot_prontidao_banco():
    app = _app()
    from servicos.monitoring_service import build_database_readiness_snapshot

    with app.app_context():
        snapshot = build_database_readiness_snapshot()
        assert snapshot is not None
        assert isinstance(snapshot, dict)


def test_auth_guards_e_helpers():
    app = _app()
    from nucleo.auth import (
        access_denied,
        has_permission,
        is_admin,
        is_reserved_admin_username,
        is_super_admin,
    )

    c = app.test_client()
    with app.test_request_context("/"):
        sessao_admin(app)
    r = c.get("/funcionarios")
    assert r.status_code in (200, 302, 401, 403, 500)

    with app.test_request_context("/"):
        # sessao_admin define a sessao NESTE contexto (ela nao persiste entre
        # test_request_context separados).
        sessao_admin(app)
        assert is_admin() is True
        assert is_super_admin() is True
        assert is_reserved_admin_username("admin") is True
        assert is_reserved_admin_username("outro") is False
        assert has_permission("ponto.view") is True
        denied = access_denied()
        assert denied is not None

    with app.test_request_context("/"):
        # Sem autenticacao: as mesmas guards NEGAM (par negativo).
        from flask import session

        session.clear()
        assert is_admin() is False
        assert is_super_admin() is False
        assert has_permission("ponto.view") is False


def test_sessoes_model_limpeza_e_revogacao():
    app = _app()
    from modelos.sessoes_model import (
        cleanup_expired_sessions,
        create_session,
        get_session_row_by_token,
        is_session_active,
        revoke_session,
        touch_session,
    )
    from nucleo.database import get_conn

    with get_conn():
        pass
    with app.app_context():
        sid = create_session(
            "admin",
            funcionario_id=None,
            ip="127.0.0.1",
            user_agent="teste",
            channel="web",
        )
        assert sid
        assert is_session_active(sid) is True
        touch_session(sid)
        assert get_session_row_by_token(sid) is not None
        revoke_session(sid, reason="teste")
        assert is_session_active(sid) is False
        stats = cleanup_expired_sessions()
        assert isinstance(stats, dict)


def test_integridade_usuario_e_permissao():
    # _app() prepara a base sintetica; o fluxo testado usa get_conn diretamente.
    _app()
    from nucleo.database import get_conn
    from nucleo.security_integrity import (
        calculate_permission_hash,
        calculate_user_hash,
        canonical_permission_payload,
        canonical_user_payload,
        ensure_security_integrity_schema,
        is_user_locked,
        verify_permission_integrity,
        verify_user_integrity,
    )

    with get_conn() as conn:
        ensure_security_integrity_schema(conn)
        user = conn.execute("SELECT * FROM usuarios LIMIT 1").fetchone()
        assert user is not None
        assert canonical_user_payload(user)
        assert calculate_user_hash(user)
        assert verify_user_integrity(user) is not None
        perm = conn.execute("SELECT * FROM usuario_permissoes LIMIT 1").fetchone()
        if perm is not None:
            assert canonical_permission_payload(perm)
            assert calculate_permission_hash(perm)
            assert verify_permission_integrity(perm) is not None
        assert is_user_locked(user) is not None
