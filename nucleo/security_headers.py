"""Cabeçalhos de segurança HTTP aplicados a todas as respostas (T5)."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from typing import cast

from flask import Flask, Response, g, request, session


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "sim"}




def request_is_secure() -> bool:
    if request.is_secure:
        return True
    if not _env_bool("FOLHA_PONTO_TRUST_PROXY", False):
        return False
    if request.headers.get("X-Forwarded-Proto", "").lower() == "https":
        return True
    # R-03: CF-Visitor so e consumido quando a origem do proxy ja foi
    # validada. Sem essa marcacao, um cliente que atinja o servico
    # diretamente poderia se passar por HTTPS.
    if not getattr(g, "proxy_origin_trusted", False):
        return False
    # Cloudflare Tunnel pode informar o protocolo externo em CF-Visitor.
    try:
        visitor_value: object = json.loads(request.headers.get("CF-Visitor", "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        visitor_value = {}
    visitor: Mapping[str, object] = (
        cast(Mapping[str, object], visitor_value)
        if isinstance(visitor_value, dict)
        else {}
    )
    return str(visitor.get("scheme") or "").lower() == "https"


def apply_security_headers(response: Response) -> Response:
    """Aplica cabeçalhos de segurança a uma resposta HTTP."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")

    # Arquivos estáticos: não acessar session (evita Vary: Cookie) e definir cache longo
    if request.path.startswith("/static/"):
        # Ativos versionados (?v=) recebem cache imutável de 1 ano
        if "v=" in request.query_string.decode("latin-1", errors="ignore"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "public, max-age=3600"
        # Remover Vary: Cookie que o Flask pode adicionar via session interface
        vary = response.headers.get("Vary", "")
        if vary:
            parts = [p.strip() for p in vary.split(",") if p.strip().lower() != "cookie"]
            if parts:
                response.headers["Vary"] = ", ".join(parts)
            else:
                response.headers.pop("Vary", None)
        return response

    if session.get("logged_in"):
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
    allow_device_media = (
        request.path.startswith("/tablet/")
        or request.path.startswith("/app/funcionario")
        or request.path == "/meu-ponto"
        or request.path.startswith("/relatorio/imprimir")
    )
    response.headers.setdefault(
        "Permissions-Policy",
        (
            "geolocation=(self), microphone=(), camera=(self), payment=()"
            if allow_device_media
            else "geolocation=(), microphone=(), camera=(), payment=()"
        ),
    )
    if _env_bool("FOLHA_PONTO_ENABLE_CSP", True):
        script_policy = "script-src 'self'"
        if request.path.startswith("/apidocs"):
            script_policy += " 'unsafe-inline'"
        if request.path == "/tablet/ponto":
            script_policy += " 'wasm-unsafe-eval'"
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "base-uri 'self'; "
            "object-src 'none'; "
            "frame-ancestors 'self'; "
            "form-action 'self'; "
            "img-src 'self' data: blob:; "
            "font-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; "
            f"{script_policy}; "
            "connect-src 'self'; "
            "frame-src 'self' https://maps.google.com https://www.google.com",
        )
    if request.path.endswith(".wasm"):
        response.headers["Content-Type"] = "application/wasm"
    elif request.path.endswith(".mjs"):
        response.headers["Content-Type"] = "text/javascript; charset=utf-8"
    if request_is_secure() and _env_bool("FOLHA_PONTO_FORCE_HSTS", False):
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains",
        )
    return response


def register_security_headers(app: Flask) -> None:
    app.after_request(apply_security_headers)
