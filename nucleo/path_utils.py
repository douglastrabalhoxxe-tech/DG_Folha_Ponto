from __future__ import annotations

import os
from pathlib import Path


def documentacao_root(base_dir: Path) -> Path:
    configured = os.environ.get("FOLHA_PONTO_DOCUMENTACAO_DIR", "").strip()
    if configured:
        return Path(configured).resolve()
    return (base_dir / "documentação").resolve()
