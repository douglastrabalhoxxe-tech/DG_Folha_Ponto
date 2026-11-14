"""Cobertura lote 7 — ramos remanescentes de jobs_service.py."""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return d, db


def test_enqueue_backup_existing_retry():
    d, db = _db()
    # seed: falha na daily_key + retry existente na chave :retry
    import servicos.jobs_service as module
    from nucleo.database import get_conn
    from nucleo.time_utils import local_today

    service = module.jobs_service
    daily_key = f"backup:{local_today().isoformat()}:scheduled"
    now = service._now()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO job_queue
               (job_type, payload_json, status, priority, created_by,
                scheduled_for, updated_at, idempotency_key)
               VALUES ('backup.generate', '{}', 'failed', 20, 'system', ?, ?, ?)""",
            (now, now, daily_key),
        )
        conn.execute(
            """INSERT INTO job_queue
               (job_type, payload_json, status, priority, created_by,
                scheduled_for, updated_at, idempotency_key)
               VALUES ('backup.generate', '{}', 'retry', 20, 'system', ?, ?, ?)""",
            (now, now, f"{daily_key}:retry"),
        )
        conn.commit()
    job_id, created, status = service.enqueue_backup_job_with_status(
        created_by="system", source="scheduled"
    )
    assert created is False
    assert status == "retry"


def test_start_worker_returns_false_when_alive():
    d, db = _db()
    import servicos.jobs_service as module

    service = module.jobs_service
    service.enabled = True
    service.poll_interval = 0.05
    assert service.start_worker() is True
    try:
        assert service.start_worker() is False
    finally:
        service.stop_worker(wait=True, timeout=2)


def test_stop_worker_timeout_raises():
    d, db = _db()
    import servicos.jobs_service as module

    service = module.jobs_service
    original_thread = service._worker_thread

    class _NeverDies:
        def is_alive(self):
            return True

        def join(self, timeout=None):
            return None

    service._worker_thread = _NeverDies()
    service._stop_event.clear()
    try:
        import pytest

        with pytest.raises(TimeoutError):
            service.stop_worker(wait=True, timeout=1)
    finally:
        service._worker_thread = original_thread


def test_process_next_job_manutencao_retorna_none():
    d, db = _db()
    import servicos.jobs_service as module
    from nucleo import maintenance

    with maintenance.maintenance_window("teste-jobs", current_request_registered=False, timeout=5):
        assert module.jobs_service.process_next_job() is None


def test_worker_loop_maintenance_continua_e_para():
    d, db = _db()
    import servicos.jobs_service as module
    from nucleo import maintenance

    service = module.jobs_service
    service.enabled = True
    service.poll_interval = 0.05
    service.maintenance = True
    # porém o teste roda dentro da janela de manutenção
    with maintenance.maintenance_window("teste-loop", current_request_registered=False, timeout=5):
        assert service.start_worker() is True
        time.sleep(0.3)
        assert service.stop_worker(wait=True, timeout=2)


def test_outbox_evento_nao_suportado_vira_retry():
    d, db = _db()
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO dominio_outbox
               (evento_tipo, agregado_tipo, agregado_id, payload_json, status,
                tentativas, max_tentativas, criado_em)
               VALUES ('tipo.desconhecido', 'teste', '1', '{"a":1}', 'pendente', 0, 5, ?)""",
            (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),),
        )
        conn.commit()

    import servicos.jobs_service as module

    module.jobs_service.drain_outbox()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT status, tentativas FROM dominio_outbox WHERE evento_tipo='tipo.desconhecido'"
        ).fetchone()
    assert row["status"] == "retry"
    assert row["tentativas"] == 1


def test_outbox_evento_falha_final():
    d, db = _db()
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO dominio_outbox
               (evento_tipo, agregado_tipo, agregado_id, payload_json, status,
                tentativas, max_tentativas, criado_em)
               VALUES ('tipo.desconhecido', 'teste', '2', 'not-json', 'pendente', 4, 5, ?)""",
            (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),),
        )
        conn.commit()

    import servicos.jobs_service as module

    module.jobs_service.drain_outbox()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT status, tentativas FROM dominio_outbox WHERE agregado_id='2'"
        ).fetchone()
    assert row["status"] == "falha"
    assert row["tentativas"] == 5


def test_requeue_failed_inexistente():
    d, db = _db()
    import pytest

    import servicos.jobs_service as module

    with pytest.raises(ValueError, match="falho"):
        module.jobs_service.requeue_failed(999999)


def test_requeue_failed_ok():
    d, db = _db()
    import servicos.jobs_service as module
    from nucleo.database import get_conn

    service = module.jobs_service
    now = service._now()
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO job_queue
               (job_type, payload_json, status, priority, created_by, scheduled_for, updated_at)
               VALUES ('analytics.invalidate_cache', '{}', 'failed', 50, 'teste', ?, ?)""",
            (now, now),
        )
        job_id = int(cur.lastrowid)
        conn.commit()
    assert service.requeue_failed(job_id, actor="teste") == job_id
    with get_conn() as conn:
        row = conn.execute(
            "SELECT status, attempts FROM job_queue WHERE id=?", (job_id,)
        ).fetchone()
    assert row["status"] == "pending"
    assert row["attempts"] == 0


def test_execute_job_analytics_incremental_e_completo():
    d, db = _db()
    from modelos.funcionarios_model import add_funcionario

    fid = add_funcionario(
        nome="Jobs Incremental",
        cpf="52998224725",
        cnpj_terc="",
        pix="",
        cargo="Operador",
        valor_hora=50,
        data_admissao="2025-01-01",
        status="Ativo",
        tipo_pagamento="hora",
        departamento="Operacao",
        carga_horaria=8,
    )

    import servicos.jobs_service as module

    service = module.jobs_service
    r = service._execute_job(
        "analytics.invalidate_cache",
        {"mode": "incremental", "funcionario_id": fid, "mes": 1, "ano": 2026},
    )
    assert r["source"] == "manual"

    r = service._execute_job("analytics.invalidate_cache", {"mes": 1, "ano": 2026})
    assert r["source"] == "manual"
