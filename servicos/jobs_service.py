"""
Fila leve de jobs em background baseada em SQLite.
"""

import json
import logging
import os
import random
import threading
import uuid
from collections.abc import Mapping
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

from modelos.backup_model import registrar_backup_evento
from nucleo import paths
from nucleo.database import get_conn
from nucleo.maintenance import status as maintenance_status
from nucleo.time_utils import local_today, utc_now, utc_now_iso
from servicos.analytics_service import AnalyticsService
from servicos.backup_service import backup_db, clean_old_backups

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parents[1]

SECURITY_SCAN_JOB_TYPE = "security.scan_integrity"
AUDIT_CHAIN_JOB_TYPE = "audit.verify_chain"
SECURITY_SCAN_PAYLOAD_KEYS = (
    "mode",
    "sample_rate",
    "full_scan_interval_seconds",
    "cache_ttl_seconds",
    "force_full_scan",
)


class JobsService:
    def __init__(self):
        self.poll_interval = float(os.getenv("FOLHA_PONTO_JOB_POLL_SECONDS", "5"))
        self.max_idle_interval = max(
            self.poll_interval,
            float(os.getenv("FOLHA_PONTO_JOB_MAX_IDLE_SECONDS", "30")),
        )
        self.enabled = os.getenv("FOLHA_PONTO_ENABLE_JOBS", "1") != "0"
        self._lock = threading.Lock()
        self._worker_thread = None
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._last_heartbeat = None
        self.worker_id = f"{os.getpid()}-{uuid.uuid4().hex[:12]}"
        self.lease_seconds = max(
            60,
            int(os.getenv("FOLHA_PONTO_JOB_LEASE_SECONDS", "900")),
        )
        # Config de proteção do worker
        self.job_timeout_seconds = float(os.getenv("FOLHA_PONTO_JOB_TIMEOUT_SECONDS", "120"))
        self.max_backoff_seconds = float(os.getenv("FOLHA_PONTO_JOB_MAX_BACKOFF_SECONDS", "300"))  # 5 min
        self.log_queue_depth = os.getenv("FOLHA_PONTO_LOG_QUEUE_DEPTH", "1") != "0"

    @staticmethod
    def _json_dumps(payload: Any) -> str:
        return json.dumps(payload or {}, ensure_ascii=True)

    @staticmethod
    def _json_loads(payload: Any) -> dict[str, Any]:
        if not payload:
            return {}
        try:
            decoded = json.loads(payload)
            if isinstance(decoded, dict):
                return cast(dict[str, Any], decoded)
            return {"raw": decoded}
        except json.JSONDecodeError:
            return {"raw": payload}

    @staticmethod
    def _now():
        return utc_now_iso()

    def enqueue(
        self,
        job_type: Any,
        payload: Any=None,
        created_by: Any="system",
        priority: Any=100,
        scheduled_for: Any=None,
        idempotency_key: Any="",
    ):
        scheduled_value = scheduled_for or self._now()
        clean_key = str(idempotency_key or "").strip()[:160]
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if clean_key:
                existing = conn.execute(
                    """
                    SELECT id FROM job_queue
                    WHERE job_type=? AND idempotency_key=?
                    LIMIT 1
                    """,
                    (job_type, clean_key),
                ).fetchone()
                if existing:
                    conn.commit()
                    self._wake_event.set()
                    return int(existing["id"])
            cursor = conn.execute(
                """
                INSERT INTO job_queue (
                    job_type, payload_json, status, priority, created_by,
                    scheduled_for, updated_at, idempotency_key
                )
                VALUES (?, ?, 'pending', ?, ?, ?, ?, ?)
                """,
                (
                    job_type,
                    self._json_dumps(payload),
                    int(priority),
                    created_by or "system",
                    scheduled_value,
                    self._now(),
                    clean_key,
                ),
            )
            conn.commit()
            self._wake_event.set()
            return cursor.lastrowid

    def enqueue_backup_job(self, created_by: Any="system", source: Any="manual"):
        job_id, _, _ = self.enqueue_backup_job_with_status(
            created_by=created_by, source=source
        )
        return job_id

    def enqueue_backup_job_with_status(
        self, created_by: Any="system", source: Any="manual"
    ) -> tuple[int, bool, str]:
        retention_days = max(
            1, int(os.getenv("FOLHA_PONTO_BACKUP_RETENTION_DAYS", "3"))
        )
        source_name = str(source or "manual").strip() or "manual"
        payload = {"source": source_name, "retention_days": retention_days}
        if source_name != "manual":
            daily_key = f"backup:{local_today().isoformat()}:{source_name}"
            with get_conn() as conn:
                conn.execute("BEGIN IMMEDIATE")
                existing = conn.execute(
                    """
                    SELECT id, status FROM job_queue
                    WHERE job_type='backup.generate' AND idempotency_key=?
                    LIMIT 1
                    """,
                    (daily_key,),
                ).fetchone()
                if existing and str(existing["status"]) != "failed":
                    conn.commit()
                    return int(existing["id"]), False, str(existing["status"])
                # Um job falho ja esgotou suas tentativas internas. Permitir
                # somente uma nova rodada, sem reenfileirar a cada sondagem.
                target_key = f"{daily_key}:retry" if existing else daily_key
                retry = conn.execute(
                    """
                    SELECT id, status FROM job_queue
                    WHERE job_type='backup.generate' AND idempotency_key=?
                    LIMIT 1
                    """,
                    (target_key,),
                ).fetchone()
                if retry:
                    conn.commit()
                    return int(retry["id"]), False, str(retry["status"])
                cursor = conn.execute(
                    """
                    INSERT INTO job_queue (
                        job_type, payload_json, status, priority, created_by,
                        scheduled_for, updated_at, idempotency_key
                    ) VALUES ('backup.generate', ?, 'pending', 20, ?, ?, ?, ?)
                    """,
                    (self._json_dumps(payload), created_by or "system", self._now(), self._now(), target_key),
                )
                conn.commit()
                self._wake_event.set()
                return int(cursor.lastrowid), True, "pending"

        # Apenas pedidos manuais ainda ativos devem absorver cliques repetidos.
        # A transacao serializa requisicoes concorrentes; jobs encerrados ficam
        # no historico e nao impedem um novo backup no mesmo dia.
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                """
                SELECT id, status FROM job_queue
                WHERE job_type='backup.generate'
                  AND status IN ('pending', 'running')
                  AND json_extract(payload_json, '$.source')='manual'
                ORDER BY id DESC LIMIT 1
                """
            ).fetchone()
            if existing:
                conn.commit()
                self._wake_event.set()
                return int(existing["id"]), False, str(existing["status"])
            cursor = conn.execute(
                """
                INSERT INTO job_queue (
                    job_type, payload_json, status, priority, created_by,
                    scheduled_for, updated_at, idempotency_key
                ) VALUES ('backup.generate', ?, 'pending', 20, ?, ?, ?, '')
                """,
                (self._json_dumps(payload), created_by or "system", self._now(), self._now()),
            )
            conn.commit()
            self._wake_event.set()
            return int(cursor.lastrowid), True, "pending"

    def enqueue_analytics_refresh(
        self,
        created_by: str = "system",
        source: str = "manual",
        *,
        funcionario_id: int | str | None = None,
        mes: int | str | None = None,
        ano: int | str | None = None,
    ) -> int:
        # Batidas podem chegar quase ao mesmo tempo em varios terminais. Um
        # unico refresh pendente absorve todas elas; se o worker ja estiver
        # executando um refresh, deixamos um novo pendente para refletir as
        # batidas que chegaram durante a execucao.
        incremental = all(
            value not in (None, "") for value in (funcionario_id, mes, ano)
        )
        payload: dict[str, object] = {"source": source}
        if incremental:
            incremental_funcionario_id = int(str(funcionario_id))
            incremental_mes = int(str(mes))
            incremental_ano = int(str(ano))
            payload.update(
                funcionario_id=incremental_funcionario_id,
                mes=incremental_mes,
                ano=incremental_ano,
                mode="incremental",
            )
        payload_json = self._json_dumps(payload)

        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if incremental:
                existente = conn.execute(
                    """
                    SELECT id
                    FROM job_queue
                    WHERE job_type='analytics.invalidate_cache'
                      AND status='pending'
                      AND (
                          (
                              json_extract(payload_json, '$.mode')='incremental'
                              AND json_extract(payload_json, '$.funcionario_id')=?
                              AND json_extract(payload_json, '$.mes')=?
                              AND json_extract(payload_json, '$.ano')=?
                          )
                          OR json_extract(payload_json, '$.mode') IS NULL
                      )
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (int(str(funcionario_id)), int(str(mes)), int(str(ano))),
                ).fetchone()
            else:
                existente = conn.execute("""
                    SELECT id
                    FROM job_queue
                    WHERE job_type='analytics.invalidate_cache'
                      AND status='pending'
                      AND json_extract(payload_json, '$.mode') IS NULL
                    ORDER BY id DESC
                    LIMIT 1
                    """).fetchone()
            if existente:
                conn.commit()
                return int(existente["id"])

            now = self._now()
            cursor = conn.execute(
                """
                INSERT INTO job_queue (
                    job_type, payload_json, status, priority, created_by,
                    scheduled_for, updated_at
                )
                VALUES ('analytics.invalidate_cache', ?, 'pending', 50, ?, ?, ?)
                """,
                (
                    payload_json,
                    created_by or "system",
                    now,
                    now,
                ),
            )
            conn.commit()
            return int(cursor.lastrowid or 0)

    def list_jobs(self, limit: Any = 20) -> list[dict[str, Any]]:
        with get_conn() as conn:
            rows = conn.execute(
                """
                SELECT *
                FROM job_queue
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (max(1, min(int(limit), 100)),),
            ).fetchall()

        jobs: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["payload"] = self._json_loads(item.pop("payload_json", None))
            item["result"] = self._json_loads(item.pop("result_json", None))
            jobs.append(item)
        return jobs

    def get_stats(self) -> dict[str, object]:
        with get_conn() as conn:
            counts = {row["status"]: row["total"] for row in conn.execute("""
                    SELECT status, COUNT(*) as total
                    FROM job_queue
                    GROUP BY status
                    """).fetchall()}
            failed_history = int(counts.get("failed", 0) or 0)
            failed_active = conn.execute("""
                SELECT COUNT(*) AS total
                FROM job_queue
                WHERE status='failed' AND COALESCE(resolved_at, '')=''
                """).fetchone()["total"]
            next_job = conn.execute("""
                SELECT id, job_type, scheduled_for
                FROM job_queue
                WHERE status = 'pending'
                ORDER BY priority ASC, scheduled_for ASC, id ASC
                LIMIT 1
                """).fetchone()
            last_finished = conn.execute("""
                SELECT id, job_type, status, finished_at
                FROM job_queue
                WHERE status IN ('completed', 'failed')
                ORDER BY finished_at DESC, id DESC
                LIMIT 1
                """).fetchone()

        return {
            "enabled": self.enabled,
            "worker_alive": bool(
                self._worker_thread and self._worker_thread.is_alive()
            ),
            "last_heartbeat": self._last_heartbeat,
            "worker_id": self.worker_id,
            "lease_seconds": self.lease_seconds,
            "poll_interval_seconds": self.poll_interval,
            "max_idle_interval_seconds": self.max_idle_interval,
            "counts": {
                "pending": counts.get("pending", 0),
                "running": counts.get("running", 0),
                "completed": counts.get("completed", 0),
                "failed": int(failed_active or 0),
                "failed_history": failed_history,
                "dead_letter": int(failed_active or 0),
            },
            "next_job": dict(next_job) if next_job else None,
            "last_finished": dict(last_finished) if last_finished else None,
        }

    def start_worker(self):
        if not self.enabled:
            logger.info("Worker de jobs desativado por configuracao.")
            return False

        with self._lock:
            if self._worker_thread and self._worker_thread.is_alive():
                return False

            self._stop_event.clear()
            self._wake_event.clear()
            self._worker_thread = threading.Thread(
                target=self._worker_loop,
                name="folha-ponto-jobs",
                daemon=True,
            )
            self._worker_thread.start()
            logger.info("Worker de jobs iniciado.")
            return True

    def stop_worker(self, *, wait: Any=True, timeout: Any=30.0):
        self._stop_event.set()
        self._wake_event.set()
        worker = self._worker_thread
        if (
            wait
            and worker
            and worker.is_alive()
            and worker is not threading.current_thread()
        ):
            worker.join(timeout=max(1.0, float(timeout)))
            if worker.is_alive():
                raise TimeoutError("Worker de jobs nao encerrou dentro do prazo.")
        return True

    def _worker_loop(self):
        idle_interval = self.poll_interval
        failure_interval = max(1.0, self.poll_interval)
        while not self._stop_event.is_set():
            try:
                self._last_heartbeat = self._now()
                if maintenance_status()["active"]:
                    self._stop_event.wait(min(self.poll_interval, 1.0))
                    continue

                # Log queue depth periodically (when enabled)
                if self.log_queue_depth:
                    self._log_queue_depth()

                processed = self.process_next_job()
                failure_interval = max(1.0, self.poll_interval)
                if processed:
                    idle_interval = self.poll_interval
                    continue
                awakened = self._wake_event.wait(idle_interval)
                self._wake_event.clear()
                idle_interval = (
                    self.poll_interval
                    if awakened
                    else min(self.max_idle_interval, idle_interval * 2)
                )
            except Exception as exc:
                logger.exception("Falha transitoria no loop do worker de jobs")
                self._log_worker_failure(exc, etapa="loop")
                self._stop_event.wait(failure_interval)
                failure_interval = min(
                    max(1.0, self.max_idle_interval), failure_interval * 2
                )

    def _log_worker_failure(
        self,
        exc: BaseException,
        etapa: str,
        *,
        job_id: Any = None,
        job_type: Any = None,
    ) -> None:
        """Grava o detalhe tecnico do erro no log de erros do sistema.

        Contexto sem dados sensiveis: apenas origem, etapa do worker e
        identificadores do job (tipo e id numerico). Nunca conteudo de
        payload, credenciais ou biometria. A mensagem ao usuario nao muda.
        """
        from nucleo.error_logger import log_exception

        contexto: dict[str, Any] = {"origem": "jobs_worker", "etapa": etapa}
        if job_id is not None:
            contexto["job_id"] = int(job_id)
        if job_type is not None:
            contexto["job_type"] = str(job_type)[:60]
        log_exception(exc, contexto)

    def _log_queue_depth(self) -> None:
        """Loga profundidade da fila para monitoramento."""
        try:
            with get_conn() as conn:
                conn.execute("PRAGMA busy_timeout = 5000")  # 5s max wait
                pending = conn.execute(
                    "SELECT COUNT(*) FROM job_queue WHERE status='pending'"
                ).fetchone()[0]
                running = conn.execute(
                    "SELECT COUNT(*) FROM job_queue WHERE status='running'"
                ).fetchone()[0]
                logger.info("Job queue depth: pending=%s running=%s", pending, running)
        except Exception:
            # Não quebrar o worker se o log falhar
            logger.debug("Falha ao logar queue depth", exc_info=True)

    def _lease_until(self):
        return (
            (utc_now() + timedelta(seconds=self.lease_seconds))
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )

    def drain_outbox(self, limit: Any=50):
        """Move eventos persistidos para a fila de jobs de forma atomica."""
        now = self._now()
        processed = 0
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            events = conn.execute(
                """
                SELECT * FROM dominio_outbox
                WHERE status IN ('pendente', 'retry')
                  AND tentativas < max_tentativas
                  AND (
                      COALESCE(proxima_tentativa_em, '')=''
                      OR datetime(proxima_tentativa_em) <= datetime(?)
                  )
                ORDER BY id
                LIMIT ?
                """,
                (now, max(1, min(int(limit), 500))),
            ).fetchall()
            for event in events:
                try:
                    payload = self._json_loads(event["payload_json"])
                    if event["evento_tipo"] != "analytics.invalidate_cache":
                        raise ValueError(
                            f"Evento de outbox nao suportado: {event['evento_tipo']}"
                        )
                    if payload.get("mode") == "incremental":
                        existing = conn.execute(
                            """
                            SELECT id FROM job_queue
                            WHERE job_type='analytics.invalidate_cache'
                              AND status='pending'
                              AND json_extract(payload_json, '$.mode')='incremental'
                              AND json_extract(payload_json, '$.funcionario_id')=?
                              AND json_extract(payload_json, '$.mes')=?
                              AND json_extract(payload_json, '$.ano')=?
                            LIMIT 1
                            """,
                            (
                                int(payload["funcionario_id"]),
                                int(payload["mes"]),
                                int(payload["ano"]),
                            ),
                        ).fetchone()
                    else:
                        existing = conn.execute("""
                            SELECT id FROM job_queue
                            WHERE job_type='analytics.invalidate_cache'
                              AND status='pending'
                              AND json_extract(payload_json, '$.mode') IS NULL
                            LIMIT 1
                            """).fetchone()
                    if not existing:
                        conn.execute(
                            """
                            INSERT INTO job_queue (
                                job_type, payload_json, status, priority,
                                created_by, scheduled_for, updated_at
                            ) VALUES (
                                'analytics.invalidate_cache', ?, 'pending', 50,
                                'domain_outbox', ?, ?
                            )
                            """,
                            (self._json_dumps(payload), now, now),
                        )
                    conn.execute(
                        """
                        UPDATE dominio_outbox
                        SET status='processado', processado_em=?, ultimo_erro='',
                            proxima_tentativa_em='', resolvido_em=?
                        WHERE id=?
                        """,
                        (now, now, int(event["id"])),
                    )
                    processed += 1
                except Exception as exc:
                    self._log_worker_failure(
                        exc,
                        "drain_outbox",
                        job_type=event["evento_tipo"],
                    )
                    attempts = int(event["tentativas"] or 0) + 1
                    max_attempts = int(event["max_tentativas"] or 5)
                    final_failure = attempts >= max_attempts
                    delay_seconds = min(self.max_backoff_seconds, 30 * (2 ** max(0, attempts - 1)))
                    retry_at = (
                        (
                            utc_now()
                            + timedelta(seconds=delay_seconds + random.randint(0, 15))
                        )
                        .isoformat(timespec="seconds")
                        .replace("+00:00", "Z")
                    )
                    conn.execute(
                        """
                        UPDATE dominio_outbox
                        SET status=?, tentativas=?, ultimo_erro=?,
                            proxima_tentativa_em=?
                        WHERE id=?
                        """,
                        (
                            "falha" if final_failure else "retry",
                            attempts,
                            str(exc)[:1000],
                            "" if final_failure else retry_at,
                            int(event["id"]),
                        ),
                    )
            conn.commit()
        return processed

    def _claim_next_job(self):
        """Recupera leases expirados e reivindica exatamente um job."""
        # Garante schema atualizado (claimed_by e colunas de lease).
        try:
            from nucleo.database import get_conn as _gc
            from nucleo.migrations import run_migrations

            with _gc() as _c:
                run_migrations(_c)
        except Exception as exc:
            self._log_worker_failure(exc, etapa="schema_job_queue")
        now = self._now()
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                UPDATE job_queue
                SET status='pending', claimed_by='', lease_until='',
                    heartbeat_at='', updated_at=?,
                    last_error=CASE
                        WHEN COALESCE(last_error, '')='' THEN 'Lease expirado; job recuperado.'
                        ELSE last_error || ' | Lease expirado; job recuperado.'
                    END
                WHERE status='running'
                  AND (
                      (
                          COALESCE(lease_until, '') <> ''
                          AND datetime(lease_until) <= datetime(?)
                      )
                      OR (
                          COALESCE(lease_until, '') = ''
                          AND datetime(updated_at) <= datetime(?, ?)
                      )
                  )
                """,
                (now, now, now, f"-{self.lease_seconds} seconds"),
            )
            job = conn.execute(
                """
                SELECT *
                FROM job_queue
                WHERE status = 'pending'
                  AND datetime(scheduled_for) <= datetime(?)
                  AND (
                      COALESCE(retry_after, '')=''
                      OR datetime(retry_after) <= datetime(?)
                  )
                ORDER BY priority ASC, scheduled_for ASC, id ASC
                LIMIT 1
                """,
                (now, now),
            ).fetchone()
            if not job:
                conn.commit()
                return None
            attempts = int(job["attempts"] or 0) + 1
            updated = conn.execute(
                """
                UPDATE job_queue
                SET status='running', started_at=?, updated_at=?, attempts=?,
                    claimed_by=?, lease_until=?, heartbeat_at=?, finished_at=NULL
                WHERE id=? AND status='pending'
                """,
                (
                    now,
                    now,
                    attempts,
                    self.worker_id,
                    self._lease_until(),
                    now,
                    int(job["id"]),
                ),
            ).rowcount
            conn.commit()
            if updated != 1:
                return None
            claimed = dict(job)
            claimed["attempts"] = attempts
            claimed["claimed_by"] = self.worker_id
            return claimed

    def _heartbeat_job(self, job_id: Any):
        now = self._now()
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE job_queue
                SET heartbeat_at=?, lease_until=?, updated_at=?
                WHERE id=? AND status='running' AND claimed_by=?
                """,
                (now, self._lease_until(), now, int(job_id), self.worker_id),
            )
            conn.commit()

    def _renovar_lease(self, job_id: Any, job_type: Any) -> None:
        """Renova o lease do job; falha vira log detalhado (job segue rodando)."""
        try:
            self._heartbeat_job(job_id)
        except Exception as exc:
            logger.exception("Falha ao renovar lease do job %s", job_id)
            self._log_worker_failure(
                exc,
                "heartbeat",
                job_id=job_id,
                job_type=job_type,
            )

    def _execute_with_heartbeat(self, job_id: Any, job_type: Any, payload: Any):
        stop_heartbeat = threading.Event()
        result_holder: dict[str, Any] = {"result": None, "error": None}

        def renew_lease():
            interval = max(15.0, self.lease_seconds / 3)
            while not stop_heartbeat.wait(interval):
                self._renovar_lease(job_id, job_type)


        def run_job():
            try:
                result_holder["result"] = self._execute_job(job_type, payload)
            except Exception as exc:
                result_holder["error"] = exc
                self._log_worker_failure(
                    exc,
                    "execucao_job",
                    job_id=job_id,
                    job_type=job_type,
                )

        heartbeat = threading.Thread(
            target=renew_lease,
            name=f"folha-ponto-job-heartbeat-{job_id}",
            daemon=True,
        )
        worker = threading.Thread(
            target=run_job,
            name=f"folha-ponto-job-worker-{job_id}",
            daemon=True,
        )
        heartbeat.start()
        worker.start()
        worker.join(timeout=self.job_timeout_seconds)
        stop_heartbeat.set()
        heartbeat.join(timeout=2)

        if worker.is_alive():
            # Job excedeu timeout - marca como falha para retry
            raise TimeoutError(f"Job {job_id} excedeu timeout de {self.job_timeout_seconds}s")

        if result_holder["error"]:
            raise result_holder["error"]

        return result_holder["result"]

    def process_next_job(self):
        if not self.enabled:
            return None

        if maintenance_status()["active"]:
            return None
        self.drain_outbox()
        job_dict = self._claim_next_job()
        if not job_dict:
            return None
        payload = self._json_loads(job_dict.get("payload_json"))

        try:
            self._heartbeat_job(job_dict["id"])
            result = self._execute_with_heartbeat(
                job_dict["id"],
                job_dict["job_type"],
                payload,
            )
            with get_conn() as conn:
                updated = conn.execute(
                    """
                    UPDATE job_queue
                    SET status = 'completed',
                        finished_at = ?,
                        updated_at = ?,
                        result_json = ?,
                        last_error = NULL,
                        lease_until='', heartbeat_at='', retry_after='',
                        resolved_at=''
                    WHERE id = ? AND status='running' AND claimed_by=?
                    """,
                    (
                        self._now(),
                        self._now(),
                        self._json_dumps(result),
                        job_dict["id"],
                        self.worker_id,
                    ),
                ).rowcount
                if updated != 1:
                    raise RuntimeError("Lease do job foi perdido antes da conclusao.")
                conn.execute(
                    """
                    UPDATE job_queue
                    SET resolved_at=?
                    WHERE job_type=? AND status='failed'
                      AND COALESCE(resolved_at, '')=''
                      AND id<>?
                    """,
                    (self._now(), job_dict["job_type"], int(job_dict["id"])),
                )
                conn.commit()
            logger.info("Job %s concluido com sucesso.", job_dict["id"])
        except Exception as exc:  # pragma: no cover - protegido por testes indiretos
            logger.exception("Falha ao executar job %s", job_dict["id"])
            self._log_worker_failure(
                exc,
                "process_next_job",
                job_id=job_dict.get("id"),
                job_type=job_dict.get("job_type"),
            )
            final_status = (
                "failed"
                if int(job_dict.get("max_attempts") or 3)
                <= int(job_dict.get("attempts") or 0)
                else "pending"
            )
            attempts = int(job_dict.get("attempts") or 0)
            delay_seconds = min(self.max_backoff_seconds, 30 * (2 ** max(0, attempts - 1)))
            retry_at = (
                (utc_now() + timedelta(seconds=delay_seconds + random.randint(0, 15)))
                .isoformat(timespec="seconds")
                .replace("+00:00", "Z")
            )
            with get_conn() as conn:
                conn.execute(
                    """
                    UPDATE job_queue
                    SET status = ?,
                        finished_at = CASE WHEN ?='failed' THEN ? ELSE NULL END,
                        updated_at = ?,
                        last_error = ?,
                        claimed_by='', lease_until='', heartbeat_at='',
                        retry_after=?,
                        scheduled_for=CASE WHEN ?='pending' THEN ? ELSE scheduled_for END,
                        dead_lettered_at=CASE WHEN ?='failed' THEN ? ELSE '' END
                    WHERE id = ? AND claimed_by=?
                    """,
                    (
                        final_status,
                        final_status,
                        self._now(),
                        self._now(),
                        str(exc),
                        "" if final_status == "failed" else retry_at,
                        final_status,
                        retry_at,
                        final_status,
                        self._now(),
                        job_dict["id"],
                        self.worker_id,
                    ),
                )
                conn.commit()

        return job_dict["id"]

    def requeue_failed(self, job_id: Any, *, actor: Any="system"):
        now = self._now()
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            job = conn.execute(
                "SELECT id, status FROM job_queue WHERE id=?", (int(job_id),)
            ).fetchone()
            if not job or job["status"] != "failed":
                raise ValueError("Job falho nao encontrado.")
            conn.execute(
                """
                UPDATE job_queue
                SET status='pending', attempts=0, scheduled_for=?, retry_after='',
                    dead_lettered_at='', resolved_at='', last_error=NULL,
                    finished_at=NULL, claimed_by='', lease_until='', heartbeat_at='',
                    updated_at=?, created_by=?
                WHERE id=?
                """,
                (now, now, str(actor or "system")[:120], int(job_id)),
            )
            conn.commit()
        return int(job_id)

    def enqueue_security_scan(
        self,
        payload: Any = None,
        created_by: Any = "system",
        priority: Any = 100,
        scheduled_for: Any = None,
    ):
        """Agenda varredura de integridade fora do request path."""
        return self.enqueue(
            SECURITY_SCAN_JOB_TYPE,
            dict(payload or {}),
            created_by=created_by,
            priority=priority,
            scheduled_for=scheduled_for,
        )

    def enqueue_audit_chain_verify(
        self,
        payload: Any = None,
        created_by: Any = "system",
        priority: Any = 100,
        scheduled_for: Any = None,
    ):
        """Agenda verificacao completa da cadeia de auditoria."""
        return self.enqueue(
            AUDIT_CHAIN_JOB_TYPE,
            dict(payload or {}),
            created_by=created_by,
            priority=priority,
            scheduled_for=scheduled_for,
        )

    def _execute_job(self, job_type: Any, payload: Any):
        if job_type == SECURITY_SCAN_JOB_TYPE:
            from servicos.security_monitor import SecurityMonitor

            scan_kwargs = {
                key: payload[key]
                for key in SECURITY_SCAN_PAYLOAD_KEYS
                if key in payload
            }
            alerts = SecurityMonitor.scan_integrity_violations(**scan_kwargs)
            return {
                "alerts": list(alerts),
                "total": len(alerts),
                "source": payload.get("source", "system"),
            }

        if job_type == AUDIT_CHAIN_JOB_TYPE:
            # Verificacao completa: o modo incremental serve ao request path.
            from modelos.auditoria_model import verify_audit_chain

            result = verify_audit_chain(full=True)
            chain: dict[str, Any] = (
                dict(result) if isinstance(result, Mapping) else {"ok": bool(result)}
            )
            chain["source"] = payload.get("source", "system")
            return chain

        if job_type == "backup.generate":
            backup_path = backup_db()
            # Retencao fixa curta (padrao 3 dias / 3 arquivos) para nao
            # acumular dados; o payload antigo so pode encurtar esse prazo.
            try:
                requested_days = int(payload.get("retention_days", 3))
            except (TypeError, ValueError):
                requested_days = 3
            clean_old_backups(min(max(requested_days, 1), 3), preserve_latest=True)
            registrar_backup_evento(
                "geracao",
                arquivo=backup_path,
                usuario="job",
                origem=payload.get("source", "manual"),
                detalhes={"job_type": job_type},
            )
            # Full backup também (com chaves completas). O pacote completo so
            # e' gerado sobre a base ativa do sistema: se o banco ativo for
            # outro (teste/dev com base em diretorio temporario), ele NAO pode
            # ler dados/ e configs de producao — fica registrado e e' pulado.
            try:
                from scripts.full_backup_package import active_db_is_default

                if not active_db_is_default(BASE_DIR):
                    logger.warning(
                        "Full backup ignorado: banco ativo fora do padrao. "
                        "O pacote completo acompanha apenas a base ativa do sistema."
                    )
                    return {
                        "backup_file": os.path.basename(backup_path),
                        "source": payload.get("source", "manual"),
                        "full_backup": "skipped_non_default_db",
                    }
                from scripts.full_backup_package import create as full_backup_create

                full_output_dir = paths.data_path("full_backups")
                full_output_dir.mkdir(parents=True, exist_ok=True)
                full_backup_path = full_backup_create(BASE_DIR, full_output_dir)
                registrar_backup_evento(
                    "full_backup_geracao",
                    arquivo=os.path.basename(str(full_backup_path)),
                    usuario="job",
                    origem=payload.get("source", "manual"),
                    detalhes={"job_type": job_type, "full_backup": True},
                )
            except Exception as exc:
                logger.warning("Falha ao gerar full backup: %s", exc)
                self._log_worker_failure(exc, etapa="full_backup")
            return {
                "backup_file": os.path.basename(backup_path),
                "source": payload.get("source", "manual"),
            }

        if job_type == "analytics.invalidate_cache":
            analytics = AnalyticsService()
            if payload.get("mode") == "incremental":
                result = analytics.sincronizar_funcionario_periodo(
                    payload["funcionario_id"],
                    payload["mes"],
                    payload["ano"],
                )
            else:
                result = analytics.reconstruir_analytics_operacionais()
            result["source"] = payload.get("source", "manual")
            return result

        if job_type == "facial.cleanup":
            from servicos.facial_cleanup_service import process_facial_cleanup

            return process_facial_cleanup(int(payload["cleanup_id"]))

        raise ValueError(f"Tipo de job nao suportado: {job_type}")


jobs_service = JobsService()
