"""Home por perfil e Central de Trabalho."""

from typing import Any, cast

from flask import render_template, request, session

from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import (
    access_denied,
    is_admin,
    is_portal_employee,
    login_required,
    redirect_to_portal,
)
from servicos.central_trabalho_service import (
    decide_profile_request_scoped,
    get_profile_request_scoped,
    refresh_work_center,
    update_work_item,
    work_center_start_date,
    work_summary,
)

PROFILE_LABELS = {
    "rh": "RH",
    "gestor_setor": "Gestão de setor",
    "financeiro": "Financeiro",
    "suporte_tecnico": "Suporte técnico",
    "auditoria": "Auditoria",
    "administrador_geral": "Administração geral",
}


def init_trabalho_routes(app: Any):
    def can_use_work_center():
        return is_admin() or str(session.get("profile_key") or "") in PROFILE_LABELS

    @app.route("/trabalho")
    @login_required
    def trabalho_home():
        if is_portal_employee():
            return redirect_to_portal()
        if not can_use_work_center():
            return access_denied()
        profile_key = str(session.get("profile_key") or "")
        cutoff = work_center_start_date()
        return render_template(
            "trabalho.html",
            active="trabalho",
            profile_key=profile_key,
            profile_label=PROFILE_LABELS.get(profile_key, "Operação"),
            work_center_start_label=cutoff.strftime("%d/%m/%Y"),
        )

    @app.route("/api/v1/trabalho", methods=["GET"])
    @login_required
    def api_v1_work_center():
        if is_portal_employee():
            return api_v1_error(
                "portal_isolado", "Use o portal do funcionario.", status=403
            )
        if not can_use_work_center():
            return access_denied()
        status = str(request.args.get("status") or "ativas")
        items = refresh_work_center()
        if status != "todas":
            allowed = {"aberta", "em_andamento"} if status == "ativas" else {status}
            items = [item for item in items if item.get("status") in allowed]
        return api_v1_ok(
            {"itens": items, "resumo": work_summary(items)},
            meta={
                "count": len(items),
                "inicio_operacional": work_center_start_date().isoformat(),
            },
        )

    @app.route("/api/v1/trabalho/<int:item_id>", methods=["PATCH"])
    @login_required
    def api_v1_work_item(item_id: Any):
        if is_portal_employee():
            return api_v1_error(
                "portal_isolado", "Use o portal do funcionario.", status=403
            )
        if not can_use_work_center():
            return access_denied()
        try:
            item = update_work_item(
                item_id,
                request.get_json(silent=True) or {},
                actor=session.get("username", "system"),
            )
            return api_v1_ok(item, message="Item atualizado.")
        except PermissionError as exc:
            return api_v1_error("fora_do_escopo", str(exc), status=403)
        except ValueError as exc:
            return api_v1_error("item_invalido", str(exc), status=400)

    @app.route(
        "/api/v1/trabalho/solicitacoes-cadastrais/<int:request_id>",
        methods=["GET", "PATCH"],
    )
    @login_required
    def api_v1_work_profile_request(request_id: Any):
        if is_portal_employee() or not can_use_work_center():
            return access_denied()
        try:
            if request.method == "GET":
                return api_v1_ok(get_profile_request_scoped(request_id))
            payload = cast(dict[str, Any], request.get_json(silent=True) or {})
            decision = str(payload.get("status") or "").strip()
            item = decide_profile_request_scoped(
                request_id,
                decision,
                actor=session.get("username", "system"),
            )
            return api_v1_ok(item, message="Solicitação cadastral atualizada.")
        except PermissionError as exc:
            return api_v1_error("fora_do_escopo", str(exc), status=403)
        except ValueError as exc:
            return api_v1_error("solicitacao_invalida", str(exc), status=400)

    return app
# pyright: reportUnusedFunction=false
