"""Resumo do sistema, precificação, lucratividade, clientes e contratos."""

from datetime import datetime
from typing import Any

from flask import request, session

from nucleo.api_response import api_v1_error, api_v1_ok
from rotas.analytics.comum import _analytics_json, _parse_filters, analytics_required
from servicos.analytics_service import AnalyticsService


def registrar_comercial(
    app: Any,
    analytics_service: AnalyticsService,
) -> None:
    """Resumo do sistema, precificação, lucratividade, clientes e contratos."""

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
