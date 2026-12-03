"""G7 — versionamento de assets extraído sem mudar o context processor."""

import hashlib
import os

from nucleo.app_assets import static_asset_version


def test_helper_usa_cache_do_caller_e_hash_do_conteudo(tmp_path):
    asset = tmp_path / "sintetico.js"
    asset.write_bytes(b"window.sintetico = 'v1';\n")
    cache = {}

    first = static_asset_version("sintetico.js", str(tmp_path), cache)
    assert first == hashlib.sha256(asset.read_bytes()).hexdigest()[:12]
    assert static_asset_version("sintetico.js", str(tmp_path), cache) == first
    assert len(cache) == 1

    asset.write_bytes(b"window.sintetico = 'v2';\n")
    # Força carimato de mtime distinto para isolar a invalidação do cache do
    # granular tempo do FS (escrita rápida colide no mesmo carimato de mtime).
    os.utime(str(asset), ns=(2_000_000_000_000, 2_000_000_000_000))
    changed = static_asset_version("sintetico.js", str(tmp_path), cache)
    assert changed == hashlib.sha256(asset.read_bytes()).hexdigest()[:12]
    assert changed != first
    assert len(cache) == 2


def test_helper_recusa_ausente_e_traversal(tmp_path):
    cache = {}
    assert static_asset_version("ausente.js", str(tmp_path), cache) == ""
    assert static_asset_version("../fora.js", str(tmp_path), cache) == ""
    assert static_asset_version(".", str(tmp_path), cache) == ""
    assert cache == {}
