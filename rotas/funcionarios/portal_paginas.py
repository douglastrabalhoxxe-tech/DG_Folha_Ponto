"""Páginas do aplicativo do funcionário."""

from __future__ import annotations

import contextlib
import io
from collections.abc import Callable
from datetime import date
from typing import cast

from flask import Flask, redirect, render_template, request, send_file, session, url_for
from flask.typing import ResponseReturnValue

from modelos.usuarios_model import PORTAL_PONTO_PERMISSION
from rotas.funcionarios.comum import (
    Record,
    _decorated_days,
    _portal_apk_preference_status,
    _record,
    _session_str,
    _session_value,
    _to_float,
    _to_int,
    access_denied,
    get_assinatura,
    get_session_funcionario_id,
    get_vales,
    has_current_permission,
    has_permission,
    is_admin,
    is_portal_employee,
    login_required,
    redirect_to_portal,
)
from rotas.funcionarios.contexto_portal import _build_funcionario_app_context
from rotas.funcionarios.dias import _resolve_funcionario_app_fid


def registrar_portal_paginas(
    app: Flask,
    _build_profile_readonly_context: Callable[[int], Record | None],
) -> None:
    """Páginas do aplicativo do funcionário."""

    @app.route("/portal-funcionario")
    @login_required
    def portal_funcionario() -> ResponseReturnValue:
        if is_admin():
            return redirect(url_for("funcionario_app_facial_admin"))
        fid = get_session_funcionario_id()
        if not fid:
            return redirect(url_for("login"))
        return redirect_to_portal(fid)

    @app.route("/app/funcionario/facial")
    @login_required
    def funcionario_app_facial_admin() -> ResponseReturnValue:
        if not is_admin() and not has_permission("tablet.manage"):
            return access_denied()
        return render_template(
            "funcionario_app_facial_admin.html",
            active="tablet_piloto",
        )

    @app.route("/app/funcionario/logout", methods=["POST"])
    def funcionario_app_logout() -> ResponseReturnValue:
        with contextlib.suppress(Exception):
            from modelos.sessoes_model import revoke_session

            revoke_session(session.get("sid") or "", reason="logout_portal")
        session.clear()
        return redirect(url_for("login"))

    @app.route("/app/funcionario/sw.js")
    def funcionario_app_service_worker() -> ResponseReturnValue:
        """
        Service Worker do portal com escopo raiz.

        Necessario no iOS: o SW em /static/ so controla /static/ e o Web Push
        da PWA (Adicionar a Tela de Inicio) fica instavel/inexistente. Servir
        em /app/funcionario/sw.js com Service-Worker-Allowed: / permite
        controlar o portal inteiro e receber push em segundo plano.
        """
        from flask import abort, current_app, send_from_directory

        static_folder = current_app.static_folder
        if static_folder is None:
            abort(404)
        response = send_from_directory(
            static_folder,
            "funcionario_app_sw.js",
            mimetype="application/javascript",
        )
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache, max-age=0, must-revalidate"
        return response

    @app.route("/app/funcionario", strict_slashes=False)
    @login_required
    def funcionario_app_home() -> ResponseReturnValue:
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("login"))
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return "Período inválido", 400
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return "Funcionário não encontrado", 404
        return render_template(
            "funcionario_app_home.html",
            active="portal_funcionario",
            app_active="home",
            **context,
        )

    @app.route("/app/funcionario/mes")
    @login_required
    def funcionario_app_mes() -> ResponseReturnValue:
        """Tela do MVP: status do mes, espelho/ciencia, contestacao e avisos."""
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("login"))
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return "Período inválido", 400
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return "Funcionário não encontrado", 404
        return render_template(
            "funcionario_app_mes.html",
            active="portal_funcionario",
            app_active="mes",
            **context,
        )

    @app.route("/app/funcionario/justificativas")
    @login_required
    def funcionario_app_justificativas() -> ResponseReturnValue:
        """Avisos do ponto, aceite de ajustes e pedidos do funcionario."""
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied or not fid:
            return denied or redirect(url_for("login"))
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return "Período inválido", 400
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return "Funcionário não encontrado", 404
        func = _record(context.get("func"))
        is_clt = str(func.get("tipo_pagamento") or "").lower() in (
            "mensal",
            "mensalista",
            "clt",
        ) and not str(func.get("cnpj_terceirizado") or "").strip()
        return render_template(
            "funcionario_app_justificativas.html",
            active="portal_funcionario",
            app_active="justificativas",
            is_clt=is_clt,
            **context,
        )

    @app.route("/app/funcionario/comprovantes")
    @login_required
    def funcionario_app_comprovantes() -> ResponseReturnValue:
        """Comprovantes de cada batida do funcionario autenticado."""
        from servicos.rep_service import listar_comprovantes

        fid, denied = _resolve_funcionario_app_fid(_to_int(_session_value("funcionario_id") or 0) or None)
        if denied or not fid:
            return denied or redirect(url_for("login"))
        hoje = date.today()
        context = _build_funcionario_app_context(fid, hoje.month, hoje.year)
        if not context:
            return "Funcionário não encontrado", 404
        return render_template(
            "funcionario_app_comprovantes.html",
            active="portal_funcionario",
            app_active="comprovantes",
            comprovantes=listar_comprovantes(fid),
            **context,
        )

    @app.route("/app/funcionario/comprovantes/<uuid_batida>.pdf")
    @login_required
    def funcionario_app_comprovante_pdf(uuid_batida: str) -> ResponseReturnValue:
        from servicos.rep_service import gerar_comprovante_pdf

        fid = _to_int(_session_value("funcionario_id") or 0)
        pdf = gerar_comprovante_pdf(fid, uuid_batida) if fid else None
        if pdf is None:
            return "Comprovante não encontrado", 404
        return send_file(
            io.BytesIO(pdf),
            mimetype="application/pdf",
            as_attachment=True,
            download_name="comprovante-ponto.pdf",
        )

    @app.route("/app/funcionario/preferencias")
    @login_required
    def funcionario_app_preferencias() -> ResponseReturnValue:
        """Tema, push e sessoes ativas no portal do funcionario."""
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("login"))
        hoje = date.today()
        context = _build_funcionario_app_context(fid, hoje.month, hoje.year)
        if not context:
            return "Funcionário não encontrado", 404
        import servicos.android_apk_service as android_apk_service

        android_apk_info = cast(
            Callable[[str], Record],
            android_apk_service.android_apk_info,
        )
        android_apk_portal = android_apk_info("portal")
        installed_version = _session_str("portal_apk_version")
        try:
            installed_version_code = _to_int(
                _session_value("portal_apk_version_code")
            )
        except (TypeError, ValueError):
            installed_version_code = 0
        portal_apk_status = _portal_apk_preference_status(
            android_apk_portal,
            installed_version,
            installed_version_code,
        )
        return render_template(
            "funcionario_app_preferencias.html",
            active="portal_funcionario",
            app_active="preferencias",
            android_apk_portal=android_apk_portal,
            portal_apk_status=portal_apk_status,
            **context,
        )

    @app.route("/app/funcionario/apk/android/download")
    @login_required
    def funcionario_app_apk_android_download() -> ResponseReturnValue:
        from flask import send_file

        import servicos.android_apk_service as android_apk_service

        android_apk_info = cast(
            Callable[[str], Record],
            android_apk_service.android_apk_info,
        )
        apk = android_apk_info("portal")
        if not apk["available"]:
            return "APK Android não encontrado", 404
        response = send_file(
            str(apk["path"]),
            as_attachment=True,
            download_name=str(apk["filename"]),
            mimetype="application/vnd.android.package-archive",
            conditional=True,
        )
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["X-APK-Version"] = str(apk["version"])
        response.headers["X-APK-Version-Code"] = str(apk["version_code"])
        response.headers["X-APK-SHA256"] = str(apk["sha256"])
        return response

    @app.route("/app/funcionario/contestacoes")
    @login_required
    def funcionario_app_contestacoes() -> ResponseReturnValue:
        """Historico completo de contestacoes do colaborador."""
        from modelos.contestacao_model import get_contestacao, listar_contestacoes

        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("login"))
        hoje = date.today()
        context = _build_funcionario_app_context(fid, hoje.month, hoje.year)
        if not context:
            return "Funcionário não encontrado", 404

        ano_filtro = request.args.get("ano", type=int)
        status_filtro = (request.args.get("status") or "").strip() or None
        detalhe_id = request.args.get("id", type=int)

        items = listar_contestacoes(
            funcionario_id=int(fid),
            ano=ano_filtro,
            status=status_filtro,
            limit=200,
        )
        detalhe = get_contestacao(detalhe_id) if detalhe_id else None
        if detalhe and int(detalhe.get("funcionario_id") or 0) != int(fid):
            detalhe = None

        anos_disp = sorted(
            {int(i.get("ano") or 0) for i in items if i.get("ano")},
            reverse=True,
        )
        if hoje.year not in anos_disp:
            anos_disp.insert(0, hoje.year)

        return render_template(
            "funcionario_app_contestacoes.html",
            active="portal_funcionario",
            app_active="mes",
            contestacoes_lista=items,
            contestacao_detalhe=detalhe,
            filtro_ano=ano_filtro,
            filtro_status=status_filtro or "",
            anos_disponiveis=anos_disp,
            **context,
        )

    @app.route("/app/funcionario/espelho")
    @login_required
    def funcionario_app_espelho() -> ResponseReturnValue:
        """Espelho dentro do portal/APK (mesma WebView = camera liberada)."""
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("login"))
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return "Período inválido", 400
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return "Funcionário não encontrado", 404

        import modelos.financeiro_model as financeiro_model
        import servicos.jornada_service as jornada_service

        get_ajustes = cast(
            Callable[[int, int, int], list[Record]],
            financeiro_model.get_ajustes,
        )
        get_fechamento = cast(
            Callable[[int, int, int], Record | None],
            financeiro_model.get_fechamento,
        )
        resumo_jornada_funcionario = cast(
            Callable[[int, int, int], Record],
            jornada_service.resumo_jornada_funcionario,
        )

        days = _decorated_days(context.get("dias"))
        vales = get_vales(fid, mes, ano)
        ajustes = get_ajustes(fid, mes, ano)
        fechamento = get_fechamento(fid, mes, ano)
        assinatura = get_assinatura(fid, mes, ano)
        jornada = resumo_jornada_funcionario(fid, mes, ano)
        totais_context = _record(context.get("totais"))
        espelho_resumo: Record = {
            "total_horas": totais_context.get("total") or "00:00",
            "extras": totais_context.get("extras") or "00:00",
            "valor_final": context.get("valor_final_mes_formatado") or "R$ 0,00",
            "total_vales": context.get("total_vales_formatado") or "R$ 0,00",
            "qtd_vales": len(vales),
            "qtd_ajustes": len(ajustes),
            "fechamento_status": (fechamento or {}).get("status") or "aberto",
            "jornada": jornada or {},
        }
        from servicos.termo_ciencia_service import get_termo_ciencia

        return render_template(
            "funcionario_app_espelho.html",
            active="portal_funcionario",
            app_active="mes",
            days=days,
            vales=vales,
            ajustes=ajustes,
            assinatura=assinatura,
            espelho_resumo=espelho_resumo,
            termo_ciencia=get_termo_ciencia(),
            auto_aceitar=request.args.get("aceitar") in ("1", "true", "yes"),
            **context,
        )

    @app.route("/app/funcionario/perfil")
    @login_required
    def funcionario_app_perfil() -> ResponseReturnValue:
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("login"))
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return "Período inválido", 400
        context = _build_funcionario_app_context(fid, mes, ano)
        profile_context = _build_profile_readonly_context(fid)
        if not context:
            return "Funcionário não encontrado", 404
        if not profile_context:
            return "Funcionário não encontrado", 404
        context.update(profile_context)
        import time as _time

        import servicos.portal_solicitacoes_service as portal_solicitacoes_service

        build_portal_hub = cast(
            Callable[[int], Record],
            portal_solicitacoes_service.build_portal_hub,
        )
        get_employee_contact_data = cast(
            Callable[[int], Record],
            portal_solicitacoes_service.get_employee_contact_data,
        )
        context["portal_hub"] = build_portal_hub(fid)
        context["privacy_unlocked"] = (
            _to_float(_session_value("portal_private_until")) > _time.time()
        )
        context["dados_cadastrais"] = (
            get_employee_contact_data(fid) if context["privacy_unlocked"] else None
        )
        return render_template(
            "funcionario_app_perfil.html",
            active="portal_funcionario",
            app_active="perfil",
            **context,
        )

    @app.route("/comprovante/<token>")
    def portal_comprovante_publico(token: str) -> ResponseReturnValue:
        """Comprovante mínimo: confirma existência sem revelar dados pessoais."""
        import servicos.portal_solicitacoes_service as portal_solicitacoes_service

        verify_receipt = cast(
            Callable[[str], Record | None],
            portal_solicitacoes_service.verify_receipt,
        )
        receipt = verify_receipt(token)
        return render_template(
            "portal_comprovante.html",
            comprovante=receipt,
            token=token if receipt else "",
        ), (200 if receipt else 404)

    @app.route("/app/funcionario/ponto")
    @app.route("/meu-ponto")
    @login_required
    def meu_ponto_mobile() -> ResponseReturnValue:
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("login"))

        hoje = date.today()
        mes = request.args.get("mes", hoje.month, type=int)
        ano = request.args.get("ano", hoje.year, type=int)
        if mes < 1 or mes > 12 or ano < 2000 or ano > 2100:
            return redirect(
                url_for("meu_ponto_mobile", fid=fid, mes=hoje.month, ano=hoje.year)
            )

        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return "Funcionário não encontrado", 404
        return render_template(
            "app_funcionario_ponto.html",
            active="portal_funcionario",
            app_active="ponto",
            **context,
        )

    @app.route("/app/funcionario/bater-ponto")
    @login_required
    def funcionario_app_bater_ponto() -> ResponseReturnValue:
        if not is_portal_employee() or not has_current_permission(PORTAL_PONTO_PERMISSION):
            return access_denied(
                "Bater ponto pelo portal não está habilitado para este usuário",
                detail="Solicite ao RH/Admin a permissão Bater ponto pelo portal.",
                error_code="portal_ponto_nao_habilitado",
            )
        return redirect(url_for("tablet_ponto", origem="portal"))

    # As referencias explicitas documentam os handlers registrados pelos
    # decorators Flask e permitem que a analise strict reconheca o uso.
    _route_handlers = (
        portal_funcionario,
        funcionario_app_facial_admin,
        funcionario_app_logout,
        funcionario_app_service_worker,
        funcionario_app_home,
        funcionario_app_mes,
        funcionario_app_justificativas,
        funcionario_app_comprovantes,
        funcionario_app_comprovante_pdf,
        funcionario_app_preferencias,
        funcionario_app_apk_android_download,
        funcionario_app_contestacoes,
        funcionario_app_espelho,
        funcionario_app_perfil,
        portal_comprovante_publico,
        meu_ponto_mobile,
        funcionario_app_bater_ponto,
    )
