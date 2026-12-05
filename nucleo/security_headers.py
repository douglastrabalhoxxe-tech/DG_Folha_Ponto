"""Cabeçalhos de segurança HTTP aplicados a todas as respostas (T5)."""

from __future__ import annotations

import json
import os
import secrets
from collections.abc import Mapping
from typing import cast

from flask import Flask, Response, g, request, session


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "sim"}


# Nome do atributo em flask.g que guarda o nonce CSP da requisição corrente.
_CSP_NONCE_ATTR = "_csp_nonce"

# Valor do cabeçalho Clear-Site-Data no logout (CSRF intacto: não mexe em sessão).
CLEAR_SITE_DATA_LOGOUT = '"cache", "cookies", "storage"'

# Rotas de logout (POST + GET defensivo) que recebem Clear-Site-Data.
_LOGOUT_PATHS = frozenset(
    {
        "/logout",
        "/app/funcionario/logout",
        "/api/v1/auth/logout",
        "/api/auth/logout",
    }
)


def csp_nonce() -> str:
    """Nonce CSP por requisição (CSP nonce-...; mesmo valor na resposta).

    Gerado uma única vez por requisição e reutilizado pelo template/shim
    injetado. Não persiste em ``session`` (CSRF intacto) — vive só em ``g``.
    Usa token URL-safe (seguro em atributo HTML e em cabeçalho HTTP).
    """
    nonce = secrets.token_urlsafe(16)
    try:
        existing = getattr(g, _CSP_NONCE_ATTR, None)
        if existing:
            return cast(str, existing)
        setattr(g, _CSP_NONCE_ATTR, nonce)
    except RuntimeError:
        # Fora de app/request context: devolve um nonce efêmero, sem persistir.
        pass
    return nonce


def _html_attr(value: str) -> str:
    """Escapa um valor para uso seguro em atributo HTML entre aspas."""
    return (
        value.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def trusted_types_shim(nonce: str | None = None) -> str:
    """Shim Trusted Types injetável com nonce CSP.

    Contrato §4.10–12 (unidade 7): com ``require-trusted-types-for 'script'``
    e ``trusted-types 'default'``, todo script/estilo injetado precisa de
    nonce. Este snippet registra a política ``default`` (Trusted Types) e
    emite um ``<style nonce=...>`` injetado com o MESMO nonce da resposta
    (sem ``style-src 'unsafe-inline'``). Use ``csp_nonce()`` no template.

    A política ``default`` é defensiva: prefira o helper seguro de DOM
    (unidade 11, ``FolhaDomSafe``) para sanitizar HTML; não cria rotas.
    """
    n = _html_attr(nonce or csp_nonce())
    shim_js = (
        "try{if(window.trustedTypes&&window.trustedTypes.createPolicy"
        "&&!window.trustedTypes.defaultPolicy){"
        "window.trustedTypes.createPolicy('default',{"
        "createHTML:function(s){return s;},"
        "createScriptURL:function(s){return s;}"
        "});}}catch(e){}"
    )
    return (
        f'<style nonce="{n}"></style>'
        f'<script nonce="{n}">{shim_js}</script>'
    )


def _is_logout_path(path: str) -> bool:
    """True se o path é uma rota de logout (recebe Clear-Site-Data)."""
    return path in _LOGOUT_PATHS or path.endswith("/logout")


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
    # Isolamento cross-origin (COOP/CORP); preserva frame-ancestors/X-Frame-Options.
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")

    # Arquivos estáticos: não acessar session (evita Vary: Cookie) e definir cache longo
    if request.path.startswith("/static/"):
        # Ativos versionados (?v=) recebem cache imutável de 1 ano
        if request.args.get("v"):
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
    # Clear-Site-Data no logout (não toca em session/CSRF; só a limpeza do cliente).
    if _is_logout_path(request.path):
        response.headers.setdefault("Clear-Site-Data", CLEAR_SITE_DATA_LOGOUT)
    if _env_bool("FOLHA_PONTO_ENABLE_CSP", True):
        # Nonce por requisição: script-src e style-src sem 'unsafe-inline'.
        # 'nonce-...' permite script/<style> injetado com o mesmo nonce
        # (csp_nonce()/trusted_types_shim); preserva Google Maps no frame-src.
        nonce = csp_nonce()
        script_policy = f"script-src 'self' 'nonce-{nonce}'"
        # S-01 (2026-12-03): nenhuma rota recebe 'unsafe-inline'. A UI do
        # Flasgger é servida em /api/docs e usa os templates customizados
        # ``templates/flasgger/{head,swagger}.html`` com ``{{ csp_nonce() }}``.
        # ``/apidocs`` não serve conteúdo (redirect/404), então não precisa de
        # exceção de CSP. Ver tests/test_s01_docs_csp_20261203.py.
        if request.path == "/tablet/ponto":
            # S-03 (informativo): foi wasm-unsafe-eval, mantido apenas para ONNX
            # Runtime Web no quiosque offline. Excecao limitada a esta rota.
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
            f"style-src 'self' 'nonce-{nonce}'; "
            "style-src-attr 'none'; "
            f"{script_policy}; "
            "connect-src 'self'; "
            # Só o embed do Google Maps; nada de frame para outras rotas do
            # google.com. Os dois hosts aparecem porque o embed usa
            # maps.google.com/maps e pode redirecionar para www.google.com/maps.
            "frame-src 'self' https://maps.google.com/maps "
            "https://www.google.com/maps; ",
        )
    if request.path.endswith(".wasm"):
        response.headers["Content-Type"] = "application/wasm"
    elif request.path.endswith(".mjs"):
        response.headers["Content-Type"] = "text/javascript; charset=utf-8"
    # HSTS só com HTTPS + flag explícita; max-age 1 ano + subdomínios + preload.
    if request_is_secure() and _env_bool("FOLHA_PONTO_FORCE_HSTS", False):
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains; preload",
        )
    return response


def register_security_headers(app: Flask) -> None:
    app.after_request(apply_security_headers)
    # Templates podem usar {{ csp_nonce() }} em <script>/<style> injetado e
    # {{ trusted_types_shim() }}; sem novas rotas. CSRF permanece intacto.
    app.jinja_env.globals.setdefault("csp_nonce", csp_nonce)
    app.jinja_env.globals.setdefault("trusted_types_shim", trusted_types_shim)
