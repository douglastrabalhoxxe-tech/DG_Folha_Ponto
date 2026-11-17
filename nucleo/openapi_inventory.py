"""Cobertura OpenAPI gerada a partir das rotas v1 registradas no Flask.

As descricoes manuais do Flasgger continuam sendo a fonte mais detalhada. Este
modulo garante que toda operacao v1 apareca no contrato, mesmo quando uma rota
nova ainda nao recebeu uma docstring YAML especifica.
"""

from __future__ import annotations

import re
from typing import Any

from flask import Flask
from werkzeug.routing import FloatConverter, IntegerConverter, Rule, UUIDConverter

from nucleo.openapi_schemas import request_schema_ref, success_data_schema

_HTTP_METHODS = ("DELETE", "GET", "PATCH", "POST", "PUT")
_PUBLIC_OPERATIONS = {
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("GET", "/api/v1/system/health"),
}
_DEVICE_CREDENTIAL_OPERATIONS = {
    ("POST", "/api/v1/dispositivos/batidas"),
    ("POST", "/api/v1/dispositivos/offline/modelos/{model_id}"),
    ("POST", "/api/v1/dispositivos/offline/provisionamentos"),
    ("POST", "/api/v1/dispositivos/pareamentos"),
    ("POST", "/api/v1/dispositivos/reconhecimento"),
    ("POST", "/api/v1/dispositivos/sincronizacoes"),
}


def flask_path_to_openapi(path: str) -> str:
    """Converte ``<int:id>``/``<path:nome>`` para a sintaxe ``{id}``."""

    return re.sub(r"<(?:[^:>]+:)?([^>]+)>", r"{\1}", str(path or ""))


def _tag_for(path: str) -> str:
    parts = path.strip("/").split("/")
    domain = parts[2] if len(parts) > 2 else "geral"
    labels = {
        "analytics": "Analytics v1",
        "auditoria": "Auditoria v1",
        "auth": "Autenticacao v1",
        "configuracao": "Configuracao v1",
        "dashboard": "Dashboard v1",
        "dispositivos": "Dispositivos v1",
        "funcionarios": "Funcionarios v1",
        "logs": "Logs v1",
        "notifications": "Notificacoes v1",
        "permissoes": "Permissoes v1",
        "ponto": "Ponto v1",
        "portal": "Portal v1",
        "relatorios": "Relatorios v1",
        "sessoes": "Sessoes v1",
        "system": "Sistema v1",
        "usuarios": "Usuarios v1",
        "vales": "Vales v1",
    }
    return labels.get(domain, f"{domain.replace('-', ' ').title()} v1")


def _path_parameters(rule: Rule) -> list[dict[str, Any]]:
    parameters: list[dict[str, Any]] = []
    converters = getattr(rule, "_converters", {})
    arguments = re.findall(r"<(?:[^:>]+:)?([^>]+)>", rule.rule)
    for name in sorted(arguments):
        converter = converters.get(name)
        parameter: dict[str, Any] = {
            "name": name,
            "in": "path",
            "required": True,
            "description": f"Identificador de rota: {name}.",
            "type": "string",
        }
        if isinstance(converter, IntegerConverter):
            parameter.update(type="integer", format="int64")
        elif isinstance(converter, FloatConverter):
            parameter.update(type="number", format="double")
        elif isinstance(converter, UUIDConverter):
            parameter.update(type="string", format="uuid")
        parameters.append(parameter)
    return parameters


def _operation_id(endpoint: str, method: str, path: str) -> str:
    suffix = re.sub(r"[^a-zA-Z0-9]+", "_", path).strip("_")
    return f"{endpoint}_{method.lower()}_{suffix}"


def _summary(app: Flask, endpoint: str, method: str, path: str) -> str:
    view = app.view_functions.get(endpoint)
    raw = str(getattr(view, "__doc__", "") or "").strip()
    if raw:
        first = raw.split("---", 1)[0].strip().splitlines()
        first_line = first[0].strip() if first else ""
        if first_line:
            return first_line[:120]
    return f"{method.title()} {path.removeprefix('/api/v1/')}"


def _success_schema(method: str, path: str) -> dict[str, Any]:
    return {
        "allOf": [
            {"$ref": "#/definitions/ApiSuccessEnvelope"},
            {
                "type": "object",
                "properties": {"data": success_data_schema(method, path)},
            },
        ]
    }


def _responses(method: str, path: str) -> dict[str, Any]:
    if path.startswith("/api/v1/portal/ponto/"):
        return _portal_ponto_responses(path)
    success = {
        "DELETE": "Recurso removido ou operacao concluida.",
        "GET": "Consulta concluida.",
        "PATCH": "Alteracao parcial concluida.",
        "POST": "Criacao ou operacao concluida.",
        "PUT": "Substituicao ou atualizacao concluida.",
    }[method]
    responses: dict[str, Any] = {
        "200": {
            "description": success,
            "schema": _success_schema(method, path),
            "headers": {
                "X-API-Version": {
                    "type": "string",
                    "description": "Versao efetiva do contrato.",
                    "default": "1",
                }
            },
        },
        "400": {
            "description": "Parametros ou corpo invalidos.",
            "schema": {"$ref": "#/definitions/ApiErrorEnvelope"},
        },
        "401": {
            "description": "Autenticacao obrigatoria.",
            "schema": {"$ref": "#/definitions/ApiErrorEnvelope"},
        },
        "403": {
            "description": "Usuario ou dispositivo sem permissao.",
            "schema": {"$ref": "#/definitions/ApiErrorEnvelope"},
        },
        "404": {
            "description": "Recurso nao encontrado.",
            "schema": {"$ref": "#/definitions/ApiErrorEnvelope"},
        },
        "409": {
            "description": "Conflito com o estado atual do recurso.",
            "schema": {"$ref": "#/definitions/ApiErrorEnvelope"},
        },
    }
    return responses


def _portal_ponto_responses(path: str) -> dict[str, Any]:
    """Contrato direto do ponto do Portal, preservado para o cliente atual."""
    error_schema: dict[str, Any] = {
        "type": "object",
        "required": ["ok", "error"],
        "properties": {
            "ok": {"type": "boolean", "enum": [False]},
            "error": {"type": "string"},
            "code": {"type": "string"},
            "retryable": {"type": "boolean"},
            "fila_status": {"type": "string"},
            "intervencao_requerida": {"type": "boolean"},
        },
    }
    receipt_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "uuid_batida": {"type": "string"},
            "status_aplicacao": {"type": "string"},
            "registro_ponto_id": {"type": "integer", "x-nullable": True},
            "campo_ponto": {"type": "string", "x-nullable": True},
        },
        "description": (
            "Recibo direto. Uma batida somente esta aplicada quando "
            "status_aplicacao=aplicado, registro_ponto_id e campo_ponto "
            "correspondem ao registro oficial."
        ),
    }
    success_properties: dict[str, Any] = {"ok": {"type": "boolean", "enum": [True]}}
    success_required = ["ok"]
    if path.endswith("/contexto"):
        success_properties.update({
            "dispositivo": {"type": "object"},
            "funcionarios": {"type": "array", "items": {"type": "object"}},
            "servidor_hora": {"type": "string"},
            "contexto_portal": {"type": "string"},
        })
        success_required += ["dispositivo", "funcionarios", "servidor_hora", "contexto_portal"]
    elif path.endswith("/reconhecimento"):
        success_properties["resultado"] = {"type": "object"}
        success_required.append("resultado")
    elif path.endswith("/lote"):
        success_properties.update({
            "resultados": {"type": "array", "items": {"type": "object"}},
            "total_enviado": {"type": "integer"},
            "total_aceito": {"type": "integer"},
            "total_rejeitado": {"type": "integer"},
        })
        success_required += ["resultados", "total_enviado", "total_aceito", "total_rejeitado"]
    else:
        success_properties["batida"] = receipt_schema
        success_required.append("batida")

    success_schema: dict[str, Any] = {
        "type": "object", "required": success_required,
        "properties": success_properties,
    }
    if "/foto/" in path:
        success_schema = {"type": "file", "description": "Foto binaria; MIME da imagem cadastrada."}
    responses: dict[str, Any] = {
        "200": {"description": "Resposta direta do Portal.", "schema": success_schema},
        "400": {"description": "Payload invalido.", "schema": error_schema},
        "401": {"description": "Sessao do Portal invalida.", "schema": error_schema},
        "403": {"description": "Permissao ou contexto invalido.", "schema": error_schema},
        "404": {"description": "Foto ou batida nao encontrada.", "schema": error_schema},
        "409": {
            "description": "Batida recente, UUID conflitante ou fila bloqueada.",
            "schema": error_schema,
            "examples": {"application/json": {
                "ok": False, "error": "Conflito da batida.", "code": "uuid_conflitante",
                "retryable": False, "fila_status": "bloqueada_intervencao",
                "intervencao_requerida": True,
            }},
        },
        "503": {
            "description": "Aplicacao oficial ou persistencia temporariamente indisponivel.",
            "schema": error_schema,
            "headers": {"Retry-After": {"type": "string", "description": "Segundos ate nova tentativa.", "default": "3"}},
            "examples": {"application/json": {
                "ok": False, "error": "Persistencia temporariamente ocupada.",
                "code": "persistencia_temporariamente_ocupada",
            }},
        },
    }
    if path.endswith("/lote"):
        responses["200"]["description"] = "Resultado por item; pode incluir status 503 e Retry-After no cabecalho."
        responses["200"]["headers"] = {"Retry-After": {"type": "string", "description": "Presente quando algum item recebeu 503."}}
        responses["413"] = {"description": "Lote acima do limite.", "schema": error_schema}
    return responses


def _security(
    method: str, path: str
) -> tuple[list[dict[str, list[str]]], str]:
    key = (method, path)
    if key in _PUBLIC_OPERATIONS:
        return [], "Publica; validacoes e limites continuam aplicados no servidor."
    if key in _DEVICE_CREDENTIAL_OPERATIONS:
        return [], "Credencial propria do dispositivo; nao usa sessao cookie."
    return (
        [{"CookieSession": []}, {"BearerAuth": []}],
        "Sessao autenticada ou token Bearer, com autorizacao validada no servidor.",
    )


def build_v1_openapi_paths(app: Flask) -> dict[str, dict[str, Any]]:
    """Retorna paths/operacoes basicos para todas as regras ``/api/v1``."""

    paths: dict[str, dict[str, Any]] = {}
    rules = sorted(
        (rule for rule in app.url_map.iter_rules() if rule.rule.startswith("/api/v1/")),
        key=lambda rule: (rule.rule, rule.endpoint),
    )
    for rule in rules:
        path = flask_path_to_openapi(rule.rule)
        path_item = paths.setdefault(path, {})
        parameters = _path_parameters(rule)
        for method in sorted(set(rule.methods or ()).intersection(_HTTP_METHODS)):
            security, authentication = _security(method, path)
            operation: dict[str, Any] = {
                "summary": _summary(app, rule.endpoint, method, path),
                "description": (
                    "Contrato v1 inventariado automaticamente a partir da rota Flask. "
                    "Descricoes manuais, quando existentes, complementam parametros, "
                    "corpos e respostas especificos."
                ),
                "operationId": _operation_id(rule.endpoint, method, path),
                "tags": [_tag_for(path)],
                "security": security,
                "produces": ["application/json"],
                "responses": _responses(method, path),
                "x-authentication": authentication,
                "x-generated-contract": True,
            }
            if path.startswith("/api/v1/portal/ponto/"):
                operation["description"] = (
                    "Contrato direto do ponto do Portal: JSON com campos no topo, "
                    "sem data/meta ou X-API-Version. A foto devolve bytes em 200 "
                    "e JSON nos erros."
                )
                if "/foto/" in path:
                    operation["produces"] = [
                        "image/jpeg", "image/png", "application/octet-stream", "application/json"
                    ]
            if parameters:
                operation["parameters"] = parameters
            body_schema = request_schema_ref(method, path)
            if body_schema and "importacoes/preview" not in path:
                operation.setdefault("consumes", ["application/json"])
                operation.setdefault("parameters", []).append(
                    {
                        "name": "body",
                        "in": "body",
                        "required": method in {"POST", "PUT"},
                        "schema": {"$ref": body_schema},
                    }
                )
            path_item[method.lower()] = operation
    return paths


def install_v1_openapi_inventory(app: Flask) -> None:
    """Instala o inventario no template usado pelo Flasgger."""

    swagger = getattr(app, "swag", None)
    if swagger is None:
        raise RuntimeError("Flasgger precisa ser inicializado antes do inventario v1")
    swagger.template.setdefault("paths", {}).update(build_v1_openapi_paths(app))
    swagger.apispecs.clear()
