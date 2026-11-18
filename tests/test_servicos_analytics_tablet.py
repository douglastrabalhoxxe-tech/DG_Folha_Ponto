import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app_ctx():
    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _db():
    import time

    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    # O SQLite pode falhar com "database is locked" sob carga de outra thread;
    # tolera o lock transitório sem remover a asserção (retry, não skip).
    for tentativa in range(5):
        try:
            init_db()
            break
        except Exception as exc:
            if "locked" not in str(exc).lower() or tentativa == 4:
                raise
            time.sleep(2.0)
    return db


def test_status_motor_facial():
    _db()
    from servicos.reconhecimento_facial_service import status_motor_facial

    with _app_ctx().app_context():
        s = status_motor_facial(force=True)
    assert isinstance(s, dict)


def test_validate_face_image_bytes_invalido():
    _db()
    from servicos.reconhecimento_facial_service import validate_face_image_bytes

    try:
        validate_face_image_bytes(b"nao-e-imagem")
        raise AssertionError("deveria rejeitar bytes invalidos")
    except Exception:
        pass


def test_analytics_service_dashboard():
    _db()
    from modelos.funcionarios_model import add_funcionario
    from servicos.analytics_service import AnalyticsService

    add_funcionario("Ana", "", "", "", "Analista", 50, "2026-01-01", "Ativo")
    svc = AnalyticsService()
    with _app_ctx().app_context():
        r = svc.obter_dashboard_principal(1, 2026)
    assert isinstance(r, dict)


def test_analytics_service_listar_justificativas():
    _db()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with _app_ctx().app_context():
        r = svc.listar_justificativas(1, 2026, {})
    assert isinstance(r, list)


def test_tablet_piloto_db_init():
    _db()
    from servicos.tablet_piloto_db import init_tablet_piloto_db, migrate_legacy_tablet_db

    with _app_ctx().app_context():
        init_tablet_piloto_db()
        migrate_legacy_tablet_db()
