"""E3 — PE-05/A-06: asset por conteúdo e uma única cópia do quiosque."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from flask import render_template_string

from tests.test_cob_app_py import _app

ROOT = Path(__file__).resolve().parents[1]
OLD = "js/pages/tablet_ponto__context1.js"
CURRENT = "js/pages/tablet_ponto__context1_v26.js"
ANDROID_KIOSK = (
    ROOT
    / "android"
    / "folha-ponto-terminal-apk"
    / "app"
    / "src"
    / "main"
    / "assets"
    / "kiosk"
)


def test_static_asset_version_usa_sha256_do_conteudo_e_muda_com_o_arquivo(tmp_path):
    app = _app()
    asset = tmp_path / "sintetico.js"
    asset.write_bytes(b"window.sintetico = 'v1';\n")
    expected_v1 = hashlib.sha256(asset.read_bytes()).hexdigest()[:12]

    with app.test_request_context("/"):
        app.static_folder = str(tmp_path)
        first = render_template_string("{{ static_asset_version('sintetico.js') }}")
        again = render_template_string("{{ static_asset_version('sintetico.js') }}")
        assert first == expected_v1
        assert again == first

        asset.write_bytes(b"window.sintetico = 'v2';\n")
        expected_v2 = hashlib.sha256(asset.read_bytes()).hexdigest()[:12]
        changed = render_template_string("{{ static_asset_version('sintetico.js') }}")
        assert changed == expected_v2
        assert changed != first

        assert render_template_string("{{ static_asset_version('ausente.js') }}") == ""
        assert render_template_string("{{ static_asset_version('../fora.js') }}") == ""


def test_cache_imutavel_exige_parametro_v_e_nao_substring_da_query():
    client = _app().test_client()

    versioned = client.get("/static/js/app-core.js?v=qualquer-versao")
    not_versioned = client.get("/static/js/app-core.js?notv=1")
    plain = client.get("/static/js/app-core.js")

    assert versioned.status_code == 200
    assert versioned.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    assert not_versioned.status_code == 200
    assert not_versioned.headers["Cache-Control"] == "public, max-age=3600"
    assert plain.headers["Cache-Control"] == not_versioned.headers["Cache-Control"]


def test_html_do_quiosque_continua_sem_store():
    response = _app().test_client().get("/tablet/ponto")
    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]
    assert b"tablet_ponto__context1_v26.js" in response.data
    assert b"tablet_ponto__context1.js" not in response.data


def test_existe_uma_unica_copia_do_controller_do_quiosque():
    assert not (ROOT / "static" / OLD).exists()
    assert (ROOT / "static" / CURRENT).is_file()
    assert not (ANDROID_KIOSK / "static" / OLD).exists()
    assert (ANDROID_KIOSK / "static" / CURRENT).is_file()

    index = (ANDROID_KIOSK / "index.html").read_text(encoding="utf-8")
    assert CURRENT in index
    assert OLD not in index


def test_gerador_e_manifesto_offline_so_contem_o_controller_vigente():
    from scripts.android.gerar_kiosque_offline_assets import STATIC_FILES

    assert OLD not in STATIC_FILES
    assert CURRENT in STATIC_FILES
    assert len(STATIC_FILES) == len(set(STATIC_FILES))
    assert all((ROOT / "static" / relative).is_file() for relative in STATIC_FILES)

    manifest = json.loads(
        (ANDROID_KIOSK / "assets-manifest.json").read_text(encoding="utf-8")
    )
    files = manifest["files"]
    assert f"static/{OLD}" not in files
    assert f"static/{CURRENT}" in files

    generated = ANDROID_KIOSK / "static" / CURRENT
    digest = hashlib.sha256(generated.read_bytes()).hexdigest()
    assert files[f"static/{CURRENT}"]["sha256"] == digest
    assert files[f"static/{CURRENT}"]["bytes"] == generated.stat().st_size
    assert hashlib.sha256((ROOT / "static" / CURRENT).read_bytes()).hexdigest() == digest


def test_service_worker_precacheia_as_urls_versionadas_do_html():
    source = (ROOT / "static" / "tablet_piloto_sw.js").read_text(encoding="utf-8")
    assert "const CACHE_NAME = 'tablet-ponto-v19-kiosk-shell';" in source
    assert "function staticAssetsFromHtml(html)" in source
    assert "value.startsWith('/static/')" in source
    assert "staticAssetsFromHtml(await response.clone().text())" in source
    assert "await cacheAssetsIndividually(linkedAssets)" in source
    # O fallback offline continua limitado a assets estáticos; APIs não entram.
    assert "path.startsWith('/api/')" in source
