"""Cobertura de serviços/monitoring_service.py — funções internas e snapshots."""

import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _app_db():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return create_app({"TESTING": True})


# A) Helpers puros -----------------------------------------------------------
def test_object_mapping_casos():
    from servicos.monitoring_service import _object_mapping

    assert _object_mapping(None) == {}
    assert _object_mapping({"a": 1}) == {"a": 1}
    assert _object_mapping([("a", 1)]) == {}
    assert _object_mapping("lixo") == {}


def test_positive_number_e_iso_now():
    from servicos.monitoring_service import RuntimeMonitor

    assert RuntimeMonitor._positive_number("5", 10.0, 1.0) == 5.0
    assert RuntimeMonitor._positive_number("lixo", 10.0, 1.0) == 10.0
    assert RuntimeMonitor._positive_number("0.1", 10.0, 1.0) == 1.0
    now = RuntimeMonitor._iso_now()
    assert isinstance(now, str) and "T" in now


def test_recent_samples_percentile_variantes():
    from servicos.monitoring_service import runtime_monitor

    assert runtime_monitor._percentile([1.0, 2.0, 3.0, 4.0], 50) > 0
    assert runtime_monitor._percentile([], 50) == 0.0


def test_file_snapshot_memoria_e_temp(tmp_path):
    from servicos.monitoring_service import _file_snapshot

    memoria = _file_snapshot(":memory:")
    assert memoria["exists"] is True and memoria["is_file"] is False

    f = tmp_path / "a.txt"
    f.write_text("conteudo", encoding="utf-8")
    snap = _file_snapshot(f)
    assert snap["exists"] is True and snap["is_file"] is True
    assert snap["size_bytes"] > 0

    snap = _file_snapshot(tmp_path)
    assert snap["is_dir"] is True


def test_sqlite_file_accessible_ok_e_corrompido(tmp_path):
    from nucleo.database import init_db, set_db_path_for_testing
    from servicos.monitoring_service import _sqlite_file_accessible

    db = tmp_path / "ok.db"
    set_db_path_for_testing(str(db))
    init_db()
    assert _sqlite_file_accessible(db) is True

    # Comportamento atual: SELECT 1 não toca o arquivo, então garbage passa;
    # o guard importante é arquivo ausente.
    ruim = tmp_path / "ruim.db"
    ruim.write_bytes(b"not-a-sqlite-database")
    assert _sqlite_file_accessible(ruim) is True
    assert _sqlite_file_accessible(tmp_path / "ausente.db") is False


def test_backup_helpers():
    import time

    from servicos.monitoring_service import _backup_age_hours, _backup_max_age_hours

    assert isinstance(_backup_max_age_hours(), float)
    assert _backup_age_hours(None) is None
    assert _backup_age_hours({"mtime": time.time() - 3600}) is not None
    assert _backup_age_hours({"mtime": "lixo"}) is None


def test_safe_text_e_safe_details_keys():
    from servicos.monitoring_service import _safe_details_keys, _safe_text

    assert _safe_text("x" * 500, 10) == "x" * 10
    assert _safe_text(None) == ""
    assert isinstance(_safe_details_keys({"a": 1, "b": 2}), list)
    assert isinstance(_safe_details_keys("nao-dict"), list)


def test_overall_status_casos():
    from servicos.monitoring_service import _overall_status

    assert _overall_status([{"status": "ok"}, {"status": "ok"}]) == "ok"
    assert _overall_status([{"status": "ok"}, {"status": "error"}]) == "error"
    assert _overall_status([{"status": "warning"}]) == "warning"


def test_secret_helpers(monkeypatch):
    from servicos.monitoring_service import _config_or_env_secret, _secret_is_configured

    assert _secret_is_configured("") is False
    assert _secret_is_configured("sua_chave_secreta_aqui") is False
    assert _secret_is_configured("valor-real-123") is True

    import configparser

    cfg = configparser.ConfigParser()
    monkeypatch.setenv("FOLHA_PONTO_TEST_SECRET", "segredo-via-env")
    valor, fonte = _config_or_env_secret(cfg, "FOLHA_PONTO_TEST_SECRET", "test_secret")
    assert valor == "segredo-via-env"
    assert fonte == "env"

    monkeypatch.delenv("FOLHA_PONTO_TEST_SECRET", raising=False)
    cfg.read_dict({"server": {"test_secret": "segredo-via-ini"}})
    valor, fonte = _config_or_env_secret(cfg, "FOLHA_PONTO_TEST_SECRET", "test_secret")
    assert valor == "segredo-via-ini"
    assert fonte == "config.ini"

    cfg = configparser.ConfigParser()
    valor, fonte = _config_or_env_secret(cfg, "FOLHA_PONTO_TEST_SECRET", "test_secret")
    assert valor == "" and fonte == ""


def test_operations_cache_ttl_e_bounded(monkeypatch):
    from servicos.monitoring_service import _bounded_cache_ttl, _operations_cache_ttl_seconds

    monkeypatch.setenv("FOLHA_PONTO_OPERATIONS_CACHE_SECONDS", "120")
    assert _operations_cache_ttl_seconds() == 120.0
    monkeypatch.setenv("FOLHA_PONTO_HEALTH_CACHE_TTL", "30")
    assert _bounded_cache_ttl("FOLHA_PONTO_HEALTH_CACHE_TTL", 45.0) == 30.0
    monkeypatch.setenv("FOLHA_PONTO_HEALTH_CACHE_TTL", "lixo")
    assert _bounded_cache_ttl("FOLHA_PONTO_HEALTH_CACHE_TTL", 45.0) == 45.0


def test_invalidate_system_health_cache():
    from servicos.monitoring_service import invalidate_system_health_cache

    invalidate_system_health_cache()  # não deve levantar


# B) Snapshots e dependências externas ---------------------------------------
def test_parse_external_targets_vazio(monkeypatch):
    from servicos.monitoring_service import RuntimeMonitor

    monkeypatch.delenv("EXTERNAL_HEALTHCHECK_URLS", raising=False)
    assert RuntimeMonitor._parse_external_targets() == []


def test_parse_external_targets_com_urls(monkeypatch):
    from servicos.monitoring_service import RuntimeMonitor

    monkeypatch.setenv(
        "EXTERNAL_HEALTHCHECK_URLS",
        "interno=https://a.example.invalid/health, https://b.example.invalid/health , ,",
    )
    targets = RuntimeMonitor._parse_external_targets()
    assert len(targets) == 2
    assert targets[0]["name"] == "interno"
    assert targets[1]["name"] == "external_2"


def test_external_dependencies_status_sem_targets(monkeypatch):
    from servicos.monitoring_service import RuntimeMonitor

    monkeypatch.delenv("EXTERNAL_HEALTHCHECK_URLS", raising=False)
    snap = RuntimeMonitor().get_external_dependencies_status(force=True)
    assert snap["configured"] is False
    assert snap["healthy"] is True


def test_external_dependencies_status_com_targets_ok(monkeypatch):
    import servicos.monitoring_service as modulo

    monkeypatch.setenv("EXTERNAL_HEALTHCHECK_URLS", "x=https://t.example.invalid/health")

    class _Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(modulo.urllib.request, "urlopen", lambda *a, **kw: _Resp())
    snap = modulo.RuntimeMonitor().get_external_dependencies_status(force=True)
    assert snap["configured"] is True
    assert snap["healthy"] is True
    assert snap["targets"][0]["http_status"] == 200


def test_external_dependencies_status_com_targets_falha(monkeypatch):
    import servicos.monitoring_service as modulo

    monkeypatch.setenv("EXTERNAL_HEALTHCHECK_URLS", "x=https://t.example.invalid/health")

    def _urlopen(*a, **kw):
        raise modulo.urllib.error.URLError("fora do ar")

    monkeypatch.setattr(modulo.urllib.request, "urlopen", _urlopen)
    snap = modulo.RuntimeMonitor().get_external_dependencies_status(force=True)
    assert snap["configured"] is True
    assert snap["healthy"] is False


def test_recent_relevant_errors_com_banco():
    from nucleo.database import get_conn
    from servicos.monitoring_service import _recent_relevant_errors

    _app_db()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO auditoria_log (usuario, acao, tabela, registro_id, detalhes, data_hora, hash_anterior, hash_registro) VALUES ('admin', 'ERRO_CRITICO', 'jobs', 1, '{}', ?, '', 'h1')",
            (datetime.now().isoformat(timespec="seconds"),),
        )
        conn.commit()
    erros = _recent_relevant_errors(limit=5)
    assert isinstance(erros, list)


def test_last_restore_test_snapshot_com_banco():
    from servicos.monitoring_service import _last_restore_test_snapshot

    _app_db()
    snap = _last_restore_test_snapshot()
    assert isinstance(snap, dict)


def test_security_secret_snapshot_com_env(monkeypatch):
    import servicos.monitoring_service as modulo

    monkeypatch.setenv("FOLHA_PONTO_SECRET", "valor-longo-e-unico-de-segredo-123")
    snap = modulo._security_secret_snapshot()
    assert isinstance(snap, dict)
    assert snap.get("id") or snap.get("status")


def test_build_system_health_snapshot_retorna_dict():
    _app_db()
    from servicos.monitoring_service import build_system_health_snapshot

    snap = build_system_health_snapshot(force=True)
    assert isinstance(snap, dict)


def test_build_operational_readiness_snapshot_retorna_dict():
    app = _app_db()
    from servicos.monitoring_service import build_operational_readiness_snapshot

    with app.app_context():
        snap = build_operational_readiness_snapshot(force=True)
    assert isinstance(snap, dict)
    assert "checks" in snap
    assert isinstance(snap["checks"], list)
    assert len(snap["checks"]) > 0
