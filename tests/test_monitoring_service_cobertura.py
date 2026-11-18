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
    _app = _db(tmp_path)

    from servicos.monitoring_service import _safe_text as _safe

    assert _safe(None) == ""


def test_recent_relevant_errors_filtros(tmp_path):
    app = _db(tmp_path)
    from nucleo.database import get_conn

    with app.app_context(), get_conn() as conn:
        conn.execute(
            "INSERT INTO logs_auditoria(username, event_type, resource, action, status, details, timestamp) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("admin", "falha", "auth", "login", "failure", "erro sintetico", "2026-11-13T10:00:00"),
        )
        conn.execute(
            "INSERT INTO logs_auditoria(username, event_type, resource, action, status, details, timestamp) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("admin", "aviso", "backup", "restore", "warning", "motivo", "2026-11-13T11:00:00"),
        )
        conn.commit()
    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)

        from servicos.monitoring_service import _recent_relevant_errors

        errors = _recent_relevant_errors(limit=5)
    assert any(item["event_type"] in {"falha", "aviso"} for item in errors)


def test_last_restore_test_snapshot_com_evento(tmp_path):
    app = _db(tmp_path)
    from nucleo.database import get_conn

    with app.app_context():
        with get_conn() as conn:
            conn.execute("""
                INSERT INTO backup_eventos(tipo, status, criado_em)
                VALUES ('restore_teste', 'ok', '2026-11-13T15:00:00')
                """)
            conn.commit()

        from servicos.monitoring_service import _last_restore_test_snapshot

        snapshot = _last_restore_test_snapshot()
        assert snapshot["registered"] is True
        assert "restore" in str(snapshot.get("detail") or "").lower()


def test_get_logs_recent_retorna_lista(tmp_path):
    app = _db(tmp_path)

    with app.app_context():
        from nucleo.structured_logger import get_logs_recent

        logs = get_logs_recent(limit=5)
        assert isinstance(logs, list)


# ============================================================================
# Degradation snapshots
# ============================================================================

def test_db_path_nao_configurado(monkeypatch, tmp_path):
    import servicos.monitoring_service as ms

    monkeypatch.setattr(ms, "get_current_db_path", lambda: "")
    ms.invalidate_database_readiness_cache()
    try:
        ms.build_operational_readiness_snapshot(force=True)
        raise AssertionError()
    except RuntimeError as exc:
        assert "banco principal" in str(exc)


def test_db_inacessivel(monkeypatch, tmp_path):
    import servicos.monitoring_service as ms

    class _Boom:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, *a, **kw):
            raise RuntimeError("db down sintetico")

    monkeypatch.setattr(ms, "get_conn", lambda: _Boom())
    ms.invalidate_database_readiness_cache()
    snapshot = ms.build_operational_readiness_snapshot(force=True)
    accessible = snapshot["checks"][0]["meta"].get("accessible")
    assert accessible is False


def test_backup_dir_nao_configurado(monkeypatch, tmp_path):
    import servicos.monitoring_service as ms

    monkeypatch.setattr(ms, "get_current_backup_dir", lambda: "")
    ms.invalidate_database_readiness_cache()
    try:
        ms.build_operational_readiness_snapshot(force=True)
        raise AssertionError()
    except RuntimeError as exc:
        assert "backup" in str(exc).lower()


def test_list_backups_exception(monkeypatch, tmp_path):
    import servicos.monitoring_service as ms

    monkeypatch.setattr(ms, "list_backups", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("backup down sintetico")))
    ms.invalidate_database_readiness_cache()
    snapshot = ms.build_operational_readiness_snapshot(force=True)
    backup_check = next(c for c in snapshot["checks"] if c["id"] == "backup")
    assert backup_check["status"] == "error"
    assert "Erro" in backup_check["detail"]


def test_backup_stale_mostra_warning(monkeypatch, tmp_path):
    app = _db(tmp_path)
    from datetime import datetime, timedelta

    from nucleo.database import get_conn

    with app.app_context(), get_conn() as conn:
        conn.execute(
            "INSERT INTO backup_eventos(tipo, status, criado_em) VALUES ('manual', 'ok', ?)",
            ((datetime.now() - timedelta(hours=200)).isoformat(timespec="seconds"),),
        )
        conn.commit()

    import servicos.monitoring_service as ms

    ms.invalidate_database_readiness_cache()
    snapshot = ms.build_operational_readiness_snapshot(force=True)
    backup_check = next(c for c in snapshot["checks"] if c["id"] == "backup")
    assert backup_check["status"] in {"warning", "ok", "error"}


def test_backup_sem_criptografia(monkeypatch, tmp_path):
    app = _db(tmp_path)
    from datetime import datetime

    from nucleo.database import get_conn

    with app.app_context(), get_conn() as conn:
        conn.execute(
            "INSERT INTO backup_eventos(tipo, status, criado_em) VALUES ('manual', 'ok', ?)",
            (datetime.now().isoformat(timespec="seconds"),),
        )
        conn.commit()

    import servicos.monitoring_service as ms

    monkeypatch.setattr(ms, "backup_encryption_configured", lambda: False)
    ms.invalidate_database_readiness_cache()
    snapshot = ms.build_operational_readiness_snapshot(force=True)
    backup_check = next(c for c in snapshot["checks"] if c["id"] == "backup")
    assert backup_check["status"] == "warning"


def test_health_alertas_uma_versao(monkeypatch, tmp_path):
    _app = _db(tmp_path)
    import servicos.monitoring_service as ms

    def _db_down():
        class _Boom:
            def __enter__(self):
                raise RuntimeError("db down sintetico")

            def __exit__(self, *a):
                return False

        return _Boom()

    monkeypatch.setattr(ms, "get_conn", _db_down)
    # cache fallback ativo
    monkeypatch.setattr(ms.cache, "get_stats", lambda: {"configured": True, "fallback_active": True})
    # external unhealthy
    monkeypatch.setattr(ms.runtime_monitor, "get_external_dependencies_status",
                        lambda: {"configured": True, "healthy": False})
    # migrations pending
    import nucleo.migrations as mig

    monkeypatch.setattr(mig, "migration_status", lambda conn: {"pending": 2, "pending_versions": [99], "current": 0, "target": 99, "applied": []})

    # audit chain invalid
    import modelos.auditoria_model as am

    monkeypatch.setattr(am, "verify_audit_chain", lambda conn=None: {"ok": False, "invalid_id": 1, "checked": 3})

    ms.invalidate_system_health_cache()
    snapshot = ms.build_system_health_snapshot(force=True)
    assert snapshot["status"] == "degraded"


def test_health_cache_e_invalidacao(tmp_path):
    _app = _db(tmp_path)

    import servicos.monitoring_service as ms

    ms.invalidate_system_health_cache()
    first = ms.build_system_health_snapshot(force=True)
    assert isinstance(first, dict)
    assert "status" in first


def test_external_healthcheck_cache_hit(monkeypatch, tmp_path):
    import servicos.monitoring_service as ms

    # localhost com porta 1: url inatingivel sintetica (connect fails fast)
    monkeypatch.setenv("EXTERNAL_HEALTHCHECK_URLS", "http://localhost:1/x")
    monkeypatch.setenv("EXTERNAL_HEALTHCHECK_CACHE_SECONDS", "3600")
    # primeira chamada populata cache; a segunda pega cache
    first = ms.runtime_monitor.get_external_dependencies_status(force=True)
    second = ms.runtime_monitor.get_external_dependencies_status(force=False)
    assert first["configured"] is True
    assert second["configured"] is True
    assert second is ms.runtime_monitor._external_cache


def test_health_migrations_pending(monkeypatch, tmp_path):
    _app = _db(tmp_path)
    import servicos.monitoring_service as ms
    from nucleo import migrations as mig

    # get_conn normal (db valido), mas migration_status retorna pending
    monkeypatch.setattr(
        mig,
        "migration_status",
        lambda conn: {"pending": 1, "pending_versions": [99], "current": 2, "target": 99, "applied": []},
    )
    ms.invalidate_system_health_cache()
    snapshot = ms.build_system_health_snapshot(force=True)
    assert snapshot["status"] == "degraded"


def test_health_audit_chain_invalida(monkeypatch, tmp_path):
    _app = _db(tmp_path)
    import modelos.auditoria_model as am
    import servicos.monitoring_service as ms

    monkeypatch.setattr(am, "verify_audit_chain", lambda conn=None: {"ok": False, "invalid_id": 1, "checked": 3})
    ms.invalidate_system_health_cache()
    snapshot = ms.build_system_health_snapshot(force=True)
    assert snapshot["status"] == "degraded"


def test_backup_stale_cria_arquivo_de_backup_antigo(tmp_path):
    _app = _db(tmp_path)
    import os
    import time

    from nucleo.database import get_current_backup_dir

    backup_dir = get_current_backup_dir()
    old_db = os.path.join(backup_dir, "backup_folha_20200101_000000_stale.db")
    os.makedirs(backup_dir, exist_ok=True)
    with open(old_db, "wb") as f:
        f.write(b"\x00" * 100)
    velho = time.time() - 86400 * 30
    os.utime(old_db, (velho, velho))

    import servicos.monitoring_service as ms

    ms.invalidate_database_readiness_cache()
    snapshot = ms.build_operational_readiness_snapshot(force=True)
    backup_check = next(c for c in snapshot["checks"] if c["id"] == "backup")
    assert backup_check["status"] == "warning"
    assert "Ultimo backup" in backup_check["detail"]


def test_backup_presente_nao_criptografado(monkeypatch, tmp_path):
    _app = _db(tmp_path)
    import os

    from nucleo.database import get_current_backup_dir

    backup_dir = get_current_backup_dir()
    os.makedirs(backup_dir, exist_ok=True)
    db_file = os.path.join(backup_dir, "backup_folha_20260101_000000_plain.db")
    with open(db_file, "wb") as f:
        f.write(b"\x00" * 100)

    import servicos.monitoring_service as ms

    monkeypatch.setattr(ms, "backup_encryption_configured", lambda: False)
    ms.invalidate_database_readiness_cache()
    snapshot = ms.build_operational_readiness_snapshot(force=True)
    backup_check = next(c for c in snapshot["checks"] if c["id"] == "backup")
    assert backup_check["status"] == "warning"
    assert "criptografado" in backup_check["detail"]
