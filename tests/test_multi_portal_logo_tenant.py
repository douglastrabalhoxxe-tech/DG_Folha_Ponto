"""Regressões adicionais do item §3.11: extensões servidas em /tenant-logo."""

from __future__ import annotations

from flask import Flask

import rotas.branding_rotas as branding

PNG = b"\x89PNG\r\n\x1a\n" + b"conteudo-sintetico"


def test_tenant_logo_serve_apenas_extensoes_permitidas(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", str(tmp_path))
    (tmp_path / "logo.png").write_bytes(PNG)
    (tmp_path / "segredo.txt").write_text("nao servir", encoding="utf-8")

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "sintetico"
    branding.init_branding_routes(app)
    client = app.test_client()

    ok = client.get("/tenant-logo/logo.png")
    assert ok.status_code == 200
    assert ok.mimetype == "image/png"
    assert ok.headers.get("X-Content-Type-Options") == "nosniff"

    negado = client.get("/tenant-logo/segredo.txt")
    assert negado.status_code == 404
