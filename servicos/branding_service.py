from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

ICON_FILENAMES = (
    "icon-180.png",
    "icon-192.png",
    "icon-512.png",
    "icon-maskable-512.png",
)
FALLBACK_VERSION = "fallback-v1"

_LOCK = threading.Lock()
_ICON_SPECS: dict[str, tuple[int, float, tuple[int, int, int, int] | None]] = {
    "icon-180.png": (180, 0.10, None),
    "icon-192.png": (192, 0.10, None),
    "icon-512.png": (512, 0.10, None),
    "icon-maskable-512.png": (512, 0.20, (5, 5, 7, 255)),
}


def _source_path(app_root: str | Path, logo_path: object) -> Path | None:
    text = str(logo_path or "").strip()
    if text.startswith("/tenant-logo/"):
        branding_root_text = os.getenv("FOLHA_PONTO_BRANDING_DIR", "").strip()
        if not branding_root_text:
            return None
        branding_root = Path(branding_root_text).resolve()
        candidate = (branding_root / text[len("/tenant-logo/") :]).resolve()
        try:
            candidate.relative_to(branding_root)
        except ValueError:
            return None
        return candidate if candidate.is_file() else None
    if not text.startswith("/static/"):
        return None
    static_root = (Path(app_root) / "static").resolve()
    candidate = (static_root / text[len("/static/") :]).resolve()
    try:
        candidate.relative_to(static_root)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _version(source: Path | None) -> str:
    if source is None:
        return FALLBACK_VERSION
    try:
        stat = source.stat()
    except OSError:
        return FALLBACK_VERSION
    return f"{stat.st_mtime_ns:x}-{stat.st_size:x}"


def branding_version(logo_path: object, app_root: str | Path) -> str:
    return _version(_source_path(app_root, logo_path))


def _fallback_image(size: int):
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (0, 0, size - 1, size - 1),
        radius=max(1, int(size * 0.25)),
        fill=(24, 24, 27, 255),
    )

    def box(x0: float, y0: float, x1: float, y1: float) -> tuple[int, int, int, int]:
        return (
            int(x0 * size),
            int(y0 * size),
            int(x1 * size),
            int(y1 * size),
        )

    draw.rectangle(box(10 / 32, 8 / 32, 14 / 32, 24 / 32), fill=(255, 255, 255, 255))
    draw.rectangle(box(18 / 32, 14 / 32, 22 / 32, 24 / 32), fill=(255, 255, 255, 255))
    draw.ellipse(box(19.5 / 32, 7.5 / 32, 24.5 / 32, 12.5 / 32), fill=(168, 85, 247, 255))
    return image


def _logo_image(
    source: Path | None,
    size: int,
    padding: float,
    background: tuple[int, int, int, int] | None,
):
    from PIL import Image, ImageOps

    if source is None:
        return _fallback_image(size)

    try:
        with Image.open(source) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGBA")
    except Exception:
        return _fallback_image(size)

    bbox = image.getbbox()
    if bbox:
        image = image.crop(bbox)

    max_side = max(1, int(size * (1 - 2 * padding)))
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (size, size), background or (0, 0, 0, 0))
    x = (size - image.width) // 2
    y = (size - image.height) // 2
    canvas.alpha_composite(image, (x, y))
    return canvas


def _write_icon(image: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    image.save(temporary, "PNG", optimize=True)
    os.replace(temporary, path)


def _branding_output_dir(app_root: str | Path) -> Path:
    configured = os.getenv("FOLHA_PONTO_BRANDING_DIR", "").strip()
    if configured:
        return Path(configured)
    return Path(app_root) / "static" / "branding"


def ensure_branding_icons(app_root: str | Path, logo_path: object) -> dict[str, Path]:
    output_dir = _branding_output_dir(app_root)
    source = _source_path(app_root, logo_path)
    version = _version(source)
    metadata_path = output_dir / "manifest.json"
    expected = {name: output_dir / name for name in ICON_FILENAMES}

    with _LOCK:
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            metadata = {}

        missing = [name for name, path in expected.items() if not path.is_file()]
        # Desenho aprovado pelo dono ("approved" no manifest.json): a troca do
        # logo nunca o sobrescreve; só um arquivo que sumiu é gerado de novo.
        approved = metadata.get("approved") is True
        current = metadata.get("version") == version and metadata.get("source") == (
            str(source) if source else ""
        )
        if not missing and (approved or current):
            return expected

        for name in missing if approved else ICON_FILENAMES:
            size, padding, background = _ICON_SPECS[name]
            _write_icon(
                _logo_image(source, size, padding, background),
                output_dir / name,
            )
        if approved:
            return expected

        metadata = {
            "version": version,
            "source": str(source) if source else "",
            "files": list(ICON_FILENAMES),
        }
        temporary = metadata_path.with_name(f".{metadata_path.name}.tmp-{os.getpid()}")
        temporary.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, metadata_path)
        return expected
