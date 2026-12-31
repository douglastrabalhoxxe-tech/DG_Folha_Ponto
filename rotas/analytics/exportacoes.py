"""Downloads em Excel, CSV e PDF."""

from datetime import datetime
from typing import Any

from flask import jsonify, request

from nucleo.api_response import api_v1_error
from rotas.analytics.comum import _parse_filters, _versioned_file, analytics_required
from servicos.analytics_service import AnalyticsService


def registrar_exportacoes(
    app: Any,
    analytics_service: AnalyticsService,
) -> None:
    """Downloads em Excel, CSV e PDF."""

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
