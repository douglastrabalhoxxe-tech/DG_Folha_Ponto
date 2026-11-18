import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")


def _app():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return create_app({"TESTING": True})


def test_termo_ciencia_import():
    import servicos.termo_ciencia_service as m

    assert m is not None


def test_system_events_import():
    import servicos.system_events_service as m

    assert m is not None


def test_pacote_rh_import():
    import servicos.pacote_rh_service as m

    assert m is not None


def test_tablet_data_migration_import():
    import servicos.tablet_data_migration_service as m

    assert m is not None


def test_telemetry_service():
    from servicos.telemetry_service import telemetry_service

    assert telemetry_service is not None


def test_security_monitor():
    from servicos.security_monitor import SecurityMonitor

    assert SecurityMonitor is not None


def test_monitoring_service():
    from servicos.monitoring_service import runtime_monitor

    assert runtime_monitor is not None


def test_jobs_service():
    from servicos.jobs_service import jobs_service

    assert jobs_service is not None


def test_kpi_service():
    import servicos.kpi_service as m

    assert m is not None


def test_suporte_service():
    import servicos.suporte_service as m

    assert m is not None
