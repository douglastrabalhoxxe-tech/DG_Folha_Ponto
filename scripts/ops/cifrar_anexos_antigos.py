"""Cifra os atestados gravados antes da cifra automatica. Pode ser repetido sem efeito."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import app  # noqa: E402,F401 - carrega o ambiente e o banco da instalacao
from nucleo import paths  # noqa: E402
from nucleo.path_utils import documentacao_root  # noqa: E402
from servicos.privacidade_service import cifrar_anexos_antigos  # noqa: E402

if __name__ == "__main__":
    print(f"Anexos cifrados agora: {cifrar_anexos_antigos(documentacao_root(paths.project_root()))}")
