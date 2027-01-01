"""Telas e APIs da folha de pagamento, em um arquivo por assunto."""

from flask import Flask

from .cadastro import init_cadastro
from .calculos import init_calculos
from .configuracao import init_configuracao
from .portal import init_portal


def init_folha_routes(app: Flask) -> None:
    init_configuracao(app)
    init_cadastro(app)
    init_calculos(app)
    init_portal(app)
