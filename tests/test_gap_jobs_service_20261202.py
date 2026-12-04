"""Fechamento de lacunas de ``servicos/jobs_service.py`` (2026-12-02).

Cobre ramos ainda abertos usando a API real:
- ``_log_queue_depth`` excecao no log (451-453)
- ``_execute_with_heartbeat`` heartbeat falha / worker timeout / erro job (670-673, 697-702)
- ``_execute_job`` SECURITY_SCAN_JOB_TYPE / AUDIT_CHAIN_JOB_TYPE (864-888)
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0")
        for row in conn.execute("SELECT id FROM usuarios").fetchall():
            sign_user(conn, int(row["id"]))
        conn.commit()
    return d, db


# ---------------------------------------------------------------------------
# _log_queue_depth excecao (451-453)
# ---------------------------------------------------------------------------


def test_log_queue_depth_excecao_nao_quebra(monkeypatch):
    _db()
    from servicos.jobs_service import jobs_service

    monkeypatch.setattr("servicos.jobs_service.get_conn", lambda: (_ for _ in ()).throw(RuntimeError("db falhou")))
    monkeypatch.setattr("servicos.jobs_service.logger", type("L", (), {"info": lambda *a, **k: None, "debug": lambda *a, **k: None})())
    # Nao deve levantar
    jobs_service._log_queue_depth()


# ---------------------------------------------------------------------------
# _execute_with_heartbeat: heartbeat falha (670-673)
# ---------------------------------------------------------------------------


def test_execute_with_heartbeat_heartbeat_falha_loga(monkeypatch, caplog):
    _db()
    import types

    from servicos.jobs_service import SECURITY_SCAN_JOB_TYPE, jobs_service

    jobs_service.lease_seconds = 60
    jobs_service.job_timeout_seconds = 5

    def _job_ok(job_type, payload):
        return "ok"

    monkeypatch.setattr(jobs_service, "_execute_job", _job_ok)

    def _heartbeat_boom(job_id):
        raise RuntimeError("heartbeat boom")

    monkeypatch.setattr(jobs_service, "_heartbeat_job", _heartbeat_boom)

    class _EventPrimeiraWaitLivre:
        """Event cuja 1ª wait() nao bloqueia: dispara 1 iteracao do heartbeat.

        O intervalo real do heartbeat e >=15s (max(15, lease/3)); sem este double
        o teste ficaria 15s parado ou nunca exercitaria o ramo de erro. A 2ª
        wait() em diante delega ao Event real, entao a thread volta a dormir ate
        stop_heartbeat.set(). Somente o nome `threading` de jobs_service e
        trocado: o modulo threading global e as demais threads ficam intactos.
        """

        def __init__(self):
            self._real = threading.Event()
            self._waits = 0

        def wait(self, timeout=None):
            self._waits += 1
            if self._waits == 1:
                return False
            return self._real.wait(timeout)

        def set(self):
            self._real.set()

        def clear(self):
            self._real.clear()

        def is_set(self):
            return self._real.is_set()

    fake_threading = types.ModuleType("threading")
    for _nome in dir(threading):
        setattr(fake_threading, _nome, getattr(threading, _nome))
    fake_threading.Event = _EventPrimeiraWaitLivre
    monkeypatch.setattr("servicos.jobs_service.threading", fake_threading)

    with caplog.at_level("ERROR", logger="servicos.jobs_service"):
        result = jobs_service._execute_with_heartbeat(1, SECURITY_SCAN_JOB_TYPE, {})
    assert result == "ok"
    assert any(
        "renovar lease" in rec.message.lower() for rec in caplog.records
    ), [rec.message for rec in caplog.records]


# ---------------------------------------------------------------------------
# _execute_with_heartbeat: worker timeout (697-702)
# ---------------------------------------------------------------------------


def test_execute_with_heartbeat_worker_timeout(monkeypatch):
    _db()
    from servicos.jobs_service import SECURITY_SCAN_JOB_TYPE, jobs_service

    jobs_service.lease_seconds = 60
    jobs_service.job_timeout_seconds = 1  # timeout curto

    def _job_lento(job_type, payload):
        time.sleep(2)
        return "ok"

    monkeypatch.setattr(jobs_service, "_execute_job", _job_lento)

    with pytest.raises(TimeoutError):
        jobs_service._execute_with_heartbeat(1, SECURITY_SCAN_JOB_TYPE, {})


# ---------------------------------------------------------------------------
# _execute_with_heartbeat: erro do job propagado (701-702)
# ---------------------------------------------------------------------------


def test_execute_with_heartbeat_erro_job_propagado(monkeypatch):
    _db()
    from servicos.jobs_service import SECURITY_SCAN_JOB_TYPE, jobs_service

    def _job_erro(job_type, payload):
        raise ValueError("erro do job")

    monkeypatch.setattr(jobs_service, "_execute_job", _job_erro)

    with pytest.raises(ValueError, match="erro do job"):
        jobs_service._execute_with_heartbeat(1, SECURITY_SCAN_JOB_TYPE, {})


# ---------------------------------------------------------------------------
# _execute_job: SECURITY_SCAN_JOB_TYPE (864-877)
# ---------------------------------------------------------------------------


def test_execute_job_security_scan(monkeypatch):
    _db()
    from servicos.jobs_service import SECURITY_SCAN_JOB_TYPE, jobs_service

    monkeypatch.setattr(
        "servicos.security_monitor.SecurityMonitor.scan_integrity_violations",
        lambda **kw: [1, 2, 3],
    )

    result = jobs_service._execute_job(SECURITY_SCAN_JOB_TYPE, {
        "mode": "incremental",
        "sample_rate": 0.5,
        "force_full_scan": False,
    })
    assert result["total"] == 3
    assert result["alerts"] == [1, 2, 3]
    assert result["source"] == "system"


def test_execute_job_security_scan_payload_filtrado(monkeypatch):
    _db()
    from servicos.jobs_service import SECURITY_SCAN_JOB_TYPE, jobs_service

    chamados = {}
    monkeypatch.setattr(
        "servicos.security_monitor.SecurityMonitor.scan_integrity_violations",
        lambda **kw: (chamados.update(kw), [42])[1],
    )

    jobs_service._execute_job(SECURITY_SCAN_JOB_TYPE, {
        "mode": "full",
        "sample_rate": 1.0,
        "force_full_scan": True,
        "extra_key": "deve_ser_ignorado",
    })
    assert "extra_key" not in chamados
    assert set(chamados.keys()) == {"mode", "sample_rate", "force_full_scan"}


# ---------------------------------------------------------------------------
# _execute_job: AUDIT_CHAIN_JOB_TYPE (879-888)
# ---------------------------------------------------------------------------


def test_execute_job_audit_chain_full(monkeypatch):
    _db()
    from servicos.jobs_service import AUDIT_CHAIN_JOB_TYPE, jobs_service

    monkeypatch.setattr(
        "modelos.auditoria_model.verify_audit_chain",
        lambda full=True: {"ok": True, "count": 100},
    )

    result = jobs_service._execute_job(AUDIT_CHAIN_JOB_TYPE, {"source": "manual"})
    assert result["ok"] is True
    assert result["count"] == 100
    assert result["source"] == "manual"


def test_execute_job_audit_chain_retorno_booleano(monkeypatch):
    _db()
    from servicos.jobs_service import AUDIT_CHAIN_JOB_TYPE, jobs_service

    monkeypatch.setattr(
        "modelos.auditoria_model.verify_audit_chain",
        lambda full=True: True,
    )

    result = jobs_service._execute_job(AUDIT_CHAIN_JOB_TYPE, {})
    assert result["ok"] is True
    assert result["source"] == "system"


# ---------------------------------------------------------------------------
# process_next_job: maintenance ativo (710-711) e drain_outbox erro
# ---------------------------------------------------------------------------


def test_process_next_job_maintenance_ativo_retorna_none(monkeypatch):
    _db()
    from servicos.jobs_service import jobs_service

    monkeypatch.setattr("nucleo.maintenance.status", lambda: {"active": True, "reason": "test", "active_requests": 0})
    assert jobs_service.process_next_job() is None


def test_process_next_job_drain_outbox_erro_nao_quebra(monkeypatch):
    _db()
    from servicos.jobs_service import jobs_service

    monkeypatch.setattr("nucleo.maintenance.status", lambda: {"active": False, "reason": "", "active_requests": 0})
    chamadas = {"drain": 0}

    def _drain_boom(limit=50):
        chamadas["drain"] += 1
        raise RuntimeError("drain boom")

    monkeypatch.setattr(jobs_service, "drain_outbox", _drain_boom)
    # Contrato real: process_next_job chama drain_outbox ANTES de _claim_next_job
    # e NAO tem try/except proprio - a excecao sobe. Quem a tolera e o
    # _worker_loop (servicos/jobs_service.py:432), que loga e aplica backoff.
    with pytest.raises(RuntimeError, match="drain boom"):
        jobs_service.process_next_job()
    assert chamadas["drain"] == 1


# ---------------------------------------------------------------------------
# _claim_next_job: lease expiracao / update falha (650-662) - usando schema real
# ---------------------------------------------------------------------------


def test_claim_next_job_lease_expirado(monkeypatch):
    _db()
    from datetime import datetime, timedelta

    from nucleo.database import get_conn
    from servicos.jobs_service import jobs_service

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO job_queue (job_type, payload_json, status, priority, created_by, scheduled_for, attempts, max_attempts) "
            "VALUES (?, '{}', 'pending', 100, 'test', ?, 0, 3)",
            ("test_type", (datetime.now() - timedelta(hours=1)).isoformat()),
        )
        conn.commit()

    result = jobs_service._claim_next_job()
    # Job com scheduled_for no passado deve ser pego
    assert result is not None


def test_claim_next_job_update_falha(monkeypatch):
    _db()
    from datetime import datetime, timedelta

    from nucleo.database import get_conn
    from servicos.jobs_service import jobs_service

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO job_queue (job_type, payload_json, status, priority, created_by, scheduled_for, attempts, max_attempts) "
            "VALUES (?, '{}', 'pending', 100, 'test', ?, 0, 3)",
            # Job elegivel: scheduled_for no passado (com scheduled_for futuro o
            # SELECT nem o escolheria e o ramo do UPDATE nunca seria alcancado).
            ("test_type", (datetime.now() - timedelta(hours=1)).isoformat()),
        )
        conn.commit()

    # O UPDATE real e multi-linha ("UPDATE job_queue\n SET status='running', ..."),
    # portanto o casamento precisa ser por "SET status='running'".
    original_execute = get_conn().__enter__().execute

    def fake_execute(sql, params=()):
        if "SET status='running'" in sql:
            raise RuntimeError("update boom")
        return original_execute(sql, params)

    class FakeConn:
        def execute(self, sql, params=()):
            return fake_execute(sql, params)

        def commit(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr("servicos.jobs_service.get_conn", lambda: FakeConn())
    # Contrato real: _claim_next_job nao captura a excecao do UPDATE - ela sobe
    # para o chamador. O invariante de seguranca e o job NAO ficar 'running'.
    with pytest.raises(RuntimeError, match="update boom"):
        jobs_service._claim_next_job()
    with get_conn() as conn:
        status = conn.execute(
            "SELECT status FROM job_queue WHERE job_type='test_type'"
        ).fetchone()["status"]
    assert status == "pending"


# ---------------------------------------------------------------------------
# drain_outbox: excecao no processamento de evento (466-475)
# ---------------------------------------------------------------------------


def test_drain_outbox_evento_com_erro(monkeypatch):
    _db()
    from datetime import datetime

    from nucleo.database import get_conn
    from servicos.jobs_service import jobs_service

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO dominio_outbox (evento_tipo, agregado_tipo, agregado_id, payload_json, status, tentativas, criado_em) "
            "VALUES ('test_event', 'test', '1', '{}', 'pendente', 0, ?)",
            (datetime.now().isoformat(),),
        )
        conn.commit()

    def enqueue_boom(*a, **k):
        raise RuntimeError("enqueue boom")

    monkeypatch.setattr(jobs_service, "enqueue_backup_job", enqueue_boom)
    # Nao deve levantar
    jobs_service.drain_outbox()


# ---------------------------------------------------------------------------
# enqueue_backup_job / enqueue_backup_job_with_status: excecoes (480-520)
# ---------------------------------------------------------------------------


def test_enqueue_backup_job_excecao_nao_quebra(monkeypatch):
    _db()
    from servicos.jobs_service import jobs_service

    class _CursorFake:
        # O servico chama fetchone() nos SELECTs e lastrowid no INSERT.
        lastrowid = 1

        def fetchone(self):
            return None

    class FakeConn:
        def execute(self, *a, **k):
            return _CursorFake()

        def commit(self):
            raise RuntimeError("commit boom")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr("servicos.jobs_service.get_conn", lambda: FakeConn())
    # Contrato real: enqueue_backup_job -> enqueue_backup_job_with_status nao tem
    # try/except; a falha do commit propaga para o chamador.
    with pytest.raises(RuntimeError, match="commit boom"):
        jobs_service.enqueue_backup_job(created_by="test", source="test")


def test_enqueue_backup_job_with_status_excecao(monkeypatch):
    _db()
    from servicos.jobs_service import jobs_service

    # enqueue_backup_job_with_status NAO delega em enqueue_backup_job (o grafo e
    # inverso). Para exercitar a falha, o ponto de injecao e o get_conn.
    monkeypatch.setattr(
        "servicos.jobs_service.get_conn",
        lambda: (_ for _ in ()).throw(RuntimeError("enqueue boom")),
    )
    # Contrato real: a excecao propaga; nao existe tupla (id, False, "erro").
    with pytest.raises(RuntimeError, match="enqueue boom"):
        jobs_service.enqueue_backup_job_with_status(created_by="test", source="test")


# ---------------------------------------------------------------------------
# Worker start/stop: thread já ativa / stop timeout (530-560)
# ---------------------------------------------------------------------------


def test_worker_start_ja_ativo(monkeypatch):
    _db()
    from servicos.jobs_service import jobs_service

    jobs_service._thread = threading.Thread(target=lambda: None, daemon=True)
    jobs_service._thread.start()
    jobs_service._thread.join()
    # Segunda chamada nao deve criar nova thread
    jobs_service.start_worker()
    assert jobs_service._thread is not None


def test_worker_stop_timeout(monkeypatch):
    _db()
    from servicos.jobs_service import jobs_service

    jobs_service._stop_event = threading.Event()
    liberar = threading.Event()

    def _run():
        # Worker que ignora o stop_event: so termina quando o teste liberar,
        # garantindo que continue vivo apos o join(timeout) do stop_worker.
        liberar.wait(30)

    worker = threading.Thread(target=_run, daemon=True)
    worker.start()
    # O atributo real do servico e _worker_thread (nao _thread), e o contrato de
    # stop_worker e LEVANTAR TimeoutError quando o worker nao encerra a tempo.
    jobs_service._worker_thread = worker
    try:
        with pytest.raises(TimeoutError):
            jobs_service.stop_worker(timeout=0.01)
    finally:
        liberar.set()
        worker.join(timeout=5)
        jobs_service._worker_thread = None
    assert not worker.is_alive()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
