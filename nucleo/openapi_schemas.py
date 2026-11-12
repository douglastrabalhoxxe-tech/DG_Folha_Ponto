"""Schemas Swagger 2.0 reutilizáveis dos contratos estáveis da API v1."""

from typing import TypeAlias

Schema: TypeAlias = dict[str, object]

OPENAPI_DEFINITIONS: dict[str, Schema] = {
    "ApiMeta": {
        "type": "object",
        "required": ["api_version"],
        "properties": {
            "api_version": {"type": "string", "enum": ["v1"], "example": "v1"},
            "request_id": {"type": "string", "example": "req-20260720-001"},
            "page": {"type": "integer", "minimum": 1, "example": 1},
            "per_page": {"type": "integer", "minimum": 1, "example": 25},
            "total": {"type": "integer", "minimum": 0, "example": 42},
        },
    },
    "ApiError": {
        "type": "object",
        "required": ["code", "message", "detail"],
        "properties": {
            "code": {"type": "string", "example": "parametros_invalidos"},
            "message": {"type": "string", "example": "Revise os campos enviados."},
            "detail": {"type": "string", "example": "mes deve estar entre 1 e 12"},
        },
    },
    "ApiSuccessEnvelope": {
        "type": "object",
        "required": ["ok", "data", "meta"],
        "properties": {
            "ok": {"type": "boolean", "enum": [True], "example": True},
            "data": {"description": "Payload específico da operação."},
            "meta": {"$ref": "#/definitions/ApiMeta"},
            "message": {"type": "string", "example": "Operação concluída."},
        },
    },
    "ApiErrorEnvelope": {
        "type": "object",
        "required": ["ok", "error", "meta"],
        "properties": {
            "ok": {"type": "boolean", "enum": [False], "example": False},
            "error": {"$ref": "#/definitions/ApiError"},
            "meta": {"$ref": "#/definitions/ApiMeta"},
        },
    },
    "Funcionario": {
        "type": "object",
        "required": ["id", "nome", "status"],
        "properties": {
            "id": {"type": "integer", "format": "int64", "example": 12},
            "nome": {"type": "string", "example": "Maria da Silva"},
            "cargo": {"type": "string", "example": "Assistente"},
            "departamento": {"type": "string", "example": "Administrativo"},
            "tipo_pagamento": {
                "type": "string",
                "enum": ["hora", "mensal", "pj"],
                "example": "mensal",
            },
            "status": {"type": "string", "example": "Ativo"},
            "foto_url": {"type": "string", "example": "/api/v1/funcionarios/12/foto"},
        },
    },
    "FuncionarioInput": {
        "type": "object",
        "required": ["nome", "tipo_pagamento"],
        "properties": {
            "nome": {"type": "string", "maxLength": 160, "example": "Maria da Silva"},
            "cpf": {"type": "string", "example": "12345678909"},
            "cargo": {"type": "string", "example": "Assistente"},
            "departamento": {"type": "string", "example": "Administrativo"},
            "tipo_pagamento": {
                "type": "string",
                "enum": ["hora", "mensal", "pj"],
                "example": "mensal",
            },
            "carga_horaria": {"type": "number", "format": "double", "example": 8.8},
        },
    },
    "PontoRegistro": {
        "type": "object",
        "required": ["funcionario_id", "data"],
        "properties": {
            "funcionario_id": {"type": "integer", "example": 12},
            "data": {"type": "string", "format": "date", "example": "2026-07-20"},
            "entrada1": {
                "type": "string",
                "pattern": "^([01]\\d|2[0-3]):[0-5]\\d",
                "example": "07:30",
            },
            "saida1": {"type": "string", "example": "12:00"},
            "entrada2": {"type": "string", "example": "13:00"},
            "saida2": {"type": "string", "example": "18:00"},
            "total_horas": {"type": "number", "format": "double", "example": 9.5},
            "status_dia": {"type": "string", "example": "Trabalho"},
        },
    },
    "PontoRegistroInput": {
        "allOf": [
            {"$ref": "#/definitions/PontoRegistro"},
            {
                "type": "object",
                "properties": {
                    "justificativa_alteracao": {
                        "type": "string",
                        "example": "Correção conferida no espelho.",
                    }
                },
            },
        ],
    },
    "AnomaliaAnalytics": {
        "type": "object",
        "required": ["tipo", "detalhe", "pontos", "revisao_humana_obrigatoria"],
        "properties": {
            "funcionario_id": {"type": "integer", "example": 12},
            "funcionario": {"type": "string", "example": "Maria da Silva"},
            "data": {"type": "string", "format": "date", "example": "2026-07-20"},
            "tipo": {
                "type": "string",
                "example": "Localização distante do dispositivo fixo",
            },
            "detalhe": {
                "type": "string",
                "example": "Batida a 1,42 km da posição fixa; requer conferência.",
            },
            "pontos": {"type": "integer", "minimum": 0, "maximum": 100, "example": 65},
            "evidencia": {
                "type": "string",
                "example": "distância=1.42 km; precisão=18 m",
            },
            "regra": {
                "type": "string",
                "example": "precisão de até 250 m e distância mínima de 1 km",
            },
            "revisao_humana_obrigatoria": {
                "type": "boolean",
                "enum": [True],
                "example": True,
            },
        },
    },
    "Dispositivo": {
        "type": "object",
        "properties": {
            "id": {"type": "integer", "example": 4},
            "nome": {"type": "string", "example": "Quiosque Recepção"},
            "status": {
                "type": "string",
                "enum": ["ativo", "revogado"],
                "example": "ativo",
            },
            "modo_kiosk": {"type": "boolean", "example": True},
            "ultimo_sync_em": {
                "type": "string",
                "format": "date-time",
                "example": "2026-07-20T08:15:00-03:00",
            },
        },
    },
    "Configuracao": {
        "type": "object",
        "properties": {
            "chave": {"type": "string", "example": "backup.retencao_dias"},
            "valor": {"type": "string", "example": "30"},
            "origem": {
                "type": "string",
                "enum": ["banco", "arquivo", "ambiente"],
                "example": "banco",
            },
        },
    },
    "SystemHealth": {
        "type": "object",
        "required": ["status", "version"],
        "properties": {
            "status": {"type": "string", "enum": ["ok", "degraded"], "example": "ok"},
            "version": {"type": "string", "example": "3.3.0"},
            "database": {"type": "string", "example": "ok"},
            "checked_at": {
                "type": "string",
                "format": "date-time",
                "example": "2026-07-20T09:30:00-03:00",
            },
        },
    },
    "AuthInput": {
        "type": "object",
        "required": ["username", "password"],
        "properties": {
            "username": {"type": "string", "example": "admin"},
            "password": {
                "type": "string",
                "format": "password",
                "example": "senha-segura",
            },
        },
    },
    "MutationInput": {
        "type": "object",
        "additionalProperties": True,
        "description": "Objeto do domínio. Consulte os campos e validações descritos na operação.",
        "example": {"campo": "valor"},
    },
}


def success_data_schema(method: str, path: str) -> Schema:
    """Schema do campo data para os domínios de maior consumo."""
    if method == "DELETE":
        return {
            "type": "object",
            "properties": {"deleted": {"type": "boolean", "example": True}},
        }
    if path == "/api/v1/funcionarios" and method == "GET":
        return {"type": "array", "items": {"$ref": "#/definitions/Funcionario"}}
    if path.startswith("/api/v1/funcionarios/") and method == "GET":
        return {"$ref": "#/definitions/Funcionario"}
    if path == "/api/v1/ponto" and method == "GET":
        return {
            "type": "object",
            "properties": {
                "days": {
                    "type": "array",
                    "items": {"$ref": "#/definitions/PontoRegistro"},
                }
            },
        }
    if "/anomalias" in path and method == "GET":
        return {
            "type": "object",
            "properties": {
                "anomalias": {
                    "type": "array",
                    "items": {"$ref": "#/definitions/AnomaliaAnalytics"},
                }
            },
        }
    if path == "/api/v1/dispositivos" and method == "GET":
        return {"type": "array", "items": {"$ref": "#/definitions/Dispositivo"}}
    if (
        path.startswith("/api/v1/dispositivos/")
        and method == "GET"
        and path.count("/") == 4
    ):
        return {"$ref": "#/definitions/Dispositivo"}
    if path == "/api/v1/configuracao" and method == "GET":
        return {"type": "array", "items": {"$ref": "#/definitions/Configuracao"}}
    if path == "/api/v1/system/health" and method == "GET":
        return {"$ref": "#/definitions/SystemHealth"}
    return {"type": "object", "additionalProperties": True}


def request_schema_ref(method: str, path: str) -> str | None:
    if method not in {"POST", "PUT", "PATCH"}:
        return None
    if path == "/api/v1/auth/login":
        return "#/definitions/AuthInput"
    if path == "/api/v1/funcionarios" or (
        path.startswith("/api/v1/funcionarios/") and path.count("/") == 4
    ):
        return "#/definitions/FuncionarioInput"
    if path == "/api/v1/ponto":
        return "#/definitions/PontoRegistroInput"
    return None
