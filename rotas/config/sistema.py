"""Caminhos, jornada, atalhos, reinício do serviço e tarefas em segundo plano."""

from datetime import datetime
from pathlib import Path
from typing import Any, cast

from flask import jsonify, request, session

from nucleo import paths
from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import access_denied, has_permission, login_required
from nucleo.database import validate_managed_path
from rotas.config.comum import (
    BASE_DIR,
    TRAY_TASK_NAME,
    WINDOWS_SCRIPTS_DIR,
    JobsResponse,
    _can_manage_config,
    _run_windows_script,
    _runtime_paths_payload,
    _write_config_values,
    logger,
)
from servicos.jobs_service import jobs_service
from servicos.ponto_import_service import expected_schedule_config, save_expected_schedule_config


def registrar_sistema(app: Any) -> None:
    """Caminhos, jornada, atalhos, reinício do serviço e tarefas em segundo plano."""

    @app.route("/api/config", methods=["GET"])
    @app.route("/api/v1/configuracao", methods=["GET"])
    @login_required
    def api_config_get():
        if not _can_manage_config():
            return access_denied()
        data = _runtime_paths_payload()
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(data)
        return jsonify(data)

    @app.route("/api/config/paths", methods=["POST"])
    @app.route("/api/v1/configuracao/caminhos", methods=["PATCH"])
    @login_required
    def api_config_paths_post():
        if not _can_manage_config():
            return access_denied()
        payload = cast(dict[str, Any], request.json or {})
        database_path = str(payload.get("database_path") or "").strip()
        backup_path = str(payload.get("backup_path") or "").strip()

        updates: dict[str, dict[str, str]] = {}
        try:
            validated_database = (
                validate_managed_path(database_path, kind="database")
                if database_path
                else ""
            )
            validated_backup = (
                validate_managed_path(backup_path, kind="backup")
                if backup_path
                else ""
            )
        except ValueError as exc:
            if request.path.startswith("/api/v1/"):
                return api_v1_error("caminho_invalido", str(exc), status=400)
            return jsonify({"error": str(exc)}), 400

        if "database_path" in payload:
            updates.setdefault("database", {})["path"] = validated_database
            if validated_database and validated_database != ":memory:":
                Path(validated_database).parent.mkdir(parents=True, exist_ok=True)
        if "backup_path" in payload:
            updates.setdefault("backup", {})["path"] = validated_backup
            if validated_backup:
                Path(validated_backup).mkdir(parents=True, exist_ok=True)
        if updates:
            _write_config_values(updates)
            logger.warning(
                "Caminhos operacionais atualizados por %s: %s",
                request.remote_addr,
                updates,
            )

        data: dict[str, object] = {
            "ok": True,
            "restart_required": True,
            "message": "Caminhos salvos no config.ini. Reinicie o servidor para aplicar banco/backup em runtime.",
            "paths": _runtime_paths_payload(),
        }
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(
                {"restart_required": data["restart_required"], "paths": data["paths"]},
                message=str(data["message"]),
            )
        return jsonify(data)

    @app.route("/api/config/jornada", methods=["GET", "POST"])
    @app.route("/api/v1/configuracao/jornada", methods=["GET", "PUT"])
    @login_required
    def api_config_jornada():
        if not _can_manage_config():
            return access_denied()
        if request.method == "GET":
            data = expected_schedule_config()
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(data)
            return jsonify(data)
        try:
            schedule = save_expected_schedule_config(request.json or {})
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(schedule, message="Jornada atualizada.")
            return jsonify({"ok": True, "jornada": schedule})
        except ValueError as exc:
            if request.path.startswith("/api/v1/"):
                return api_v1_error("jornada_invalida", str(exc), status=400)
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/config/shortcuts", methods=["POST"])
    @app.route("/api/v1/configuracao/atalhos", methods=["POST"])
    @login_required
    def api_config_shortcuts_post():
        if not _can_manage_config():
            return access_denied()

        def shortcut_response(data: dict[str, Any], status: int):
            if not request.path.startswith("/api/v1/"):
                return jsonify(data), status
            if status >= 400:
                return api_v1_error(
                    "acao_atalho_falhou",
                    data.get("error") or "Falha ao executar ação de atalho.",
                    status=status,
                    data=data,
                )
            return api_v1_ok(data)

        payload = cast(dict[str, Any], request.json or {})
        action = str(payload.get("action") or "").strip()
        if action == "install_startup":
            data, status = _run_windows_script(
                ["schtasks.exe", "/Change", "/TN", TRAY_TASK_NAME, "/ENABLE"]
            )
            return shortcut_response(data, status)
        if action == "remove_startup":
            data, status = _run_windows_script(
                ["schtasks.exe", "/Change", "/TN", TRAY_TASK_NAME, "/DISABLE"]
            )
            return shortcut_response(data, status)
        if action == "install_shortcuts":
            data, status = _run_windows_script(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(WINDOWS_SCRIPTS_DIR / "instalar_atalhos_usuario.ps1"),
                    "-BaseDir",
                    str(BASE_DIR),
                ]
            )
            return shortcut_response(data, status)
        if request.path.startswith("/api/v1/"):
            return api_v1_error("acao_invalida", "Ação inválida.", status=400)
        return jsonify({"error": "Ação inválida"}), 400

    @app.route("/api/v1/configuracao/servico/reiniciar", methods=["POST"])
    @login_required
    def api_servico_reiniciar():
        """Pede ao supervisor do servico que reinicie a aplicacao.

        O supervisor roda em outro processo e e' o unico que pode encerrar e
        religar a aplicacao com seguranca: ele tambem aplica uma restauracao
        de full backup preparada. Aqui apenas registramos o pedido em um
        arquivo-sinal dentro de ``runtime/``; o supervisor o consome em ate
        alguns segundos. Nao tentamos reiniciar o proprio servico Windows de
        dentro dele (isso deixava o servico parado).
        """
        if not _can_manage_config():
            return access_denied()
        runtime_dir = paths.runtime_dir(BASE_DIR)
        try:
            runtime_dir.mkdir(parents=True, exist_ok=True)
            (runtime_dir / "restart_requested").write_text(
                datetime.now().isoformat(), encoding="utf-8"
            )
        except OSError:
            logger.exception("Falha ao registrar pedido de reinicio")
            return api_v1_error(
                "reinicio_falhou",
                "Nao foi possivel registrar o pedido de reinicio. Consulte o log do servidor.",
                status=500,
            )
        return api_v1_ok(
            message=(
                "Reinicio solicitado. A aplicacao sera reiniciada pelo servico "
                "em alguns segundos."
            )
        )

    @app.route("/api/jobs", methods=["GET", "POST"])
    @app.route("/api/v1/configuracao/jobs", methods=["GET", "POST"])
    @login_required
    def api_jobs():
        if not (_can_manage_config() or has_permission("jobs.manage")):
            return access_denied()

        if request.method == "GET":
            limit = request.args.get("limit", 12, type=int)
            data: JobsResponse = {
                "stats": jobs_service.get_stats(),
                "items": jobs_service.list_jobs(limit=limit),
            }
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    data, meta={"count": len(data["items"]), "limit": limit}
                )
            return jsonify(data)

        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        action = str(payload.get("action") or "").strip().lower()
        if action == "requeue":
            try:
                job_id = jobs_service.requeue_failed(
                    int(payload.get("job_id") or 0),
                    actor=session.get("username") or "admin",
                )
            except (TypeError, ValueError) as exc:
                if request.path.startswith("/api/v1/"):
                    return api_v1_error("job_requeue_invalido", str(exc), status=400)
                return jsonify({"error": str(exc)}), 400
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    {"job_id": job_id}, status=202, message="Job reenfileirado."
                )
            return jsonify({"ok": True, "job_id": job_id})

        job_type = str(payload.get("job_type") or "").strip()
        if job_type == "backup.generate":
            job_id, created, job_status = jobs_service.enqueue_backup_job_with_status(
                created_by=session.get("username") or "admin",
                source="manual",
            )
        elif job_type == "analytics.invalidate_cache":
            job_id = jobs_service.enqueue_analytics_refresh(
                created_by=session.get("username") or "admin",
                source="manual",
            )
        else:
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "tipo_job_invalido", "Tipo de job inválido.", status=400
                )
            return jsonify({"error": "Tipo de job invalido"}), 400

        if job_type == "backup.generate":
            message = "Job enfileirado." if created else "Backup manual ja esta pendente ou em execucao."
            data = {"job_id": job_id, "created": created, "job_status": job_status}
        else:
            message = "Job enfileirado."
            data = {"job_id": job_id}
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(data, status=202, message=message)
        return jsonify({"ok": True, **data, "message": message})
