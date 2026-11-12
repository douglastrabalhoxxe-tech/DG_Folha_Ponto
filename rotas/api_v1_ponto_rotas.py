"""Contratos v1 para ponto e importacao."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

from flask import Flask, Response
from nucleo import api_contract, application_handlers, auth

View = Callable[[], Response]
InternalHandler = Callable[..., object]


class ApplicationHandlerResolver(Protocol):
    def __call__(self, app: Flask, name: str) -> InternalHandler: ...


class HandlerPublisher(Protocol):
    def __call__(
        self,
        handler: InternalHandler,
        resource: str,
        *args: object,
        transform: Callable[[object], object] | None = None,
        **kwargs: object,
    ) -> Response: ...


_application_handler = cast(
    ApplicationHandlerResolver,
    getattr(application_handlers, "application_handler"),
)
_publish_handler_result = cast(
    HandlerPublisher,
    getattr(api_contract, "publish_handler_result"),
)
_login_required = cast(
    Callable[[View], View],
    getattr(auth, "login_required"),
)


def init_api_v1_ponto_routes(app: Flask) -> Flask:
    def call_internal(endpoint: str, resource: str) -> Response:
        handler = _application_handler(app, endpoint)
        return _publish_handler_result(handler, resource)

    def api_v1_ponto_get() -> Response:
        """Retorna o espelho mensal de ponto de um funcionario.
        ---
        tags: [Ponto v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: funcionario_id, in: query, type: integer, required: true}
          - {name: mes, in: query, type: integer, minimum: 1, maximum: 12}
          - {name: ano, in: query, type: integer}
        responses:
          200: {description: Espelho mensal no envelope v1}
          400: {description: Parametros invalidos}
          403: {description: Fora do escopo do usuario}
        """
        return call_internal("api_ponto_get", "ponto.mensal")

    def api_v1_ponto_post() -> Response:
        """Cria ou ajusta manualmente um registro de ponto.
        ---
        tags: [Ponto v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Registro salvo}
          400: {description: Payload ou justificativa invalida}
          403: {description: Sem permissao ponto.import}
          409: {description: Conflito de versao ou periodo fechado}
          422: {description: Justificativa de alteracao obrigatoria}
        """
        return call_internal("api_ponto_post", "ponto.registro")

    def api_v1_ponto_history() -> Response:
        """Historico de origem e alteracoes de uma marcacao.
        ---
        tags: [Ponto v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: funcionario_id, in: query, type: integer, required: true}
          - {name: data, in: query, type: string, format: date, required: true}
          - {name: campo, in: query, type: string, required: true}
        responses:
          200: {description: Historico da marcacao}
          400: {description: Parametros invalidos}
        """
        return call_internal("api_ponto_marcacao_historico", "ponto.marcacao_historico")

    def api_v1_ponto_import_preview() -> Response:
        """Analisa arquivo de relogio sem persistir registros.
        ---
        tags: [Ponto v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        consumes: [multipart/form-data]
        parameters:
          - {name: file, in: formData, type: file, required: true}
        responses:
          200: {description: Previa da importacao}
          400: {description: Arquivo ausente ou invalido}
        """
        return call_internal("api_ponto_import_preview", "ponto.importacao_preview")

    def api_v1_ponto_import_apply() -> Response:
        """Aplica os itens previamente validados da importacao.
        ---
        tags: [Ponto v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Resultado da importacao}
          403: {description: Sem permissao ponto.import}
        """
        return call_internal("api_ponto_import_apply", "ponto.importacao")

    def api_v1_ponto_inconsistencies() -> Response:
        """Lista inconsistencias operacionais do periodo.
        ---
        tags: [Ponto v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer}
          - {name: ano, in: query, type: integer}
        responses:
          200: {description: Inconsistencias do periodo}
        """
        return call_internal("api_ponto_inconsistencias", "ponto.inconsistencias")

    def api_v1_ponto_pending() -> Response:
        """Lista turnos incompletos anteriores ao dia atual.
        ---
        tags: [Ponto v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer}
          - {name: ano, in: query, type: integer}
        responses:
          200: {description: Pendencias do periodo}
        """
        return call_internal("api_ponto_pendencias", "ponto.pendencias")

    route_specs: tuple[tuple[str, str, View, list[str]], ...] = (
        ("/api/v1/ponto", "api_v1_ponto_get", api_v1_ponto_get, ["GET"]),
        ("/api/v1/ponto", "api_v1_ponto_post", api_v1_ponto_post, ["POST"]),
        (
            "/api/v1/ponto/marcacoes/historico",
            "api_v1_ponto_history",
            api_v1_ponto_history,
            ["GET"],
        ),
        (
            "/api/v1/ponto/importacoes/preview",
            "api_v1_ponto_import_preview",
            api_v1_ponto_import_preview,
            ["POST"],
        ),
        (
            "/api/v1/ponto/importacoes",
            "api_v1_ponto_import_apply",
            api_v1_ponto_import_apply,
            ["POST"],
        ),
        (
            "/api/v1/ponto/inconsistencias",
            "api_v1_ponto_inconsistencies",
            api_v1_ponto_inconsistencies,
            ["GET"],
        ),
        (
            "/api/v1/ponto/pendencias",
            "api_v1_ponto_pending",
            api_v1_ponto_pending,
            ["GET"],
        ),
    )
    for rule, endpoint, view, methods in route_specs:
        app.add_url_rule(
            rule,
            endpoint=endpoint,
            view_func=_login_required(view),
            methods=methods,
        )

    return app
