"""Versionamento de assets por conteúdo, com cache fornecido pelo chamador."""

from __future__ import annotations

import hashlib
import os


def static_asset_version(
    filename: object,
    static_root: str,
    version_cache: dict[tuple[str, int, int, int], str],
) -> str:
    """Retorna 12 hex de SHA-256; vazio para ausência, diretório ou traversal.

    `version_cache` pertence ao `create_app` que criou o context processor,
    preservando o isolamento entre instâncias Flask e evitando leituras repetidas
    do mesmo arquivo inalterado.
    """

    candidate = os.path.abspath(os.path.join(static_root, str(filename or "")))
    try:
        if os.path.commonpath((static_root, candidate)) != static_root:
            return ""
        stat = os.stat(candidate)
        if not os.path.isfile(candidate):
            return ""
        key = (
            candidate,
            stat.st_mtime_ns,
            stat.st_ctime_ns,
            stat.st_size,
        )
        if key not in version_cache:
            digest = hashlib.sha256()
            with open(candidate, "rb") as source:
                for chunk in iter(lambda: source.read(128 * 1024), b""):
                    digest.update(chunk)
            version_cache[key] = digest.hexdigest()[:12]
        return version_cache[key]
    except (OSError, ValueError):
        return ""
