"""Diz ao CI se o PR so troca imagens (e os arquivos do bump de versao).

Na duvida responde "false" e a suite inteira roda.
"""

import re
import subprocess
from pathlib import PurePosixPath

# SVG fica de fora: aceita script.
IMAGENS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}
BUMP = {"VERSION", "CHANGELOG.md", "README.md"}
K8S = "k8s/deployment.yaml"


def so_versao(diff: str) -> bool:
    """O diff so troca numeros de versao."""

    def lado(sinal: str) -> list[str]:
        linhas = [x[1:] for x in diff.splitlines() if x.startswith(sinal) and not x.startswith(sinal * 3)]
        return [re.sub(r"\d+\.\d+\.\d+", "X", x) for x in linhas]

    return lado("-") == lado("+")


def so_imagem(mudancas: list[tuple[str, str]], diff_k8s: str) -> bool:
    imagens = 0
    for status, caminho in mudancas:
        if status not in {"A", "M"}:
            return False
        if PurePosixPath(caminho).suffix.lower() in IMAGENS:
            imagens += 1
        elif caminho not in BUMP and not (caminho == K8S and so_versao(diff_k8s)):
            return False
    return imagens > 0


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout


if __name__ == "__main__":
    import sys

    # No PR o checkout e o merge com a base: HEAD^1 e a base.
    faixa = sys.argv[1:] or ["HEAD^1", "HEAD"]
    campos = _git("diff", "--no-renames", "--name-status", "-z", *faixa).split("\0")[:-1]
    mudancas = list(zip(campos[::2], campos[1::2], strict=True))
    print("true" if so_imagem(mudancas, _git("diff", "-U0", *faixa, "--", K8S)) else "false")
