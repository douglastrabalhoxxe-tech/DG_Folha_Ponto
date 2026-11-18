"""Cobertura direta de modelos/sessoes_model.py — caminhos de borda."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def test_parse_iso_invalido():
    from modelos.sessoes_model import _parse_iso

    assert _parse_iso("") is None
    assert _parse_iso("lixo") is None
    assert _parse_iso(None) is None
    assert _parse_iso("2026-11-13T10:00:00") is not None


def test_create_session_sem_lastrowid(monkeypatch, tmp_path):
    app = _db(tmp_path)
    import modelos.sessoes_model as sm

    real_get_conn = sm.get_conn

    class _FakeCur:
        lastrowid = None

    class _ProxyConn:
        def __init__(self, real_conn):
            self._real = real_conn

        def __getattr__(self, name):
            return getattr(self._real, name)

        def execute(self, sql, params=()):
            if sql.strip().upper().startswith("INSERT INTO SESSOES_ATIVAS"):
                return _FakeCur()
            return self._real.execute(sql, params)

    def _conn():
        ctx = real_get_conn()
        real_conn = ctx.__enter__()
        proxy = _ProxyConn(real_conn)

        class _Wrapper:
            def __enter__(self_):
                return proxy

            def __exit__(self_, exc_type, exc, tb):
                return ctx.__exit__(exc_type, exc, tb)

        return _Wrapper()

    monkeypatch.setattr(sm, "get_conn", _conn)
    with app.app_context():
        try:
            sm.create_session("admin", ip="127.0.0.1")
            raise AssertionError()
        except RuntimeError:
            pass


def test_get_session_row_por_vazio():
    from modelos.sessoes_model import get_session_row_by_token

    assert get_session_row_by_token("") is None


def test_is_access_token_valid_edge():
    from modelos.sessoes_model import is_access_token_valid

    assert is_access_token_valid(None) is False
    assert is_access_token_valid({"authz_version": "x", "current_authz_version": 1}) is False
    assert is_access_token_valid({"authz_version": 1, "current_authz_version": 1, "access_expires_at": ""}) is True


def test_touch_session_empty():
    from modelos.sessoes_model import touch_session

    assert touch_session("") is False


def test_revoke_session_empty():
    from modelos.sessoes_model import revoke_session

    assert revoke_session("") is False


def test_rotate_refresh_token_vazio():
    from modelos.sessoes_model import rotate_refresh_token

    try:
        rotate_refresh_token("")
        raise AssertionError()
    except ValueError as exc:
        assert "ausente" in str(exc)


def test_rotate_refresh_token_invalido(tmp_path):
    app = _db(tmp_path)
    import modelos.sessoes_model as sm

    with app.app_context():
        try:
            sm.rotate_refresh_token("refresh-totalmente-inexistente")
            raise AssertionError()
        except ValueError as exc:
            assert "invalido" in str(exc)


def test_rotate_refresh_token_sessao_nao_encontrada(monkeypatch, tmp_path):
    app = _db(tmp_path)
    import modelos.sessoes_model as sm

    real_get_conn = sm.get_conn

    class _ProxyConn:
        def __init__(self, real_conn):
            self._real = real_conn

        def __getattr__(self, name):
            return getattr(self._real, name)

        def execute(self, sql, params=()):
            upper = sql.strip().upper()
            if upper.startswith("SELECT SA.*") and "JOIN USUARIOS" in upper:
                class _Cur:
                    def fetchone(self_):
                        return None

                return _Cur()
            return self._real.execute(sql, params)

    def _conn():
        ctx = real_get_conn()
        real_conn = ctx.__enter__()
        proxy = _ProxyConn(real_conn)

        class _Wrapper:
            def __enter__(self_):
                return proxy

            def __exit__(self_, exc_type, exc, tb):
                return ctx.__exit__(exc_type, exc, tb)

        return _Wrapper()

    monkeypatch.setattr(sm, "get_conn", _conn)
    with app.app_context():
        created = sm.create_session(
            "admin", channel="api", with_refresh=True, access_ttl_seconds=-1000,
        )
        refresh = created["refresh_token"]
        try:
            sm.rotate_refresh_token(refresh)
            raise AssertionError()
        except ValueError as exc:
            assert "nao encontrada" in str(exc)


def test_rotate_refresh_token_sessao_revogada(tmp_path):
    app = _db(tmp_path)
    import modelos.sessoes_model as sm

    with app.app_context():
        created = sm.create_session(
            "admin", channel="api", with_refresh=True, access_ttl_seconds=3600,
        )
        refresh = created["refresh_token"]
        sid = created["session_id"]
        # revoga apenas a sessão; o refresh continua válido no banco
        with sm.get_conn() as conn:
            conn.execute(
                "UPDATE sessoes_ativas SET revoked_at=?, revoke_reason=? WHERE id=?",
                (sm._now(), "unidade", sid),
            )
            conn.commit()
        try:
            sm.rotate_refresh_token(refresh)
            raise AssertionError()
        except ValueError as exc:
            assert "revogada" in str(exc)


def test_rotate_refresh_token_authz_desatualizada(tmp_path):
    app = _db(tmp_path)
    import modelos.sessoes_model as sm

    with app.app_context():
        created = sm.create_session(
            "admin", channel="api", with_refresh=True, access_ttl_seconds=3600,
        )
        refresh = created["refresh_token"]
        with sm.get_conn() as conn:
            conn.execute("UPDATE usuarios SET authz_version=authz_version+1 WHERE username='admin'")
            conn.commit()
        try:
            sm.rotate_refresh_token(refresh)
            raise AssertionError()
        except ValueError as exc:
            assert "Permissoes" in str(exc) or "revogado" in str(exc)


def test_rotate_refresh_token_refresh_expirado(monkeypatch, tmp_path):
    app = _db(tmp_path)
    import modelos.sessoes_model as sm

    _real_get_conn = sm.get_conn

    with app.app_context():
        created = sm.create_session(
            "admin", channel="api", with_refresh=True, access_ttl_seconds=3600,
        )
        refresh = created["refresh_token"]
    with sm.get_conn() as conn:
        conn.execute("UPDATE sessoes_refresh SET expires_at='2000-01-01T00:00:00'")
        conn.commit()
    with app.app_context():
        try:
            sm.rotate_refresh_token(refresh)
            raise AssertionError()
        except ValueError as exc:
            assert "expirado" in str(exc)


def test_rotate_refresh_token_lastrowid_falsy(monkeypatch, tmp_path):
    app = _db(tmp_path)
    import modelos.sessoes_model as sm

    real_get_conn = sm.get_conn

    class _ProxyConn:
        def __init__(self, real_conn):
            self._real = real_conn

        def __getattr__(self, name):
            return getattr(self._real, name)

        def execute(self, sql, params=()):
            if sql.strip().upper().startswith("INSERT INTO SESSOES_REFRESH"):
                class _FakeCur:
                    lastrowid = None

                return _FakeCur()
            return self._real.execute(sql, params)

    def _conn():
        ctx = real_get_conn()
        real_conn = ctx.__enter__()
        proxy = _ProxyConn(real_conn)

        class _Wrapper:
            def __enter__(self_):
                return proxy

            def __exit__(self_, exc_type, exc, tb):
                return ctx.__exit__(exc_type, exc, tb)

        return _Wrapper()

    with app.app_context():
        created = sm.create_session(
            "admin", channel="api", with_refresh=True, access_ttl_seconds=3600,
        )
        refresh = created["refresh_token"]
        monkeypatch.setattr(sm, "get_conn", _conn)
        try:
            sm.rotate_refresh_token(refresh)
            raise AssertionError()
        except RuntimeError:
            pass


def test_cleanup_expired_sessions_revoga_access(tmp_path):
    app = _db(tmp_path)
    import modelos.sessoes_model as sm

    with app.app_context():
        sm.create_session(
            "admin", channel="api", with_refresh=True, access_ttl_seconds=-10000,
        )
        result = sm.cleanup_expired_sessions()
    assert result["sessoes_access_expiradas"] >= 1
