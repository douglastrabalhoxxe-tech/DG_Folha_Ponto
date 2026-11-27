"""Cobertura direta de nucleo/database.py — validacao de caminhos e demo."""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ["FOLHA_PONTO_ALLOWED_PATH_ROOTS"] = os.pathsep.join(
    list(
        dict.fromkeys(
            [
                "/tmp",
                os.getcwd(),
                tempfile.gettempdir(),
                str(Path(tempfile.gettempdir()).parent),
                str(Path(os.environ["TMPDIR"]).parent) if os.getenv("TMPDIR") else "",
            ]
        )
    )
)


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


# ============================================================================
# A) Helpers puros
# ============================================================================

def test_ensure_parent_dir_memory_e_arquivo(tmp_path):
    from nucleo.database import _ensure_parent_dir

    _ensure_parent_dir(None)
    _ensure_parent_dir(":memory:")
    alvo = tmp_path / "sub" / "db.db"
    _ensure_parent_dir(str(alvo))
    assert alvo.parent.is_dir()


def test_approved_path_roots_default(monkeypatch):
    from nucleo import database as db

    monkeypatch.delenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", raising=False)
    roots = db._approved_path_roots()
    assert roots
    assert all(hasattr(r, "resolve") for r in roots)


def test_approved_path_roots_custom(monkeypatch):
    from nucleo import database as db

    monkeypatch.setenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", os.pathsep.join(["/tmp/amostra-a", "/tmp/amostra-b"]))
    roots = db._approved_path_roots()
    assert len(roots) == 2


def test_validate_managed_path_memory():
    from nucleo.database import validate_managed_path

    assert validate_managed_path(":memory:", kind="database") == ":memory:"


def test_validate_managed_path_vazio():
    from nucleo.database import validate_managed_path

    try:
        validate_managed_path("", kind="database")
        raise AssertionError()
    except ValueError:
        pass


def test_validate_managed_path_diretorio_como_banco(tmp_path):
    from nucleo.database import validate_managed_path

    dire = tmp_path / "pasta"
    dire.mkdir()
    try:
        validate_managed_path(str(dire), kind="database")
        raise AssertionError()
    except ValueError as exc:
        assert "arquivo" in str(exc)


def test_resolve_operational_db_path_default(monkeypatch, tmp_path):
    from nucleo import database as db

    monkeypatch.delenv("FOLHA_PONTO_DB", raising=False)
    monkeypatch.setattr(db, "_CONFIG_PATH", str(tmp_path / "sem-config.ini"))
    path = db._resolve_operational_db_path()
    assert path


def test_resolve_operational_db_path_config(monkeypatch, tmp_path):
    ini = tmp_path / "teste.ini"
    ini.write_text(
        f"[database]\npath = {tmp_path / 'db-pelo-config.db'}\n",
        encoding="utf-8",
    )
    from nucleo import database as db

    monkeypatch.delenv("FOLHA_PONTO_DB", raising=False)
    monkeypatch.setattr(db, "_CONFIG_PATH", str(ini))
    path = db._resolve_operational_db_path()
    assert path.endswith("db-pelo-config.db")


def test_resolve_backup_dir_config(monkeypatch, tmp_path):
    ini = tmp_path / "teste.ini"
    ini.write_text(
        f"[backup]\npath = {tmp_path / 'backup-pelo-config'}\n",
        encoding="utf-8",
    )
    from nucleo import database as db

    monkeypatch.delenv("FOLHA_PONTO_BACKUP_DIR", raising=False)
    monkeypatch.setattr(db, "_CONFIG_PATH", str(ini))
    path = db._resolve_backup_dir(str(tmp_path / "qualquer.db"))
    assert "backup-pelo-config" in path


def test_resolve_backup_dir_memory(monkeypatch):
    from nucleo import database as db

    monkeypatch.delenv("FOLHA_PONTO_BACKUP_DIR", raising=False)
    monkeypatch.setattr(db, "_CONFIG_PATH", "/tmp/inexistente-backup.ini")
    path = db._resolve_backup_dir(":memory:")
    assert path


def test_get_current_paths_sem_cache(monkeypatch):
    from nucleo import database as db

    monkeypatch.setattr(db, "_active_db_path", None)
    monkeypatch.setattr(db, "_backup_dir", None)
    path = db.get_current_db_path()
    assert path
    monkeypatch.setattr(db, "_backup_dir", None)
    backup = db.get_current_backup_dir()
    assert backup


# ============================================================================
# B) Demo path validation
# ============================================================================

def test_demo_mode_desabilitado():
    from nucleo.database import validate_demo_database_path

    try:
        validate_demo_database_path("/tmp/qualquer.db")
        raise AssertionError()
    except RuntimeError:
        pass


def test_demo_path_memory(monkeypatch, tmp_path):
    from nucleo import database as db

    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", str(tmp_path))
    monkeypatch.setenv("FOLHA_PONTO_DEMO_DB", str(tmp_path / "demo.db"))
    try:
        db.validate_demo_database_path(":memory:")
        raise AssertionError()
    except RuntimeError:
        pass


def test_demo_path_raiz_como_path(monkeypatch, tmp_path):
    from nucleo import database as db

    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", str(tmp_path))
    try:
        db.validate_demo_database_path(str(tmp_path))
        raise AssertionError()
    except RuntimeError:
        pass


def test_demo_path_operacional_coincidencia(monkeypatch, tmp_path):
    from nucleo import database as db

    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", str(tmp_path))
    monkeypatch.setenv("FOLHA_PONTO_DB", str(tmp_path / "operacional.db"))
    try:
        db.validate_demo_database_path(str(tmp_path / "operacional.db"))
        raise AssertionError()
    except RuntimeError as exc:
        assert "operacional" in str(exc)


def test_demo_root_igual_operacional(monkeypatch, tmp_path):
    from nucleo import database as db

    operacional = tmp_path / "app.db"
    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", str(operacional))
    monkeypatch.setenv("FOLHA_PONTO_DB", str(operacional))
    try:
        db.validate_demo_database_path(str(tmp_path / "outro.db"))
        raise AssertionError()
    except RuntimeError as exc:
        assert "raiz" in str(exc) or "operacional" in str(exc)


def test_demo_root_nao_diretorio(monkeypatch, tmp_path):
    from nucleo import database as db

    arquivo = tmp_path / "arquivo.txt"
    arquivo.write_text("nao é diretório", encoding="utf-8")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", str(arquivo))
    monkeypatch.setenv("FOLHA_PONTO_DB", str(tmp_path / "app.db"))
    try:
        db.validate_demo_database_path(str(arquivo / "demo.db"))
        raise AssertionError()
    except RuntimeError as exc:
        assert "não é um diretório" in str(exc) or "fora" in str(exc)


def test_resolve_default_db_path_em_demo(monkeypatch, tmp_path):
    from nucleo import database as db

    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", str(tmp_path))
    monkeypatch.setenv("FOLHA_PONTO_DEMO_DB", str(tmp_path / "demo.db"))
    db._active_db_path = str(tmp_path / "demo.db")
    assert db._resolve_default_db_path().endswith("demo.db")


def test_init_db_com_demo_mode(monkeypatch, tmp_path):
    from nucleo import database as db

    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", str(tmp_path))
    monkeypatch.delenv("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", raising=False)
    db.set_db_path_for_testing(str(tmp_path / "demo.db"))
    db.init_db()
    with db.get_conn() as conn:
        row = conn.execute("SELECT username FROM usuarios WHERE username='admin'").fetchone()
    assert row is not None


# ============================================================================
# C) Demo admin initial — primeiro boot
# ============================================================================

def test_primeiro_boot_sem_senha_sem_demo_falha(monkeypatch, tmp_path):
    from nucleo import database as db

    monkeypatch.delenv("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("FOLHA_PONTO_DEMO_MODE", raising=False)
    db.set_db_path_for_testing(str(tmp_path / "app.db"))
    try:
        db.init_db()
        raise AssertionError()
    except RuntimeError as exc:
        assert "Primeiro boot bloqueado" in str(exc)


# ============================================================================
# D) Migração de registros_ponto legado ("entrada")
# ============================================================================

def test_migrate_registros_legado_entrada(monkeypatch):
    from nucleo import migrations as mig

    monkeypatch.setattr(mig, "run_migrations", lambda conn: [])
    from nucleo import database as db

    class _Cursor:
        def __init__(self, rows):
            self.rows = rows

        def fetchall(self):
            return self.rows

        def fetchone(self):
            return self.rows[0] if self.rows else None

    class _Conn:
        def __init__(self):
            self.executadas = []

        def _curso(self, rows):
            return _Cursor(rows)

        def execute(self, sql, params=()):
            upper = sql.strip().upper()
            if upper.startswith("PRAGMA TABLE_INFO(REGISTROS_PONTO)"):
                return self._curso(
                    [
                        (0, "id", "INTEGER"),
                        (1, "entrada", "TEXT"),
                        (2, "saida", "TEXT"),
                        (3, "entrada1", "TEXT"),
                        (4, "saida1", "TEXT"),
                    ]
                )
            if "UPDATE REGISTROS_PONTO" in upper:
                self.executadas.append(sql)
            return self._curso([])

        def executemany(self, sql, params=()):
            return self._curso([])

        def executescript(self, script):
            return self._curso([])

        def commit(self):
            return None

        def rollback(self):
            return None

    conn = _Conn()
    db._migrate(conn)
    assert any("entrada1 = COALESCE" in sql for sql in conn.executadas)


# ============================================================================
# E) init_app duplo
# ============================================================================

def test_init_app_duplo_registra_uma_vez():
    from app import create_app
    from nucleo.database import init_app

    app1 = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    app2 = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    init_app(app2)
    assert app1.extensions.get("folha_ponto_database_lifecycle") is True
    assert app2.extensions.get("folha_ponto_database_lifecycle") is True


def test_resolve_backup_dir_memory_sem_validar(monkeypatch):
    from nucleo import database as db

    monkeypatch.delenv("FOLHA_PONTO_BACKUP_DIR", raising=False)
    monkeypatch.setattr(db, "_CONFIG_PATH", "/tmp/inexistente-backup2.ini")
    path = db._resolve_backup_dir(":memory:", validate=False)
    assert path


def test_resolve_backup_dir_derivado_do_db(monkeypatch):
    from nucleo import database as db

    monkeypatch.delenv("FOLHA_PONTO_BACKUP_DIR", raising=False)
    monkeypatch.setattr(db, "_CONFIG_PATH", "/tmp/inexistente-backup3.ini")
    path = db._resolve_backup_dir("/qualquer/caminho/db.db", validate=False)
    assert path.endswith("backup")
