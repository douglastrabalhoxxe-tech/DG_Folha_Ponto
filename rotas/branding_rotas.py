from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, abort, send_file
from flask.typing import ResponseReturnValue

from modelos.empresa_model import get_empresa
from servicos.branding_service import ICON_FILENAMES, ensure_branding_icons

# Somente formatos de imagem aceitos no upload de logo sao servidos por esta rota.
TENANT_LOGO_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "gif", "webp"})


def init_branding_routes(app: Flask) -> None:
    @app.route("/branding/<name>")
    def branding_asset(name: str) -> ResponseReturnValue:
        if name not in ICON_FILENAMES:
            abort(404)
        try:
            logo_path = (get_empresa() or {}).get("logo_path", "")
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "branding_rotas", "etapa": "logo_path"})
            logo_path = ""
        paths = ensure_branding_icons(app.root_path, logo_path)
        response = send_file(
            paths[name],
            mimetype="image/png",
            conditional=True,
            max_age=0,
        )
        response.headers["Cache-Control"] = "no-cache, max-age=0, must-revalidate"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.route("/tenant-logo/<path:name>")
    def tenant_logo(name: str) -> ResponseReturnValue:
        extensao = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if extensao not in TENANT_LOGO_EXTENSIONS:
            abort(404)
        branding_root_text = os.getenv("FOLHA_PONTO_BRANDING_DIR", "").strip()
        if not branding_root_text:
            abort(404)
        branding_root = Path(branding_root_text).resolve()
        candidate = (branding_root / name).resolve()
        try:
            candidate.relative_to(branding_root)
        except ValueError:
            abort(404)
        if not candidate.is_file():
            abort(404)
        response = send_file(candidate, conditional=True, max_age=0)
        response.headers["Cache-Control"] = "no-cache, max-age=0, must-revalidate"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
