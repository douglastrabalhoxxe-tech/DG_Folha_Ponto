"""Contratos v1 exclusivos do Portal do Funcionario."""

from __future__ import annotations

import time
from typing import Any, cast

from flask import request, send_file, session

from nucleo.api_contract import publish_handler_result
from nucleo.application_handlers import application_handler
from nucleo.auth import login_required
from nucleo.field_crypto import decrypt_text
from nucleo.path_utils import documentacao_root


def init_api_v1_portal_routes(app: Any):
    def call(endpoint: Any, resource: Any, *args: Any, transform: Any=None):
        return publish_handler_result(
            application_handler(app, endpoint),
            resource,
            *args,
            transform=transform,
        )

    def versionar_links_espelho(data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data_map = cast(dict[str, Any], data)
        links = data_map.get("links")
        periodo = cast(dict[str, Any], data_map.get("periodo") or {})
        funcionario = cast(dict[str, Any], data_map.get("funcionario") or {})
        if isinstance(links, dict):
            links = cast(dict[str, Any], links)
            fid = funcionario.get("id")
            mes = periodo.get("mes")
            ano = periodo.get("ano")
            if fid and mes and ano:
                base = f"/api/v1/relatorios/{fid}/{mes}/{ano}/assinatura"
                links["challenge"] = f"{base}/challenge"
                links["assinar"] = base
        return data_map

    @app.route("/api/v1/portal/home", methods=["GET"])
    @login_required
    def api_v1_portal_home():
        """Retorna os dados da home do funcionario autenticado.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer}
          - {name: ano, in: query, type: integer}
        responses:
          200: {description: Home individual}
          400: {description: Periodo invalido}
          403: {description: Sessao sem funcionario}
        """
        return call("api_portal_home", "portal.home")

    @app.route("/api/v1/portal/mes", methods=["GET"])
    @login_required
    def api_v1_portal_mes():
        """Retorna o resumo mensal do funcionario autenticado.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer}
          - {name: ano, in: query, type: integer}
        responses:
          200: {description: Resumo mensal individual}
          400: {description: Periodo invalido}
        """
        return call("api_portal_mes", "portal.mes")

    @app.route("/api/v1/portal/espelho", methods=["GET"])
    @login_required
    def api_v1_portal_espelho():
        """Retorna o espelho completo do funcionario autenticado.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer}
          - {name: ano, in: query, type: integer}
        responses:
          200: {description: Espelho individual}
          400: {description: Periodo invalido}
        """
        return call(
            "api_portal_espelho",
            "portal.espelho",
            transform=versionar_links_espelho,
        )

    @app.route("/api/v1/portal/justificativas", methods=["GET"])
    @login_required
    def api_v1_portal_justificativas_get():
        """Lista justificativas CLT do funcionario autenticado.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer}
          - {name: ano, in: query, type: integer}
        responses:
          200: {description: Justificativas individuais}
          403: {description: Fluxo indisponivel para o contrato}
        """
        return call("api_portal_justificativas", "portal.justificativas")

    @app.route("/api/v1/portal/justificativas", methods=["POST"])
    @login_required
    def api_v1_portal_justificativas_post():
        """Envia justificativa CLT com anexo opcional.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        consumes: [application/json, multipart/form-data]
        responses:
          200: {description: Justificativa enviada}
          400: {description: Dados ou anexo invalidos}
          403: {description: Fluxo indisponivel para o contrato}
        """
        return call("api_portal_justificativas", "portal.justificativa")

    @app.route("/api/v1/portal/vales/ciencia", methods=["GET"])
    @login_required
    def api_v1_portal_vales_ciencia_get():
        """Consulta a ciencia individual dos vales do periodo.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Estado individual da ciencia dos vales}
          403: {description: Acesso restrito ao proprio funcionario}
        """
        return call("api_portal_vales_ciencia", "portal.vales_ciencia")

    @app.route("/api/v1/portal/vales/ciencia", methods=["POST"])
    @login_required
    def api_v1_portal_vales_ciencia_post():
        """Registra a ciencia de um vale especifico.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object, required: [vale_id, aceito]}}
        responses:
          200: {description: Ciencia individual registrada}
          400: {description: Vale invalido ou termo nao confirmado}
          403: {description: Acesso restrito ao proprio funcionario}
        """
        return call("api_portal_vales_ciencia", "portal.vales_ciencia")

    @app.route("/api/v1/portal/banco-horas", methods=["GET"])
    @login_required
    def api_v1_portal_banco_horas():
        """Retorna saldo e extrato individual do banco de horas.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer}
          - {name: ano, in: query, type: integer}
        responses:
          200: {description: Banco de horas individual}
        """
        return call("api_portal_banco_horas", "portal.banco_horas")

    @app.route("/api/v1/portal/perfil", methods=["GET"])
    @login_required
    def api_v1_portal_perfil():
        """Retorna o perfil somente leitura do funcionario autenticado.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Perfil individual}
          404: {description: Funcionario nao encontrado}
        """
        return call("api_portal_perfil", "portal.perfil")

    @app.route("/api/v1/portal/onboarding", methods=["GET"])
    @login_required
    def api_v1_portal_onboarding_get():
        """Consulta o estado do guia inicial.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Estado do onboarding}
        """
        return call("api_portal_onboarding", "portal.onboarding")

    @app.route("/api/v1/portal/onboarding", methods=["PATCH"])
    @login_required
    def api_v1_portal_onboarding_patch():
        """Registra conclusao ou dispensa do guia inicial.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Estado atualizado}
          400: {description: Acao invalida}
        """
        return call("api_portal_onboarding", "portal.onboarding")

    @app.route("/api/v1/portal/push/chave-publica", methods=["GET"])
    @login_required
    def api_v1_portal_push_vapid_public():
        """Retorna a chave publica Web Push.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Chave publica VAPID}
        """
        return call("api_portal_push_vapid_public", "portal.push_chave")

    @app.route("/api/v1/portal/push/inscricoes", methods=["POST"])
    @login_required
    def api_v1_portal_push_subscribe():
        """Registra uma inscricao Web Push do funcionario.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Inscricao registrada}
          400: {description: Inscricao invalida}
        """
        return call("api_portal_push_subscribe", "portal.push_inscricao")

    @app.route("/api/v1/portal/push/inscricoes", methods=["DELETE"])
    @login_required
    def api_v1_portal_push_unsubscribe():
        """Remove uma inscricao Web Push do funcionario.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Inscricao removida}
        """
        return call("api_portal_push_unsubscribe", "portal.push_inscricao")

    @app.route("/api/v1/portal/push/diagnostico", methods=["POST"])
    @login_required
    def api_v1_portal_push_diagnostico():
        """Registra o motivo real da falha de ativacao de push no navegador.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Diagnostico registrado}
        """
        return call("api_portal_push_diagnostico", "portal.push_diagnostico")

    @app.route("/api/v1/portal/notificacoes", methods=["GET"])
    @login_required
    def api_v1_portal_notificacoes():
        """Lista notificacoes individuais do portal.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: nao_lidas, in: query, type: boolean}
        responses:
          200: {description: Notificacoes individuais}
        """
        return call("api_portal_notificacoes", "portal.notificacoes")

    @app.route("/api/v1/portal/notificacoes/<int:nid>", methods=["PATCH"])
    @login_required
    def api_v1_portal_notificacao_lida(nid: Any):
        """Marca uma notificacao individual como lida.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Notificacao atualizada}
        """
        return call("api_portal_notificacao_lida", "portal.notificacao", nid)

    @app.route("/api/v1/portal/contestacoes", methods=["POST"])
    @login_required
    def api_v1_portal_espelho_contestar():
        """Cria uma contestacao do espelho pelo funcionario.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Contestacao criada}
          400: {description: Motivo ou periodo invalido}
          403: {description: Sessao sem funcionario}
        """
        return call("api_portal_espelho_contestar", "portal.contestacao")

    @app.route("/api/v1/portal/contestacoes/periodo", methods=["GET"])
    @login_required
    def api_v1_portal_espelho_contestacoes():
        """Lista contestacoes individuais de um periodo.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer}
          - {name: ano, in: query, type: integer}
        responses:
          200: {description: Contestacoes do periodo}
        """
        return call("api_portal_espelho_contestacoes", "portal.contestacoes_periodo")

    @app.route("/api/v1/portal/contestacoes", methods=["GET"])
    @login_required
    def api_v1_portal_contestacoes_historico():
        """Consulta o historico individual de contestacoes.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: id, in: query, type: integer}
          - {name: ano, in: query, type: integer}
          - {name: status, in: query, type: string}
          - {name: limit, in: query, type: integer}
        responses:
          200: {description: Historico individual}
          404: {description: Contestacao fora do escopo ou inexistente}
        """
        return call("api_portal_contestacoes_historico", "portal.contestacoes")

    @app.route("/api/v1/portal/avisos", methods=["GET"])
    @login_required
    def api_v1_portal_avisos():
        """Lista avisos ativos destinados ao funcionario.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Avisos individuais}
        """
        return call("api_portal_avisos", "portal.avisos")

    @app.route("/api/v1/portal/central", methods=["GET"])
    @login_required
    def api_v1_portal_central():
        from nucleo.api_response import api_v1_error, api_v1_ok
        from servicos.portal_solicitacoes_service import build_portal_hub

        fid = session.get("funcionario_id")
        if not fid:
            return api_v1_error(
                "apenas_funcionario", "Somente o funcionário.", status=403
            )
        return api_v1_ok(build_portal_hub(int(fid)))

    @app.route("/api/v1/portal/solicitacoes-cadastrais", methods=["GET", "POST"])
    @login_required
    def api_v1_portal_profile_requests():
        from nucleo.api_response import api_v1_error, api_v1_ok
        from servicos.portal_solicitacoes_service import (
            create_profile_request,
            list_profile_requests,
        )

        fid = session.get("funcionario_id")
        if not fid:
            return api_v1_error(
                "apenas_funcionario", "Somente o funcionário.", status=403
            )
        if request.method == "GET":
            return api_v1_ok({"solicitacoes": list_profile_requests(int(fid))})
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return api_v1_error(
                "solicitacao_invalida", "Informe um objeto JSON válido.", status=400
            )
        try:
            item = create_profile_request(
                int(fid),
                payload,
                actor=session.get("username") or "portal",
            )
            return api_v1_ok(item, message="Solicitação enviada ao RH.", status=201)
        except ValueError as exc:
            return api_v1_error("solicitacao_invalida", str(exc), status=400)

    @app.route("/api/v1/portal/privacidade", methods=["GET", "POST", "DELETE"])
    @login_required
    def api_v1_portal_privacy():
        from modelos.usuarios_model import verificar_login
        from nucleo.api_response import api_v1_error, api_v1_ok

        if not session.get("funcionario_id"):
            return api_v1_error(
                "apenas_funcionario", "Somente o funcionário.", status=403
            )
        now = time.time()
        if request.method == "GET":
            remaining = max(
                0, int(float(session.get("portal_private_until") or 0) - now)
            )
            return api_v1_ok(
                {"desbloqueado": remaining > 0, "segundos_restantes": remaining}
            )
        if request.method == "DELETE":
            session.pop("portal_private_until", None)
            session.modified = True
            return api_v1_ok(
                {"desbloqueado": False}, message="Dados protegidos novamente."
            )
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        password = str(payload.get("senha") or "")
        if not password:
            return api_v1_error("senha_obrigatoria", "Informe sua senha.", status=400)
        try:
            user = verificar_login(
                str(session.get("username") or ""),
                password,
                origin=request.remote_addr or "",
            )
        except Exception:
            user = None
        if not user:
            return api_v1_error("credencial_invalida", "Senha inválida.", status=403)
        session["portal_private_until"] = now + 300
        session.modified = True
        return api_v1_ok(
            {"desbloqueado": True, "segundos_restantes": 300},
            message="Dados liberados por 5 minutos.",
        )

    @app.route(
        "/api/v1/portal/documentos/justificativas/<int:justificativa_id>",
        methods=["GET"],
    )
    @login_required
    def api_v1_portal_justification_document(justificativa_id: Any):
        from pathlib import Path

        from flask import abort

        from nucleo.database import get_conn

        fid = session.get("funcionario_id")
        if not fid:
            abort(403)
        with get_conn() as conn:
            row = conn.execute(
                """
                SELECT anexo_path FROM justificativas_ponto
                WHERE id=? AND funcionario_id=?
                """,
                (int(justificativa_id), int(fid)),
            ).fetchone()
        if not row or not str(row["anexo_path"] or "").strip():
            abort(404)
        base_dir = Path(__file__).resolve().parents[1]
        documentation_root = documentacao_root(base_dir)
        candidate = (base_dir / str(row["anexo_path"])).resolve()
        try:
            candidate.relative_to(documentation_root)
        except ValueError:
            abort(404)
        if not candidate.is_file():
            abort(404)
        # R-01: a autorizacao e conferida sobre o arquivo real vinculado ao
        # funcionario da justificativa, e nao apenas sobre o registro.
        from nucleo.documentos_vinculo import anexo_pertenece_ao_funcionario

        with get_conn() as conn:
            linha_func = conn.execute(
                "SELECT nome FROM funcionarios WHERE id=?", (int(fid),)
            ).fetchone()
            try:
                nome_funcionario = decrypt_text(linha_func["nome"]) if linha_func else ""
            except Exception:
                nome_funcionario = ""
            autorizado = anexo_pertenece_ao_funcionario(
                conn,
                int(justificativa_id),
                int(fid),
                str(row["anexo_path"]),
                documentation_root,
                nome_funcionario,
            )
        if not autorizado:
            abort(404)
        from io import BytesIO

        from nucleo.anexos_seguranca import ler_anexo

        return send_file(
            BytesIO(ler_anexo(candidate)), as_attachment=True, download_name=candidate.name
        )

    return app
# pyright: reportUnusedFunction=false
