"""Cadastro, foto, banco de horas e linha do tempo dos funcionários."""

from __future__ import annotations

import traceback
from collections.abc import Callable, Mapping
from datetime import date
from typing import cast

from flask import Flask, Response, jsonify, render_template, request, session
from flask.typing import ResponseReturnValue

from modelos.funcionarios_model import add_funcionario
from nucleo.security_integrity import PasswordPolicyError
from rotas.funcionarios.comum import (
    JobsServiceProtocol,
    Record,
    TimelineServiceProtocol,
    _can_manage_funcionarios,
    _json_object,
    _optional_bool,
    _optional_int,
    _record,
    _session_str,
    _session_value,
    _to_float,
    _to_int,
    access_denied,
    add_usuario,
    can_change_privileged_role,
    delete_funcionario,
    deny_privilege_change,
    excluir_foto_funcionario,
    get_funcionario,
    get_funcionarios,
    get_usuario_by_func,
    get_usuario_by_id,
    has_permission,
    is_admin,
    ler_foto_funcionario,
    log_acao,
    logger,
    login_required,
    rows_to_list,
    salvar_foto_funcionario,
    update_funcionario,
    update_usuario,
    validar_cnpj,
    validar_cpf,
)
from rotas.funcionarios.contexto_portal import _json_safe
from servicos.funcionario_timeline_service import FuncionarioTimelineService
from servicos.jobs_service import jobs_service


def registrar_cadastro(
    app: Flask,
    _build_profile_readonly_context: Callable[[int], Record | None],
) -> None:
    """Cadastro, foto, banco de horas e linha do tempo dos funcionários."""

    timeline_service = cast(TimelineServiceProtocol, FuncionarioTimelineService())

    typed_jobs_service = cast(JobsServiceProtocol, jobs_service)

    def _enqueue_employee_refresh(source: str) -> None:
        try:
            typed_jobs_service.enqueue_analytics_refresh(
                created_by=_session_str("username", "system"),
                source=source,
            )
        except Exception:
            logger.exception("Funcionario salvo, mas refresh analitico nao enfileirado")

    def _is_employee_self_access() -> bool:
        return bool(
            _session_value("funcionario_id")
            and _session_value("role") != "admin"
        )

    campos_auditoria_funcionario = [
        "nome",
        "cpf",
        "cnpj_terceirizado",
        "pix",
        "cargo",
        "valor_hora",
        "data_admissao",
        "status",
        "tipo_pagamento",
        "salario_mensal",
        "carga_horaria",
        "carga_horaria_mensal",
        "departamento",
        "relogio_id",
        "assinatura_digital_ativa",
        "banco_horas_ativo",
    ]

    campos_sensiveis_funcionario = {
        "cpf",
        "cnpj_terceirizado",
        "pix",
        "salario_mensal",
        "valor_hora",
    }

    def _get_departamento(payload: Mapping[str, object]) -> str:
        departamento = str(
            payload.get("departamento") or payload.get("setor") or "Administrativo"
        ).strip()
        return departamento or "Administrativo"

    def _audit_value(value: object) -> object:
        if value is None:
            return ""
        if isinstance(value, float):
            return round(value, 2)
        return str(value).strip()

    def _campos_alterados_funcionario(
        antes: Mapping[str, object] | None, depois: Mapping[str, object]
    ) -> list[str]:
        alterados: list[str] = []
        antes = antes or {}
        for campo in campos_auditoria_funcionario:
            if _audit_value(antes.get(campo)) != _audit_value(depois.get(campo)):
                alterados.append(campo)
        return alterados

    @app.route("/funcionarios")
    @login_required
    def funcionarios() -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        return render_template("funcionarios.html", active="funcionarios")

    @app.route("/perfil/<int:fid>")
    @login_required
    def perfil_funcionario(fid: int) -> ResponseReturnValue:
        """Página de perfil do funcionário"""
        # Verificar permissão
        if not _can_manage_funcionarios() and session.get("funcionario_id") != fid:
            return access_denied()

        profile_context = _build_profile_readonly_context(fid)
        if not profile_context:
            return "Funcionário não encontrado", 404

        return render_template(
            "perfil.html",
            active=(
                "portal_funcionario" if request.args.get("portal") else "funcionarios"
            ),
            portal_mode=bool(request.args.get("portal")),
            **profile_context,
        )

    @app.route("/api/funcionarios_list")
    @app.route("/api/funcionarios", methods=["GET"])
    @login_required
    def api_funcionarios_get() -> ResponseReturnValue:
        if not (_can_manage_funcionarios() or has_permission("permissions.manage")):
            fid = session.get("funcionario_id")
            if not fid or not _is_employee_self_access():
                return jsonify([])
            func = get_funcionario(fid)
            return jsonify([dict(func)]) if func else jsonify([])
        # Padrao: so ativos (selects de vale/aviso/etc).
        # Para tela de cadastro com toggle de inativos: ?todos=1 ou ?apenas_ativos=0
        raw = (request.args.get("apenas_ativos") or "1").strip().lower()
        todos = (request.args.get("todos") or "").strip().lower() in (
            "1",
            "true",
            "yes",
        )
        apenas_ativos = (not todos) and raw not in ("0", "false", "no", "todos")
        return jsonify(
            rows_to_list(get_funcionarios(apenas_ativos=apenas_ativos, force_all=True))
        )

    @app.route("/api/banco-horas/politica", methods=["GET", "PUT"])
    @app.route("/api/v1/configuracao/time-bank-policy", methods=["GET", "PUT"])
    @login_required
    def api_banco_horas_politica() -> ResponseReturnValue:
        """Politica de banco de horas da empresa (prazos CLT art. 59)."""
        from nucleo.api_response import api_error, api_ok
        from servicos.banco_horas_service import (
            get_politica_banco_horas,
            save_politica_banco_horas,
        )

        if not (
            _can_manage_funcionarios() or has_permission("config.manage") or is_admin()
        ):
            return access_denied()
        if request.method == "GET":
            return api_ok({"politica": get_politica_banco_horas()})
        data = _json_object()
        try:
            pol = save_politica_banco_horas(
                tipo_acordo=str(data.get("tipo_acordo") or "individual"),
                validade_meses=_optional_int(data, "validade_meses"),
                observacao=str(data.get("observacao") or ""),
                domingo_no_banco=_optional_bool(data, "domingo_no_banco"),
                atualizado_por=_session_str("username"),
            )
        except ValueError as exc:
            return api_error("validacao", str(exc), status=400)
        return api_ok(
            {"politica": pol, "message": "Política de banco de horas atualizada."}
        )

    @app.route("/api/funcionarios/<int:fid>/banco-horas", methods=["GET"])
    @login_required
    def api_funcionario_banco_horas(fid: int) -> ResponseReturnValue:
        from nucleo.api_response import api_error, api_ok
        from servicos.banco_horas_service import calcular_banco_horas

        if not _can_manage_funcionarios():
            sess_fid = session.get("funcionario_id")
            if not sess_fid or int(sess_fid) != int(fid):
                return access_denied()
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return api_error("periodo_invalido", "Período inválido.", status=400)
        data = calcular_banco_horas(fid, mes, ano, force_all=True)
        return api_ok({"banco_horas": _json_safe(data)})

    @app.route("/api/funcionarios/<int:fid>/banco-horas/ajustes", methods=["POST"])
    @login_required
    def api_funcionario_banco_horas_ajuste(fid: int) -> ResponseReturnValue:
        """Ajuste manual do RH (compensacao, pagamento, correcao)."""
        from nucleo.api_response import api_error, api_ok
        from servicos.banco_horas_service import add_ajuste

        if not _can_manage_funcionarios():
            return access_denied()
        payload = _json_object()
        try:
            item = add_ajuste(
                fid,
                mes=_to_int(payload.get("mes")),
                ano=_to_int(payload.get("ano")),
                minutos=_to_int(payload.get("minutos")),
                tipo=str(payload.get("tipo") or "ajuste_rh"),
                descricao=str(payload.get("descricao") or ""),
                criado_por=_session_str("username"),
            )
        except (TypeError, ValueError) as exc:
            return api_error("validacao", str(exc), status=400)
        except PermissionError as exc:
            return api_error("escopo_negado", str(exc), status=403)
        return api_ok({"ajuste": item, "message": "Ajuste lançado no banco de horas."})

    @app.route("/api/funcionarios/<int:fid>/timeline", methods=["GET"])
    @login_required
    def api_funcionario_timeline(fid: int) -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        hoje = date.today()
        mes = request.args.get("mes", type=int)
        ano = request.args.get("ano", type=int)
        limite = request.args.get("limite", 120, type=int)
        limite_meses = request.args.get("limite_meses", 1, type=int)
        if (mes is None) != (ano is None):
            return (
                jsonify(
                    {"error": "Informe mês e ano juntos ou deixe ambos em branco."}
                ),
                400,
            )
        if mes is not None and ano is not None and (
            mes < 1 or mes > 12 or ano < 2000 or ano > 2100
        ):
            return jsonify({"error": "Período inválido."}), 400
        limite_meses = max(1, min(limite_meses or 1, 24))
        dados = timeline_service.obter_timeline_funcionario(
            fid,
            mes=mes,
            ano=ano or hoje.year,
            limite=limite,
            limite_meses=limite_meses,
        )
        if dados is None:
            return jsonify({"error": "Funcionário não encontrado"}), 404
        return jsonify(dados)

    @app.route("/api/funcionarios", methods=["POST"])
    @login_required
    def api_funcionarios_post() -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        d = _record(cast(object, request.json))
        if d.get("login_username") and d.get("login_password"):
            requested_login_role = d.get("login_role") or "padrao"
            if not can_change_privileged_role(None, requested_login_role):
                return deny_privilege_change(
                    "employee_create_login",
                    requested_role=requested_login_role,
                )
        cpf = str(d.get("cpf") or "")
        cnpj_terceirizado = str(d.get("cnpj_terceirizado") or "")
        if cpf and not validar_cpf(cpf):
            return jsonify({"error": "CPF inválido."}), 400
        if cnpj_terceirizado and not validar_cnpj(cnpj_terceirizado):
            return jsonify({"error": "CNPJ inválido."}), 400
        departamento = _get_departamento(d)
        fid = add_funcionario(
            str(d.get("nome") or ""),
            cpf,
            cnpj_terceirizado,
            str(d.get("pix") or ""),
            str(d.get("cargo") or ""),
            _to_float(d.get("valor_hora")),
            str(d.get("data_admissao") or ""),
            str(d.get("status") or "Ativo"),
            str(d.get("tipo_pagamento") or "hora"),
            _to_float(d.get("salario_mensal")),
            _to_float(d.get("carga_horaria"), 8.75),
            _to_float(d.get("carga_horaria_mensal"), 220.0),
            departamento,
            str(d.get("relogio_id") or "") or None,
            _to_int(d.get("assinatura_digital_ativa")),
            _to_int(d.get("banco_horas_ativo")),
        )
        log_acao(
            _session_str("username", "desconhecido"),
            "INSERT",
            "funcionarios",
            registro_id=fid,
            detalhes={
                "funcionario_id": fid,
                "campos": campos_auditoria_funcionario,
                "campos_sensiveis": sorted(campos_sensiveis_funcionario),
            },
        )
        aviso = None
        if d.get("login_username") and d.get("login_password"):
            try:
                add_usuario(
                    str(d["login_username"]),
                    str(d["login_password"]),
                    str(d.get("login_role") or "padrao"),
                    fid,
                    actor=_session_str("username", "system"),
                    must_change_password=False,
                )
            except PasswordPolicyError as e:
                aviso = f"Funcionário salvo, mas login não pôde ser criado: {e}"
            except Exception as e:
                logger.error(
                    "Erro ao criar login do funcionário %d: %s\n%s",
                    fid,
                    str(e),
                    traceback.format_exc(),
                )
                aviso = "Funcionário salvo, mas login não pôde ser criado."
        foto_info = None
        foto_error = None
        try:
            if d.get("foto_remover"):
                excluir_foto_funcionario(fid)
            elif d.get("foto_data_url"):
                foto_info = salvar_foto_funcionario(
                    fid, str(d.get("foto_data_url") or "")
                )
                from servicos.tablet_piloto_service import (
                    sincronizar_biometria_com_foto_funcionario,
                )

                sincronizar_biometria_com_foto_funcionario(
                    fid, d.get("foto_data_url")
                )
        except ValueError as exc:
            foto_error = str(exc)
        except Exception as exc:
            logger.error("Erro ao salvar foto do funcionario %s: %s", fid, exc)
            foto_error = "Nao foi possivel salvar a foto do funcionario."
        _enqueue_employee_refresh("employee_create")
        payload: Record = {"ok": True, "id": fid}
        if aviso:
            payload["aviso"] = aviso
        if foto_info:
            payload["foto"] = foto_info
        if foto_error:
            payload["foto_error"] = foto_error
            if not aviso:
                payload["aviso"] = (
                    f"Funcionário salvo, mas a foto não foi atualizada: {foto_error}"
                )
        return jsonify(payload)

    @app.route("/api/funcionarios", methods=["PUT"])
    @login_required
    def api_funcionarios_put() -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        d = _record(cast(object, request.json))
        if d.get("edit_login_id") and d.get("edit_login_username"):
            login_id = _to_int(d["edit_login_id"])
            current_login = get_usuario_by_id(login_id)
            requested_login_role = d.get("edit_login_role") or "padrao"
            if current_login and not can_change_privileged_role(
                current_login.get("role"), requested_login_role
            ):
                return deny_privilege_change(
                    "employee_update_login",
                    target_user_id=login_id,
                    current_role=current_login.get("role"),
                    requested_role=requested_login_role,
                )
        elif d.get("login_username") and d.get("login_password"):
            requested_login_role = d.get("login_role") or "padrao"
            if not can_change_privileged_role(None, requested_login_role):
                return deny_privilege_change(
                    "employee_create_login",
                    requested_role=requested_login_role,
                )
        cpf = str(d.get("cpf") or "")
        if cpf and not validar_cpf(cpf):
            return jsonify({"error": "CPF inválido."}), 400
        fid = _to_int(d["id"])
        departamento = _get_departamento(d)
        antes = get_funcionario(fid)
        nome = str(d.get("nome") or "")
        cnpj_terceirizado = str(d.get("cnpj_terceirizado") or "")
        pix = str(d.get("pix") or "")
        cargo = str(d.get("cargo") or "")
        valor_hora = _to_float(d.get("valor_hora"))
        data_admissao = str(d.get("data_admissao") or "")
        status_funcionario = str(d.get("status") or "Ativo")
        tipo_pagamento = str(d.get("tipo_pagamento") or "hora")
        salario_mensal = _to_float(d.get("salario_mensal"))
        carga_horaria = _to_float(d.get("carga_horaria"), 8.75)
        carga_horaria_mensal = _to_float(d.get("carga_horaria_mensal"), 220.0)
        relogio_id = str(d.get("relogio_id") or "") or None
        assinatura_digital_ativa = _to_int(d.get("assinatura_digital_ativa"))
        banco_horas_ativo = _to_int(d.get("banco_horas_ativo"))
        depois_auditoria: Record = {
            "nome": nome,
            "cpf": cpf,
            "cnpj_terceirizado": cnpj_terceirizado,
            "pix": pix,
            "cargo": cargo,
            "valor_hora": valor_hora,
            "data_admissao": data_admissao,
            "status": status_funcionario,
            "tipo_pagamento": tipo_pagamento,
            "salario_mensal": salario_mensal,
            "carga_horaria": carga_horaria,
            "carga_horaria_mensal": carga_horaria_mensal,
            "departamento": departamento,
            "relogio_id": relogio_id,
            "assinatura_digital_ativa": assinatura_digital_ativa,
            "banco_horas_ativo": banco_horas_ativo,
        }
        update_funcionario(
            fid,
            nome,
            cpf,
            cnpj_terceirizado,
            pix,
            cargo,
            valor_hora,
            data_admissao,
            status_funcionario,
            tipo_pagamento,
            salario_mensal,
            carga_horaria,
            carga_horaria_mensal,
            departamento,
            relogio_id,
            assinatura_digital_ativa,
            banco_horas_ativo,
        )
        alterados = _campos_alterados_funcionario(antes, depois_auditoria)
        if alterados:
            log_acao(
                session.get("username", "desconhecido"),
                "UPDATE",
                "funcionarios",
                registro_id=fid,
                detalhes={
                    "funcionario_id": fid,
                    "campos_alterados": alterados,
                    "campos_sensiveis": sorted(
                        c for c in alterados if c in campos_sensiveis_funcionario
                    ),
                },
            )
        # Login embutido no PUT (criacao/atualizacao)
        aviso = None
        if d.get("edit_login_id") and d.get("edit_login_username"):
            try:
                update_usuario(
                    _to_int(d["edit_login_id"]),
                    d.get("edit_login_username"),
                    d.get("edit_login_password") or None,
                    d.get("edit_login_role", "padrao"),
                    fid,
                    actor=session.get("username", "system"),
                )
            except PasswordPolicyError as e:
                aviso = f"Funcionário salvo, mas login não pôde ser atualizado: {e}"
            except Exception as e:
                logger.error("Erro ao atualizar login do funcionario %s: %s", fid, e)
                aviso = "Funcionário salvo, mas login não pôde ser atualizado."
        elif d.get("login_username") and d.get("login_password"):
            try:
                add_usuario(
                    d["login_username"],
                    d["login_password"],
                    d.get("login_role", "padrao"),
                    fid,
                    actor=session.get("username", "system"),
                    must_change_password=False,
                )
            except PasswordPolicyError as e:
                aviso = f"Funcionário salvo, mas login não pôde ser criado: {e}"
            except Exception as e:
                logger.error("Erro ao criar login do funcionario %s: %s", fid, e)
                aviso = "Funcionário salvo, mas login não pôde ser criado."

        foto_info = None
        foto_error = None
        try:
            if d.get("foto_remover"):
                excluir_foto_funcionario(fid)
            elif d.get("foto_data_url"):
                foto_info = salvar_foto_funcionario(
                    fid, str(d.get("foto_data_url") or "")
                )
                from servicos.tablet_piloto_service import (
                    sincronizar_biometria_com_foto_funcionario,
                )

                sincronizar_biometria_com_foto_funcionario(
                    fid, d.get("foto_data_url")
                )
        except ValueError as exc:
            foto_error = str(exc)
        except Exception as exc:
            logger.error("Erro ao salvar foto do funcionario %s: %s", fid, exc)
            foto_error = "Nao foi possivel salvar a foto do funcionario."

        _enqueue_employee_refresh("employee_update")
        payload: Record = {"ok": True, "id": fid}
        if aviso:
            payload["aviso"] = aviso
        if foto_info:
            payload["foto"] = foto_info
        if foto_error:
            payload["foto_error"] = foto_error
            if not aviso:
                payload["aviso"] = (
                    f"Funcionário salvo, mas a foto não foi atualizada: {foto_error}"
                )
        return jsonify(payload)

    @app.route("/api/funcionarios", methods=["DELETE"])
    @login_required
    def api_funcionarios_delete() -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        fid = _to_int(_record(cast(object, request.json)).get("id"))
        try:
            delete_funcionario(fid)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 409
        log_acao(
            session.get("username", "desconhecido"),
            "DELETE",
            "funcionarios",
            registro_id=fid,
            detalhes={"funcionario_id": fid, "campos": ["status"]},
        )
        _enqueue_employee_refresh("employee_delete")
        return jsonify({"ok": True})

    @app.route("/api/funcionarios/<int:fid>/foto", methods=["GET"])
    @login_required
    def api_funcionario_foto(fid: int) -> ResponseReturnValue:
        if not _can_manage_funcionarios() and session.get("funcionario_id") != fid:
            return access_denied()
        foto = ler_foto_funcionario(fid)
        if not foto:
            return jsonify({"error": "Foto não encontrada."}), 404
        foto_data = foto.get("data")
        if not isinstance(foto_data, bytes):
            return jsonify({"error": "Conteúdo da foto inválido."}), 500
        return Response(
            foto_data,
            mimetype=str(foto.get("mimetype") or "application/octet-stream"),
            headers={
                "Content-Disposition": (
                    f"inline; filename={str(foto.get('download_name') or 'foto')}"
                )
            },
        )

    @app.route("/api/funcionarios/<int:fid>/foto", methods=["POST", "DELETE"])
    @login_required
    def api_funcionario_foto_admin(fid: int) -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        try:
            if request.method == "DELETE":
                if not excluir_foto_funcionario(fid):
                    return jsonify({"error": "Funcionário não encontrado."}), 404
                return jsonify({"ok": True})
            body = _json_object()
            foto = salvar_foto_funcionario(
                fid, str(body.get("foto_data_url") or "")
            )
            from servicos.tablet_piloto_service import (
                sincronizar_biometria_com_foto_funcionario,
            )

            sincronizar_biometria_com_foto_funcionario(
                fid, body.get("foto_data_url")
            )
            return jsonify({"ok": True, "foto": foto})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/funcionario_login/<int:fid>")
    @login_required
    def api_funcionario_login(fid: int) -> ResponseReturnValue:
        if not (_can_manage_funcionarios() or has_permission("permissions.manage")):
            return access_denied()
        return jsonify(get_usuario_by_func(fid) or {})

    # As referencias explicitas documentam os handlers registrados pelos
    # decorators Flask e permitem que a analise strict reconheca o uso.
    _route_handlers = (
        funcionarios,
        perfil_funcionario,
        api_funcionarios_get,
        api_banco_horas_politica,
        api_funcionario_banco_horas,
        api_funcionario_banco_horas_ajuste,
        api_funcionario_timeline,
        api_funcionarios_post,
        api_funcionarios_put,
        api_funcionarios_delete,
        api_funcionario_foto,
        api_funcionario_foto_admin,
        api_funcionario_login,
    )
