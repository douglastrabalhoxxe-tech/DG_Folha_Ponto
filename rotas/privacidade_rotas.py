"""Aviso de privacidade e copia dos dados do funcionario (LGPD)."""

import io
import json
import time

from flask import Flask, render_template, send_file, session
from flask.typing import ResponseReturnValue

from modelos.auditoria_model import log_acao
from modelos.empresa_model import get_empresa
from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import access_denied, get_session_funcionario_id, is_portal_employee, login_required
from servicos import privacidade_service


def init_privacidade_routes(app: Flask) -> None:
    @app.route("/privacidade")
    def aviso_privacidade() -> ResponseReturnValue:
        """Publica de proposito: quem usa o quiosque precisa ler antes da camera e do GPS."""
        fid = get_session_funcionario_id() if is_portal_employee() else None
        return render_template(
            "privacidade.html",
            empresa=get_empresa(),
            versao=privacidade_service.AVISO_VERSAO,
            data_aviso=privacidade_service.AVISO_DATA,
            no_portal=fid is not None,
            ciente_em=privacidade_service.ciencia_do_aviso(fid) if fid is not None else "",
        )

    @app.route("/api/v1/portal/privacidade/ciencia", methods=["POST"])
    @login_required
    def api_v1_portal_privacidade_ciencia() -> ResponseReturnValue:
        fid = get_session_funcionario_id()
        if not is_portal_employee() or fid is None:
            return access_denied()
        ciente_em = privacidade_service.registrar_ciencia(fid, usuario=str(session["username"]))
        return api_v1_ok({"ciente_em": ciente_em}, message="Ciência registrada.")

    @app.route("/api/v1/portal/meus-dados", methods=["GET"])
    @login_required
    def api_v1_portal_meus_dados() -> ResponseReturnValue:
        fid = get_session_funcionario_id()
        if not is_portal_employee() or fid is None:
            return access_denied()
        if float(session.get("portal_private_until") or 0) <= time.time():
            return api_v1_error(
                "privacidade_bloqueada", "Desbloqueie o modo privacidade com sua senha.", status=403
            )
        dados = privacidade_service.copia_dos_dados(fid)
        log_acao(str(session["username"]), "COPIA_MEUS_DADOS", "funcionarios", registro_id=fid)
        corpo = json.dumps(dados, ensure_ascii=False, indent=2).encode("utf-8")
        resposta = send_file(
            io.BytesIO(corpo), mimetype="application/json", as_attachment=True, download_name="meus-dados.json"
        )
        resposta.headers["Cache-Control"] = "private, no-store, max-age=0"
        return resposta
