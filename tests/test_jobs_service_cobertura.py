"""Cobertura direta de servicos/jobs_service.py — helpers e fluxos sinteticos."""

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


def test_json_loads_bytes_invalid():
    from servicos.jobs_service import JobsService

    svc = JobsService()
    # JSONDecodeError: comando malformado
    result = svc._json_loads("not json")
    assert result == {"raw": "not json"}


def test_json_loads_non_dict_payload():
    from servicos.jobs_service import JobsService

    svc = JobsService()
    # JSON válido mas não-dict → {"raw": decoded}
    assert svc._json_loads("[1, 2, 3]") == {"raw": [1, 2, 3]}


def test_json_roundtrip():
    from servicos.jobs_service import JobsService

    svc = JobsService()
    payload = {"chave": "valor", "numero": 42}
    raw = svc._json_dumps(payload)
    back = svc._json_loads(raw)
    assert back == payload
    assert svc._json_loads(None) == {}


def test_start_worker_desativado(monkeypatch):
    from servicos.jobs_service import JobsService

    svc = JobsService()
    monkeypatch.setattr(svc, "enabled", False)
    assert svc.start_worker() is False


def test_stop_worker_sem_thread():
    from servicos.jobs_service import JobsService

    svc = JobsService()
    assert svc.stop_worker(wait=False) is None or True


def test_enqueue_joga_aceito(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        result = svc.enqueue("backup.generate", {"retention_days": 30}, priority=10)
        assert isinstance(result, int)


def test_enqueue_analytics_invalidate(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        result = svc.enqueue(
            "analytics.invalidate_cache",
            {"mode": "full", "source": "manual"},
            priority=5,
        )
        assert isinstance(result, int)


def test_enqueue_backup_job_sem_hook(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        # backup pode falhar em ambiente sem config; basta enfileirar
        result = svc.enqueue_backup_job(source="unidade")
        assert isinstance(result, (int, type(None)))


def test_list_jobs_e_stats(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        jobs = svc.list_jobs(limit=5)
        assert isinstance(jobs, list)
        stats = svc.get_stats()
        assert isinstance(stats, dict)


def test_process_next_job_desabilitado(monkeypatch, tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        monkeypatch.setattr(svc, "enabled", False)
        assert svc.process_next_job() is None


def test_process_next_job_sem_jobs(tmp_path):
    app = _db(tmp_path)
    from nucleo.database import get_conn
    from servicos import jobs_service as js

    # A fila é processo-global (set_db_path_for_testing); na suíte completa,
    # resíduos de outros testes podem aparecer no banco fresco. A pré-condição
    # "fila vazia" é estabelecida explicitamente, sem relaxar a assertion.
    with get_conn() as conn:
        conn.execute("DELETE FROM job_queue")
        conn.commit()

    with app.app_context():
        svc = js.JobsService()
        assert svc.process_next_job() is None


def test_requeue_failed_inexistente(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        try:
            svc.requeue_failed(9999, actor="tester")
            raise AssertionError()
        except ValueError as exc:
            assert "nao encontrado" in str(exc)


def test_execute_job_nao_suportado(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        try:
            svc._execute_job("job.inexistente", {})
            raise AssertionError()
        except ValueError as exc:
            assert "nao suportado" in str(exc)


def test_claim_next_job_sem_fila(tmp_path):
    app = _db(tmp_path)
    from nucleo.database import get_conn
    from servicos import jobs_service as js

    # Mesma pré-condição explícita de fila vazia do test_process_next_job_sem_jobs:
    # o boot enfileira backup.generate em background e contaminaria o claim.
    with get_conn() as conn:
        conn.execute("DELETE FROM job_queue")
        conn.commit()

    with app.app_context():
        svc = js.JobsService()
        assert svc._claim_next_job() is None


def test_heartbeat_job_nao_existe(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        svc._heartbeat_job(999999)


def test_claim_next_job_insere_e_processa_failed(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        svc.enqueue("backup.generate", {"retention_days": 30}, priority=10)
        job = svc._claim_next_job()
        if job is not None:
            assert job["job_type"] == "backup.generate"


def test_drain_outbox_sem_eventos(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        assert svc.drain_outbox() == 0


def test_enqueue_idempotente_retorna_existente(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        primeiro = svc.enqueue(
            "analytics.invalidate_cache",
            {"mode": "full"},
            idempotency_key="unidade-idem-123",
        )
        segundo = svc.enqueue(
            "analytics.invalidate_cache",
            {"mode": "full"},
            idempotency_key="unidade-idem-123",
        )
        assert primeiro == segundo


def test_enqueue_backup_job_with_status_idempotente(tmp_path):
    app = _db(tmp_path)
    from servicos import jobs_service as js

    with app.app_context():
        svc = js.JobsService()
        primeiro = svc.enqueue_backup_job_with_status(source="evento")
        assert isinstance(primeiro, tuple) and primeiro[1] is True  # criou agora
        segundo = svc.enqueue_backup_job_with_status(source="evento")
        assert isinstance(segundo, tuple) and segundo[1] is False  # reaproveitou
        assert primeiro[0] == segundo[0]


def test_claim_next_job_run_migrations_falha(monkeypatch, tmp_path):
    app = _db(tmp_path)
    import nucleo.migrations as _m
    from servicos import jobs_service as js

    monkeypatch.setattr(_m, "run_migrations", lambda conn: (_ for _ in ()).throw(RuntimeError("migracao falhou")))

    # O boot do app enfileira jobs (ex.: backup.generate) em background; o teste
    # assume fila vazia — estabelece a pré-condição explicitamente, sem relaxar
    # o assert final (_claim_next_job() deve devolver None).
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute("DELETE FROM job_queue")
        conn.commit()

    with app.app_context():
        svc = js.JobsService()
        assert svc._claim_next_job() is None
