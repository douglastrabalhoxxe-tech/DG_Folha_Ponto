"""Documentos, regras, escalas, justificativas, dossiê e pacote de auditoria."""

import contextlib
import io
import os
import unicodedata
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from flask import current_app, jsonify, request, send_file, session
from werkzeug.utils import secure_filename

from nucleo.access_scope import can_access_employee
from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.database import get_conn
from nucleo.documentos_vinculo import anexo_pertenece_ao_funcionario
from nucleo.field_crypto import decrypt_text
from rotas.analytics.comum import _analytics_json, _build_response, _parse_filters, analytics_required
from servicos.analytics_service import AnalyticsService


def registrar_documentos(
    app: Any,
    analytics_service: AnalyticsService,
) -> None:
    """Documentos, regras, escalas, justificativas, dossiê e pacote de auditoria."""

    base_dir = Path(__file__).resolve().parents[2]

    allowed_justificativa_ext = {
        "pdf",
        "png",
        "jpg",
        "jpeg",
        "webp",
        "doc",
        "docx",
        "xls",
        "xlsx",
        "txt",
    }

    def _documentacao_root():
        config = cast(Mapping[str, Any], current_app.config)
        configured = (
            config.get("DOCUMENTACAO_DIR")
            or os.environ.get("FOLHA_PONTO_DOCUMENTACAO_DIR")
            or ""
        )
        return (
            Path(configured).resolve()
            if configured
            else (base_dir / "documentação").resolve()
        )

    def _slug_folder(value: Any, fallback: Any):
        normalized = (
            unicodedata.normalize("NFKD", value or "")
            .encode("ascii", "ignore")
            .decode("ascii")
        )
        slug = secure_filename(normalized).strip("._-")
        return slug or f"funcionario_{fallback}"

    def _funcionario_clt_para_documento(funcionario_id: Any):
        with get_conn() as conn:
            if not can_access_employee(conn, int(funcionario_id)):
                return None, "Funcionário fora do seu escopo de acesso."
            row = conn.execute(
                """
                SELECT id, nome, tipo_pagamento, cnpj_terceirizado_hash
                FROM funcionarios
                WHERE id = ? AND ativo = 1
                """,
                (funcionario_id,),
            ).fetchone()
        if not row:
            return None, "Funcionário não encontrado."
        if (row["tipo_pagamento"] or "hora") != "mensal" or (
            row["cnpj_terceirizado_hash"] or ""
        ).strip():
            return None, "Justificativas com anexo são aplicadas apenas a CLT."
        return row, ""

    def _salvar_anexo_justificativa(funcionario_id: Any, arquivo: Any):
        if not arquivo or not arquivo.filename:
            return ""
        original = secure_filename(arquivo.filename)
        ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
        if ext not in allowed_justificativa_ext:
            raise ValueError("Tipo de arquivo não permitido para justificativa.")
        if request.content_length and request.content_length > 12 * 1024 * 1024:
            raise ValueError("Arquivo muito grande. Limite de 12 MB.")

        funcionario, erro = _funcionario_clt_para_documento(funcionario_id)
        if erro:
            raise ValueError(erro)

        nome = decrypt_text(funcionario["nome"])
        pasta_funcionario = _documentacao_root() / _slug_folder(nome, funcionario_id)
        pasta_funcionario.mkdir(parents=True, exist_ok=True)

        # R-05: nome unico com criacao exclusiva e validacao do formato real
        # do conteudo, e nao apenas da extensao informada.
        from nucleo.anexos_seguranca import (
            AnexoInvalido,
            cifrar_anexo,
            nome_unico,
            permissao_restrita,
            validar_conteudo,
        )

        try:
            destino = nome_unico(pasta_funcionario, ext, original)
        except AnexoInvalido as exc:
            raise ValueError(str(exc)) from exc
        arquivo.save(str(destino))
        try:
            validar_conteudo(destino, ext)
        except AnexoInvalido as exc:
            with contextlib.suppress(OSError):
                destino.unlink()
            raise ValueError(str(exc)) from exc
        permissao_restrita(destino)
        cifrar_anexo(destino)
        return (
            str(destino.relative_to(base_dir))
            if destino.is_relative_to(base_dir)
            else str(destino)
        )

    def _resolve_anexo_justificativa(anexo_path: Any):
        raw = str(anexo_path or "").strip()
        if not raw:
            return None
        candidate = Path(raw)
        candidate = (base_dir / raw).resolve() if not candidate.is_absolute() else candidate.resolve()
        root = _documentacao_root()
        try:
            candidate.relative_to(root)
        except ValueError:
            return None
        return candidate if candidate.exists() and candidate.is_file() else None

    @app.route("/api/analytics/pacote-auditoria", methods=["GET"])
    @app.route("/api/v1/analytics/audit-package", methods=["GET"])
    @analytics_required
    def api_analytics_pacote_auditoria():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        dados = analytics_service.obter_pacote_mensal_auditoria(mes, ano, filters)
        return _analytics_json("analytics.audit_package", dados, mes, ano, filters)

    @app.route("/api/analytics/documentos-pendentes", methods=["GET"])
    @app.route("/api/v1/analytics/pending-documents", methods=["GET"])
    @analytics_required
    def api_analytics_documentos_pendentes():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        dados = analytics_service.obter_central_documentos_pendentes(mes, ano, filters)
        return _analytics_json("analytics.pending_documents", dados, mes, ano, filters)

    @app.route("/api/analytics/documentos-conferencias", methods=["POST"])
    @app.route("/api/v1/analytics/document-confirmations", methods=["POST"])
    @analytics_required
    def api_analytics_documentos_conferencias():
        dados = analytics_service.salvar_documento_conferencia(
            request.get_json(silent=True) or {},
            usuario=session.get("username", "admin"),
        )
        if dados.get("erro"):
            if request.path.startswith("/api/v1/"):
                return api_v1_error("documento_invalido", dados["erro"], status=400)
            return jsonify({"ok": False, "error": dados["erro"]}), 400
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(dados, status=201, message="Documento confirmado.")
        return jsonify(dados)

    @app.route("/api/analytics/regras-trabalhistas", methods=["GET", "POST"])
    @app.route("/api/v1/analytics/labor-rules", methods=["GET", "PUT"])
    @analytics_required
    def api_analytics_regras_trabalhistas():
        if request.method == "POST":
            dados = analytics_service.salvar_regras_trabalhistas(
                request.get_json(silent=True) or {},
                usuario=session.get("username", "admin"),
            )
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(dados, message="Regras trabalhistas atualizadas.")
            return jsonify({"ok": True, "regras": dados})
        dados = analytics_service.obter_regras_trabalhistas()
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(dados)
        return jsonify(dados)

    @app.route("/api/analytics/escalas", methods=["GET", "POST"])
    @app.route("/api/v1/analytics/scales", methods=["GET", "POST"])
    @analytics_required
    def api_analytics_escalas():
        if request.method == "POST":
            dados = analytics_service.salvar_escala_formal(
                request.get_json(silent=True) or {}
            )
            if isinstance(dados, dict) and dados.get("erro"):
                if request.path.startswith("/api/v1/"):
                    return api_v1_error("escala_invalida", dados["erro"], status=400)
                return jsonify({"ok": False, "error": dados["erro"]}), 400
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(dados, status=201, message="Escala registrada.")
            return jsonify({"ok": True, "escalas": dados})
        dados = analytics_service.listar_escalas_formais(_parse_filters())
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(dados, meta={"count": len(dados)})
        return jsonify(dados)

    @app.route("/api/analytics/justificativas", methods=["GET", "POST"])
    @app.route("/api/v1/analytics/justifications", methods=["GET", "POST"])
    @analytics_required
    def api_analytics_justificativas():
        if request.method == "POST":
            if request.content_type and request.content_type.startswith(
                "multipart/form-data"
            ):
                payload = dict(request.form)
                try:
                    funcionario_id = int(payload.get("funcionario_id") or 0)
                    anexo_path = _salvar_anexo_justificativa(
                        funcionario_id,
                        request.files.get("anexo"),
                    )
                    if anexo_path:
                        payload["anexo_path"] = anexo_path
                except ValueError as exc:
                    if request.path.startswith("/api/v1/"):
                        return api_v1_error("anexo_invalido", str(exc), status=400)
                    return jsonify({"ok": False, "error": str(exc)}), 400
            else:
                payload = cast(dict[str, Any], request.get_json(silent=True) or {})
                # R-01: o cliente nao determina o caminho final do arquivo.
                # O vinculo e controlado pelo servidor (upload ou vinculo salvo).
                payload.pop("anexo_path", None)
            dados = analytics_service.criar_justificativa(
                payload,
                usuario=session.get("username", "admin"),
            )
            if isinstance(dados, dict) and dados.get("erro"):
                if request.path.startswith("/api/v1/"):
                    return api_v1_error(
                        "justificativa_invalida", dados["erro"], status=400
                    )
                return jsonify({"ok": False, "error": dados["erro"]}), 400
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(dados, status=201, message="Justificativa registrada.")
            return jsonify({"ok": True, "justificativas": dados})
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        dados = analytics_service.listar_justificativas(mes, ano, _parse_filters())
        if request.path.startswith("/api/v1/"):
            return _build_response(
                "analytics.justifications", dados, mes, ano, _parse_filters()
            )
        return jsonify(dados)

    @app.route(
        "/api/analytics/justificativas/<int:justificativa_id>", methods=["PUT", "PATCH"]
    )
    @app.route(
        "/api/v1/analytics/justifications/<int:justificativa_id>", methods=["PATCH"]
    )
    @analytics_required
    def api_analytics_atualizar_justificativa(justificativa_id: Any):
        if request.content_type and request.content_type.startswith(
            "multipart/form-data"
        ):
            payload = dict(request.form)
            try:
                with get_conn() as conn:
                    row = conn.execute(
                        "SELECT funcionario_id FROM justificativas_ponto WHERE id = ?",
                        (int(justificativa_id),),
                    ).fetchone()
                funcionario_id = int(row["funcionario_id"]) if row else 0
                anexo_path = _salvar_anexo_justificativa(
                    funcionario_id,
                    request.files.get("anexo"),
                )
                if anexo_path:
                    payload["anexo_path"] = anexo_path
            except ValueError as exc:
                if request.path.startswith("/api/v1/"):
                    return api_v1_error("anexo_invalido", str(exc), status=400)
                return jsonify({"ok": False, "error": str(exc)}), 400
        else:
            payload = cast(dict[str, Any], request.get_json(silent=True) or {})
            # R-01: remocao de anexo continua permitida (string vazia), mas
            # nenhum caminho arbitrario pode ser apontado pelo cliente.
            if str(payload.get("anexo_path") or "").strip():
                payload.pop("anexo_path", None)
        dados = analytics_service.atualizar_justificativa(
            justificativa_id,
            payload,
            usuario=session.get("username", "admin"),
        )
        if isinstance(dados, dict) and dados.get("erro"):
            status_code = 404 if "não encontrada" in dados["erro"].lower() else 400
            if request.path.startswith("/api/v1/"):
                code = (
                    "justificativa_nao_encontrada"
                    if status_code == 404
                    else "justificativa_invalida"
                )
                return api_v1_error(code, dados["erro"], status=status_code)
            return jsonify({"ok": False, "error": dados["erro"]}), status_code
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(dados, message="Justificativa atualizada.")
        return jsonify({"ok": True, "justificativas": dados})

    @app.route(
        "/api/analytics/justificativas/<int:justificativa_id>/anexo", methods=["GET"]
    )
    @app.route(
        "/api/v1/analytics/justifications/<int:justificativa_id>/attachment",
        methods=["GET"],
    )
    @analytics_required
    def api_analytics_download_justificativa_anexo(justificativa_id: Any):
        with get_conn() as conn:
            row = conn.execute(
                "SELECT anexo_path, funcionario_id FROM justificativas_ponto WHERE id = ?",
                (justificativa_id,),
            ).fetchone()
        if not row:
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "justificativa_nao_encontrada",
                    "Justificativa não encontrada.",
                    status=404,
                )
            return jsonify({"error": "Justificativa não encontrada"}), 404
        with get_conn() as conn:
            if not can_access_employee(conn, int(row["funcionario_id"])):
                raise PermissionError("Justificativa fora do seu escopo de acesso.")
            # R-01: a autorizacao e conferida sobre o anexo real, e nao apenas
            # sobre o funcionario da justificativa.
            with get_conn() as conn_nome:
                linha_func = conn_nome.execute(
                    "SELECT nome FROM funcionarios WHERE id = ?",
                    (int(row["funcionario_id"]),),
                ).fetchone()
            try:
                nome_funcionario = decrypt_text(linha_func["nome"]) if linha_func else ""
            except Exception:
                nome_funcionario = ""
            if not anexo_pertenece_ao_funcionario(
                conn,
                int(justificativa_id),
                int(row["funcionario_id"]),
                str(row["anexo_path"] or ""),
                _documentacao_root(),
                nome_funcionario,
            ):
                raise PermissionError("Anexo fora do escopo do funcionário.")
        filepath = _resolve_anexo_justificativa(row["anexo_path"])
        if not filepath:
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "anexo_nao_encontrado", "Anexo não encontrado.", status=404
                )
            return jsonify({"error": "Anexo não encontrado"}), 404
        from modelos.auditoria_model import log_acao
        from nucleo.anexos_seguranca import ler_anexo

        conteudo = ler_anexo(filepath)
        log_acao(
            session.get("username") or "desconhecido",
            "DOWNLOAD_ANEXO_JUSTIFICATIVA",
            "justificativas_ponto",
            registro_id=int(justificativa_id),
            detalhes={"funcionario_id": int(row["funcionario_id"])},
        )
        response = send_file(
            io.BytesIO(conteudo), as_attachment=True, download_name=filepath.name
        )
        if request.path.startswith("/api/v1/"):
            response.headers["X-API-Version"] = "1"
        return response

    @app.route(
        "/api/analytics/funcionario/<int:funcionario_id>/linha-tempo", methods=["GET"]
    )
    @app.route(
        "/api/v1/analytics/employees/<int:funcionario_id>/timeline", methods=["GET"]
    )
    @analytics_required
    def api_analytics_linha_tempo_funcionario(funcionario_id: Any):
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        limite = request.args.get("limite", 6, type=int)
        dados = analytics_service.obter_linha_tempo_funcionario(
            funcionario_id,
            mes,
            ano,
            limite_meses=max(1, min(limite, 12)),
        )
        return _analytics_json("analytics.employee_timeline", dados, mes, ano)

    @app.route(
        "/api/analytics/funcionario/<int:funcionario_id>/dossie", methods=["GET"]
    )
    @app.route(
        "/api/v1/analytics/employees/<int:funcionario_id>/dossier", methods=["GET"]
    )
    @analytics_required
    def api_analytics_dossie_funcionario(funcionario_id: Any):
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        dados = analytics_service.obter_dossie_mensal_funcionario(
            funcionario_id, mes, ano
        )
        status = 404 if dados.get("erro") else 200
        if request.path.startswith("/api/v1/"):
            if status == 404:
                return api_v1_error(
                    "funcionario_nao_encontrado", dados["erro"], status=404
                )
            return _build_response("analytics.employee_dossier", dados, mes, ano)
        return jsonify(dados), status
