"""
Analytics Routes - Rotas para dashboards de BI
Todas as rotas requerem autenticação e acesso administrativo
"""

import os
import unicodedata
from collections.abc import Mapping
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any, cast

from flask import current_app, jsonify, render_template, request, send_file, session
from werkzeug.utils import secure_filename

from modelos.auditoria_model import log_acao
from nucleo.access_scope import (
    can_access_employee,
    employee_scope_clause,
    resolve_employee_scope,
)
from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import access_denied, can_access_analytics, login_required
from nucleo.database import get_conn
from nucleo.documentos_vinculo import anexo_pertenece_ao_funcionario
from nucleo.field_crypto import decrypt_text
from servicos.alerts_service import AlertsService
from servicos.analytics_service import AnalyticsService
from servicos.jobs_service import jobs_service


def init_analytics_routes(app: Any):
    """Registrar rotas de analytics"""

    analytics_service = AnalyticsService()
    base_dir = Path(__file__).resolve().parent.parent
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
        if funcionario is None:
            raise ValueError("Funcionario nao encontrado para anexar a justificativa.")

        nome = decrypt_text(funcionario["nome"])
        pasta_funcionario = _documentacao_root() / _slug_folder(nome, funcionario_id)
        pasta_funcionario.mkdir(parents=True, exist_ok=True)

        # R-05: nome unico com criacao exclusiva e validacao do formato real
        # do conteudo, e nao apenas da extensao informada.
        from nucleo.anexos_seguranca import (
            AnexoInvalido,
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
            try:
                destino.unlink()
            except OSError:
                pass
            raise ValueError(str(exc)) from exc
        permissao_restrita(destino)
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
        if not candidate.is_absolute():
            candidate = (base_dir / raw).resolve()
        else:
            candidate = candidate.resolve()
        root = _documentacao_root()
        try:
            candidate.relative_to(root)
        except ValueError:
            return None
        return candidate if candidate.exists() and candidate.is_file() else None

    # Middleware: Verificar acesso a analytics (qualquer usuario com acesso admin)
    def analytics_required(f: Any):
        @wraps(f)
        @login_required
        def decorated_function(*args: Any, **kwargs: Any):
            if not can_access_analytics():
                return access_denied(
                    "O usuário não tem permissão para isso",
                    detail="Contate o setor de RH/Admin para obter acesso.",
                    error_code="Acesso negado. Apenas administradores podem acessar analytics.",
                )
            try:
                return f(*args, **kwargs)
            except PermissionError as exc:
                return access_denied(
                    "O usuário não tem acesso a esse escopo.",
                    detail=str(exc),
                    error_code="Escopo de dados não autorizado.",
                )

        return decorated_function

    def _parse_filters() -> dict[str, Any]:
        filters: dict[str, Any] = {}
        funcionario_id = request.args.get("funcionario_id", type=int)
        departamento = request.args.get("departamento", type=str) or request.args.get(
            "setor", type=str
        )
        turno = request.args.get("turno", type=str)

        with get_conn() as conn:
            scope = resolve_employee_scope(conn)
            if funcionario_id:
                if not can_access_employee(conn, funcionario_id):
                    raise PermissionError("Funcionário fora do seu escopo de acesso.")
                filters["funcionario_id"] = funcionario_id
            elif departamento:
                requested_department = departamento.strip()
                if (
                    not scope.global_access
                    and requested_department not in scope.sectors
                ):
                    raise PermissionError("Setor fora do seu escopo de acesso.")
                filters["departamento"] = requested_department
            elif not scope.global_access:
                if len(scope.sectors) == 1 and not scope.employee_ids:
                    filters["departamento"] = scope.sectors[0]
                elif len(scope.employee_ids) == 1 and not scope.sectors:
                    filters["funcionario_id"] = scope.employee_ids[0]
                else:
                    raise PermissionError(
                        "Selecione um setor ou funcionário autorizado para consultar o Analytics."
                    )
        if turno:
            filters["turno"] = turno.strip()

        return filters

    def _build_response(resource: Any, data: Any, mes: Any=None, ano: Any=None, filters: Any=None):
        return api_v1_ok(
            data,
            meta={
                "resource": resource,
                "mes": mes,
                "ano": ano,
                "filters": filters or {},
                "generated_at": datetime.now().isoformat(),
            },
        )

    def _analytics_json(resource: Any, data: Any, mes: Any=None, ano: Any=None, filters: Any=None):
        if request.path.startswith("/api/v1/"):
            return _build_response(resource, data, mes, ano, filters)
        return jsonify(data)

    def _versioned_file(response: Any):
        if request.path.startswith("/api/v1/"):
            response.headers["X-API-Version"] = "1"
        return response

    def _period_context() -> tuple[int, int, dict[str, Any]]:
        mes = int(request.args.get("mes", datetime.now().month, type=int) or datetime.now().month)
        ano = int(request.args.get("ano", datetime.now().year, type=int) or datetime.now().year)
        return mes, ano, _parse_filters()

    def _render_analytics(template: Any, dados: Any, mes: Any, ano: Any, filters: Any, **extra_context: Any):
        area_por_template: dict[str, str] = {
            "analytics/dashboard_principal.html": "operacional",
            "analytics/dashboard_operacional.html": "operacional",
            "analytics/dashboard_rh.html": "pessoas",
            "analytics/dashboard_financeiro.html": "financeiro",
            "analytics/dashboard_executivo.html": "executivo",
            "analytics/gestao.html": "gestao",
            "analytics/impactos.html": "gestao",
            "analytics/gestao_avancada.html": "gestao",
            "analytics/onboarding.html": "gestao",
            "analytics/resumo_sistema.html": "resumo",
            "analytics/estrategico.html": "resumo",
        }
        context: dict[str, Any] = {
            "dados": dados,
            "active": "analytics",
            "mes_selecionado": mes,
            "ano_selecionado": ano,
            "filtros": filters,
            "filtros_disponiveis": _load_filter_options(),
            "analytics_area_ativa": area_por_template.get(template, "operacional"),
        }
        context.update(extra_context)
        return render_template(template, **context)

    def _load_filter_options() -> dict[str, Any]:
        with get_conn() as conn:
            scope_clause, scope_params = employee_scope_clause(
                conn,
                "id",
                force_all=True,
            )
            departamentos = [
                row[0]
                for row in conn.execute(
                    """
                    SELECT DISTINCT departamento
                    FROM funcionarios
                    WHERE ativo = 1 AND departamento IS NOT NULL AND departamento != ''
                    """
                    + scope_clause
                    + """
                    ORDER BY departamento
                    """,
                    scope_params,
                ).fetchall()
            ]
            funcionarios: list[dict[str, Any]] = [
                {
                    "id": row["id"],
                    "nome": decrypt_text(row["nome"]),
                    "tipo_pagamento": row["tipo_pagamento"] or "hora",
                    "is_clt": (
                        (row["tipo_pagamento"] or "hora") == "mensal"
                        and not (row["cnpj_terceirizado_hash"] or "").strip()
                    ),
                }
                for row in conn.execute(
                    """
                    SELECT id, nome, tipo_pagamento, cnpj_terceirizado_hash
                    FROM funcionarios
                    WHERE ativo = 1
                    """
                    + scope_clause
                    + """
                    ORDER BY nome
                    """,
                    scope_params,
                ).fetchall()
            ]
            funcionarios.sort(key=lambda item: str(item["nome"]).lower())
            turnos = [row[0] for row in conn.execute("""
                    SELECT DISTINCT turno
                    FROM fato_ponto_dia
                    WHERE turno IS NOT NULL AND turno != ''
                    ORDER BY turno
                    """).fetchall()]
        return {
            "departamentos": departamentos,
            "funcionarios": funcionarios,
            "turnos": turnos,
        }

    # ============ DASHBOARDS HTML ============

    @app.route("/analytics/principal")
    @analytics_required
    def analytics_principal():
        """Dashboard principal de analytics"""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_dashboard_principal(mes, ano, filters)
        alertas = AlertsService.obter_alertas_nao_resolvidos()
        return _render_analytics(
            "analytics/dashboard_principal.html",
            dados,
            mes,
            ano,
            filters,
            alertas=alertas,
        )

    @app.route("/analytics/rh")
    @analytics_required
    def analytics_rh():
        """Dashboard de RH"""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_dashboard_rh(mes, ano, filters)
        alertas = AlertsService.obter_alertas_nao_resolvidos()
        return _render_analytics(
            "analytics/dashboard_rh.html",
            dados,
            mes,
            ano,
            filters,
            alertas=alertas,
        )

    @app.route("/analytics/financeiro")
    @analytics_required
    def analytics_financeiro():
        """Dashboard financeiro"""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_dashboard_financeiro(mes, ano, filters)
        return _render_analytics(
            "analytics/dashboard_financeiro.html", dados, mes, ano, filters
        )

    @app.route("/analytics/operacional")
    @analytics_required
    def analytics_operacional():
        """Dashboard operacional"""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_dashboard_operacional(mes, ano, filters)
        return _render_analytics(
            "analytics/dashboard_operacional.html", dados, mes, ano, filters
        )

    @app.route("/analytics/executivo")
    @analytics_required
    def analytics_executivo():
        """Dashboard executivo consolidado"""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_dashboard_executivo(mes, ano, filters)
        return _render_analytics(
            "analytics/dashboard_executivo.html", dados, mes, ano, filters
        )

    @app.route("/analytics/gestao")
    @analytics_required
    def analytics_gestao():
        """Central operacional de analytics sem automações obrigatórias."""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_inteligencia_operacional(mes, ano, filters)
        return _render_analytics("analytics/gestao.html", dados, mes, ano, filters)

    @app.route("/analytics/impactos")
    @analytics_required
    def analytics_impactos():
        """Central de impacto de jornada, vinculo e fechamento."""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_central_impacto_jornada(mes, ano, filters)
        return _render_analytics("analytics/impactos.html", dados, mes, ano, filters)

    @app.route("/analytics/gestao-avancada")
    @analytics_required
    def analytics_gestao_avancada():
        """Suite avançada de analytics gerencial."""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_suite_gestao_avancada(mes, ano, filters)
        return _render_analytics(
            "analytics/gestao_avancada.html", dados, mes, ano, filters
        )

    @app.route("/analytics/resumo-sistema")
    @analytics_required
    def analytics_resumo_sistema():
        """Resumo comercial e executivo das capacidades do sistema."""
        mes, ano, filters = _period_context()
        dados = analytics_service.obter_resumo_comercial_sistema(mes, ano, filters)
        dados["precificacao"] = analytics_service.obter_painel_precificacao_comercial(
            mes, ano, filters
        )
        return _render_analytics(
            "analytics/resumo_sistema.html", dados, mes, ano, filters
        )

    @app.route("/analytics/onboarding")
    @analytics_required
    def analytics_onboarding():
        """Onboarding guiado para configurar o sistema."""
        mes, ano, filters = _period_context()
        return _render_analytics(
            "analytics/onboarding.html",
            analytics_service.obter_onboarding_guiado(mes, ano, filters),
            mes,
            ano,
            filters,
        )

    @app.route("/analytics/estrategico")
    @analytics_required
    def analytics_estrategico():
        """Central estratégica: cenários, evidências, implantação e qualidade."""
        mes, ano, filters = _period_context()
        return _render_analytics(
            "analytics/estrategico.html",
            analytics_service.obter_central_estrategica(mes, ano, filters),
            mes,
            ano,
            filters,
        )

    # ============ APIs REST ============

    @app.route("/api/analytics/principal", methods=["GET"])
    @analytics_required
    def api_analytics_principal():
        """
        API: Dashboard Principal
        ---
        tags:
          - Analytics
        parameters:
          - in: query
            name: mes
            type: integer
            default: mes atual
          - in: query
            name: ano
            type: integer
            default: ano atual
        responses:
          200:
            description: Dados do dashboard principal
        """
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_dashboard_principal(mes, ano, filters)
        return jsonify(dados)

    @app.route("/api/analytics/rh", methods=["GET"])
    @analytics_required
    def api_analytics_rh():
        """
        API: Dashboard RH
        ---
        tags:
          - Analytics
        responses:
          200:
            description: Dados do dashboard de RH
        """
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_dashboard_rh(mes, ano, filters)
        return jsonify(dados)

    @app.route("/api/analytics/financeiro", methods=["GET"])
    @analytics_required
    def api_analytics_financeiro():
        """
        API: Dashboard Financeiro
        ---
        tags:
          - Analytics
        responses:
          200:
            description: Dados do dashboard financeiro
        """
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_dashboard_financeiro(mes, ano, filters)
        return jsonify(dados)

    @app.route("/api/analytics/operacional", methods=["GET"])
    @analytics_required
    def api_analytics_operacional():
        """
        API: Dashboard Operacional
        ---
        tags:
          - Analytics
        responses:
          200:
            description: Dados do dashboard operacional
        """
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_dashboard_operacional(mes, ano, filters)
        return jsonify(dados)

    @app.route("/api/analytics/comparar", methods=["GET"])
    @analytics_required
    def api_analytics_comparar():
        """
        API: Comparar dois períodos
        ---
        tags:
          - Analytics
        parameters:
          - in: query
            name: mes1
            type: integer
          - in: query
            name: ano1
            type: integer
          - in: query
            name: mes2
            type: integer
          - in: query
            name: ano2
            type: integer
        responses:
          200:
            description: Comparação de períodos
        """
        mes1 = request.args.get("mes1", type=int)
        ano1 = request.args.get("ano1", type=int)
        mes2 = request.args.get("mes2", type=int)
        ano2 = request.args.get("ano2", type=int)

        if mes1 is None or ano1 is None or mes2 is None or ano2 is None:
            return (
                jsonify({"error": "Parâmetros obrigatórios: mes1, ano1, mes2, ano2"}),
                400,
            )

        dados = analytics_service.comparar_periodos(
            int(mes1), int(ano1), int(mes2), int(ano2), _parse_filters()
        )
        return jsonify(dados)

    @app.route("/api/analytics/alertas", methods=["GET"])
    @analytics_required
    def api_alertas():
        """
        API: Obter alertas
        ---
        tags:
          - Analytics
        parameters:
          - in: query
            name: mes
            type: integer
          - in: query
            name: ano
            type: integer
        responses:
          200:
            description: Lista de alertas
        """
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)

        alertas = AlertsService.verificar_alertas(mes, ano)
        resumo = AlertsService.obter_resumo_alertas()

        return jsonify({"alertas": alertas, "resumo": resumo})

    @app.route("/api/analytics/alertas/<int:alerta_id>/resolver", methods=["POST"])
    @analytics_required
    def api_resolver_alerta(alerta_id: Any):
        """
        API: Resolver alerta
        ---
        tags:
          - Analytics
        parameters:
          - in: path
            name: alerta_id
            type: integer
        responses:
          200:
            description: Alerta resolvido com sucesso
        """
        try:
            AlertsService.resolver_alerta(alerta_id)
        except PermissionError:
            return access_denied()
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404
        return jsonify({"status": "success", "message": "Alerta resolvido"})

    @app.route("/api/v1/analytics/alerts", methods=["GET"])
    @analytics_required
    def api_v1_analytics_alerts():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        data: dict[str, object] = {
            "alertas": AlertsService.verificar_alertas(mes, ano),
            "resumo": AlertsService.obter_resumo_alertas(),
        }
        return _build_response("analytics.alerts", data, mes, ano)

    @app.route("/api/v1/analytics/alerts/<int:alerta_id>", methods=["PATCH"])
    @analytics_required
    def api_v1_analytics_alert_patch(alerta_id: Any):
        try:
            AlertsService.resolver_alerta(alerta_id)
        except PermissionError:
            return access_denied()
        except ValueError as exc:
            return api_v1_error("alerta_nao_encontrado", str(exc), status=404)
        return api_v1_ok(
            {"id": alerta_id, "status": "resolvido"},
            message="Alerta resolvido.",
        )

    @app.route("/api/analytics/export/csv", methods=["GET"])
    @analytics_required
    def api_analytics_export_csv():
        """
        API: Exportar KPIs como CSV
        ---
        tags:
          - Analytics
        parameters:
          - in: query
            name: mes
            type: integer
          - in: query
            name: ano
            type: integer
        responses:
          200:
            description: Arquivo CSV
            schema:
              type: file
        """
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        csv_data = analytics_service.exportar_kpis_csv(mes, ano, filters)

        response = make_response(csv_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=analytics_{mes}_{ano}.csv"
        )
        response.headers["Content-Type"] = "text/csv"

        return response

    @app.route("/api/analytics/export/inteligencia.csv", methods=["GET"])
    @analytics_required
    def api_analytics_export_inteligencia_csv():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        csv_data = analytics_service.exportar_inteligencia_csv(mes, ano, filters)

        response = make_response(csv_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=inteligencia_operacional_{mes}_{ano}.csv"
        )
        response.headers["Content-Type"] = "text/csv"

        return response

    @app.route("/api/analytics/export/inteligencia.xls", methods=["GET"])
    @analytics_required
    def api_analytics_export_inteligencia_xls():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        xls_data = analytics_service.exportar_inteligencia_excel_html(mes, ano, filters)

        response = make_response(xls_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=inteligencia_operacional_{mes}_{ano}.xls"
        )
        response.headers["Content-Type"] = "application/vnd.ms-excel; charset=utf-8"

        return response

    @app.route(
        "/api/v1/analytics/exports/operational-intelligence.xlsx", methods=["GET"]
    )
    @analytics_required
    def api_v1_analytics_export_inteligencia_xlsx():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        data = analytics_service.exportar_inteligencia_operacional_xlsx(
            mes, ano, _parse_filters()
        )
        response = make_response(data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=inteligencia_operacional_{mes}_{ano}.xlsx"
        )
        response.headers["Content-Type"] = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        return _versioned_file(response)

    @app.route("/api/analytics/recalcular", methods=["POST"])
    @analytics_required
    def api_recalcular_analytics():
        """
        API: Forçar recálculo de analytics
        ---
        tags:
          - Analytics
        responses:
          200:
            description: Recálculo iniciado
        """
        return jsonify(
            {
                "status": "success",
                "message": "Job de recálculo enfileirado. Os fatos analíticos serão reconstruídos em background.",
                "job_id": jobs_service.enqueue_analytics_refresh(
                    created_by=request.remote_addr or "admin",
                    source="api",
                ),
            }
        )

    @app.route("/api/analytics/executivo", methods=["GET"])
    @app.route("/api/v1/analytics/executive", methods=["GET"])
    @analytics_required
    def api_analytics_executivo():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_dashboard_executivo(mes, ano, filters)
        return _analytics_json("analytics.executive", dados, mes, ano, filters)

    @app.route("/api/analytics/previsao", methods=["GET"])
    @analytics_required
    def api_analytics_previsao():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        meses_historico = request.args.get("meses_historico", 6, type=int)
        filters = _parse_filters()

        dados = analytics_service.prever_absenteismo_e_custos(
            mes,
            ano,
            filters=filters,
            meses_historico=max(1, min(meses_historico, 12)),
        )
        return jsonify(dados)

    @app.route("/api/analytics/previsao-sazonal", methods=["GET"])
    @analytics_required
    def api_analytics_previsao_sazonal():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        meses_historico = request.args.get("meses_historico", 12, type=int)
        return jsonify(
            analytics_service.prever_absenteismo_e_custos_sazonal(
                mes,
                ano,
                filters=_parse_filters(),
                meses_historico=max(6, min(meses_historico, 24)),
            )
        )

    @app.route("/api/analytics/inteligencia", methods=["GET"])
    @analytics_required
    def api_analytics_inteligencia():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        dados = analytics_service.obter_inteligencia_operacional(mes, ano, filters)
        return jsonify(dados)

    @app.route("/api/analytics/impactos", methods=["GET"])
    @analytics_required
    def api_analytics_impactos():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_central_impacto_jornada(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/gestao-avancada", methods=["GET"])
    @analytics_required
    def api_analytics_gestao_avancada():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_suite_gestao_avancada(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/resumo-sistema", methods=["GET"])
    @app.route("/api/v1/analytics/system-summary", methods=["GET"])
    @analytics_required
    def api_analytics_resumo_sistema():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        dados = analytics_service.obter_resumo_comercial_sistema(mes, ano, filters)
        return _analytics_json("analytics.system_summary", dados, mes, ano, filters)

    @app.route("/api/analytics/relatorio-executivo-comercial", methods=["GET"])
    @app.route("/api/v1/analytics/commercial-executive-report", methods=["GET"])
    @analytics_required
    def api_analytics_relatorio_executivo_comercial():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        dados = analytics_service.obter_relatorio_executivo_comercial(mes, ano, filters)
        return _analytics_json(
            "analytics.commercial_executive_report", dados, mes, ano, filters
        )

    @app.route("/api/analytics/precificacao-comercial", methods=["GET"])
    @app.route("/api/v1/analytics/commercial-pricing", methods=["GET"])
    @analytics_required
    def api_analytics_precificacao_comercial():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        dados = analytics_service.obter_painel_precificacao_comercial(mes, ano, filters)
        return _analytics_json("analytics.commercial_pricing", dados, mes, ano, filters)

    @app.route("/api/analytics/lucratividade", methods=["GET"])
    @app.route("/api/v1/analytics/profitability", methods=["GET"])
    @analytics_required
    def api_analytics_lucratividade():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        dados = analytics_service.obter_painel_lucratividade_contratos(
            mes, ano, filters
        )
        return _analytics_json("analytics.profitability", dados, mes, ano, filters)

    @app.route("/api/v1/analytics/revenue/clients", methods=["GET", "POST"])
    @analytics_required
    def api_v1_analytics_revenue_clients():
        if request.method == "POST":
            try:
                data = analytics_service.salvar_cliente_receita(
                    request.get_json(silent=True) or {},
                    usuario=session.get("username", "admin"),
                )
            except (TypeError, ValueError) as exc:
                return api_v1_error("cliente_receita_invalido", str(exc), status=400)
            return api_v1_ok(
                data,
                status=201,
                meta={"resource": "analytics.revenue_client"},
                message="Cliente de receita criado.",
            )
        ativo_raw = request.args.get("ativo")
        ativo = (
            None
            if ativo_raw is None
            else ativo_raw.strip().lower() in {"1", "true", "yes", "sim", "on"}
        )
        data = analytics_service.listar_clientes_receita(ativo=ativo)
        return api_v1_ok(
            data,
            meta={"resource": "analytics.revenue_clients", "count": len(data)},
        )

    @app.route(
        "/api/v1/analytics/revenue/clients/<int:cliente_id>",
        methods=["GET", "PUT", "PATCH", "DELETE"],
    )
    @analytics_required
    def api_v1_analytics_revenue_client_item(cliente_id: Any):
        if request.method == "GET":
            data = analytics_service.obter_cliente_receita(cliente_id)
            if not data:
                return api_v1_error(
                    "cliente_receita_nao_encontrado",
                    "Cliente nao encontrado.",
                    status=404,
                )
            return api_v1_ok(data, meta={"resource": "analytics.revenue_client"})
        try:
            if request.method == "DELETE":
                data = analytics_service.desativar_cliente_receita(
                    cliente_id,
                    usuario=session.get("username", "admin"),
                )
                message = "Cliente de receita desativado."
            else:
                data = analytics_service.salvar_cliente_receita(
                    request.get_json(silent=True) or {},
                    cliente_id=cliente_id,
                    usuario=session.get("username", "admin"),
                )
                message = "Cliente de receita atualizado."
        except LookupError as exc:
            return api_v1_error("cliente_receita_nao_encontrado", str(exc), status=404)
        except PermissionError as exc:
            return api_v1_error("cliente_receita_em_uso", str(exc), status=409)
        except (TypeError, ValueError) as exc:
            return api_v1_error("cliente_receita_invalido", str(exc), status=400)
        return api_v1_ok(
            data, meta={"resource": "analytics.revenue_client"}, message=message
        )

    @app.route("/api/v1/analytics/revenue/contracts", methods=["GET", "POST"])
    @analytics_required
    def api_v1_analytics_revenue_contracts():
        if request.method == "POST":
            try:
                data = analytics_service.salvar_contrato_receita(
                    request.get_json(silent=True) or {},
                    usuario=session.get("username", "admin"),
                )
            except (TypeError, ValueError) as exc:
                return api_v1_error("contrato_receita_invalido", str(exc), status=400)
            return api_v1_ok(
                data,
                status=201,
                meta={"resource": "analytics.revenue_contract"},
                message="Contrato de receita criado.",
            )
        ativo_raw = request.args.get("ativo")
        ativo = (
            None
            if ativo_raw is None
            else ativo_raw.strip().lower() in {"1", "true", "yes", "sim", "on"}
        )
        data = analytics_service.listar_contratos_receita(
            ativo=ativo,
            cliente_id=request.args.get("cliente_id", type=int),
            departamento=request.args.get("departamento", type=str),
            mes=request.args.get("mes", type=int),
            ano=request.args.get("ano", type=int),
        )
        return api_v1_ok(
            data,
            meta={"resource": "analytics.revenue_contracts", "count": len(data)},
        )

    @app.route(
        "/api/v1/analytics/revenue/contracts/<int:contrato_id>",
        methods=["GET", "PUT", "PATCH", "DELETE"],
    )
    @analytics_required
    def api_v1_analytics_revenue_contract_item(contrato_id: Any):
        if request.method == "GET":
            data = analytics_service.obter_contrato_receita(contrato_id)
            if not data:
                return api_v1_error(
                    "contrato_receita_nao_encontrado",
                    "Contrato nao encontrado.",
                    status=404,
                )
            return api_v1_ok(data, meta={"resource": "analytics.revenue_contract"})
        try:
            if request.method == "DELETE":
                data = analytics_service.desativar_contrato_receita(
                    contrato_id,
                    usuario=session.get("username", "admin"),
                )
                message = "Contrato de receita desativado."
            else:
                data = analytics_service.salvar_contrato_receita(
                    request.get_json(silent=True) or {},
                    contrato_id=contrato_id,
                    usuario=session.get("username", "admin"),
                )
                message = "Contrato de receita atualizado."
        except LookupError as exc:
            return api_v1_error("contrato_receita_nao_encontrado", str(exc), status=404)
        except (TypeError, ValueError) as exc:
            return api_v1_error("contrato_receita_invalido", str(exc), status=400)
        return api_v1_ok(
            data, meta={"resource": "analytics.revenue_contract"}, message=message
        )

    @app.route("/api/analytics/anomalias", methods=["GET"])
    @analytics_required
    def api_analytics_anomalias():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_analise_anomalias(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/ranking-setores", methods=["GET"])
    @analytics_required
    def api_analytics_ranking_setores():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_ranking_eficiencia_setores(
                mes, ano, _parse_filters()
            )
        )

    @app.route("/api/analytics/calendario-risco", methods=["GET"])
    @analytics_required
    def api_analytics_calendario_risco():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_calendario_risco(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/comparador-automatico", methods=["GET"])
    @analytics_required
    def api_analytics_comparador_automatico():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_comparador_mensal_automatico(
                mes, ano, _parse_filters()
            )
        )

    @app.route("/api/analytics/alertas-inteligentes", methods=["GET"])
    @analytics_required
    def api_analytics_alertas_inteligentes():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_central_alertas_inteligentes(
                mes, ano, _parse_filters()
            )
        )

    @app.route("/api/analytics/alertas-decisoes", methods=["GET", "POST"])
    @analytics_required
    def api_analytics_alertas_decisoes():
        if request.method == "POST":
            return jsonify(
                analytics_service.salvar_decisao_alerta(
                    request.get_json(silent=True) or {},
                    usuario=session.get("username", "admin"),
                )
            )
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(analytics_service.listar_decisoes_alertas(mes, ano))

    @app.route("/api/analytics/onboarding", methods=["GET", "POST"])
    @analytics_required
    def api_analytics_onboarding():
        if request.method == "POST":
            return jsonify(
                analytics_service.salvar_onboarding_item(
                    request.get_json(silent=True) or {},
                    usuario=session.get("username", "admin"),
                )
            )
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_onboarding_guiado(mes, ano, _parse_filters())
        )

    @app.route("/api/v1/analytics/alert-decisions", methods=["GET"])
    @analytics_required
    def api_v1_analytics_alert_decisions():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        data = analytics_service.listar_decisoes_alertas(mes, ano)
        return _build_response("analytics.alert_decisions", data, mes, ano)

    @app.route("/api/v1/analytics/alert-decisions/<path:alert_key>", methods=["PUT"])
    @analytics_required
    def api_v1_analytics_alert_decision_put(alert_key: Any):
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        payload["alert_key"] = alert_key
        usuario = session.get("username", "admin")
        try:
            data = analytics_service.salvar_decisao_alerta(
                payload,
                usuario=usuario,
            )
        except (TypeError, ValueError) as exc:
            return api_v1_error("decisao_invalida", str(exc), status=400)
        data_items = cast(list[dict[str, Any]], data)
        default_decisao: dict[str, Any] = {}
        decisao: dict[str, Any] = next(
            (item for item in data_items if item.get("alert_key") == alert_key),
            default_decisao,
        )
        log_acao(
            usuario,
            (
                "ANOMALIA_REVISADA"
                if payload.get("tipo") == "anomalia"
                and decisao.get("resultado_revisao")
                else "ALERTA_DECISAO_ATUALIZADA"
            ),
            "analytics_alerta",
            registro_id=decisao.get("id"),
            detalhes={
                "alert_key": alert_key,
                "status": decisao.get("status"),
                "resultado_revisao": decisao.get("resultado_revisao", ""),
                "periodo": decisao.get("periodo", ""),
            },
        )
        return api_v1_ok(data, message="Decisão de alerta atualizada.")

    @app.route("/api/v1/analytics/goals", methods=["GET"])
    @analytics_required
    def api_v1_analytics_goals_get():
        data = analytics_service.listar_metas_analytics(
            request.args.get("data_referencia", ""),
            request.args.get("escopo_tipo", ""),
            request.args.get("escopo_valor", ""),
        )
        return api_v1_ok(data)

    @app.route("/api/v1/analytics/goals/<string:indicador>", methods=["PUT"])
    @analytics_required
    def api_v1_analytics_goal_put(indicador: Any):
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        payload["indicador"] = indicador
        try:
            data = analytics_service.salvar_meta_analytics(
                payload,
                usuario=session.get("username", "admin"),
            )
        except (TypeError, ValueError) as exc:
            return api_v1_error("meta_invalida", str(exc), status=400)
        return api_v1_ok(data, message="Meta do Analytics atualizada.")

    @app.route("/api/v1/analytics/onboarding", methods=["GET"])
    @analytics_required
    def api_v1_analytics_onboarding_get():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        data = analytics_service.obter_onboarding_guiado(mes, ano, filters)
        return _build_response("analytics.onboarding", data, mes, ano, filters)

    @app.route("/api/v1/analytics/onboarding/<path:chave>", methods=["PUT"])
    @analytics_required
    def api_v1_analytics_onboarding_put(chave: Any):
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        payload["chave"] = chave
        try:
            data = analytics_service.salvar_onboarding_item(
                payload,
                usuario=session.get("username", "admin"),
            )
        except (TypeError, ValueError) as exc:
            return api_v1_error("onboarding_invalido", str(exc), status=400)
        return api_v1_ok(data, message="Etapa de onboarding atualizada.")

    @app.route("/api/analytics/estrategico", methods=["GET"])
    @app.route("/api/v1/analytics/strategic", methods=["GET"])
    @analytics_required
    def api_analytics_estrategico():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        dados = analytics_service.obter_central_estrategica(mes, ano, filters)
        return _analytics_json("analytics.strategic", dados, mes, ano, filters)

    @app.route("/api/analytics/export/estrategico.xls", methods=["GET"])
    @analytics_required
    def api_analytics_export_estrategico_xls():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        xls_data = analytics_service.exportar_central_estrategica_excel_html(
            mes, ano, _parse_filters()
        )

        response = make_response(xls_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=central_estrategica_{mes}_{ano}.xls"
        )
        response.headers["Content-Type"] = "application/vnd.ms-excel; charset=utf-8"
        return response

    @app.route("/api/v1/analytics/exports/strategic.xlsx", methods=["GET"])
    @analytics_required
    def api_v1_analytics_export_estrategico_xlsx():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        data = analytics_service.exportar_central_estrategica_xlsx(
            mes, ano, _parse_filters()
        )
        response = make_response(data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=central_estrategica_{mes}_{ano}.xlsx"
        )
        response.headers["Content-Type"] = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        return _versioned_file(response)

    @app.route("/api/analytics/export/estrategico.pdf", methods=["GET"])
    @app.route("/api/v1/analytics/exports/strategic.pdf", methods=["GET"])
    @analytics_required
    def api_v1_analytics_export_estrategico_pdf():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        pdf_data = analytics_service.exportar_central_estrategica_pdf(
            mes, ano, _parse_filters()
        )

        response = make_response(pdf_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=central_estrategica_{mes}_{ano}.pdf"
        )
        response.headers["Content-Type"] = "application/pdf"
        return _versioned_file(response)

    @app.route("/api/analytics/export/comercial-executivo.pdf", methods=["GET"])
    @app.route("/api/v1/analytics/exports/commercial-executive.pdf", methods=["GET"])
    @analytics_required
    def api_analytics_export_comercial_executivo_pdf():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        pdf_data = analytics_service.exportar_relatorio_executivo_comercial_pdf(
            mes, ano, _parse_filters()
        )

        response = make_response(pdf_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=relatorio_executivo_comercial_{mes}_{ano}.pdf"
        )
        response.headers["Content-Type"] = "application/pdf"
        return _versioned_file(response)

    @app.route("/api/analytics/export/comercial-executivo.xlsx", methods=["GET"])
    @app.route("/api/v1/analytics/exports/commercial-executive.xlsx", methods=["GET"])
    @analytics_required
    def api_analytics_export_comercial_executivo_xlsx():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        xlsx_data = analytics_service.exportar_relatorio_executivo_comercial_xlsx(
            mes, ano, _parse_filters()
        )

        response = make_response(xlsx_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=relatorio_executivo_comercial_{mes}_{ano}.xlsx"
        )
        response.headers["Content-Type"] = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        return _versioned_file(response)

    @app.route("/api/analytics/export/precificacao-comercial.xlsx", methods=["GET"])
    @app.route("/api/v1/analytics/exports/commercial-pricing.xlsx", methods=["GET"])
    @analytics_required
    def api_analytics_export_precificacao_comercial_xlsx():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        xlsx_data = analytics_service.exportar_painel_precificacao_comercial_xlsx(
            mes, ano, _parse_filters()
        )

        response = make_response(xlsx_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=precificacao_comercial_{mes}_{ano}.xlsx"
        )
        response.headers["Content-Type"] = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        return _versioned_file(response)

    @app.route("/api/analytics/export/precificacao-comercial.pdf", methods=["GET"])
    @app.route("/api/v1/analytics/exports/commercial-pricing.pdf", methods=["GET"])
    @analytics_required
    def api_analytics_export_precificacao_comercial_pdf():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        pdf_data = analytics_service.exportar_painel_precificacao_comercial_pdf(
            mes, ano, _parse_filters()
        )

        response = make_response(pdf_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=precificacao_comercial_{mes}_{ano}.pdf"
        )
        response.headers["Content-Type"] = "application/pdf"
        return _versioned_file(response)

    @app.route("/api/analytics/pacote-auditoria", methods=["GET"])
    @app.route("/api/v1/analytics/audit-package", methods=["GET"])
    @analytics_required
    def api_analytics_pacote_auditoria():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        dados = analytics_service.obter_pacote_mensal_auditoria(mes, ano, filters)
        return _analytics_json("analytics.audit_package", dados, mes, ano, filters)

    @app.route("/api/analytics/export/pacote-auditoria.xlsx", methods=["GET"])
    @app.route("/api/v1/analytics/exports/audit-package.xlsx", methods=["GET"])
    @analytics_required
    def api_analytics_export_pacote_auditoria_xlsx():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        xlsx_data = analytics_service.exportar_pacote_mensal_auditoria_xlsx(
            mes, ano, _parse_filters()
        )

        response = make_response(xlsx_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=pacote_auditoria_{mes}_{ano}.xlsx"
        )
        response.headers["Content-Type"] = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        return _versioned_file(response)

    @app.route("/api/analytics/dashboard-dono", methods=["GET"])
    @analytics_required
    def api_analytics_dashboard_dono():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_dashboard_dono(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/matriz-clt-pj-horista", methods=["GET"])
    @analytics_required
    def api_analytics_matriz_clt_pj_horista():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_matriz_clt_pj_horista(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/mapa-intervalos", methods=["GET"])
    @analytics_required
    def api_analytics_mapa_intervalos():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_mapa_intervalos(mes, ano, _parse_filters())
        )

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
        response = send_file(
            str(filepath), as_attachment=True, download_name=filepath.name
        )
        if request.path.startswith("/api/v1/"):
            response.headers["X-API-Version"] = "1"
        return response

    @app.route("/api/analytics/setores", methods=["GET"])
    @analytics_required
    def api_analytics_setores():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_analise_setores(mes, ano, _parse_filters())
        )

    @app.route("/api/analytics/tendencias", methods=["GET"])
    @analytics_required
    def api_analytics_tendencias():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        return jsonify(
            analytics_service.obter_tendencias_preditivas(mes, ano, _parse_filters())
        )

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

    @app.route("/api/analytics/export/dossie-funcionario.xls", methods=["GET"])
    @app.route("/api/v1/analytics/exports/employee-dossier.xls", methods=["GET"])
    @app.route("/api/v1/analytics/exports/employee-dossier.xlsx", methods=["GET"])
    @analytics_required
    def api_analytics_export_dossie_funcionario():
        from flask import make_response

        funcionario_id = request.args.get("funcionario_id", type=int)
        if not funcionario_id:
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "funcionario_id_obrigatorio",
                    "funcionario_id obrigatório.",
                    status=400,
                )
            return jsonify({"error": "funcionario_id obrigatorio"}), 400
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        if request.path.startswith("/api/v1/"):
            file_data = analytics_service.exportar_dossie_funcionario_xlsx(
                funcionario_id, mes, ano
            )
            filename = f"dossie_funcionario_{funcionario_id}_{mes}_{ano}.xlsx"
            content_type = (
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            file_data = analytics_service.exportar_dossie_funcionario_html(
                funcionario_id, mes, ano
            )
            filename = f"dossie_funcionario_{funcionario_id}_{mes}_{ano}.xls"
            content_type = "application/vnd.ms-excel; charset=utf-8"

        response = make_response(file_data)
        response.headers["Content-Disposition"] = f"attachment;filename={filename}"
        response.headers["Content-Type"] = content_type
        return _versioned_file(response)

    @app.route("/api/analytics/export/relatorio-gerencial.xls", methods=["GET"])
    @app.route("/api/analytics/export/relatorio-gerencial.xlsx", methods=["GET"])
    @app.route("/api/v1/analytics/exports/management-report.xlsx", methods=["GET"])
    @analytics_required
    def api_analytics_export_relatorio_gerencial():
        from flask import make_response

        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        xlsx_data = analytics_service.exportar_relatorio_gerencial_mensal_xlsx(
            mes, ano, _parse_filters()
        )

        response = make_response(xlsx_data)
        response.headers["Content-Disposition"] = (
            f"attachment;filename=relatorio_gerencial_{mes}_{ano}.xlsx"
        )
        response.headers["Content-Type"] = (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        return _versioned_file(response)

    @app.route("/api/v1/analytics/dashboards/<string:nome>", methods=["GET"])
    @analytics_required
    def api_v1_analytics_dashboards(nome: Any):
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()

        loaders: dict[str, Any] = {
            "principal": analytics_service.obter_dashboard_principal,
            "rh": analytics_service.obter_dashboard_rh,
            "financeiro": analytics_service.obter_dashboard_financeiro,
            "operacional": analytics_service.obter_dashboard_operacional,
            "executivo": analytics_service.obter_dashboard_executivo,
            "inteligencia": analytics_service.obter_inteligencia_operacional,
        }
        loader = loaders.get(nome)
        if loader is None:
            return api_v1_error(
                "dashboard_invalido",
                f"Dashboard inválido: {nome}",
                status=404,
            )

        return _build_response(
            resource=f"analytics.dashboard.{nome}",
            data=loader(mes, ano, filters),
            mes=mes,
            ano=ano,
            filters=filters,
        )

    @app.route("/api/v1/analytics/kpis", methods=["GET"])
    @analytics_required
    def api_v1_analytics_kpis():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        data = analytics_service.obter_dashboard_principal(mes, ano, filters)["kpis"]
        return _build_response("analytics.kpis", data, mes, ano, filters)

    @app.route("/api/v1/analytics/forecast", methods=["GET"])
    @analytics_required
    def api_v1_analytics_forecast():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        meses_historico = request.args.get("meses_historico", 6, type=int)
        filters = _parse_filters()
        data = analytics_service.prever_absenteismo_e_custos(
            mes,
            ano,
            filters=filters,
            meses_historico=max(1, min(meses_historico, 12)),
        )
        return _build_response("analytics.forecast", data, mes, ano, filters)

    @app.route("/api/v1/analytics/forecast/evaluation", methods=["GET"])
    @analytics_required
    def api_v1_analytics_forecast_evaluation():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        meses_historico = request.args.get("meses_historico", 12, type=int)
        filters = _parse_filters()
        forecast = analytics_service.prever_absenteismo_e_custos_sazonal(
            mes,
            ano,
            filters=filters,
            meses_historico=max(6, min(meses_historico, 24)),
        )
        data: dict[str, object] = {
            "metodo": forecast.get("metodo"),
            "meses_historico": forecast.get("meses_historico", 0),
            "dados_suficientes": forecast.get("dados_suficientes", False),
            "confianca": forecast.get("confianca", {}),
            "faixas": forecast.get("faixas", {}),
            "validacao_historica": forecast.get("validacao_historica", {}),
            "desempenho_snapshots": forecast.get("desempenho_snapshots", {}),
            "premissas_cenarios": forecast.get("premissas_cenarios", []),
            "snapshots": analytics_service.listar_snapshots_forecast(
                filters,
                request.args.get("limite", 24, type=int),
            ),
            "snapshot_id": forecast.get("snapshot_id"),
            "frescor_dados": forecast.get("frescor_dados", {}),
        }
        return _build_response("analytics.forecast_evaluation", data, mes, ano, filters)

    @app.route(
        "/api/v1/analytics/forecast/scenario-assumptions", methods=["GET", "PUT"]
    )
    @analytics_required
    def api_v1_analytics_forecast_scenario_assumptions():
        if request.method == "PUT":
            try:
                data = analytics_service.salvar_premissas_forecast(
                    request.get_json(silent=True) or {},
                    usuario=session.get("username", "admin"),
                )
            except (TypeError, ValueError) as exc:
                return api_v1_error(
                    "premissas_forecast_invalidas",
                    str(exc),
                    status=400,
                )
            return api_v1_ok(
                data,
                meta={"resource": "analytics.forecast_scenario_assumptions"},
                message="Premissas de forecast atualizadas.",
            )
        return api_v1_ok(
            analytics_service.listar_premissas_forecast(),
            meta={"resource": "analytics.forecast_scenario_assumptions"},
        )

    @app.route("/api/v1/analytics/freshness", methods=["GET"])
    @analytics_required
    def api_v1_analytics_freshness():
        return api_v1_ok(
            analytics_service.obter_frescor_analytics(),
            meta={"resource": "analytics.freshness"},
        )

    @app.route("/api/v1/analytics/monthly-consolidated", methods=["GET"])
    @analytics_required
    def api_v1_analytics_monthly_consolidated():
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        limite = request.args.get("limite", 6, type=int)
        filters = _parse_filters()
        data = analytics_service.obter_consolidado_mensal(
            referencia_mes=mes,
            referencia_ano=ano,
            limite_meses=max(1, min(limite, 12)),
            filters=filters,
        )
        return _build_response(
            "analytics.monthly_consolidated", data, mes, ano, filters
        )

    @app.route("/api/v1/analytics/insights/<string:nome>", methods=["GET"])
    @analytics_required
    def api_v1_analytics_insights(nome: Any):
        mes = request.args.get("mes", datetime.now().month, type=int)
        ano = request.args.get("ano", datetime.now().year, type=int)
        filters = _parse_filters()
        meses_historico = request.args.get("meses_historico", 12, type=int)
        loaders = {
            "seasonal-forecast": lambda: analytics_service.prever_absenteismo_e_custos_sazonal(
                mes,
                ano,
                filters=filters,
                meses_historico=max(6, min(meses_historico, 24)),
            ),
            "operational-intelligence": lambda: analytics_service.obter_inteligencia_operacional(
                mes, ano, filters
            ),
            "workday-impacts": lambda: analytics_service.obter_central_impacto_jornada(
                mes, ano, filters
            ),
            "advanced-management": lambda: analytics_service.obter_suite_gestao_avancada(
                mes, ano, filters
            ),
            "profitability": lambda: analytics_service.obter_painel_lucratividade_contratos(
                mes, ano, filters
            ),
            "anomalies": lambda: analytics_service.obter_analise_anomalias(
                mes, ano, filters
            ),
            "department-ranking": lambda: analytics_service.obter_ranking_eficiencia_setores(
                mes, ano, filters
            ),
            "risk-calendar": lambda: analytics_service.obter_calendario_risco(
                mes, ano, filters
            ),
            "automatic-comparison": lambda: analytics_service.obter_comparador_mensal_automatico(
                mes, ano, filters
            ),
            "intelligent-alerts": lambda: analytics_service.obter_central_alertas_inteligentes(
                mes, ano, filters
            ),
            "owner-dashboard": lambda: analytics_service.obter_dashboard_dono(
                mes, ano, filters
            ),
            "workforce-matrix": lambda: analytics_service.obter_matriz_clt_pj_horista(
                mes, ano, filters
            ),
            "interval-map": lambda: analytics_service.obter_mapa_intervalos(
                mes, ano, filters
            ),
            "departments": lambda: analytics_service.obter_analise_setores(
                mes, ano, filters
            ),
            "trends": lambda: analytics_service.obter_tendencias_preditivas(
                mes, ano, filters
            ),
        }
        loader = loaders.get(nome)
        if loader is None:
            return api_v1_error(
                "insight_invalido",
                f"Insight inválido: {nome}",
                status=404,
            )
        return _build_response(
            f"analytics.insight.{nome}",
            loader(),
            mes,
            ano,
            filters,
        )

    return app
# pyright: reportUnusedFunction=false
