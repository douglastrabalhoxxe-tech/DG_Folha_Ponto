"""Gera o shell web autonomo usado exclusivamente pelo APK Kiosque Fixo."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, cast

from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader


ROOT = Path(__file__).resolve().parents[2]
ANDROID_PROJECT = ROOT / "android" / "folha-ponto-terminal-apk"
ASSET_ROOT = ANDROID_PROJECT / "app" / "src" / "main" / "assets" / "kiosk"
STATIC_ROOT = ASSET_ROOT / "static"
TWA_MANIFEST = ANDROID_PROJECT / "twa-manifest.json"

BASE_TEMPLATE = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
    <meta name="description" content="Kiosque Fixo autonomo para registro de ponto">
    <meta name="csrf-token" content="">
    <title>{% block title %}Kiosque Fixo{% endblock %}</title>
    <link rel="icon" type="image/png" href="/static/ponto-192.png">
    <link rel="stylesheet" href="/static/vendor/inter/inter.css">
    <link rel="stylesheet" href="/static/vendor/bootstrap/bootstrap.min.css">
    <link rel="stylesheet" href="/static/vendor/bootstrap-icons/bootstrap-icons.min.css">
    <link rel="stylesheet" href="/static/style.css">
    <link rel="stylesheet" href="/static/css/utilities.css">
    {% block head_extra %}{% endblock %}
    <script>
    window.showConfirm = async message => window.confirm(message);
    window.showToast = message => {
        const feedback = document.getElementById('tablet-feedback');
        if (feedback) feedback.textContent = String(message || '');
    };
    </script>
</head>
<body>
    {% block content %}{% endblock %}
    {% block scripts %}{% endblock %}
</body>
</html>
"""

STATIC_FILES = (
    "ponto-192.png",
    "tablet_manifest.webmanifest",
    "style.css",
    "css/utilities.css",
    "css/pages/tablet_ponto.css",
    "js/kiosk_offline_face.js",
    "js/pages/tablet_ponto_bootstrap.js",
    "js/pages/tablet_ponto__context1.js",
    "js/pages/tablet_ponto__context1_v26.js",
    "vendor/inter/inter.css",
    "vendor/inter/inter-latin.woff2",
    "vendor/bootstrap/bootstrap.min.css",
    "vendor/bootstrap-icons/bootstrap-icons.min.css",
    "vendor/bootstrap-icons/fonts/bootstrap-icons.woff",
    "vendor/bootstrap-icons/fonts/bootstrap-icons.woff2",
    "vendor/onnxruntime-web/ort.wasm.min.js",
    "vendor/onnxruntime-web/ort-wasm-simd-threaded.mjs",
    "vendor/onnxruntime-web/ort-wasm-simd-threaded.wasm",
)

MODEL_FILES = {
    "yunet.onnx": ROOT
    / "dados"
    / "modelos_face"
    / "face_detection_yunet_2023mar.onnx",
    "sface.onnx": ROOT
    / "dados"
    / "modelos_face"
    / "face_recognition_sface_2021dec.onnx",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy(source: Path, destination: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(f"Ativo obrigatorio nao encontrado: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def _render_index(version: str) -> None:
    def offline_url_for(endpoint: str, filename: str = "") -> str:
        return f"/static/{filename}" if endpoint == "static" else "/"

    def static_asset_version(_filename: str) -> str:
        return version

    environment = Environment(
        loader=ChoiceLoader(
            [
                DictLoader({"base.html": BASE_TEMPLATE}),
                FileSystemLoader(str(ROOT / "templates")),
            ]
        ),
        autoescape=True,
    )
    globals_map = cast(dict[str, Any], cast(Any, environment).globals)
    globals_map["url_for"] = offline_url_for
    globals_map["static_asset_version"] = static_asset_version
    rendered = environment.get_template("tablet_ponto.html").render(
        empresa=None,
        funcionario_demo=None,
        android_apk_ponto={"version": version},
        portal_ponto_mode=False,
        asset_version=version,
    )
    (ASSET_ROOT / "index.html").write_text(rendered, encoding="utf-8", newline="\n")


def main() -> None:
    manifest = json.loads(TWA_MANIFEST.read_text(encoding="utf-8"))
    version = str(manifest["appVersion"])
    if ASSET_ROOT.exists():
        shutil.rmtree(ASSET_ROOT)
    STATIC_ROOT.mkdir(parents=True)
    _render_index(version)

    for relative in STATIC_FILES:
        _copy(ROOT / "static" / relative, STATIC_ROOT / relative)
    for name, source in MODEL_FILES.items():
        _copy(source, STATIC_ROOT / "kiosk-models" / name)

    inventory: dict[str, dict[str, Any]] = {}
    for path in sorted(ASSET_ROOT.rglob("*")):
        if path.is_file():
            inventory[path.relative_to(ASSET_ROOT).as_posix()] = {
                "bytes": path.stat().st_size,
                "sha256": _sha256(path),
            }
    (ASSET_ROOT / "assets-manifest.json").write_text(
        json.dumps(
            {
                "app_version": version,
                "offline_shell": True,
                "files": inventory,
            },
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Kiosque offline {version}: {len(inventory)} ativos gerados.")


if __name__ == "__main__":
    main()
