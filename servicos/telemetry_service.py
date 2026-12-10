"""Persistencia de telemetria operacional."""

from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any, cast

from nucleo.database import get_conn
from nucleo.maintenance import status as maintenance_status
from nucleo.time_utils import utc_now, utc_now_iso
from servicos.backup_service import backup_encryption_configured, list_backups
from servicos.jobs_service import jobs_service
from servicos.monitoring_service import runtime_monitor

logger = logging.getLogger(__name__)


class TelemetryService:
    def __init__(self):
        self.interval_seconds = max(
            30,
            int(os.getenv("FOLHA_PONTO_TELEMETRY_SECONDS", "300")),
        )
        self._stop_event = threading.Event()
        self._thread = None
        self._lock = threading.Lock()

    @staticmethod
    def _table_columns(conn: Any, table_name: Any) -> set[str]:
        rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        return {str(row["name"]) for row in rows}

    @classmethod
    def _table_exists(cls, conn: Any, table_name: Any) -> bool:
        return bool(cls._table_columns(conn, table_name))

    @staticmethod
    def _now() -> str:
        return utc_now_iso()

    @staticmethod
    def _backup_age_hours() -> float | None:
        backups = list_backups()
        if not backups:
            return None
        newest = max(float(str(item.get("mtime") or 0)) for item in backups)
        if not newest:
            return None
        return round(
            max(0.0, (utc_now().timestamp() - newest) / 3600),
            2,
        )

    def capture(self) -> dict[str, Any]:
        requests = cast(dict[str, Any], runtime_monitor.get_request_summary())
        latency = cast(dict[str, Any], runtime_monitor.get_latency_assessment())
        jobs = cast(dict[str, Any], jobs_service.get_stats())
        counts = cast(dict[str, Any], jobs.get("counts") or {})
        backup_age = self._backup_age_hours()
        alerts: list[str] = []
        with get_conn() as conn:
            from modelos.auditoria_model import verify_audit_chain
            from nucleo.migrations import migration_status

            migrations = cast(dict[str, Any], migration_status(conn))
            audit_chain = cast(dict[str, Any], verify_audit_chain(conn))
        if requests["total_requests"] >= 20 and requests["error_rate"] >= 5:
            alerts.append("taxa_erros_http_alta")
        if requests["server_errors"] > 0:
            alerts.append("erros_http_5xx")
        if latency["status"] == "warning":
            alerts.append("latencia_p95_alta")
        if counts.get("pending", 0) and not jobs.get("worker_alive"):
            alerts.append("worker_jobs_parado")
        if counts.get("failed", 0):
            alerts.append("jobs_com_falha")
        if backup_age is None or backup_age > 48:
            alerts.append("backup_ausente_ou_desatualizado")
        if not backup_encryption_configured():
            alerts.append("backup_sem_criptografia")
        if migrations.get("pending"):
            alerts.append("migracoes_pendentes")
        if not audit_chain.get("ok"):
            alerts.append("cadeia_auditoria_invalida")

        status = "ok" if not alerts else "degraded"
        captured_at = self._now()
        with get_conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO telemetria_snapshots (
                    capturado_em, status, total_requests, total_errors,
                    client_errors, server_errors, error_rate, p95_ms,
                    jobs_pending, jobs_failed, worker_alive,
                    backup_age_hours, alertas_json, jobs_failed_active
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    captured_at,
                    status,
                    requests["total_requests"],
                    requests["total_errors"],
                    requests["client_errors"],
                    requests["server_errors"],
                    requests["error_rate"],
                    requests["p95_ms"],
                    counts.get("pending", 0),
                    counts.get("failed_history", counts.get("failed", 0)),
                    1 if jobs.get("worker_alive") else 0,
                    backup_age,
                    json.dumps(alerts, ensure_ascii=True),
                    counts.get("failed", 0),
                ),
            )
            conn.execute("""
                DELETE FROM telemetria_snapshots
                WHERE id NOT IN (
                    SELECT id FROM telemetria_snapshots
                    ORDER BY id DESC LIMIT 2016
                )
                """)
            conn.commit()

        snapshot: dict[str, Any] = {
            "id": int(cursor.lastrowid or 0),
            "capturado_em": captured_at,
            "status": status,
            "requests": requests,
            "latency": latency,
            "jobs": jobs,
            "backup_age_hours": backup_age,
            "migrations": migrations,
            "audit_chain": audit_chain,
            "alerts": alerts,
        }
        return snapshot

    def history(self, limit: Any = 96) -> list[dict[str, Any]]:
        with get_conn() as conn:
            if not self._table_exists(conn, "telemetria_snapshots"):
                return []
            rows = conn.execute(
                """
                SELECT * FROM telemetria_snapshots
                ORDER BY id DESC LIMIT ?
                """,
                (max(1, min(int(limit), 2016)),),
            ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["alertas"] = json.loads(item.pop("alertas_json") or "[]")
            items.append(item)
        return items

    def start(self):
        with self._lock:
            if self._thread and self._thread.is_alive():
                return False
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name="folha-ponto-telemetry",
                daemon=True,
            )
            self._thread.start()
        return True

    def is_alive(self):
        return bool(self._thread and self._thread.is_alive())

    def stop(self, timeout: Any=10):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=max(1, float(timeout)))
            if self._thread.is_alive():
                raise TimeoutError("Telemetria nao encerrou dentro do prazo.")
        return True

    def _loop(self):
        if self._stop_event.wait(10):
            return
        while not self._stop_event.is_set():
            try:
                if not maintenance_status()["active"]:
                    self.capture()
            except Exception as exc:
                # L3: log detalhado do erro (mensagem ao usuario preservada).
                from nucleo.error_logger import log_exception
                log_exception(exc, {"origem": "telemetry", "etapa": "captura"})
                logger.exception("Falha ao persistir telemetria operacional.")
            self._stop_event.wait(self.interval_seconds)


telemetry_service = TelemetryService()
