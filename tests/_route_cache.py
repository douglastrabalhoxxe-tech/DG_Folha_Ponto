"""Reaproveita, dentro do processo de teste, a compilacao das regras de URL.

Cada ``create_app`` registra centenas de rotas e o werkzeug gera e compila o
construtor de URL de cada uma, sempre com o mesmo resultado. Isso respondia
pela maior parte do tempo da suite. A aplicacao nao e alterada: cada teste
continua criando o proprio app, com rotas, mapa e handlers proprios; so o
codigo gerado para uma regra identica deixa de ser recompilado.

O construtor e uma funcao pura, ligada a regra por ``__get__`` no werkzeug. A
chave contem tudo que entra na geracao; regras com ``defaults`` nao usam o
cache porque dependem do conversor.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from werkzeug.routing import Rule

_builders: dict[tuple[Any, ...], Callable[..., tuple[str, str]]] = {}
_original = Rule._compile_builder


def _compile_builder(self: Rule, append_unknown: bool = True) -> Callable[..., tuple[str, str]]:
    if self.defaults:
        return _original(self, append_unknown)
    chave = (self.rule, tuple(self._trace), append_unknown)
    builder = _builders.get(chave)
    if builder is None:
        builder = _builders[chave] = _original(self, append_unknown)
    return builder


def install() -> None:
    Rule._compile_builder = _compile_builder
