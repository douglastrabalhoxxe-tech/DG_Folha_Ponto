"""Notificações, contestações e avisos do portal."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from datetime import date
from typing import cast

from flask import Flask, jsonify, render_template, request, session
from flask.typing import ResponseReturnValue

from rotas.funcionarios.comum import (
    Record,
    _json_object,
    _optional_bool,
    _optional_int,
    _optional_str,
    _record,
    _session_str,
    _session_value,
    _to_int,
    access_denied,
    get_funcionarios,
    has_permission,
    is_admin,
    is_portal_employee,
    log_acao,
    logger,
    login_required,
    redirect_to_portal,
)
from rotas.funcionarios.contexto_portal import _json_safe


def registrar_portal_avisos(app: Flask) -> None:
    """Notificações, contestações e avisos do portal."""

    @app.route("/api/portal/push/vapid-public", methods=["GET"])
    @login_required
    def api_portal_push_vapid_public() -> ResponseReturnValue:
        from servicos.push_notification_service import get_vapid_public_key

        return jsonify({"ok": True, "publicKey": get_vapid_public_key()})

    @app.route("/api/portal/push/subscribe", methods=["POST"])
    @login_required
    def api_portal_push_subscribe() -> ResponseReturnValue:
        from servicos.push_notification_service import save_subscription

        payload = _json_object()
        endpoint = str(payload.get("endpoint") or "")
        keys = _record(payload.get("keys"))
        raw_funcionario_id = _session_value("funcionario_id")
        try:
            sub_id = save_subscription(
                username=_session_str("username"),
                funcionario_id=(
                    _to_int(raw_funcionario_id) if raw_funcionario_id else None
                ),
                endpoint=endpoint,
                p256dh=str(keys.get("p256dh") or ""),
                auth=str(keys.get("auth") or ""),
                user_agent=request.headers.get("User-Agent", ""),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"ok": True, "id": sub_id})

    @app.route("/api/portal/push/unsubscribe", methods=["POST"])
    @login_required
    def api_portal_push_unsubscribe() -> ResponseReturnValue:
        from servicos.push_notification_service import remove_subscription

        payload = _json_object()
        ok = remove_subscription(
            str(payload.get("endpoint") or ""),
            username=_session_str("username"),
        )
        return jsonify({"ok": ok})

    @app.route("/api/portal/push/diagnostico", methods=["POST"])
    @login_required
    def api_portal_push_diagnostico() -> ResponseReturnValue:
        """Registra no servidor o motivo real pelo qual a ativacao de push falhou
        no navegador do funcionario (permissao, SW, subscribe, servidor).

        Nunca recebe/persiste endpoint nem chaves da inscricao.
        """
        from nucleo.structured_logger import structured_logger

        payload = _json_object()
        fase = str(payload.get("fase") or "inicio")[:20]
        motivo = str(payload.get("motivo") or "")[:120]
        contexto = payload.get("contexto")
        if not isinstance(contexto, dict):
            contexto = {}
        seguro = {
            str(k)[:40]: str(v)[:160]
            for k, v in contexto.items()
            if str(k).lower() not in ("endpoint", "keys", "p256dh", "auth", "subscription")
        }
        seguro["motivo"] = motivo
        structured_logger.log_event(
            _session_str("username") or "",
            "CONFIG",
            "portal_push",
            f"diagnostico_{fase}",
            details=seguro,
            status="success" if (fase == "resultado" and motivo == "ok") else "warning",
            # Os detalhes ficam cifrados; o motivo da falha precisa ser legivel.
            error=motivo if fase == "resultado" and motivo != "ok" else None,
            ip_address=request.headers.get("X-Forwarded-For") or request.remote_addr,
        )
        return jsonify({"ok": True})

    @app.route("/api/portal/notificacoes", methods=["GET"])
    @login_required
    def api_portal_notificacoes() -> ResponseReturnValue:
        from servicos.push_notification_service import listar_notificacoes_portal

        fid = _session_value("funcionario_id")
        items = listar_notificacoes_portal(
            funcionario_id=_to_int(fid) if fid else None,
            username=_session_str("username"),
            apenas_nao_lidas=request.args.get("nao_lidas") in ("1", "true", "yes"),
        )
        return jsonify({"ok": True, "notificacoes": items})

    @app.route("/api/portal/notificacoes/<int:nid>/lida", methods=["POST"])
    @login_required
    def api_portal_notificacao_lida(nid: int) -> ResponseReturnValue:
        from servicos.push_notification_service import marcar_notificacao_lida

        fid = session.get("funcionario_id")
        ok = marcar_notificacao_lida(
            nid,
            funcionario_id=int(fid) if fid else None,
            username=session.get("username") or "",
        )
        return jsonify({"ok": ok})

    @app.route("/api/portal/espelho/contestar", methods=["POST"])
    @login_required
    def api_portal_espelho_contestar() -> ResponseReturnValue:
        from modelos.contestacao_model import criar_contestacao

        payload = _json_object()
        raw_fid = _session_value("funcionario_id")
        if not raw_fid:
            return (
                jsonify({"error": "Somente funcionarios podem contestar o espelho."}),
                403,
            )
        try:
            mes = _to_int(payload.get("mes"))
            ano = _to_int(payload.get("ano"))
            item = criar_contestacao(
                _to_int(raw_fid),
                mes,
                ano,
                str(payload.get("motivo") or ""),
                criado_por=_session_str("username"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"ok": True, "contestacao": item})

    @app.route("/api/portal/espelho/contestacoes", methods=["GET"])
    @login_required
    def api_portal_espelho_contestacoes() -> ResponseReturnValue:
        from modelos.contestacao_model import listar_contestacoes

        raw_fid = _session_value("funcionario_id")
        if not raw_fid:
            return access_denied()
        items = listar_contestacoes(
            funcionario_id=_to_int(raw_fid),
            mes=request.args.get("mes", type=int),
            ano=request.args.get("ano", type=int),
        )
        return jsonify({"ok": True, "contestacoes": items})

    @app.route("/api/portal/avisos", methods=["GET"])
    @login_required
    def api_portal_avisos() -> ResponseReturnValue:
        from modelos.avisos_rh_model import listar_avisos

        fid = session.get("funcionario_id")
        return jsonify(
            {
                "ok": True,
                "avisos": listar_avisos(
                    apenas_ativos=True,
                    limit=30,
                    funcionario_id=int(fid) if fid else None,
                    para_portal=True,
                ),
            }
        )

    def _can_manage_avisos_portal() -> bool:
        return (
            is_admin()
            or has_permission("config.manage")
            or has_permission("funcionarios.manage")
        )

    def _notificar_aviso_portal(item: Record) -> None:
        try:
            import servicos.push_notification_service as push_notification_service

            notify_funcionario = cast(
                Callable[..., Record],
                push_notification_service.notify_funcionario,
            )
            titulo = str(item.get("titulo") or "Aviso do RH")
            corpo = str(item.get("corpo") or "")
            url = "/app/funcionario/mes"
            meta: Record = {
                "aviso_id": _to_int(item.get("id")),
                "destinatario": item.get("destinatario") or "todos",
            }
            if item.get("destinatario") == "funcionario" and item.get("funcionario_id"):
                result = notify_funcionario(
                    _to_int(item["funcionario_id"]),
                    tipo="aviso_rh",
                    titulo=titulo,
                    corpo=corpo,
                    url=url,
                    meta=meta,
                )
                logger.info(
                    "Push aviso individual fid=%s notif=%s push_sent=%s subs=%s",
                    item.get("funcionario_id"),
                    result.get("notif_id"),
                    result.get("push_sent"),
                    result.get("subscriptions"),
                )
                return
            for func in get_funcionarios(apenas_ativos=True, force_all=True):
                with contextlib.suppress(Exception):
                    notify_funcionario(
                        _to_int(func["id"]),
                        tipo="aviso_rh",
                        titulo=titulo,
                        corpo=corpo,
                        url=url,
                        meta=meta,
                    )
        except Exception:
            logger.exception("Falha ao notificar aviso do portal")

    @app.route("/avisos-portal")
    @login_required
    def avisos_portal_page() -> ResponseReturnValue:
        if is_portal_employee():
            return redirect_to_portal()
        if not _can_manage_avisos_portal():
            return access_denied()
        return render_template("avisos_portal.html", active="avisos_portal")

    @app.route("/api/avisos-portal", methods=["GET", "POST"])
    @login_required
    def api_avisos_portal_admin() -> ResponseReturnValue:
        from modelos.avisos_rh_model import criar_aviso, listar_avisos

        if is_portal_employee():
            return access_denied()
        if not _can_manage_avisos_portal():
            return access_denied()
        if request.method == "GET":
            return jsonify(
                {"ok": True, "avisos": listar_avisos(apenas_ativos=False, limit=100)}
            )
        payload = _json_object()
        try:
            item = criar_aviso(
                str(payload.get("titulo") or ""),
                str(payload.get("corpo") or ""),
                criado_por=_session_str("username"),
                ativo=bool(payload.get("ativo", True)),
                data_inicio=str(payload.get("data_inicio") or ""),
                data_fim=str(payload.get("data_fim") or ""),
                funcionario_id=(
                    _to_int(payload.get("funcionario_id"))
                    if payload.get("funcionario_id")
                    else None
                ),
                destinatario=str(payload.get("destinatario") or "todos"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        log_acao(
            _session_str("username", "system"),
            "AVISO_PORTAL_CRIADO",
            "avisos_portal",
            registro_id=item.get("id"),
            detalhes={
                "titulo": item.get("titulo"),
                "destinatario": item.get("destinatario"),
                "funcionario_id": item.get("funcionario_id"),
            },
        )
        _notificar_aviso_portal(item)
        with contextlib.suppress(Exception):
            from servicos.system_events_service import emit_event

            emit_event(
                "aviso_rh",
                titulo=item.get("titulo") or "Aviso do RH",
                payload={
                    "aviso_id": item.get("id"),
                    "destinatario": item.get("destinatario"),
                    "funcionario_id": item.get("funcionario_id"),
                },
                usuario=session.get("username") or "",
                funcionario_id=item.get("funcionario_id"),
                origem="admin",
            )
        return jsonify({"ok": True, "aviso": item})

    @app.route("/api/avisos-portal/<int:aid>", methods=["PUT", "DELETE"])
    @login_required
    def api_avisos_portal_item(aid: int) -> ResponseReturnValue:
        from modelos.avisos_rh_model import atualizar_aviso, excluir_aviso

        if is_portal_employee():
            return access_denied()
        if not _can_manage_avisos_portal():
            return access_denied()
        if request.method == "DELETE":
            # excluir_aviso ja limpa a caixa (meta + titulo + orfaos)
            ok = excluir_aviso(aid)
            if ok:
                log_acao(
                    _session_str("username", "system"),
                    "AVISO_PORTAL_EXCLUIDO",
                    "avisos_portal",
                    registro_id=aid,
                )
            return jsonify({"ok": ok})
        payload = _json_object()
        try:
            item = atualizar_aviso(
                aid,
                titulo=_optional_str(payload, "titulo"),
                corpo=_optional_str(payload, "corpo"),
                ativo=_optional_bool(payload, "ativo"),
                data_inicio=_optional_str(payload, "data_inicio"),
                data_fim=_optional_str(payload, "data_fim"),
                funcionario_id=_optional_int(payload, "funcionario_id"),
                destinatario=_optional_str(payload, "destinatario"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        # Se desativou o aviso, remove da caixa de notificacoes do portal
        if "ativo" in payload and not payload.get("ativo"):
            try:
                from servicos.push_notification_service import (
                    excluir_notificacoes_aviso_por_titulo,
                    excluir_notificacoes_por_aviso,
                    purgar_notificacoes_aviso_orfaos,
                )

                excluir_notificacoes_por_aviso(aid)
                excluir_notificacoes_aviso_por_titulo(
                    item.get("titulo") or "",
                    funcionario_id=None,
                    corpo=item.get("corpo") or "",
                )
                purgar_notificacoes_aviso_orfaos()
            except Exception:
                logger.exception(
                    "Falha ao limpar notificacoes ao desativar aviso %s", aid
                )
        log_acao(
            _session_str("username", "system"),
            "AVISO_PORTAL_ATUALIZADO",
            "avisos_portal",
            registro_id=aid,
            detalhes={
                "titulo": item.get("titulo"),
                "ativo": item.get("ativo"),
                "destinatario": item.get("destinatario"),
            },
        )
        return jsonify({"ok": True, "aviso": item})

    @app.route("/api/v1/portal/ponto/avisos", methods=["GET", "POST"])
    @login_required
    def api_v1_portal_ponto_avisos() -> ResponseReturnValue:
        """Avisos do ponto do funcionario autenticado; POST confirma um dia.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}]
        responses:
          200: {description: Avisos pendentes ou confirmacao registrada}
          403: {description: Somente o funcionario}
        """
        from nucleo.api_response import api_v1_error, api_v1_ok
        from servicos.avisos_ponto_service import confirmar_aviso, listar_avisos

        fid = _to_int(_session_value("funcionario_id") or 0)
        if not fid:
            return api_v1_error("apenas_funcionario", "Somente o funcionário.", status=403)
        hoje = date.today()
        try:
            if request.method == "POST":
                confirmar_aviso(
                    fid,
                    str(_json_object().get("data") or ""),
                    _session_str("username", "portal"),
                )
                return api_v1_ok({}, message="Dia confirmado.")
            return api_v1_ok(
                {
                    "avisos": listar_avisos(
                        fid,
                        request.args.get("mes", default=hoje.month, type=int),
                        request.args.get("ano", default=hoje.year, type=int),
                    )
                }
            )
        except ValueError as exc:
            return api_v1_error("aviso_invalido", str(exc), status=400)

    @app.route("/api/v1/portal/ponto/aceites", methods=["GET"])
    @login_required
    def api_v1_portal_ponto_aceites() -> ResponseReturnValue:
        """Ajustes de ponto do funcionario autenticado.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}]
        responses:
          200: {description: Ajustes e respectivos aceites}
          403: {description: Somente o funcionario}
        """
        from nucleo.api_response import api_v1_error, api_v1_ok
        from servicos.ajuste_aceite_service import listar_aceites

        fid = _to_int(_session_value("funcionario_id") or 0)
        if not fid:
            return api_v1_error("apenas_funcionario", "Somente o funcionário.", status=403)
        return api_v1_ok({"aceites": listar_aceites(fid)})

    @app.route("/api/v1/portal/ponto/aceites/<int:aceite_id>", methods=["POST"])
    @login_required
    def api_v1_portal_ponto_aceite(aceite_id: int) -> ResponseReturnValue:
        """Aceita ou recusa um ajuste com reconhecimento facial e GPS.
        ---
        tags: [Portal v1]
        security: [{CookieSession: []}]
        responses:
          200: {description: Resposta registrada}
          400: {description: Rosto, GPS ou ajuste invalido}
          403: {description: Somente o funcionario}
        """
        from nucleo.api_response import api_v1_error, api_v1_ok
        from servicos.ajuste_aceite_service import responder_aceite

        fid = _to_int(_session_value("funcionario_id") or 0)
        if not fid:
            return api_v1_error("apenas_funcionario", "Somente o funcionário.", status=403)
        try:
            resultado = responder_aceite(
                fid,
                aceite_id,
                _json_object(),
                usuario=_session_str("username", "portal"),
                ip=request.remote_addr or "",
            )
        except ValueError as exc:
            return api_v1_error("aceite_invalido", str(exc), status=400)
        return api_v1_ok(resultado, message="Resposta registrada.")

    @app.route("/api/portal/contestacoes", methods=["GET"])
    @login_required
    def api_portal_contestacoes_historico() -> ResponseReturnValue:
        """Historico de contestacoes do funcionario logado."""
        from modelos.contestacao_model import get_contestacao, listar_contestacoes
        from nucleo.api_response import api_error, api_ok

        raw_fid = _session_value("funcionario_id")
        if not raw_fid:
            return api_error(
                "apenas_funcionario",
                "Somente o funcionário acessa o histórico.",
                status=403,
            )
        ano = request.args.get("ano", type=int)
        status = (request.args.get("status") or "").strip() or None
        cid = request.args.get("id", type=int)
        if cid:
            item = get_contestacao(cid)
            if not item or _to_int(item.get("funcionario_id")) != _to_int(raw_fid):
                return api_error(
                    "nao_encontrado", "Contestação não encontrada.", status=404
                )
            return api_ok({"contestacao": _json_safe(item)})
        items = listar_contestacoes(
            funcionario_id=_to_int(raw_fid),
            ano=ano,
            status=status,
            limit=min(request.args.get("limit", default=100, type=int) or 100, 200),
        )
        return api_ok({"contestacoes": _json_safe(items), "total": len(items)})

    # As referencias explicitas documentam os handlers registrados pelos
    # decorators Flask e permitem que a analise strict reconheca o uso.
    _route_handlers = (
        api_portal_push_vapid_public,
        api_portal_push_subscribe,
        api_portal_push_unsubscribe,
        api_portal_push_diagnostico,
        api_portal_notificacoes,
        api_portal_notificacao_lida,
        api_portal_espelho_contestar,
        api_portal_espelho_contestacoes,
        api_portal_avisos,
        avisos_portal_page,
        api_avisos_portal_admin,
        api_avisos_portal_item,
        api_v1_portal_ponto_avisos,
        api_v1_portal_ponto_aceites,
        api_v1_portal_ponto_aceite,
        api_portal_contestacoes_historico,
    )
