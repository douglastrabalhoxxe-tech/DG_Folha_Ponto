"""Monta os arquivos grandes das telas a partir das partes guardadas em ``telas/``.

O navegador, o aplicativo Android e o modo offline continuam recebendo um
arquivo só, igual ao de sempre. Para mudar algo, edite a parte e rode::

    python scripts/montar_telas.py

Com ``--conferir`` nada é gravado: o script só avisa se falta montar.
"""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
TELAS = {
    "telas/style": "static/style.css",
    "telas/tablet_ponto": "static/js/pages/tablet_ponto__context1_v26.js",
}


def juntar(pasta: Path) -> bytes:
    """Junta as partes na ordem dos números que começam os nomes."""
    return b"".join(parte.read_bytes() for parte in sorted(pasta.iterdir()))


def main(argumentos: list[str], raiz: Path = RAIZ) -> int:
    conferir = "--conferir" in argumentos
    diferentes = [
        (origem, destino)
        for origem, destino in TELAS.items()
        if juntar(raiz / origem) != (raiz / destino).read_bytes()
    ]
    for origem, destino in diferentes:
        if conferir:
            print(f"{destino} está diferente das partes em {origem}")
        else:
            (raiz / destino).write_bytes(juntar(raiz / origem))
            print(f"{destino} montado")
    return 1 if conferir and diferentes else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
