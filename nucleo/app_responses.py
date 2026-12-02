"""Compressão e limite de respostas, sem alterar os hooks de `create_app`."""

from __future__ import annotations

import gzip

from flask import Response, jsonify, request


def _compress_static_response(response: Response) -> Response:
    """Aplica gzip aos assets textuais locais quando o cliente oferece suporte."""

    if (
        not request.path.startswith("/static/")
        or request.method == "HEAD"
        or response.status_code != 200
        or response.headers.get("Content-Encoding")
        or response.headers.get("Content-Range")
        or "gzip" not in request.headers.get("Accept-Encoding", "").lower()
    ):
        return response

    mimetype = str(response.mimetype or "").lower()
    if not (
        mimetype.startswith("text/")
        or mimetype
        in {
            "application/javascript",
            "application/json",
            "application/xml",
            "image/svg+xml",
        }
    ):
        return response

    response.direct_passthrough = False
    payload = response.get_data()
    if len(payload) < 1024:
        return response
    compressed = gzip.compress(payload, compresslevel=5)
    if len(compressed) >= len(payload) - 64:
        return response

    response.set_data(compressed)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(compressed))
    response.headers.pop("ETag", None)
    response.vary.add("Accept-Encoding")
    return response


def _limit_response_body(response: Response, limit: int) -> Response:
    """Recusa respostas materializadas maiores que o limite configurado."""

    if limit <= 0 or response.status_code in {204, 304}:
        return response
    raw_length = response.headers.get("Content-Length")
    try:
        content_length = int(raw_length) if raw_length is not None else None
    except (TypeError, ValueError):
        content_length = None
    # get_data() esgota geradores (inclusive SSE) antes do primeiro byte.
    # Streams sem tamanho declarado não são respostas materializadas.
    if content_length is None and not response.direct_passthrough and not response.is_streamed:
        content_length = len(response.get_data())
    if content_length is None or content_length <= limit:
        return response
    replacement = jsonify({"error": "resposta_excede_limite"})
    replacement.status_code = 413
    replacement.headers["X-Response-Limit"] = str(limit)
    return replacement
