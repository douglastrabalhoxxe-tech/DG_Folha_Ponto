"""Alertas, decisões, metas e implantação guiada."""

from datetime import datetime
from typing import Any, cast

from flask import jsonify, request, session

from modelos.auditoria_model import log_acao
from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import access_denied
from rotas.analytics.comum import _build_response, _parse_filters, analytics_required
from servicos.alerts_service import AlertsService
from servicos.analytics_service import AnalyticsService


def registrar_alertas(
    app: Any,
    analytics_service: AnalyticsService,
) -> None:
    """Alertas, decisões, metas e implantação guiada."""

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
        data = analytics_service.salvar_onboarding_item(
            payload,
            usuario=session.get("username", "admin"),
        )
        return api_v1_ok(data, message="Etapa de onboarding atualizada.")
