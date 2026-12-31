"""Demonstrativos liberados, so da propria pessoa."""

from flask import Flask
from flask.typing import ResponseReturnValue

from nucleo.auth import get_session_funcionario_id
from servicos.folha import registro

from ..funcionarios_rotas import _build_funcionario_app_context
from .comum import baixar_holerite, pagina, rota


def init_portal(app: Flask) -> None:
    @app.route("/app/funcionario/holerites")
    @rota()
    def funcionario_app_holerites() -> ResponseReturnValue:
        fid = int(get_session_funcionario_id() or 0)
        contexto = _build_funcionario_app_context(fid)
        if not contexto:
            raise PermissionError("Funcionário não encontrado.")
        contexto.pop("active", None)
        return pagina(
            "folha/portal.html", app_active="rh", itens=registro.do_funcionario(fid, so_liberados=True), **contexto
        )

    @app.route("/app/funcionario/holerites/<int:calculo_id>.pdf")
    @rota()
    def funcionario_app_holerite_pdf(calculo_id: int) -> ResponseReturnValue:
        calculo = registro.abrir(calculo_id)
        if calculo["funcionario_id"] != get_session_funcionario_id() or calculo["status"] not in ("aprovado", "pago"):
            raise PermissionError("Demonstrativo não disponível.")
        return baixar_holerite(calculo)
