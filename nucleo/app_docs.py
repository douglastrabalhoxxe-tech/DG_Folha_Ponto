"""Configuração do Swagger/Flasgger, extraída sem alterar a ordem do boot."""

from __future__ import annotations

from typing import TYPE_CHECKING

from flasgger import Flasgger

from nucleo.openapi_schemas import OPENAPI_DEFINITIONS

if TYPE_CHECKING:
    from flask import Flask


def configure_app_docs(app: Flask) -> None:
    """Registra documentação v1 com as mesmas rotas, filtros e definições."""

    def _include_swagger_item(_item: object) -> bool:
        return True

    swagger_config: dict[str, object] = {
        "headers": [],
        "specs": [
            {
                "endpoint": "apispec",
                "route": "/apispec.json",
                "rule_filter": _include_swagger_item,
                "model_filter": _include_swagger_item,
            }
        ],
        "static_url_path": "/flasgger_static",
        "swagger_ui": True,
        "specs_route": "/api/docs",
    }
    swagger_template: dict[str, object] = {
        "swagger": "2.0",
        "info": {
            "title": "Folha Ponto API",
            "version": "1.0",
        },
        "securityDefinitions": {
            "BearerAuth": {
                "type": "apiKey",
                "name": "Authorization",
                "in": "header",
                "description": "Authorization: Bearer <token>",
            },
            "CookieSession": {
                "type": "apiKey",
                "name": "Cookie",
                "in": "header",
                "description": "Sessao autenticada do painel ou portal.",
            },
        },
        "definitions": OPENAPI_DEFINITIONS,
    }
    Flasgger(app, config=swagger_config, template=swagger_template)
