"""Permissao, erros e respostas iguais em todas as rotas da folha."""

import io
import logging
from collections.abc import Callable
from decimal import Decimal
from functools import wraps
from typing import Any

from flask import Response, make_response, render_template, request, send_file, session
from flask.typing import ResponseReturnValue

from modelos.auditoria_model import log_acao
from nucleo.api_response import api_v1_error
from nucleo.auth import access_denied, has_permission, is_portal_employee, login_required
from servicos.folha import comum, configuracao
from servicos.folha.documentos import holerite_pdf

logger = logging.getLogger(__name__)
View = Callable[..., ResponseReturnValue]
GERIR = "folha.manage"
CONFERIR = "folha.approve"


def rota(*permissoes: str, com_modulo_desligado: bool = False) -> Callable[[View], View]:
    """Exige login e uma das permissoes (nenhuma = portal) e o modulo ligado."""

    def decorar(handler: View) -> View:
        @wraps(handler)
        @login_required
        def dentro(*args: Any, **kwargs: Any) -> ResponseReturnValue:
            liberado = any(has_permission(p) for p in permissoes) if permissoes else is_portal_employee()
            if not liberado:
                return access_denied()
            if not com_modulo_desligado and not configuracao.ativa():
                return access_denied(
                    "A folha de pagamento está desligada", detail="Ligue em Folha de pagamento, Configuração.",
                    error_code="folha_desligada",
                )
            try:
                return handler(*args, **kwargs)
            except PermissionError as exc:
                if request.path.startswith("/api/"):
                    return api_v1_error("fora_do_acesso", str(exc), status=403)
                return access_denied(str(exc))
            except (ValueError, OverflowError) as exc:
                if request.path.startswith("/api/"):
                    return api_v1_error("dados_invalidos", str(exc), status=400)
                return pagina("folha/erro.html", mensagem=str(exc)), 400

        return dentro

    return decorar


def pagina(modelo: str, **dados: Any) -> Response:
    """Tela com valores de pessoas nunca fica guardada no navegador."""
    resposta = make_response(render_template(
        modelo, active="folha", brl=lambda valor: comum.brl(Decimal(str(valor))), comp_br=comum.comp_br, **dados
    ))
    resposta.headers["Cache-Control"] = "no-store"
    return resposta


def payload() -> dict[str, Any]:
    dados = request.get_json(silent=True)
    return dados if isinstance(dados, dict) else {}


def usuario() -> str:
    return str(session.get("username") or "system")


def arquivo(conteudo: bytes, nome: str, tipo: str) -> Response:
    resposta = send_file(io.BytesIO(conteudo), mimetype=tipo, as_attachment=True, download_name=nome)
    resposta.headers["Cache-Control"] = "no-store"
    return resposta


def baixar_holerite(calculo: dict[str, Any]) -> Response:
    log_acao(usuario(), "DOWNLOAD_HOLERITE", "folha_calculos", registro_id=calculo["id"])
    nome = f"holerite-{calculo['tipo']}-{calculo['competencia']}.pdf"
    return arquivo(holerite_pdf(calculo), nome, "application/pdf")
