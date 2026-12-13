#!/usr/bin/env python3
"""Bump semver do DG Folha Ponto e sincroniza VERSION/CHANGELOG/README/k8s.

Uso típico (workflow de PR em .github/workflows/version-bump.yml):

    python tools/bump_version.py --pr 169 --title "feat: ..."

Uso manual:

    python tools/bump_version.py --part patch
    python tools/bump_version.py --part minor --pr 170 --title "..."

Comportamento:
- Lê ``VERSION`` (x.y.z), calcula a próxima versão (patch por padrão) e grava
  de volta em ``VERSION``.
- Insere entrada no topo do ``CHANGELOG.md`` no formato
  ``## <versao> - <data> (PR #<n>)`` (sem PR: ``## <versao> - <data>``).
- Atualiza a linha "Versão: arquivo `VERSION` (...)" do ``README.md``.
- Atualiza ``k8s/deployment.yaml``: label ``app.kubernetes.io/version`` e as
  imagens ``folha-ponto:<tag>`` para ``folha-ponto:v<versao>``.
- Idempotente por PR: se o CHANGELOG já tem a entrada da próxima versão citando
  esse número de PR, não altera nada (exit 0, imprime "já atualizado").

Multiplataforma (Windows/Linux): só usa a stdlib e caminhos via pathlib.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
README_VERSION_RE = re.compile(r"(- Versão: arquivo `VERSION` \()[^)]*(\))")
K8S_LABEL_RE = re.compile(r'(app\.kubernetes\.io/version: )"[^"]*"')
K8S_IMAGE_RE = re.compile(r"(image: folha-ponto:)(?:v[\d.]+|latest)")


def read_version(root: Path) -> str:
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    if not SEMVER_RE.match(version):
        raise ValueError(f"VERSION inválido em {root / 'VERSION'}: {version!r}")
    return version


def bump(version: str, part: str) -> str:
    major, minor, patch = (int(g) for g in SEMVER_RE.match(version).groups())
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def _changelog_entry(new_version: str, pr: int | None, title: str) -> str:
    hoje = date.today().isoformat()
    ref = f" (PR #{pr})" if pr else ""
    linhas = [f"## {new_version} - {hoje}{ref}", ""]
    if title:
        linhas.append(f"- {title}")
        linhas.append("")
    return "\n".join(linhas) + "\n"


def changelog_has_pr(root: Path, pr: int) -> bool:
    """True se alguma entrada do CHANGELOG já cita essa PR (bump idempotente)."""
    changelog = root / "CHANGELOG.md"
    if not changelog.exists():
        return False
    texto = changelog.read_text(encoding="utf-8")
    return re.search(rf"^## .*\(PR #{pr}\)", texto, re.M) is not None


def apply_bump(root: Path, new_version: str, pr: int | None, title: str) -> list[str]:
    alterados: list[str] = []

    version_file = root / "VERSION"
    version_file.write_text(new_version + "\n", encoding="utf-8")
    alterados.append("VERSION")

    changelog = root / "CHANGELOG.md"
    texto = changelog.read_text(encoding="utf-8") if changelog.exists() else ""
    changelog.write_text(_changelog_entry(new_version, pr, title) + texto, encoding="utf-8")
    alterados.append("CHANGELOG.md")

    readme = root / "README.md"
    if readme.exists():
        novo = README_VERSION_RE.sub(rf"\g<1>{new_version}\g<2>", readme.read_text(encoding="utf-8"))
        if novo != readme.read_text(encoding="utf-8"):
            readme.write_text(novo, encoding="utf-8")
            alterados.append("README.md")

    deployment = root / "k8s" / "deployment.yaml"
    if deployment.exists():
        yaml = deployment.read_text(encoding="utf-8")
        novo = K8S_LABEL_RE.sub(rf'\g<1>"{new_version}"', yaml)
        novo = K8S_IMAGE_RE.sub(rf"\g<1>v{new_version}", novo)
        if novo != yaml:
            deployment.write_text(novo, encoding="utf-8")
            alterados.append("k8s/deployment.yaml")

    return alterados


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="raiz do repositório (default: pai de tools/)")
    parser.add_argument("--part", choices=["patch", "minor", "major"], default="patch")
    parser.add_argument("--pr", type=int, default=None, help="número da PR para o CHANGELOG")
    parser.add_argument("--title", default="", help="título da mudança para o CHANGELOG")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    if args.pr and changelog_has_pr(root, args.pr):
        print(f"já atualizado: PR #{args.pr} já consta no CHANGELOG ({read_version(root)})")
        return 0
    atual = read_version(root)
    nova = bump(atual, args.part)

    alterados = apply_bump(root, nova, args.pr, args.title.strip())
    print(f"versão: {atual} -> {nova}")
    print("alterados: " + ", ".join(alterados))
    return 0


if __name__ == "__main__":
    sys.exit(main())
