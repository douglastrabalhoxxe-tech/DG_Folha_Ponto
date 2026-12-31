"""Turnos de cada funcionário CLT."""

from __future__ import annotations

import logging
from datetime import date

from flask import Flask, request
from flask.typing import ResponseReturnValue

from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import access_denied, login_required
from rotas.funcionarios.comum import _can_manage_funcionarios, _json_object, _session_str
from servicos import turnos_funcionario_service as turnos
from servicos.jobs_service import jobs_service

logger = logging.getLogger(__name__)


def _atualizar_paineis() -> None:
    try:
        jobs_service.enqueue_analytics_refresh(
            created_by=_session_str("username", "system"), source="turnos_funcionario"
        )
    except Exception:
        logger.exception("Turnos salvos, mas refresh analitico nao enfileirado")


def registrar_turnos(app: Flask) -> None:
    @app.route("/api/v1/funcionarios/turnos/pendentes", methods=["GET"])
    @login_required
    def api_v1_turnos_pendentes() -> ResponseReturnValue:
        """CLT sem turnos cadastrados, com a sugestão pelas batidas."""
        if not _can_manage_funcionarios():
            return access_denied()
        itens = turnos.funcionarios_sem_turnos()
        return api_v1_ok(
            {"funcionarios": itens, "inicio_sugerido": turnos.inicio_sugerido(date.today())},
            meta={"count": len(itens)},
        )

    @app.route("/api/v1/funcionarios/<int:fid>/turnos", methods=["GET", "PUT"])
    @login_required
    def api_v1_funcionario_turnos(fid: int) -> ResponseReturnValue:
        """Consulta ou grava os turnos de um funcionário."""
        if not _can_manage_funcionarios():
            return access_denied()
        try:
            if request.method == "GET":
                return api_v1_ok(turnos.obter_turnos(fid))
            dados = _json_object()
            salvo = turnos.salvar_turnos(fid, dados.get("inicio"), dados.get("turnos"), _session_str("username", "system"))
            _atualizar_paineis()
            return api_v1_ok(salvo, message="Turnos salvos.")
        except LookupError as exc:
            return api_v1_error("funcionario_nao_encontrado", str(exc), status=404)
        except (ValueError, TypeError, AttributeError) as exc:
            mensagem = str(exc) if type(exc) is ValueError else "Turnos inválidos."
            return api_v1_error("turnos_invalidos", mensagem, status=400)
