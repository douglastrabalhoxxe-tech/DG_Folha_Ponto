"""Fluxo permitido: rotas -> servicos -> modelos -> nucleo. Nunca para cima."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROIBIDO = {
    "nucleo":   {"modelos", "servicos", "rotas"},
    "modelos":  {"servicos", "rotas"},
    "servicos": {"rotas"},
}
# dívida conhecida (arquivo, pacote). Só pode ENCOLHER; remova a linha ao corrigir.
DIVIDA_CONHECIDA = set([
])


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):                       # inclui imports dentro de funções
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name.split(".")[0], node.lineno
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0], node.lineno


def test_camadas():
    violacoes = set()
    for camada, proibidos in PROIBIDO.items():
        for py in (ROOT / camada).rglob("*.py"):
            for pkg, line in _imports(py):
                if pkg in proibidos:
                    violacoes.add((py.relative_to(ROOT).as_posix(), pkg))
    novas = violacoes - DIVIDA_CONHECIDA
    resolvidas = DIVIDA_CONHECIDA - violacoes
    assert not novas, f"inversão de camada nova: {sorted(novas)}"
    assert not resolvidas, f"dívida resolvida — remova de DIVIDA_CONHECIDA: {sorted(resolvidas)}"