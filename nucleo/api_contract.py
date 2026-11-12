"""Publicacao de um handler de aplicacao no envelope estavel da API v1."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, cast

from flask import Response, make_response
from flask.typing import ResponseReturnValue

from nucleo.api_response import api_v1_error, api_v1_ok

DataTransform = Callable[[Any], Any]


def _preserve_response_headers(source: Response, target: Response) -> Response:
    for name in (
        "Cache-Control",
        "Pragma",
        "Expires",
        "Retry-After",
        "ETag",
        "Last-Modified",
        "Location",
    ):
        if source.headers.get(name):
            target.headers[name] = source.headers[name]
    return target


def publish_handler_result(
    handler: Callable[..., ResponseReturnValue],
    resource: str,
    *args: Any,
    transform: DataTransform | None = None,
    **kwargs: Any,
) -> Response:
    result = handler(*args, **kwargs)
    response = make_response(result)
    if not response.is_json:
        response.headers["X-API-Version"] = "1"
        return response

    payload = cast(object, response.get_json(silent=True))
    payload_map = (
        cast(Mapping[str, object], payload) if isinstance(payload, dict) else None
    )
    meta_value = payload_map.get("meta") if payload_map is not None else None
    if isinstance(meta_value, dict):
        meta = cast(Mapping[str, object], meta_value)
    else:
        meta = None
    if (
        payload_map is not None
        and meta is not None
        and meta.get("api_version") == "v1"
    ):
        normalized_meta: dict[str, object] = {**meta, "resource": resource}
        if payload_map.get("ok") is True:
            data = payload_map.get("data")
            if transform:
                data = transform(data)
            adapted = api_v1_ok(
                data,
                meta=normalized_meta,
                message=str(payload_map.get("message") or ""),
                status=response.status_code,
            )
            return _preserve_response_headers(response, adapted)
        raw_error_value = payload_map.get("error")
        envelope_error: Mapping[str, object] = (
            cast(Mapping[str, object], raw_error_value)
            if isinstance(raw_error_value, dict)
            else cast(Mapping[str, object], {})
        )
        adapted = api_v1_error(
            str(envelope_error.get("code") or f"http_{response.status_code}"),
            str(envelope_error.get("message") or "Falha na requisicao."),
            status=response.status_code,
            detail=str(envelope_error.get("detail") or ""),
            meta=normalized_meta,
            data=payload_map.get("data"),
        )
        return _preserve_response_headers(response, adapted)

    if response.status_code >= 400:
        raw_error = payload_map.get("error") if payload_map is not None else None
        raw_error_map = (
            cast(Mapping[str, object], raw_error)
            if isinstance(raw_error, dict)
            else None
        )
        raw_error_message = (
            None if raw_error_map is not None else cast(object, raw_error)
        )
        message = (
            raw_error_map.get("message")
            if raw_error_map is not None
            else raw_error_message
        ) or (payload_map.get("message") if payload_map is not None else None)
        code = (raw_error_map.get("code") if raw_error_map is not None else None) or (
            payload_map.get("code") if payload_map is not None else None
        )
        error_data = None
        if payload_map is not None:
            error_data = {
                key: value
                for key, value in payload_map.items()
                if key not in {"ok", "error", "message", "detail", "code"}
            } or None
        adapted = api_v1_error(
            str(code or f"http_{response.status_code}"),
            str(message or "Falha na requisicao."),
            status=response.status_code,
            detail=(
                str(payload_map.get("detail") or "")
                if payload_map is not None
                else ""
            ),
            data=error_data,
        )
        return _preserve_response_headers(response, adapted)

    data = cast(object, payload)
    if payload_map is not None and payload_map.get("ok") is True:
        data = {key: value for key, value in payload_map.items() if key != "ok"}
    if transform:
        data = transform(data)
    adapted = api_v1_ok(
        data,
        meta={"resource": resource},
        status=response.status_code,
    )
    return _preserve_response_headers(response, adapted)
