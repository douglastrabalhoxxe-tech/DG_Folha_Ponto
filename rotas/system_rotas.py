"""
Rotas de observabilidade e runtime.
"""

import json
import os
from datetime import datetime
from typing import Any, cast

from flask import jsonify, make_response, render_template, request

from modelos.auditoria_model import verify_audit_chain
from modelos.funcionarios_model import get_funcionarios
from nucleo import build_info
from nucleo.api_response import api_v1_ok
from nucleo.auth import access_denied, has_permission, permission_required
from nucleo.database import get_conn
from nucleo.migrations import migration_status
from nucleo.structured_logger import get_logs_count
from servicos.alerts_service import AlertsService
from servicos.contingencia_service import (
    catalogo_contingencia,
    listar_contingencias,
    resumo_contingencias,
)
from servicos.jobs_service import jobs_service
from servicos.monitoring_service import (
    build_operational_readiness_snapshot,
    build_system_health_snapshot,
    build_technical_audit_summary,
    runtime_monitor,
)
from servicos.suporte_service import build_suporte_diagnostico
from servicos.telemetry_service import telemetry_service


def init_system_routes(app: Any):
    def _safe_cache_stats(stats: Any) -> dict[str, Any]:
        hidden = {"last_error", "redis_url", "redis_configured"}
        stats_map = cast(dict[str, Any], stats or {})
        return {key: value for key, value in stats_map.items() if key not in hidden}

    @app.route("/api/system/metrics", methods=["GET"])
    @app.route("/api/v1/system/metrics", methods=["GET"])
    @permission_required("system.metrics")
    def system_metrics():
        with get_conn() as conn:
            total_funcionarios = conn.execute(
                "SELECT COUNT(*) FROM funcionarios WHERE ativo = 1"
            ).fetchone()[0]
            total_usuarios = conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]
            total_registros = conn.execute(
                "SELECT COUNT(*) FROM registros_ponto"
            ).fetchone()[0]
            migrations = migration_status(conn)
            audit_chain = verify_audit_chain(conn)

        alertas = AlertsService.obter_resumo_alertas()
        health = cast(dict[str, Any], build_system_health_snapshot())
        operations = cast(dict[str, Any], build_operational_readiness_snapshot())
        request_summary = runtime_monitor.get_request_summary()
        v1_request_summary = runtime_monitor.get_request_summary(prefix="/api/v1/")
        retired_api_attempts = runtime_monitor.get_retired_api_attempts()
        job_stats = jobs_service.get_stats()

        payload: dict[str, Any] = {
            "status": health["status"],
            "timestamp": health["timestamp"],
            "operations": operations,
            "runtime": {
                "uptime_seconds": runtime_monitor.uptime_seconds(),
                "python_pid": os.getpid(),
                "requests": request_summary,
                "v1_requests": v1_request_summary,
                "retired_api_attempts": retired_api_attempts,
            },
            "application": {
                "funcionarios_ativos": total_funcionarios,
                "usuarios": total_usuarios,
                "registros_ponto": total_registros,
                "logs_auditoria": get_logs_count(),
                "alertas": alertas,
            },
            "dependencies": {
                "cache": _safe_cache_stats(health["services"]["cache"]["stats"]),
                "jobs": job_stats,
                "external_dependencies": health["services"]["external_dependencies"],
            },
            "integrity": {
                "migrations": migrations,
                "audit_chain": audit_chain,
            },
            "telemetry": telemetry_service.history(limit=24),
            "route_latency": {
                "summary": request_summary,
                "v1_summary": v1_request_summary,
                "top_slowest": runtime_monitor.get_route_metrics(),
                "v1_top_slowest": runtime_monitor.get_route_metrics(prefix="/api/v1/"),
            },
            "alerts": health["alerts"],
        }
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(payload)
        return jsonify(payload)

    @app.route("/api/v1/system/telemetry", methods=["GET", "POST"])
    @permission_required("system.metrics")
    def api_v1_system_telemetry():
        if request.method == "POST":
            return api_v1_ok(
                telemetry_service.capture(),
                message="Snapshot de telemetria persistido.",
            )
        limit = request.args.get("limit", 96, type=int)
        items = telemetry_service.history(limit=limit)
        return api_v1_ok(items, meta={"count": len(items)})

    @app.route("/api/system/health/export", methods=["GET"])
    @app.route("/api/v1/system/health/export", methods=["GET"])
    @permission_required("system.metrics")
    def system_health_export():
        payload = build_technical_audit_summary()
        body = json.dumps(payload, ensure_ascii=False, indent=2)
        response = make_response(body)
        response.headers["Content-Type"] = "application/json; charset=utf-8"
        response.headers["Content-Disposition"] = (
            "attachment; filename="
            f"saude_tecnica_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        if request.path.startswith("/api/v1/"):
            response.headers["X-API-Version"] = "1"
        return response

    @app.route("/api/v1/system/health", methods=["GET"])
    def system_health_alias():
        snapshot = cast(dict[str, Any], build_system_health_snapshot())
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        payload: dict[str, Any] = {
            "status": snapshot["status"],
            "version": build_info.read_app_version(base_dir),
        }
        # PT-01: commit e branch so para quem tem system.metrics (nao anonimo).
        if has_permission("system.metrics"):
            payload["commit"] = build_info.read_git_commit_short(base_dir)
            payload["branch"] = build_info.read_git_branch(base_dir)
        return api_v1_ok(payload, status=200 if snapshot["status"] == "ok" else 503)

    @app.route("/sistema/saude", methods=["GET"])
    @permission_required("system.metrics")
    def system_health_page():
        health = cast(dict[str, Any], build_system_health_snapshot())
        operations = cast(dict[str, Any], build_operational_readiness_snapshot())
        request_summary = runtime_monitor.get_request_summary()
        v1_request_summary = runtime_monitor.get_request_summary(prefix="/api/v1/")
        retired_api_attempts = runtime_monitor.get_retired_api_attempts()
        return render_template(
            "sistema_saude.html",
            active="system_health",
            health=health,
            operations=operations,
            jobs=jobs_service.get_stats(),
            routes=runtime_monitor.get_route_metrics(),
            v1_routes=runtime_monitor.get_route_metrics(prefix="/api/v1/"),
            request_summary=request_summary,
            v1_request_summary=v1_request_summary,
            retired_api_attempts=retired_api_attempts,
            telemetry=telemetry_service.history(limit=24),
        )

    @app.route("/sistema/saude-mobile", methods=["GET"])
    @permission_required("system.metrics")
    def system_health_mobile_page():
        """Visao compacta para celular do admin: health, backup, jobs falhos."""
        health = cast(dict[str, Any], build_system_health_snapshot())
        operations = cast(dict[str, Any], build_operational_readiness_snapshot())
        jobs = cast(dict[str, Any], jobs_service.get_stats())
        return render_template(
            "sistema_saude_mobile.html",
            active="system_health",
            health=health,
            operations=operations,
            jobs=jobs,
        )

    @app.route("/api/system/ops-summary", methods=["GET"])
    @app.route("/api/v1/system/operations-summary", methods=["GET"])
    @permission_required("system.metrics")
    def api_system_ops_summary():
        health = cast(dict[str, Any], build_system_health_snapshot())
        operations = cast(dict[str, Any], build_operational_readiness_snapshot())
        jobs = cast(dict[str, Any], jobs_service.get_stats())
        backups = cast(dict[str, Any], operations.get("backups") or {})
        latest = cast(dict[str, Any], backups.get("latest") or {})
        services = cast(dict[str, Any], health.get("services") or {})
        database = cast(dict[str, Any], services.get("database") or {})
        counts = cast(dict[str, Any], jobs.get("counts") or {})
        alerts = cast(list[Any], health.get("alerts") or [])
        data: dict[str, Any] = {
            "ok": True,
            "status": health.get("status"),
            "timestamp": health.get("timestamp"),
            "database_ok": database.get("ok"),
            "backup": {
                "latest": latest.get("filename"),
                "age_hours": backups.get("age_hours"),
                "stale": backups.get("stale"),
            },
            "jobs": {
                "worker_alive": jobs.get("worker_alive"),
                "pending": counts.get("pending"),
                "failed": counts.get("failed"),
            },
            "alerts": len(alerts),
        }
        if request.path.startswith("/api/v1/"):
            data.pop("ok", None)
            return api_v1_ok(data)
        return jsonify(data)

    @app.route("/suporte", methods=["GET"])
    @permission_required("system.metrics")
    def suporte_page():
        diagnostico = build_suporte_diagnostico()
        return render_template(
            "suporte.html",
            active="support_center",
            diagnostico=diagnostico,
        )

    @app.route("/api/suporte/diagnostico", methods=["GET"])
    @app.route("/api/v1/system/support-diagnostic", methods=["GET"])
    @permission_required("system.metrics")
    def api_suporte_diagnostico():
        data = build_suporte_diagnostico()
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(data)
        return jsonify(data)

    @app.route("/api/system/events", methods=["GET"])
    @app.route("/api/v1/system/events", methods=["GET"])
    @permission_required("system.metrics")
    def api_system_events():
        """
        Lista eventos internos do sistema (T6).
        ---
        tags:
          - Sistema
        parameters:
          - name: limit
            in: query
            type: integer
            default: 50
          - name: tipo
            in: query
            type: string
            description: Filtrar por tipo (ex. ciencia_espelho, vale_lancado, aviso_rh)
          - name: funcionario_id
            in: query
            type: integer
        responses:
          200:
            description: Lista de eventos
        """
        from servicos.system_events_service import listar_eventos

        limit = request.args.get("limit", 50, type=int)
        tipo = (request.args.get("tipo") or "").strip()
        fid = request.args.get("funcionario_id", type=int)
        if fid:
            # Pentest 2026-12-12 (varredura de escopo): filtrar por funcionário
            # fora do escopo do usuário não pode vazar eventos de terceiros.
            from nucleo.access_scope import can_access_employee
            from nucleo.database import get_conn

            with get_conn() as conn:
                if not can_access_employee(conn, fid):
                    return access_denied()
        items = listar_eventos(limit=limit, tipo=tipo, funcionario_id=fid)
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(items, meta={"count": len(items)})
        return jsonify({"ok": True, "eventos": items, "total": len(items)})

    @app.route("/contingencia", methods=["GET"])
    @permission_required("contingencia.manage")
    def contingencia_page():
        return render_template(
            "contingencia.html",
            active="contingencia",
            catalogo=catalogo_contingencia(),
            resumo=resumo_contingencias(),
            funcionarios=get_funcionarios(apenas_ativos=True, force_all=True),
            contingencias=listar_contingencias(limite=80),
            hoje=datetime.now().date().isoformat(),
        )

    return app
# pyright: reportUnusedFunction=false
