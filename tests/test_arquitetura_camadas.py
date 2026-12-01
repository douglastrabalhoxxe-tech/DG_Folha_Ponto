"""Fluxo permitido: rotas -> servicos -> modelos -> nucleo. Nunca para cima.

A versão anterior deste teste apontava ``ROOT`` para ``tests/`` e varria
diretórios inexistentes: passava sempre, sem inspecionar o projeto. Agora a
raiz é a do repositório, cada dívida conhecida precisa existir de fato e o
detector tem testes próprios (topo de módulo e import adiado).
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PROIBIDO = {
    "nucleo": {"modelos", "servicos", "rotas"},
    "modelos": {"servicos", "rotas"},
    "servicos": {"rotas"},
}

# Dívida conhecida (arquivo, pacote). Só pode ENCOLHER: ao corrigir, remova a
# linha. Todas são imports adiados dentro de funções para evitar ciclo de
# importação, exceto ``nucleo/auth.py:19`` (constantes de permissão no topo).
DIVIDA_CONHECIDA = {
    ("nucleo/auth.py", "modelos"),
    ("nucleo/database.py", "servicos"),
    ("nucleo/migrations.py", "modelos"),
    ("nucleo/migrations.py", "servicos"),
    ("modelos/assinatura_model.py", "servicos"),
    ("modelos/avisos_rh_model.py", "servicos"),
    ("modelos/contestacao_model.py", "servicos"),
    ("modelos/funcionarios_model.py", "servicos"),
    ("modelos/ponto_model.py", "servicos"),
    ("modelos/vales_model.py", "servicos"),
}


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):  # inclui imports dentro de funções
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0], node.lineno
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0], node.lineno


def _violacoes(root: Path) -> set[tuple[str, str]]:
    violacoes: set[tuple[str, str]] = set()
    for camada, proibidos in PROIBIDO.items():
        for py in (root / camada).rglob("*.py"):
            for pkg, _line in _imports(py):
                if pkg in proibidos:
                    violacoes.add((py.relative_to(root).as_posix(), pkg))
    return violacoes


def _criar_arvore(root: Path, arquivos: dict[str, str]) -> Path:
    for relativo, conteudo in arquivos.items():
        destino = root / relativo
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(conteudo, encoding="utf-8")
    return root


def test_raiz_varrida_e_a_do_projeto():
    for camada in PROIBIDO:
        assert (ROOT / camada).is_dir(), f"camada ausente na raiz: {camada}"


def test_divida_conhecida_aponta_para_arquivos_existentes():
    ausentes = sorted(
        {arquivo for arquivo, _pkg in DIVIDA_CONHECIDA if not (ROOT / arquivo).is_file()}
    )
    assert not ausentes, f"dívida aponta para arquivo inexistente: {ausentes}"


def test_camadas():
    violacoes = _violacoes(ROOT)
    novas = violacoes - DIVIDA_CONHECIDA
    resolvidas = DIVIDA_CONHECIDA - violacoes
    assert not novas, f"inversão de camada nova: {sorted(novas)}"
    assert not resolvidas, (
        f"dívida resolvida — remova de DIVIDA_CONHECIDA: {sorted(resolvidas)}"
    )


def test_detector_marca_import_no_topo_e_dentro_de_funcao(tmp_path):
    _criar_arvore(
        tmp_path,
        {
            "modelos/m.py": (
                "from servicos import ponto_service\n\n\n"
                "def f():\n    from servicos.x import y\n"
            ),
            "nucleo/n.py": "import rotas\n",
            "servicos/s.py": "from rotas import z\n",
        },
    )

    assert _violacoes(tmp_path) == {
        ("modelos/m.py", "servicos"),
        ("nucleo/n.py", "rotas"),
        ("servicos/s.py", "rotas"),
    }


def test_detector_nao_marca_fluxo_permitido_nem_import_relativo(tmp_path):
    _criar_arvore(
        tmp_path,
        {
            "modelos/m.py": (
                "from nucleo.database import get_conn\nfrom . import outro\n"
            ),
            "servicos/s.py": "from modelos.m import f\nfrom nucleo.x import g\n",
            "nucleo/n.py": "import sqlite3\n",
        },
    )

    assert _violacoes(tmp_path) == set()
