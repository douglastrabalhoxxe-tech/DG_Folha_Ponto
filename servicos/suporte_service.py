import os
from typing import Any, cast

from nucleo.structured_logger import get_logs_recent
from servicos.jobs_service import jobs_service
from servicos.monitoring_service import (
    build_operational_readiness_snapshot,
    build_system_health_snapshot,
    runtime_monitor,
)
from servicos.reconhecimento_facial_service import status_motor_facial


def _check_by_id(operations: Any, check_id: Any) -> dict[str, Any]:
    for item in operations.get("checks", []):
        if item.get("id") == check_id:
            return item
    return {"id": check_id, "title": check_id, "status": "warning", "detail": "Nao verificado."}


def _component_from_check(
    operations: Any, check_id: Any, title: Any = None
) -> dict[str, Any]:
    check = _check_by_id(operations, check_id)
    return {
        "id": check_id,
        "titulo": title or check.get("title") or check_id,
        "status": check.get("status") or "warning",
        "detalhe": check.get("detail") or "",
    }


def _job_errors(jobs: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for job in jobs:
        last_error = str(job.get("last_error") or "").strip()
        if not last_error:
            continue
        items.append(
            {
                "origem": "job",
                "titulo": job.get("job_type") or "job",
                "detalhe": last_error[:500],
                "quando": job.get("updated_at") or job.get("created_at") or "",
            }
        )
    return items


def _structured_errors() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in get_logs_recent(limit=10, status="failure"):
        error = str(item.get("error") or "").strip()
        items.append(
            {
                "origem": "logs_auditoria",
                "titulo": f"{item.get('resource') or '-'} / {item.get('action') or '-'}",
                "detalhe": error[:500] if error else str(item.get("details") or "")[:500],
                "quando": item.get("timestamp") or "",
            }
        )
    return items


def _procedimentos_reinicio() -> list[dict[str, Any]]:
    return [
        {
            "titulo": "Reiniciar servidor web",
            "passos": [
                "Abrir PowerShell em D:\\Folha_ponto.",
                "Executar scripts\\windows\\parar_servidor.ps1.",
                "Executar scripts\\windows\\iniciar_servidor.ps1.",
                "Conferir /health e /api/system/metrics.",
            ],
        },
        {
            "titulo": "Abrir servidor em modo console",
            "passos": [
                "Abrir PowerShell em D:\\Folha_ponto.",
                "Abrir FolhaPontoTray.exe e iniciar o servico Folha Ponto.",
                "Manter a janela aberta enquanto estiver em atendimento.",
            ],
        },
        {
            "titulo": "Conferir backup antes de manutencao",
            "passos": [
                "Entrar em Configuracoes.",
                "Verificar o ultimo backup listado.",
                "Gerar novo backup pela tela antes de restaurar ou atualizar.",
            ],
        },
    ]


def build_suporte_diagnostico() -> dict[str, Any]:
    health = cast(dict[str, Any], build_system_health_snapshot())
    operations = cast(dict[str, Any], build_operational_readiness_snapshot())
    recent_jobs = jobs_service.list_jobs(limit=20)
    motor = status_motor_facial()

    componentes: list[dict[str, Any]] = [
        {
            "id": "server",
            "titulo": "Servidor",
            "status": "ok" if health.get("status") == "ok" else "warning",
            "detalhe": f"PID {os.getpid()} | uptime {int(runtime_monitor.uptime_seconds())}s",
        },
        _component_from_check(operations, "database", "Banco principal"),
        _component_from_check(operations, "tablet_database", "Banco tablet/mobile"),
        _component_from_check(operations, "backup", "Backup"),
        _component_from_check(operations, "android_apks", "APKs internos"),
        _component_from_check(operations, "android_signing_key", "Chave APK"),
        {
            "id": "motor_facial",
            "titulo": "Motor facial",
            "status": "ok" if motor.get("disponivel") else "error",
            "detalhe": (
                f"OpenCV {motor.get('opencv_versao') or ''}"
                if motor.get("disponivel")
                else motor.get("motivo") or "Motor indisponivel."
            ),
        },
        _component_from_check(operations, "jobs", "Jobs"),
        _component_from_check(operations, "route_latency", "Latencia"),
    ]

    ultimos_erros: list[dict[str, Any]] = (
        _job_errors(recent_jobs) + _structured_errors()
    )
    checks_com_atencao: list[dict[str, Any]] = [
        {
            "origem": "check",
            "titulo": item.get("title") or item.get("id"),
            "detalhe": item.get("detail") or "",
            "quando": operations.get("timestamp") or "",
        }
        for item in operations.get("checks", [])
        if item.get("status") in {"warning", "error"}
    ]

    return {
        "status": operations.get("status") or health.get("status"),
        "timestamp": operations.get("timestamp") or health.get("timestamp"),
        "componentes": componentes,
        "ultimos_erros": (checks_com_atencao + ultimos_erros)[:20],
        "procedimentos": _procedimentos_reinicio(),
        "metricas": {
            "requests": runtime_monitor.get_request_summary(),
            "rotas_lentas": runtime_monitor.get_route_metrics(limit=5),
            "health_alerts": health.get("alerts", []),
        },
    }
