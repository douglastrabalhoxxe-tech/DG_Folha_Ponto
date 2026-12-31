"""Troca de nomes, nos testes, em arquivos de entrada divididos em partes.

``rotas.funcionarios_rotas`` e outros são só a entrada: o código fica em um
pacote com um arquivo por assunto, e cada parte importa os nomes que usa.
Trocar o nome apenas na entrada não teria efeito; aqui a troca vale em todas
as partes que o usam.
"""

import importlib
import pkgutil

PACOTES = {
    "rotas.analytics_rotas": "rotas.analytics",
    "rotas.funcionarios_rotas": "rotas.funcionarios",
}


def trocar_nas_partes(monkeypatch, entrada, nome, valor):
    """Equivale a ``monkeypatch.setattr(entrada, nome, valor)`` em todas as partes."""
    entrada = entrada if isinstance(entrada, str) else entrada.__name__
    pacote = importlib.import_module(PACOTES[entrada])
    modulos = [importlib.import_module(entrada)]
    modulos += [
        importlib.import_module(f"{pacote.__name__}.{parte.name}")
        for parte in pkgutil.iter_modules(pacote.__path__)
    ]
    alvos = [modulo for modulo in modulos if hasattr(modulo, nome)]
    assert alvos, f"{nome} não existe em {entrada} nem nas suas partes"
    for modulo in alvos:
        monkeypatch.setattr(modulo, nome, valor)
