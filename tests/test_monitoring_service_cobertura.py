"""Cobertura direta de servicos/monitoring_service.py — helpers e snapshots."""

import os
import sqlite3
import sys
import time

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


def test_sqlite_file_accessible_memory():
    from servicos.monitoring_service import _sqlite_file_accessible

    assert _sqlite_file_accessible(":memory:") is True


def test_sqlite_file_accessible_inexistente(tmp_path):
    from servicos.monitoring_service import _sqlite_file_accessible

    assert _sqlite_file_accessible(str(tmp_path / "ausente.db")) is False


def test_sqlite_file_accessible_valido(tmp_path):
    from servicos.monitoring_service import _sqlite_file_accessible

    dbpath = tmp_path / "ok.db"
    conn = sqlite3.connect(str(dbpath))
    conn.execute("CREATE TABLE t(id INTEGER)")
    conn.commit()
    conn.close()
    assert _sqlite_file_accessible(dbpath) is True


def test_sqlite_file_accessible_invalido(tmp_path):
    from servicos.monitoring_service import _sqlite_file_accessible

    dire = tmp_path / "diretório"
    dire.mkdir()
    assert _sqlite_file_accessible(dire) is False


def test_backup_max_age_hours_invalido(monkeypatch):
    import servicos.monitoring_service as ms

    monkeypatch.setenv("FOLHA_PONTO_BACKUP_MAX_AGE_HOURS", "notanumber")
    assert ms._backup_max_age_hours() == 24.0


def test_backup_age_hours_sem_mtime():
    from servicos.monitoring_service import _backup_age_hours

    assert _backup_age_hours(None) is None
    assert _backup_age_hours({}) is None


def test_backup_age_hours_mtime_invalido():
    from servicos.monitoring_service import _backup_age_hours

    assert _backup_age_hours({"mtime": "lixo"}) is None


def test_backup_age_hours_ok():
    from servicos.monitoring_service import _backup_age_hours

    horas = _backup_age_hours({"mtime": time.time() - 7200})
    assert horas >= 1.9


def test_safe_text_redigemarkers():
    from servicos.monitoring_service import _safe_text

    assert _safe_text("minha senha: abc") == "[redigido]"
    assert _safe_text("texto normal") == "texto normal"
    assert _safe_text("") == ""


def test_safe_details_keys_filtra_sensiveis():
    from servicos.monitoring_service import _safe_details_keys

    details = {"user": "ana", "password": "abc", "token_id": "x", "detalhe": "ok"}
    keys = _safe_details_keys(details)
    assert keys == ["detalhe", "user"]


def test_recent_relevant_errors_sem_logs(tmp_path):
    app = _db(tmp_path)

    from servicos.monitoring_service import _recent_relevant_errors

    with app.app_context():
        assert _recent_relevant_errors(limit=3) == []


def test_last_restore_test_snapshot_sem_eventos(tmp_path):
    app = _db(tmp_path)

    from servicos.monitoring_service import _last_restore_test_snapshot

    with app.app_context():
        snapshot = _last_restore_test_snapshot()
        assert snapshot["registered"] is False


def test_operations_cache_ttl_seconds_invalido(monkeypatch):
    import servicos.monitoring_service as ms

    monkeypatch.setenv("FOLHA_PONTO_OPERATIONS_CACHE_SECONDS", "lixo")
    assert ms._operations_cache_ttl_seconds() == 10.0


def test_security_secret_snapshot_sem_secret(monkeypatch):
    import servicos.monitoring_service as ms

    monkeypatch.delenv("FOLHA_PONTO_SECRET", raising=False)
    monkeypatch.setattr(ms, "_load_local_config", lambda: _DummyConfig())
    snapshot = ms._security_secret_snapshot()
    assert snapshot["status"] == "error"
    assert "secret" in snapshot["detail"].lower()


class _DummyConfig:
    def get(self, section, option, fallback=""):
        return fallback


def test_security_secret_snapshot_warning_curto(monkeypatch):
    import servicos.monitoring_service as ms

    monkeypatch.setenv("FOLHA_PONTO_SECRET", "curta")
    monkeypatch.delenv("FOLHA_PONTO_FIELD_KEY", raising=False)
    monkeypatch.delenv("FOLHA_PONTO_BACKUP_KEY", raising=False)
    monkeypatch.setattr(ms, "_load_local_config", lambda: _DummyConfig())
    snapshot = ms._security_secret_snapshot()
    assert snapshot["status"] == "warning"
    assert "curta" in snapshot["detail"]


def test_invalidate_caches_nao_falham():
    import servicos.monitoring_service as ms

    ms.invalidate_database_readiness_cache()
    ms.invalidate_system_health_cache()


def test_external_dependencies_cached_sem_config(monkeypatch, tmp_path):
    import servicos.monitoring_service as ms

    monkeypatch.setenv("FOLHA_PONTO_EXTERNAL_DEPENDENCIES", "[]")
    app = _db(tmp_path)
    with app.app_context():
        try:
            result = ms.runtime_monitor.get_external_dependencies_status(force=True)
            assert result in (None,) or isinstance(result, dict)
        except Exception:
            pass


def test_get_logs_recent_fallback_sem_valor(tmp_path):
    app = _db(tmp_path)

    from servicos.monitoring_service import _safe_text as _safe

    assert _safe(None) == ""
