"""Backup, restauração, envio e download de arquivos."""

import configparser as _cp
import os
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from flask import jsonify, request, send_file, session

from modelos.backup_model import listar_backup_eventos, registrar_backup_evento
from nucleo import paths
from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import access_denied, login_required
from rotas.config.comum import (
    BASE_DIR,
    DB_BACKUP_SUFFIXES,
    FULL_BACKUP_SUFFIXES,
    RESTORE_UPLOAD_MAX_BYTES,
    _can_manage_config,
    _full_backup_dir,
    _list_uploaded_backups,
    _resolve_backup_restore_path,
    _resolve_full_backup_package,
    _restore_upload_dir,
    _store_restore_file,
    logger,
)
from scripts.full_backup_package import create as full_backup_create
from scripts.full_backup_package import discard_pending_restore as full_backup_discard_pending
from scripts.full_backup_package import pending_restore_info as full_backup_pending_info
from scripts.full_backup_package import stage_restore as full_backup_stage_restore
from servicos.backup_service import list_backups, register_external_backup, restore_db
from servicos.jobs_service import jobs_service
from servicos.telemetry_service import telemetry_service


def registrar_backup(app: Any) -> None:
    """Backup, restauração, envio e download de arquivos."""

    def _restore_with_worker_paused(filepath: Any) -> tuple[str, dict[str, object]]:
        worker_was_alive = jobs_service.get_stats().get("worker_alive", False)
        telemetry_was_alive = telemetry_service.is_alive()
        if worker_was_alive:
            jobs_service.stop_worker(wait=True, timeout=30)
        if telemetry_was_alive:
            telemetry_service.stop(timeout=10)
        try:
            return restore_db(
                str(filepath),
                actor=session.get("username", "admin"),
            )
        finally:
            if worker_was_alive:
                jobs_service.start_worker()
            if telemetry_was_alive:
                telemetry_service.start()

    @app.route("/api/backup", methods=["POST"])
    @app.route("/api/v1/configuracao/backups", methods=["POST"])
    @login_required
    def api_backup():
        if not _can_manage_config():
            return access_denied()
        try:
            job_id, created, job_status = jobs_service.enqueue_backup_job_with_status(
                created_by=request.remote_addr or "admin",
                source="manual",
            )
            if created:
                registrar_backup_evento(
                    "enfileirado",
                    status="queued",
                    usuario=request.remote_addr or "admin",
                    origem="manual",
                    detalhes={"job_id": job_id},
                )
                logger.info(
                    "Backup manual enfileirado por %s: job=%s", request.remote_addr, job_id
                )
            message = (
                "Backup enfileirado para execucao em background."
                if created else "Backup manual ja esta pendente ou em execucao."
            )
            data: dict[str, object] = {
                "ok": True,
                "queued": True,
                "created": created,
                "job_status": job_status,
                "job_id": job_id,
                "message": message,
            }
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    {"queued": True, "created": created, "job_status": job_status, "job_id": job_id},
                    status=202,
                    message=str(data["message"]),
                )
            return jsonify(data)
        except Exception as e:
            logger.error("Erro ao criar backup: %s", str(e))
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "erro_ao_criar_backup", "Erro ao criar backup.", status=500
                )
            return jsonify({"error": "Erro ao criar backup."}), 500

    @app.route("/api/backups_list", methods=["GET"])
    @app.route("/api/v1/configuracao/backups", methods=["GET"])
    @login_required
    def api_backups_list():
        if not _can_manage_config():
            return access_denied()
        try:
            backups = list_backups()
            result: list[dict[str, Any]] = []
            for b in backups:
                b = cast(dict[str, Any], b)
                dt = datetime.fromtimestamp(float(b["mtime"]))
                result.append(
                    {
                        "filename": b["filename"],
                        "size_kb": round(float(b["size"]) / 1024, 2),
                        "size_bytes": b["size"],
                        "datetime": dt.strftime("%d/%m/%Y %H:%M:%S"),
                        "filepath": b["filepath"],
                        "encrypted": b.get("encrypted", False),
                    }
                )
            for upload in _list_uploaded_backups(DB_BACKUP_SUFFIXES):
                result.append(
                    {
                        "filename": upload["filename"],
                        "size_kb": round(float(upload["size"]) / 1024, 2),
                        "size_bytes": upload["size"],
                        "datetime": datetime.fromtimestamp(
                            float(upload["mtime"])
                        ).strftime("%d/%m/%Y %H:%M:%S"),
                        "filepath": str(
                            _restore_upload_dir() / str(upload["filename"])
                        ),
                        "encrypted": str(upload["filename"]).endswith(".db.enc"),
                        "uploaded": True,
                    }
                )
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(result, meta={"count": len(result)})
            return jsonify(result)
        except Exception as e:
            logger.error("Erro ao salvar configuracao de backup: %s", str(e))
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "erro_ao_listar_backups", "Erro ao listar backups.", status=500
                )
            return jsonify({"error": "Erro ao salvar configuração de backup."}), 500

    @app.route("/api/config_backup", methods=["POST"])
    @app.route("/api/v1/configuracao/backup-policy", methods=["PUT"])
    @login_required
    def api_config_backup():
        if not _can_manage_config():
            return access_denied()
        try:
            payload = cast(dict[str, Any], request.json or {})
            hora = int(payload.get("backup_hora", 12))
            if hora < 0 or hora > 23:
                if request.path.startswith("/api/v1/"):
                    return api_v1_error(
                        "hora_invalida", "Hora deve estar entre 0 e 23.", status=400
                    )
                return jsonify({"error": "Hora deve estar entre 0 e 23"}), 400

            config_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                "config.ini",
            )
            cfg = _cp.ConfigParser()
            cfg.read(config_path, encoding="utf-8")

            if "server" not in cfg:
                cfg["server"] = {}
            cfg["server"]["backup_hora"] = str(hora)

            with open(config_path, "w", encoding="utf-8") as f:
                cfg.write(f)

            logger.info(
                "Hora do backup automático alterada para %d por %s",
                hora,
                request.remote_addr,
            )
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    {"backup_hora": hora}, message="Política de backup atualizada."
                )
            return jsonify({"ok": True, "backup_hora": hora})
        except Exception as e:
            logger.error("Erro ao carregar configuracao de backup: %s", str(e))
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "erro_ao_salvar_politica_backup",
                    "Erro ao salvar política de backup.",
                    status=500,
                )
            return jsonify({"error": "Erro ao carregar configuração de backup."}), 500

    @app.route("/api/config_backup", methods=["GET"])
    @app.route("/api/v1/configuracao/backup-policy", methods=["GET"])
    @login_required
    def api_config_backup_get():
        if not _can_manage_config():
            return access_denied()
        try:
            config_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                "config.ini",
            )
            cfg = _cp.ConfigParser()
            cfg.read(config_path, encoding="utf-8")
            hora = int(cfg.get("server", "backup_hora", fallback="12"))
            if request.path.startswith("/api/v1/"):
                return api_v1_ok({"backup_hora": hora})
            return jsonify({"backup_hora": hora})
        except Exception as e:
            logger.error("Erro ao restaurar backup: %s", str(e))
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "erro_ao_ler_politica_backup",
                    "Erro ao carregar política de backup.",
                    status=500,
                )
            return jsonify({"error": "Erro ao restaurar backup."}), 500

    @app.route("/api/backup_restore", methods=["POST"])
    @login_required
    def api_backup_restore():
        if not _can_manage_config():
            return access_denied()
        try:
            payload = cast(dict[str, Any], request.json or {})
            filename = payload.get("filename")
            filepath = _resolve_backup_restore_path(filename)
            if not filepath:
                return jsonify({"error": "Arquivo de backup inválido"}), 400
            if not filepath.exists():
                return jsonify({"error": "Arquivo de backup não encontrado"}), 404
            restored = _restore_with_worker_paused(filepath)
            prev = os.path.basename(restored[0])
            _validation = restored[1]
            logger.warning(
                "Banco restaurado para %s por %s. Backup anterior: %s",
                filename,
                request.remote_addr,
                prev,
            )
            return jsonify(
                {
                    "ok": True,
                    "message": "Backup restaurado com sucesso",
                    "previous_backup": prev,
                }
            )
        except Exception as e:
            logger.error("Erro ao listar backups: %s", str(e))
            return jsonify({"error": "Erro ao listar backups."}), 500

    @app.route("/api/v1/configuracao/backups/<path:filename>/restore", methods=["POST"])
    @login_required
    def api_v1_backup_restore(filename: Any):
        if not _can_manage_config():
            return access_denied()
        try:
            filepath = _resolve_backup_restore_path(filename)
            if not filepath:
                return api_v1_error(
                    "backup_invalido", "Arquivo de backup inválido.", status=400
                )
            if not filepath.exists():
                return api_v1_error(
                    "backup_nao_encontrado",
                    "Arquivo de backup não encontrado.",
                    status=404,
                )
            restored = _restore_with_worker_paused(filepath)
            previous = os.path.basename(restored[0])
            validation = restored[1]
            return api_v1_ok(
                {"previous_backup": previous, "validation": validation},
                message="Backup restaurado com sucesso.",
            )
        except Exception:
            logger.exception("Erro ao restaurar backup v1")
            return api_v1_error(
                "erro_ao_restaurar_backup", "Erro ao restaurar backup.", status=500
            )

    @app.route("/api/backup_download/<path:filename>", methods=["GET"])
    @app.route("/api/v1/configuracao/backups/<path:filename>/download", methods=["GET"])
    @login_required
    def api_backup_download(filename: Any):
        if not _can_manage_config():
            return access_denied()
        filepath = _resolve_backup_restore_path(filename)
        if not filepath or not filepath.exists():
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "backup_nao_encontrado", "Arquivo de backup inválido.", status=404
                )
            return jsonify({"error": "Arquivo de backup inválido"}), 404
        response = send_file(
            str(filepath), as_attachment=True, download_name=filepath.name
        )
        if request.path.startswith("/api/v1/"):
            response.headers["X-API-Version"] = "1"
        return response

    @app.route("/api/backup_events", methods=["GET"])
    @app.route("/api/v1/configuracao/backup-events", methods=["GET"])
    @login_required
    def api_backup_events():
        if not _can_manage_config():
            return access_denied()
        limit = request.args.get("limit", 30, type=int)
        items = listar_backup_eventos(limit=limit)
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(items, meta={"count": len(items), "limit": limit})
        return jsonify(items)

    @app.route("/api/full_backup/create", methods=["POST"])
    @app.route("/api/v1/configuracao/full-backup/create", methods=["POST"])
    @login_required
    def api_full_backup_create():
        if not _can_manage_config():
            return access_denied()
        try:
            # O pacote inclui dados/ e configs da base; com banco ativo fora do
            # padrao (teste/dev), gerar o pacote leria producao indevidamente.
            from scripts.full_backup_package import active_db_is_default

            if not active_db_is_default(BASE_DIR):
                if request.path.startswith("/api/v1/"):
                    return api_v1_error(
                        "full_backup_non_default_db",
                        "O pacote completo so e' gerado sobre a base ativa do sistema.",
                        status=409,
                    )
                return jsonify(
                    {"error": "O pacote completo so e' gerado sobre a base ativa do sistema."}
                ), 409
            output_dir = _full_backup_dir()
            result = full_backup_create(BASE_DIR, output_dir)
            filename = result.name
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    {"filename": filename, "path": str(result)},
                    message="Full backup criado com sucesso."
                )
            return jsonify({"ok": True, "filename": filename, "path": str(result)})
        except RuntimeError as e:
            if request.path.startswith("/api/v1/"):
                return api_v1_error("full_backup_create_failed", str(e), status=500)
            return jsonify({"error": str(e)}), 500
        except Exception:
            logger.exception("Erro ao criar full backup")
            if request.path.startswith("/api/v1/"):
                return api_v1_error("full_backup_create_error", "Erro interno.", status=500)
            return jsonify({"error": "Erro interno."}), 500

    @app.route("/api/full_backup/restore", methods=["POST"])
    @app.route("/api/v1/configuracao/full-backup/restore", methods=["POST"])
    @login_required
    def api_full_backup_restore():
        if not _can_manage_config():
            return access_denied()
        payload = request.get_json(silent=True) or {}
        filename = str(payload.get("filename") or "").strip()
        if not filename:
            if request.path.startswith("/api/v1/"):
                return api_v1_error("filename_required", "Nome do arquivo é obrigatório.", status=400)
            return jsonify({"error": "Nome do arquivo é obrigatório."}), 400
        try:
            package_path = _resolve_full_backup_package(filename)
            if package_path is None:
                if request.path.startswith("/api/v1/"):
                    return api_v1_error("package_not_found", "Pacote não encontrado.", status=404)
                return jsonify({"error": "Pacote não encontrado."}), 404
            destination = BASE_DIR
            pending = full_backup_stage_restore(package_path, destination)
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    {"pending": str(pending)},
                    message=(
                        "Restauração preparada. O serviço aplicará o pacote ao "
                        "reiniciar; o estado atual será salvo em runtime/restore_safety/."
                    ),
                )
            return jsonify(
                {
                    "ok": True,
                    "pending": str(pending),
                    "message": "Restauração preparada. Reinicie o serviço para aplicar.",
                }
            )
        except FileExistsError:
            logger.warning("Restauracao completa recusada: destino ja existe.", exc_info=True)
            message = "Ja existe uma restauracao preparada. Cancele-a antes de preparar outra."
            if request.path.startswith("/api/v1/"):
                return api_v1_error("destination_exists", message, status=400)
            return jsonify({"error": message}), 400
        except Exception:
            logger.exception("Erro ao restaurar full backup")
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "full_backup_restore_error", "Erro ao restaurar full backup.", status=500,
                )
            return jsonify({"error": "Erro ao restaurar full backup."}), 500

    @app.route("/api/full_backup/download/<path:filename>", methods=["GET"])
    @app.route("/api/v1/configuracao/full-backup/download/<path:filename>", methods=["GET"])
    @login_required
    def api_full_backup_download(filename: Any):
        if not _can_manage_config():
            return access_denied()
        filepath = _resolve_full_backup_package(filename)
        if filepath is None:
            if request.path.startswith("/api/v1/"):
                return api_v1_error("file_not_found", "Arquivo não encontrado.", status=404)
            return jsonify({"error": "Arquivo não encontrado."}), 404
        response = send_file(str(filepath), as_attachment=True, download_name=filepath.name)
        if request.path.startswith("/api/v1/"):
            response.headers["X-API-Version"] = "1"
        return response

    @app.route("/api/v1/configuracao/backup/upload", methods=["POST"])
    @login_required
    def api_backup_upload():
        """Recebe um backup simples escolhido pelo operador e o valida.

        Aceita ``file`` (arquivo do computador) ou ``server_path`` (caminho de
        um backup feito manualmente no servidor). O arquivo so' fica apto a
        restaurar depois das validacoes de integridade do SQLite.
        """
        if not _can_manage_config():
            return access_denied()
        request.max_content_length = RESTORE_UPLOAD_MAX_BYTES
        source = request.files.get("file") or request.form.get("server_path")
        if source is None:
            source = (request.get_json(silent=True) or {}).get("server_path")
        try:
            stored = _store_restore_file(source, DB_BACKUP_SUFFIXES)
        except ValueError as exc:
            return api_v1_error("backup_upload_invalid", str(exc), status=400)
        try:
            result = register_external_backup(str(stored))
        except Exception as exc:
            logger.warning("Backup enviado reprovado na validacao: %s", exc)
            for artifact in (stored, Path(f"{stored}.manifest.json")):
                if artifact.exists():
                    artifact.unlink()
            return api_v1_error(
                "backup_upload_rejected",
                "Backup invalido ou incompativel. Consulte o log do servidor.",
                status=400,
            )
        return api_v1_ok(
            {
                "filename": stored.name,
                "size": stored.stat().st_size,
                "validation": result["validation"],
            },
            message="Backup recebido e validado. Confirme a restauracao.",
        )

    @app.route("/api/v1/configuracao/full-backup/upload", methods=["POST"])
    @login_required
    def api_full_backup_upload():
        """Recebe um pacote de full backup (.tar.gz.aesgcm) para restaurar."""
        if not _can_manage_config():
            return access_denied()
        request.max_content_length = RESTORE_UPLOAD_MAX_BYTES
        source = request.files.get("file") or request.form.get("server_path")
        if source is None:
            source = (request.get_json(silent=True) or {}).get("server_path")
        try:
            stored = _store_restore_file(source, FULL_BACKUP_SUFFIXES)
        except ValueError as exc:
            return api_v1_error("full_backup_upload_invalid", str(exc), status=400)
        try:
            with stored.open("rb") as handle:
                if handle.read(8) != b"FPFULL1\0":
                    raise ValueError("Arquivo nao e' um pacote de full backup.")
        except Exception as exc:
            logger.warning("Pacote de full backup reprovado: %s", exc)
            stored.unlink(missing_ok=True)
            return api_v1_error(
                "full_backup_upload_rejected",
                "Pacote invalido: arquivo nao e' um pacote de full backup.",
                status=400,
            )
        return api_v1_ok(
            {"filename": stored.name, "size": stored.stat().st_size},
            message="Pacote recebido. Confirme a restauracao.",
        )

    @app.route("/api/full_backup/list", methods=["GET"])
    @app.route("/api/v1/configuracao/full-backup/list", methods=["GET"])
    @login_required
    def api_full_backup_list():
        if not _can_manage_config():
            return access_denied()
        backup_dir = _full_backup_dir()
        files = []
        for f in sorted(backup_dir.glob("backup_sistema_*.tar.gz.aesgcm"), key=lambda x: x.stat().st_mtime, reverse=True):
            stat = f.stat()
            files.append({
                "filename": f.name,
                "size": stat.st_size,
                "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
            })
        for upload in _list_uploaded_backups(FULL_BACKUP_SUFFIXES):
            files.append({
                "filename": upload["filename"],
                "size": upload["size"],
                "mtime": datetime.fromtimestamp(upload["mtime"]).isoformat(),
                "size_mb": round(upload["size"] / (1024 * 1024), 2),
                "uploaded": True,
            })
        pending = None if paths.empresa_isolada() else full_backup_pending_info(BASE_DIR)
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(files, meta={"count": len(files), "pending": pending})
        return jsonify(files)

    @app.route("/api/v1/configuracao/full-backup/restore/cancel", methods=["POST"])
    @login_required
    def api_full_backup_restore_cancel():
        """Cancela uma restauracao preparada, antes de ser aplicada."""
        if not _can_manage_config():
            return access_denied()
        try:
            discarded = full_backup_discard_pending(BASE_DIR)
        except OSError:
            logger.exception("Falha ao cancelar restauracao pendente")
            return api_v1_error(
                "full_backup_cancel_failed",
                "Nao foi possivel cancelar a restauracao. Consulte o log do servidor.",
                status=500,
            )
        return api_v1_ok(
            {"discarded": discarded},
            message=(
                "Restauracao pendente cancelada."
                if discarded
                else "Nao havia restauracao pendente."
            ),
        )
