"""Cobertura de servicos/demo_service.py com base exclusivamente sintetica."""

import os
import sys
import tempfile
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _fast_generate_password_hash(password, method="pbkdf2:sha256:1", salt_length=None):
    """Versão rápida de generate_password_hash para testes (usa 1 iteração)."""
    from werkzeug.security import generate_password_hash as _orig
    # pbkdf2:sha256:1 requer salt_length > 0; scrypt default é None
    if method == "pbkdf2:sha256:1" and salt_length is None:
        salt_length = 16
    return _orig(password, method=method, salt_length=salt_length)


def _paths(tmp):
    root = os.path.join(tmp, "demo-root")
    db = os.path.join(root, "demo.db")
    return root, db


def test_demo_disabled_e_parse_datetime(monkeypatch):
    monkeypatch.delenv("FOLHA_PONTO_DEMO_MODE", raising=False)
    from servicos import demo_service

    assert demo_service.seed_demo_data_if_enabled() is False
    try:
        demo_service.seed_demo_data()
        raise AssertionError("esperava RuntimeError")
    except RuntimeError:
        pass
    assert demo_service._parse_demo_datetime("not-a-date") is None


def test_demo_seed_expiry_force_and_invalid_path(monkeypatch):
    tmp = tempfile.mkdtemp()
    root, db = _paths(tmp)
    os.makedirs(root, exist_ok=True)

    from nucleo.database import get_conn, set_db_path_for_testing
    from tests._model_db import copy_model_to

    copy_model_to(db)
    set_db_path_for_testing(db)
    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", root)
    monkeypatch.setenv("FOLHA_PONTO_DEMO_DB", db)
    monkeypatch.setenv("FOLHA_PONTO_DEMO_PASSWORD", os.environ["FOLHA_PONTO_SENHA_DEMO_TESTE"])
    # Acelera hashing de senha nos testes de seed demo (scrypt -> pbkdf2:sha256:1)
    monkeypatch.setattr(
        "servicos.demo_service.generate_password_hash", _fast_generate_password_hash
    )

    from servicos import demo_service

    r = demo_service.seed_demo_data_if_enabled()
    assert r and r["username"] == "demo_admin"
    assert r["password"] == os.environ["FOLHA_PONTO_SENHA_DEMO_TESTE"]

    with get_conn() as conn:
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("funcionarios", "registros_ponto", "usuarios", "vales")
        }
        meta = conn.execute(
            "SELECT seed_version, credential_issued_at, credential_expires_at FROM demo_seed_meta"
        ).fetchone()
    assert all(v > 0 for v in counts.values())
    assert meta["seed_version"] == demo_service.DEMO_SEED_VERSION

    # Mesma versao com credencial valida nao represa os dados.
    assert demo_service.seed_demo_data_if_enabled() is False

    # Credencial vencida deve gerar nova senha sem limpar a base.
    with get_conn() as conn:
        conn.execute(
            "UPDATE demo_seed_meta SET credential_expires_at=? WHERE id=1",
            ((datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds"),),
        )
        conn.commit()
    r2 = demo_service.seed_demo_data_if_enabled()
    assert r2 and r2["username"] == "demo_admin"
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM funcionarios").fetchone()[0] == counts["funcionarios"]

    # force=True refaz o seed e cria outra senha (ambiente controlado).
    r3 = demo_service.seed_demo_data(force=True)
    assert r3 and r3["username"] == "demo_admin"

    # Caminho fora da raiz demo e recusado antes de qualquer limpeza.
    outside = os.path.join(tmp, "outside.db")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_DB", outside)
    try:
        demo_service.seed_demo_data(force=True)
        raise AssertionError("esperava RuntimeError")
    except RuntimeError:
        pass


def test_demo_legacy_meta_clear_cleanup_e_calendario(monkeypatch):
    tmp = tempfile.mkdtemp()
    root, db = _paths(tmp)
    os.makedirs(root, exist_ok=True)

    from nucleo.database import get_conn, set_db_path_for_testing
    from tests._model_db import copy_model_to

    copy_model_to(db)
    set_db_path_for_testing(db)
    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", root)
    monkeypatch.setenv("FOLHA_PONTO_DEMO_DB", db)
    monkeypatch.setenv("FOLHA_PONTO_DEMO_PASSWORD", os.environ["FOLHA_PONTO_SENHA_DEMO_TESTE"])
    # Acelera hashing de senha nos testes de seed demo (scrypt -> pbkdf2:sha256:1)
    monkeypatch.setattr(
        "servicos.demo_service.generate_password_hash", _fast_generate_password_hash
    )

    from servicos import demo_service

    with get_conn() as conn:
        conn.execute("DROP TABLE IF EXISTS demo_seed_meta")
        conn.execute(
            "CREATE TABLE demo_seed_meta (id INTEGER PRIMARY KEY, seed_version TEXT, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        conn.commit()
    r = demo_service.seed_demo_data(force=True)
    assert r["username"] == "demo_admin"

    class FakeDate(date):
        @classmethod
        def today(cls):
            # Mês fixo com os dias 3 e 17 úteis: as faltas da demonstração caem neles.
            return date(2026, 3, 31)

    monkeypatch.setattr(demo_service, "date", FakeDate)
    r = demo_service.seed_demo_data(force=True)
    assert r["username"] == "demo_admin"
    with get_conn() as conn:
        faltas = conn.execute(
            "SELECT data FROM registros_ponto WHERE status_dia='Falta' ORDER BY data"
        ).fetchall()
    assert [linha["data"] for linha in faltas] == ["2026-03-03", "2026-03-17"]

    # Falha de DROP/DELETE individual e ignorada pelo limpador.
    with get_conn() as conn:
        conn.execute("DROP TABLE IF EXISTS alertas_analytics")
        demo_service._clear_demo_data(conn)

    # Usuario demo sumido: a emissao de nova credencial falha explicitamente.
    with get_conn() as conn:
        conn.execute("DELETE FROM demo_seed_meta WHERE id=1")
        conn.execute(
            "INSERT INTO demo_seed_meta(id, seed_version, credential_issued_at, credential_expires_at) VALUES (1, ?, '', '')",
            (demo_service.DEMO_SEED_VERSION,),
        )
        conn.execute("DELETE FROM usuarios WHERE username='demo_admin'")
        conn.commit()
    try:
        demo_service.seed_demo_data(force=False)
        raise AssertionError("esperava RuntimeError")
    except RuntimeError:
        pass


class _FakeCursor:
    def __init__(self, lastrowid=None, rows=None):
        self.lastrowid = lastrowid
        self.rows = rows if rows is not None else []

    def fetchall(self):
        return self.rows


class _FakeConnection:
    def __init__(self, admin_lastrowid=1, employee_lastrowid=1):
        self.admin_lastrowid = admin_lastrowid
        self.employee_lastrowid = employee_lastrowid

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def execute(self, sql, params=None):
        if "INSERT INTO usuarios" in sql and "'admin'" in sql:
            return _FakeCursor(self.admin_lastrowid)
        if "INSERT INTO usuarios" in sql and "'padrao'" in sql:
            return _FakeCursor(self.employee_lastrowid)
        if "FROM usuario_permissoes" in sql:
            return _FakeCursor(rows=[])
        return _FakeCursor(1)

    def executemany(self, sql, params):
        return None

    def commit(self):
        return None


def test_seed_usuarios_falhas_internas_sao_explicitas(monkeypatch):
    from servicos import demo_service

    monkeypatch.setattr(demo_service, "sign_user", lambda *_a, **_k: None)
    monkeypatch.setattr(demo_service, "sign_permission", lambda *_a, **_k: None)

    monkeypatch.setattr(
        demo_service,
        "get_conn",
        lambda: _FakeConnection(admin_lastrowid=None, employee_lastrowid=1),
    )
    try:
        demo_service._seed_usuarios({"Funcionario": 1}, os.environ["FOLHA_PONTO_SENHA_DEMO_TESTE"])
        raise AssertionError("admin sem lastrowid deveria falhar")
    except RuntimeError as exc:
        assert "demo administrador" in str(exc)

    monkeypatch.setattr(
        demo_service,
        "get_conn",
        lambda: _FakeConnection(admin_lastrowid=1, employee_lastrowid=None),
    )
    try:
        demo_service._seed_usuarios({"Funcionario": 1}, os.environ["FOLHA_PONTO_SENHA_DEMO_TESTE"])
        raise AssertionError("funcionario sem lastrowid deveria falhar")
    except RuntimeError as exc:
        assert "usuario demo" in str(exc)
