"""Respostas JSON padronizadas para APIs do Folha Ponto (T4)."""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional

from flask import Response, jsonify, request


API_V1 = "v1"


def _normalize_error_code(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or "erro"))
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "_", ascii_value).strip("_")[:80] or "erro"


def _v1_response(body: dict[str, Any], status: int = 200) -> Response:
    response = jsonify(body)
    response.status_code = int(status)
    response.headers["X-API-Version"] = "1"
    return response


def api_v1_ok(
    data: Any = None,
    *,
    meta: Optional[dict[str, Any]] = None,
    message: str = "",
    status: int = 200,
) -> Response:
    """Resposta de sucesso estavel para endpoints sob /api/v1/."""
    response_meta = {"api_version": API_V1}
    if meta:
        response_meta.update(meta)
    body: dict[str, Any] = {
        "ok": True,
        "data": data,
        "meta": response_meta,
    }
    if message:
        body["message"] = str(message)
    return _v1_response(body, status)


def api_v1_error(
    code: str,
    message: str,
    *,
    status: int = 400,
    detail: str = "",
    meta: Optional[dict[str, Any]] = None,
    data: Any = None,
) -> Response:
    """Resposta de erro estavel para endpoints sob /api/v1/."""
    response_meta = {"api_version": API_V1}
    if meta:
        response_meta.update(meta)
    body: dict[str, Any] = {
        "ok": False,
        "error": {
            "code": _normalize_error_code(code),
            "message": str(message or code or "Erro na requisicao"),
            "detail": str(detail or ""),
        },
        "meta": response_meta,
    }
    if data is not None:
        body["data"] = data
    return _v1_response(body, status)


def api_error(
    error: str,
    message: str,
    *,
    status: int = 400,
    detail: str = "",
    **extra: Any,
) -> tuple[Response, int] | Response:
    """
    Formato unico de erro:

        { "ok": false, "error": "codigo", "message": "...", "detail": "..." }
    """
    if request.path.startswith("/api/v1/"):
        return api_v1_error(
            error,
            message,
            status=status,
            detail=detail,
        )

    body: dict[str, Any] = {
        "ok": False,
        "error": str(error or "erro")[:80],
        "message": str(message or error or "Erro na requisicao"),
        "detail": str(detail or ""),
    }
    if extra:
        body.update(extra)
    return jsonify(body), int(status)


def api_ok(
    payload: Optional[dict[str, Any]] = None, **extra: Any
) -> Response:
    """Resposta de sucesso com ok=true (mescla payload e extras)."""
    if request.path.startswith("/api/v1/"):
        data = dict(payload or {})
        if extra:
            data.update(extra)
        return api_v1_ok(data)

    body: dict[str, Any] = {"ok": True}
    if payload:
        body.update(payload)
    if extra:
        body.update(extra)
    return jsonify(body)
