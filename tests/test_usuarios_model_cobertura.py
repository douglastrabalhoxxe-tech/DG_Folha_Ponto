"""Cobertura direta de modelos/usuarios_model.py — helpers e fluxos sinteticos."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from tests._usuarios_vales_db import criar_app_com_banco as _db

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def test_normalize_role_invalido():
    from modelos.usuarios_model import _normalize_role

    assert _normalize_role("Admin") == "admin"
    assert _normalize_role("") == "padrao"
    try:
        _normalize_role("superadmin")
        raise AssertionError()
    except ValueError:
        pass


def test_assert_safe_admin_username_reservado():
    from modelos.usuarios_model import _assert_safe_admin_username

    assert _assert_safe_admin_username("admin", current_username="admin") == "admin"
    assert _assert_safe_admin_username("outro") == "outro"
    try:
        _assert_safe_admin_username("admin", current_username="outro")
        raise AssertionError()
    except ValueError:
        pass


def test_assert_user_integrity_statuses(tmp_path):
    import sqlite3

    from modelos import usuarios_model as um
    from nucleo import security_integrity as si

    app = _db(tmp_path)
    with app.app_context():
        um.add_usuario("integridade.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    conn = sqlite3.connect(str(tmp_path / "t.db"))
    conn.row_factory = sqlite3.Row
    row_ok = conn.execute("SELECT * FROM usuarios WHERE username='integridade.t'").fetchone()
    si.sign_user(conn, row_ok["id"])
    conn.commit()
    um._assert_user_integrity(conn.execute("SELECT * FROM usuarios WHERE username='integridade.t'").fetchone())
    # token removido: unsigned
    conn.execute("UPDATE usuarios SET integridade_hash='' WHERE username='integridade.t'")
    conn.commit()
    try:
        um._assert_user_integrity(conn.execute("SELECT * FROM usuarios WHERE username='integridade.t'").fetchone())
        raise AssertionError()
    except si.SecurityIntegrityError:
        pass
    # adulterado
    conn.execute("UPDATE usuarios SET integridade_hash='adulterado' WHERE username='integridade.t'")
    conn.commit()
    try:
        um._assert_user_integrity(conn.execute("SELECT * FROM usuarios WHERE username='integridade.t'").fetchone())
        raise AssertionError()
    except si.SecurityIntegrityError:
        pass
    conn.close()


def test_demo_credential_expired_sem_demo(monkeypatch):
    from modelos.usuarios_model import _demo_credential_expired

    monkeypatch.setattr("modelos.usuarios_model.is_demo_mode_enabled", lambda: False)

    class _Conn:
        def execute(self, sql, params=()):
            return self

        def fetchone(self):
            return None

    assert _demo_credential_expired(_Conn(), "demo_admin") is False
    assert _demo_credential_expired(_Conn(), "outro") is False


def test_demo_credential_expired_data_invalida(monkeypatch):
    from modelos.usuarios_model import _demo_credential_expired

    monkeypatch.setattr("modelos.usuarios_model.is_demo_mode_enabled", lambda: True)

    class _Conn:
        def execute(self, sql, params=()):
            class _R:
                def fetchone(self_):
                    return {"credential_expires_at": "lixo"}

            return _R()

    assert _demo_credential_expired(_Conn(), "demo_admin") is True


def test_demo_credential_expired_sem_row(monkeypatch):
    from modelos.usuarios_model import _demo_credential_expired

    monkeypatch.setattr("modelos.usuarios_model.is_demo_mode_enabled", lambda: True)

    class _Conn:
        def execute(self, sql, params=()):
            class _R:
                def fetchone(self_):
                    return None

            return _R()

    assert _demo_credential_expired(_Conn(), "demo_admin") is False


def test_add_usuario_e_login_fluxo(tmp_path):
    app = _db(tmp_path)
    from modelos import usuarios_model as um

    with app.app_context():
        fid = um.add_usuario("fluxo.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        assert fid
        # login com role invalido na criacao
        try:
            um.add_usuario("fluxo.t2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "superuser")
            raise AssertionError()
        except ValueError:
            pass
        # login ok
        result = um.verificar_login("fluxo.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], origin="unit")
        assert result is not False
        # usuario inexistente (tempo constante)
        assert um.verificar_login("inexistente.xyz", os.environ["FOLHA_PONTO_SENHA_TESTE"], origin="unit") is False
        # senha incorreta
        assert um.verificar_login("fluxo.t", "errada", origin="unit") is False


def test_change_own_password_wrong_current(tmp_path):
    app = _db(tmp_path)
    from modelos import usuarios_model as um

    with app.app_context():
        um.add_usuario("senha.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        # senha atual incorreta
        try:
            um.change_own_password("senha.t", "000", "NovaSenha9")
            raise AssertionError()
        except ValueError:
            pass
        # mesma senha
        try:
            um.change_own_password("senha.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], os.environ["FOLHA_PONTO_SENHA_TESTE"])
            raise AssertionError()
        except ValueError:
            pass
        # fluxo ok
        um.change_own_password("senha.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], "NovaSenha9")


def test_user_has_permission_assinatura(tmp_path):

    app = _db(tmp_path)
    from modelos import usuarios_model as um

    with app.app_context():
        um.add_usuario("perm.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        um.grant_permission("perm.t", "ponto.view")
        assert um.user_has_permission("perm.t", "ponto.view") is True
        um.revoke_permission("perm.t", "ponto.view")
        assert um.user_has_permission("perm.t", "ponto.view") is False


def test_grant_e_revoke_funcionam_usuario_inexistente(tmp_path):
    app = _db(tmp_path)
    from modelos import usuarios_model as um

    with app.app_context():
        try:
            um.grant_permission("sem.usuario.xyz", "ponto.view")
            raise AssertionError()
        except Exception:
            pass
        try:
            um.revoke_permission("sem.usuario.xyz", "ponto.view")
            raise AssertionError()
        except Exception:
            pass


def test_delete_usuario_admin_reservado(tmp_path):
    app = _db(tmp_path)
    from modelos import usuarios_model as um

    with app.app_context():
        try:
            um.delete_usuario_audited(1, actor="admin")
            raise AssertionError()
        except ValueError:
            pass


def test_grant_permission_duplo_assina_existente(tmp_path):
    app = _db(tmp_path)
    from modelos import usuarios_model as um

    with app.app_context():
        um.add_usuario("duplo.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        um.grant_permission("duplo.t", "ponto.view")
        # segunda vez: INSERT OR IGNORE não insere; valida readback existente
        um.grant_permission("duplo.t", "ponto.view")
        assert um.user_has_permission("duplo.t", "ponto.view") is True


def test_replace_access_policy_admin_reservado(tmp_path):
    app = _db(tmp_path)
    from modelos import usuarios_model as um

    with app.app_context():
        try:
            um.replace_access_policy(1, ["ponto.view"], actor="tester")
            raise AssertionError()
        except ValueError as exc:
            assert "admin" in str(exc)


def test_replace_access_policy_gestor_setor_exige_setor(tmp_path):
    app = _db(tmp_path)
    from modelos import usuarios_model as um

    with app.app_context():
        fid = um.add_usuario("gestor.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        try:
            um.replace_access_policy(
                fid, ["ponto.view"], profile_key="gestor_setor", actor="tester",
                scopes=[{"tipo": "global", "valor": ""}],
            )
            raise AssertionError()
        except ValueError as exc:
            assert "setor" in str(exc)
        try:
            um.replace_access_policy(
                fid, ["ponto.view"], profile_key="gestor_setor", actor="tester", scopes=[],
            )
            raise AssertionError()
        except ValueError:
            pass


def test_add_usuario_sem_lastrowid_raise_runtime(monkeypatch, tmp_path):
    import modelos.usuarios_model as um

    class _Cur:
        lastrowid = None

    class _FakeConn:
        def __init__(self):
            self._committed = False

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=()):
            return _Cur()

    monkeypatch.setattr(um, "get_conn", lambda: _FakeConn())
    try:
        um.add_usuario("sem.id", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        raise AssertionError()
    except RuntimeError:
        pass


def test_verificar_login_demo_expirado(monkeypatch, tmp_path):
    import modelos.usuarios_model as um

    app = _db(tmp_path)
    monkeypatch.setattr(um, "is_demo_mode_enabled", lambda: True)
    with app.app_context():
        um.add_usuario("demo_admin", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        from nucleo.database import get_conn

        with get_conn() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS demo_seed_meta (id INTEGER PRIMARY KEY, credential_expires_at TEXT)"
            )
            conn.execute(
                "INSERT INTO demo_seed_meta(id, credential_expires_at) VALUES (1, ?)",
                ("2000-01-01T00:00:00",),
            )
            conn.commit()
        assert um.verificar_login("demo_admin", os.environ["FOLHA_PONTO_SENHA_TESTE"], origin="unit") is False


def test_verificar_login_bloqueado_sem_origin(tmp_path):
    app = _db(tmp_path)
    import modelos.usuarios_model as um

    with app.app_context():
        um.add_usuario("lock.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        from nucleo.database import get_conn

        with get_conn() as conn:
            conn.execute(
                "UPDATE usuarios SET locked_until=? WHERE username='lock.t'",
                ("2999-01-01T00:00:00",),
            )
            from nucleo.security_integrity import sign_user

            uid = conn.execute("SELECT id FROM usuarios WHERE username='lock.t'").fetchone()[0]
            sign_user(conn, uid)
            conn.commit()
        try:
            um.verificar_login("lock.t", os.environ["FOLHA_PONTO_SENHA_TESTE"])
            raise AssertionError()
        except um.LoginBlockedError:
            pass


def test_demo_credential_expired_query_falha(monkeypatch):
    import modelos.usuarios_model as um

    monkeypatch.setattr(um, "is_demo_mode_enabled", lambda: True)

    class _BoomConn:
        def execute(self, sql, params=()):
            raise RuntimeError("db down")

    assert um._demo_credential_expired(_BoomConn(), "demo_admin") is False


def test_replace_permissions_insert_ignore_lastrowid_falsy(monkeypatch, tmp_path):
    app = _db(tmp_path)

    import modelos.usuarios_model as um

    with app.app_context():
        um.add_usuario("ignore.t", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")

    real_get_conn = um.get_conn

    class _ProxyConn:
        def __init__(self, real_conn):
            self._real = real_conn

        def __getattr__(self, name):
            return getattr(self._real, name)

        def execute(self, sql, params=()):
            if "INSERT OR IGNORE INTO usuario_permissoes" in sql:
                cur = self._real.execute(sql, params)
                real_lastrowid = getattr(cur, "lastrowid", None)
                if real_lastrowid:
                    class _Cur:
                        lastrowid = None

                    _Cur().lastrowid = None
                    # devolve cursor com lastrowid falsy mas linha existente
                    class _FakeCur:
                        lastrowid = None

                    return _FakeCur()
                return cur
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

    monkeypatch.setattr(um, "get_conn", _conn)
    with app.app_context():
        normalized = um.replace_permissions("ignore.t", ["ponto.view"])
        assert normalized == ["ponto.view"]
