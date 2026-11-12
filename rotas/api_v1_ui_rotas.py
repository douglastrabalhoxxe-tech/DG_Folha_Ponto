"""Fachadas v1 para os ultimos consumidores JavaScript do painel."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import ParamSpec, Protocol, TypeVar, cast

from flask import Flask, Response, current_app, request, session

import nucleo.api_contract as api_contract
import nucleo.application_handlers as application_handlers
import nucleo.auth as auth
import servicos.contingencia_service as contingencia_service
from nucleo.api_response import api_v1_error, api_v1_ok

P = ParamSpec("P")
R = TypeVar("R")
ApplicationHandler = Callable[..., object]


class PublishHandlerResultProtocol(Protocol):
    def __call__(
        self,
        handler: ApplicationHandler,
        resource: str,
        *args: object,
    ) -> Response: ...


class PermissionRequiredProtocol(Protocol):
    def __call__(
        self, permission: str
    ) -> Callable[[Callable[P, R]], Callable[P, R]]: ...


class ListarContingenciasProtocol(Protocol):
    def __call__(
        self, status: str = "", limite: int = 100
    ) -> list[dict[str, object]]: ...


class CriarContingenciaProtocol(Protocol):
    def __call__(
        self, payload: Mapping[str, object], usuario: str = "system"
    ) -> dict[str, object]: ...


class RevisarContingenciaProtocol(Protocol):
    def __call__(
        self,
        item_id: int,
        payload: Mapping[str, object],
        usuario: str = "system",
    ) -> dict[str, object]: ...


_PUBLISH_HANDLER_RESULT = cast(
    PublishHandlerResultProtocol,
    getattr(api_contract, "publish_handler_result"),
)
_APPLICATION_HANDLER = cast(
    Callable[[Flask, str], ApplicationHandler],
    getattr(application_handlers, "application_handler"),
)
_PERMISSION_REQUIRED = cast(
    PermissionRequiredProtocol,
    getattr(auth, "permission_required"),
)
_CATALOGO_CONTINGENCIA = cast(
    Callable[[], dict[str, object]],
    getattr(contingencia_service, "catalogo_contingencia"),
)
_LISTAR_CONTINGENCIAS = cast(
    ListarContingenciasProtocol,
    getattr(contingencia_service, "listar_contingencias"),
)
_RESUMO_CONTINGENCIAS = cast(
    Callable[[], dict[str, object]],
    getattr(contingencia_service, "resumo_contingencias"),
)
_CRIAR_CONTINGENCIA = cast(
    CriarContingenciaProtocol,
    getattr(contingencia_service, "criar_contingencia"),
)
_REVISAR_CONTINGENCIA = cast(
    RevisarContingenciaProtocol,
    getattr(contingencia_service, "revisar_contingencia"),
)


def _json_payload() -> Mapping[str, object]:
    payload = cast(object, request.get_json(silent=True))
    if not isinstance(payload, dict):
        return {}
    return cast(dict[str, object], payload)


def _current_username() -> str:
    username = cast(object, session.get("username", "system"))
    return str(username or "system")


def init_api_v1_ui_routes(app: Flask) -> Flask:
    def _call(endpoint: str, *args: object) -> Response:
        """Publica um handler compartilhado no contrato HTTP v1."""
        return _PUBLISH_HANDLER_RESULT(
            _APPLICATION_HANDLER(current_app, endpoint),
            endpoint.removeprefix("api_").replace("_", "."),
            *args,
        )

    def api_v1_dashboard() -> Response:
        return _call("api_dashboard")

    def api_v1_dashboard_month_climate() -> Response:
        return _call("api_dashboard_clima_mes")

    def api_v1_notifications() -> Response:
        return _call("api_notificacoes")

    def api_v1_notifications_dismiss() -> Response:
        return _call("api_notificacoes_dispensar")

    def api_v1_contingencies() -> Response:
        if request.method == "GET":
            try:
                items = _LISTAR_CONTINGENCIAS(
                    status=request.args.get("status", ""),
                    limite=120,
                )
            except ValueError as exc:
                return api_v1_error("filtro_invalido", str(exc), status=400)
            return api_v1_ok(
                {
                    "catalogo": _CATALOGO_CONTINGENCIA(),
                    "resumo": _RESUMO_CONTINGENCIAS(),
                    "contingencias": items,
                }
            )

        usuario = _current_username()
        try:
            item = _CRIAR_CONTINGENCIA(
                _json_payload(),
                usuario=usuario,
            )
        except ValueError as exc:
            return api_v1_error("contingencia_invalida", str(exc), status=400)
        return api_v1_ok(
            {"contingencia": item, "resumo": _RESUMO_CONTINGENCIAS()},
            status=201,
            message="Contingência registrada.",
        )

    def api_v1_contingency_item(item_id: int) -> Response:
        usuario = _current_username()
        try:
            item = _REVISAR_CONTINGENCIA(
                item_id,
                _json_payload(),
                usuario=usuario,
            )
        except ValueError as exc:
            return api_v1_error("contingencia_invalida", str(exc), status=400)
        return api_v1_ok(
            {"contingencia": item, "resumo": _RESUMO_CONTINGENCIAS()},
            message="Contingência revisada.",
        )

    def api_v1_portal_admin_notices() -> Response:
        return _call("api_avisos_portal_admin")

    def api_v1_portal_admin_notice_item(notice_id: int) -> Response:
        return _call("api_avisos_portal_item", notice_id)

    def api_v1_employee_time_bank(fid: int) -> Response:
        return _call("api_funcionario_banco_horas", fid)

    def api_v1_employee_time_bank_adjustments(fid: int) -> Response:
        return _call("api_funcionario_banco_horas_ajuste", fid)

    def api_v1_employee_timeline(fid: int) -> Response:
        return _call("api_funcionario_timeline", fid)

    def api_v1_employee_login(fid: int) -> Response:
        return _call("api_funcionario_login", fid)

    def api_v1_employee_form_create() -> Response:
        """Mantem a criacao transacional usada pela tela (cadastro, login e foto)."""
        endpoint = (
            "api_funcionarios_post"
            if request.method == "POST"
            else "api_funcionarios_put"
        )
        return _call(endpoint)

    app.add_url_rule(
        "/api/v1/dashboard",
        view_func=api_v1_dashboard,
        methods=["GET"],
    )
    app.add_url_rule(
        "/api/v1/dashboard/month-climate",
        view_func=api_v1_dashboard_month_climate,
        methods=["GET"],
    )
    app.add_url_rule(
        "/api/v1/notifications",
        view_func=api_v1_notifications,
        methods=["GET"],
    )
    app.add_url_rule(
        "/api/v1/notifications/dismiss",
        view_func=api_v1_notifications_dismiss,
        methods=["POST"],
    )
    app.add_url_rule(
        "/api/v1/system/contingencies",
        view_func=_PERMISSION_REQUIRED("contingencia.manage")(
            api_v1_contingencies
        ),
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/api/v1/system/contingencies/<int:item_id>",
        view_func=_PERMISSION_REQUIRED("contingencia.manage")(
            api_v1_contingency_item
        ),
        methods=["PATCH"],
    )
    app.add_url_rule(
        "/api/v1/portal/admin/notices",
        view_func=api_v1_portal_admin_notices,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/api/v1/portal/admin/notices/<int:notice_id>",
        view_func=api_v1_portal_admin_notice_item,
        methods=["PATCH", "DELETE"],
    )
    app.add_url_rule(
        "/api/v1/funcionarios/<int:fid>/time-bank",
        view_func=api_v1_employee_time_bank,
        methods=["GET"],
    )
    app.add_url_rule(
        "/api/v1/funcionarios/<int:fid>/time-bank-adjustments",
        view_func=api_v1_employee_time_bank_adjustments,
        methods=["POST"],
    )
    app.add_url_rule(
        "/api/v1/funcionarios/<int:fid>/timeline",
        view_func=api_v1_employee_timeline,
        methods=["GET"],
    )
    app.add_url_rule(
        "/api/v1/funcionarios/<int:fid>/login",
        view_func=api_v1_employee_login,
        methods=["GET"],
    )
    app.add_url_rule(
        "/api/v1/funcionarios/form",
        view_func=api_v1_employee_form_create,
        methods=["POST", "PUT"],
    )

    return app
