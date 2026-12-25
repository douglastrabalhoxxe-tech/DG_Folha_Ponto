import logging
import re
from datetime import date, datetime
from typing import Any, cast

from flask import jsonify, make_response, render_template, request, session

from modelos.auditoria_model import log_acao
from modelos.funcionarios_model import get_funcionario, get_funcionarios
from modelos.ponto_model import PontoVersionConflict, upsert_registro
from modelos.usuarios_model import PONTO_SELF_ADJUST_PERMISSION
from nucleo.access_scope import can_access_employee
from nucleo.auth import access_denied, has_permission, login_required
from nucleo.database import get_conn
from nucleo.ponto_integrity import decrypt_ponto_row
from nucleo.utils import row_to_dict, rows_to_list
from nucleo.validacao import (
    ParametroInvalido,
    parse_date_arg,
    parse_int_required,
    periodo_mes_ano,
)
from servicos import ponto_service
from servicos.ajuste_aceite_service import abrir_aceite, horarios_de
from servicos.jobs_service import jobs_service
from servicos.ponto_import_service import (
    apply_import_items,
    build_import_preview,
    build_inconsistencias,
    build_ponto_pendencias,
    decode_import_bytes,
)
from servicos.ponto_origem_service import obter_historico, registrar_origem

logger = logging.getLogger(__name__)

_PONTO_TIME_FIELDS = ("e1", "s1", "e2", "s2", "e3", "s3")
_PONTO_STATUS_CANONICAL = {
    value.casefold(): value
    for value in (
        "Trabalho",
        "Falta",
        "Férias",
        "Atestado",
        "Feriado",
        "Folga",
        "Licença",
    )
}


def _canonical_ponto_time(value: Any):
    text = str(value or "").strip()
    if not text:
        return ""
    if text.casefold() == "falta":
        return "FALTA"
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?", text):
        raise ValueError("Formato de hora inválido.")
    return f"{text}:00" if len(text) == 5 else text


def _canonical_ponto_status(value: Any):
    text = str(value or "Trabalho").strip()
    status = _PONTO_STATUS_CANONICAL.get(text.casefold())
    if not status:
        raise ValueError("Status do dia inválido.")
    return status


def _json_bool(value: Any, field_name: Any):
    if isinstance(value, bool):
        return value
    if value in (None, "", 0, "0", "false", "False"):
        return False
    if value in (1, "1", "true", "True"):
        return True
    raise ValueError(f"Valor inválido para {field_name}.")


def _fmt_minutes(total: Any):
    return f"{int(total)//60:02d}:{int(total)%60:02d}" if total > 0 else "00:00"


def _ponto_totais(days: Any):
    return {
        "t1": _fmt_minutes(sum(d["t1_min"] for d in days)),
        "t2": _fmt_minutes(sum(d["t2_min"] for d in days)),
        "t3": _fmt_minutes(sum(d["t3_min"] for d in days)),
        "t12": _fmt_minutes(sum(d["t1_min"] + d["t2_min"] for d in days)),
        "total": _fmt_minutes(sum(d["total_min"] for d in days)),
        "extras_50": _fmt_minutes(sum(d["extras_50_min"] for d in days)),
        "noturno": _fmt_minutes(sum(d.get("noturno_min", 0) for d in days)),
        "extras_100": _fmt_minutes(sum(d["extras_100_min"] for d in days)),
        "faltas": _fmt_minutes(sum(d["faltas_min"] for d in days)),
    }


def init_ponto_routes(app: Any):
    def _can_import_ponto():
        return has_permission("ponto.import")

    def _can_self_adjust_ponto(fid: Any = None):
        # Permite ao funcionario vinculado ajustar o proprio ponto somente
        # quando o administrador conceder a permissao dedicada, sem exigir
        # a permissao administrativa de importacao.
        if not has_permission(PONTO_SELF_ADJUST_PERMISSION):
            return False
        self_fid = session.get("funcionario_id")
        if not self_fid:
            return False
        return not (fid is not None and int(self_fid) != int(fid))

    def _is_employee_self_access():
        return bool(session.get("funcionario_id") and session.get("role") != "admin")

    def _can_view_ponto():
        return has_permission("ponto.view") or _is_employee_self_access()

    def _erro_parametro(exc: ParametroInvalido):
        return (
            jsonify(
                {
                    "error": {
                        "code": "parametro_invalido",
                        "message": f"Parâmetro inválido: {exc.campo} — {exc.detalhe}",
                        "campo": exc.campo,
                        "detalhe": exc.detalhe,
                    }
                }
            ),
            400,
        )

    def _autorizar_leitura_ponto(fid: int):
        """F-01/F-02 (pentest 2026-12-12): leitura de ponto exige escopo.

        Com ``ponto.view`` o acesso vale somente dentro do escopo do usuário
        (setor/funcionário/global). Sem a permissão, apenas o próprio
        funcionário vinculado (portal). Fora do escopo e ID inexistente
        devolvem o mesmo 403 — sem oráculo de existência de ID.
        """
        if has_permission("ponto.view"):
            with get_conn() as conn:
                if not can_access_employee(conn, fid):
                    return access_denied()
            return None
        self_fid = session.get("funcionario_id")
        if (
            not _is_employee_self_access()
            or self_fid is None
            or int(self_fid) != fid
        ):
            return access_denied()
        return None

    def _audit_ponto_changes(antes: Any, depois: Any) -> list[dict[str, str]]:
        campos = {
            "entrada1": "entrada 1",
            "saida1": "saida 1",
            "entrada2": "entrada 2",
            "saida2": "saida 2",
            "entrada3": "entrada 3",
            "saida3": "saida 3",
            "status": "status",
            "observacao": "observação",
        }
        antes_map = cast(dict[str, Any], antes or {})
        depois_map = cast(dict[str, Any], depois or {})
        alteracoes: list[dict[str, str]] = []
        for campo, label in campos.items():
            old_key = "status_dia" if campo == "status" else campo
            before_value = str(antes_map.get(old_key) or antes_map.get(campo) or "")
            after_value = str(depois_map.get(campo) or "")
            if campo not in {"status", "observacao"} and re.fullmatch(r"\d{2}:\d{2}", before_value):
                before_value += ":00"
            if before_value != after_value:
                alteracoes.append(
                    {
                        "campo": campo,
                        "label": label,
                        "antes": before_value,
                        "depois": after_value,
                    }
                )
        return alteracoes

    def _audit_ponto_snapshot(registro: Any) -> dict[str, Any]:
        if not registro:
            return {}
        registro_map = cast(dict[str, Any], registro)
        return {
            "funcionario_id": registro_map.get("funcionario_id"),
            "data": registro_map.get("data"),
            "status": registro_map.get("status_dia") or registro_map.get("status") or "",
            "entrada1": registro_map.get("entrada1") or "",
            "saida1": registro_map.get("saida1") or "",
            "entrada2": registro_map.get("entrada2") or "",
            "saida2": registro_map.get("saida2") or "",
            "entrada3": registro_map.get("entrada3") or "",
            "saida3": registro_map.get("saida3") or "",
            "observacao": registro_map.get("observacao") or "",
        }

    def _manual_adjustment_observation(
        current: Any, changes: list[dict[str, str]], reason: Any
    ) -> str:
        base = str(current or "").split(" | Correção manual - ", 1)[0].strip()

        def display_value(value: Any):
            text = str(value or "").strip()
            if re.fullmatch(r"\d{2}:\d{2}:\d{2}", text):
                return text[:5]
            return text or "vazio"

        details = "; ".join(
            f"{str(item.get('label') or item.get('campo') or 'campo').title()}: "
            f"{display_value(item.get('antes'))} -> {display_value(item.get('depois'))}"
            for item in changes
        )
        correction = f"Correção manual - {details}. Justificativa: {reason.strip()}"
        return f"{base} | {correction}" if base else correction

    @app.route("/ponto")
    @login_required
    def ponto():
        if not _can_view_ponto():
            return access_denied()
        # Suporta navegação direta do dashboard via query string ?fid=X&mes=X&ano=X
        prefill_fid = request.args.get("fid", "")
        prefill_mes = request.args.get("mes", "")
        prefill_ano = request.args.get("ano", "")
        prefill_data = request.args.get("data", "")

        if has_permission("ponto.view"):
            funcs = rows_to_list(get_funcionarios(apenas_ativos=True, force_all=True))
        else:
            fid = session.get("funcionario_id")
            func = get_funcionario(fid) if fid else None
            funcs = [row_to_dict(func)] if func else []

        return render_template(
            "ponto.html",
            active="ponto",
            funcionarios=funcs,
            prefill_fid=prefill_fid,
            prefill_mes=prefill_mes,
            prefill_ano=prefill_ano,
            prefill_data=prefill_data,
        )

    @app.route("/api/ponto", methods=["GET"])
    @login_required
    def api_ponto_get():
        """
        Listar registros de ponto
        ---
        tags:
          - Ponto
        parameters:
          - in: query
            name: funcionario_id
            type: integer
            required: true
            description: ID do funcionário
          - in: query
            name: mes
            type: integer
            required: false
            description: Mês (1-12), padrão = mês atual
          - in: query
            name: ano
            type: integer
            required: false
            description: Ano, padrão = ano atual
        responses:
          200:
            description: Sucesso. Retorna registros de ponto do mês
            schema:
              type: object
              properties:
                days:
                  type: array
                  items:
                    type: object
                    properties:
                      data:
                        type: string
                        format: date
                      entrada1:
                        type: string
                      saida1:
                        type: string
                      entrada2:
                        type: string
                      saida2:
                        type: string
                      total_min:
                        type: integer
                      extras_50_min:
                        type: integer
                      extras_100_min:
                        type: integer
                totais:
                  type: object
                  properties:
                    total:
                      type: string
                      example: "160:30"
                    extras_50:
                      type: string
                    extras_100:
                      type: string
                    faltas:
                      type: string
                func_nome:
                  type: string
                tipo_pagamento:
                  type: string
          400:
            description: Parâmetro funcionario_id obrigatório não fornecido
          401:
            description: Não autenticado
          403:
            description: Sem permissão para acessar dados deste funcionário
        """
        try:
            fid = parse_int_required("funcionario_id", min_value=1)
            mes, ano = periodo_mes_ano()
        except ParametroInvalido as exc:
            return _erro_parametro(exc)
        negado = _autorizar_leitura_ponto(fid)
        if negado is not None:
            return negado
        can_view_all = has_permission("ponto.view")
        func = row_to_dict(get_funcionario(fid, force_all=can_view_all))
        days = ponto_service.build_ponto_days(
            fid,
            mes,
            ano,
            force_all=can_view_all,
        )

        totais = _ponto_totais(days)
        integridade_statuses = [
            d.get("integridade_status") for d in days if d.get("integridade_status")
        ]
        return jsonify(
            {
                "days": days,
                "totais": totais,
                "integridade": {
                    "ok": not any(
                        s in {"tampered", "invalid"} for s in integridade_statuses
                    ),
                    "violados": sum(
                        s in {"tampered", "invalid"} for s in integridade_statuses
                    ),
                    "sem_assinatura": sum(
                        s == "unsigned" for s in integridade_statuses
                    ),
                },
                "func_nome": func["nome"] if func else "",
                "tipo_pagamento": func.get("tipo_pagamento") if func else "hora",
            }
        )

    @app.route("/api/ponto/marcacoes/historico", methods=["GET"])
    @login_required
    def api_ponto_marcacao_historico():
        try:
            fid = parse_int_required("funcionario_id", min_value=1)
            data_registro = parse_date_arg("data") or ""
        except ParametroInvalido as exc:
            return _erro_parametro(exc)
        campo = str(request.args.get("campo") or "").strip()
        if not data_registro or not campo:
            return (
                jsonify({"error": "Funcionário, data e campo são obrigatórios."}),
                400,
            )
        negado = _autorizar_leitura_ponto(fid)
        if negado is not None:
            return negado
        return jsonify(
            {
                "ok": True,
                "historico": obter_historico(fid, data_registro, campo),
            }
        )

    @app.route("/ponto/pdf", methods=["GET"])
    @login_required
    def ponto_pdf():
        try:
            fid = parse_int_required("funcionario_id", min_value=1)
            mes, ano = periodo_mes_ano()
        except ParametroInvalido as exc:
            return _erro_parametro(exc)
        negado = _autorizar_leitura_ponto(fid)
        if negado is not None:
            return negado

        can_view_all = has_permission("ponto.view")
        func = row_to_dict(get_funcionario(fid, force_all=can_view_all))
        if not func:
            return jsonify({"error": "Funcionário não encontrado"}), 404

        days = ponto_service.build_ponto_days(
            fid,
            mes,
            ano,
            force_all=can_view_all,
        )
        pdf_data = ponto_service.exportar_ponto_pdf(
            func, days, _ponto_totais(days), mes, ano
        )
        safe_nome = (
            re.sub(r"[^A-Za-z0-9_-]+", "_", func.get("nome") or "funcionario")
            .strip("_")
            .lower()
        )
        filename = f"registro_ponto_{safe_nome}_{mes:02d}_{ano}.pdf"
        response = make_response(pdf_data)
        response.headers["Content-Type"] = "application/pdf"
        response.headers["Content-Disposition"] = f"inline; filename={filename}"
        return response

    @app.route("/api/ponto", methods=["POST"])
    @login_required
    def api_ponto_post():
        """
        Criar/Atualizar registro de ponto
        ---
        tags:
          - Ponto
        parameters:
          - in: body
            name: body
            required: true
            schema:
              type: object
              properties:
                funcionario_id:
                  type: integer
                  example: 1
                data:
                  type: string
                  format: date
                  example: "2025-04-20"
                e1:
                  type: string
                  example: "09:00"
                s1:
                  type: string
                  example: "12:00"
                e2:
                  type: string
                  example: "13:00"
                s2:
                  type: string
                  example: "18:00"
                e3:
                  type: string
                s3:
                  type: string
                falta_t1:
                  type: boolean
                falta_t2:
                  type: boolean
                falta_t3:
                  type: boolean
                status_dia:
                  type: string
                  enum: ["Trabalho", "Férias", "Atestado", "Licença"]
                observacao:
                  type: string
              required:
                - funcionario_id
                - data
        responses:
          200:
            description: Registro salvo com sucesso
            schema:
              type: object
              properties:
                ok:
                  type: boolean
          400:
            description: Dados inválidos (formato de hora, data inválida, etc)
          401:
            description: Não autenticado
          403:
            description: Sem permissão para registrar ponto deste funcionário
          500:
            description: Erro interno do servidor
        """
        try:
            d = cast(dict[str, Any], request.get_json(silent=True) or {})
            try:
                fid = int(d.get("funcionario_id", 0))
                status_dia = _canonical_ponto_status(d.get("status_dia", "Trabalho"))
                horarios = {
                    field: _canonical_ponto_time(d.get(field, ""))
                    for field in _PONTO_TIME_FIELDS
                }
                faltas_turno = {
                    turno: _json_bool(d.get(turno), turno)
                    for turno in ("falta_t1", "falta_t2", "falta_t3")
                }
            except (TypeError, ValueError) as exc:
                return jsonify({"error": str(exc)}), 400

            can_edit_all = _can_import_ponto()
            if not can_edit_all and _can_self_adjust_ponto(fid):
                can_edit_all = True
            if not can_edit_all:
                return (
                    jsonify(
                        {
                            "error": (
                                "O registro de ponto do funcionario deve ser feito "
                                "pelos fluxos autorizados do portal facial ou quiosque."
                            ),
                            "code": "lancamento_manual_funcionario_negado",
                        }
                    ),
                    403,
                )

            # Mapear flags de falta por turno para o valor especial "FALTA"
            e1 = "FALTA" if faltas_turno["falta_t1"] else horarios["e1"]
            s1 = "FALTA" if faltas_turno["falta_t1"] else horarios["s1"]
            e2 = "FALTA" if faltas_turno["falta_t2"] else horarios["e2"]
            s2 = "FALTA" if faltas_turno["falta_t2"] else horarios["s2"]
            e3 = "FALTA" if faltas_turno["falta_t3"] else horarios["e3"]
            s3 = "FALTA" if faltas_turno["falta_t3"] else horarios["s3"]

            observacao = str(d.get("observacao") or "")
            justificativa_alteracao = str(
                d.get("justificativa_alteracao") or ""
            ).strip()
            if len(justificativa_alteracao) > 1000:
                return (
                    jsonify(
                        {
                            "error": "A justificativa deve ter no máximo 1000 caracteres.",
                            "code": "justificativa_alteracao_muito_longa",
                        }
                    ),
                    400,
                )

            # Validar e parsear data
            try:
                dt = datetime.strptime(d.get("data", ""), "%Y-%m-%d")
            except (ValueError, TypeError):
                return jsonify({"error": "Data inválida ou ausente."}), 400
            data_registro = dt.date().isoformat()

            func = row_to_dict(get_funcionario(fid, force_all=can_edit_all))
            if not func:
                return jsonify({"error": "Funcionário não encontrado."}), 404

            h50, h100, hf = 0, 0, 0
            if func and (func.get("tipo_pagamento") or "hora") == "mensal":
                calc = ponto_service.calcular_mensalista_dia(
                    func,
                    data_registro,
                    e1,
                    s1,
                    e2,
                    s2,
                    e3,
                    s3,
                    status_dia,
                )
                h50 = calc["extras_50_min"]
                h100 = calc["extras_100_min"]
                hf = calc["faltas_min"]

            versao_informada = "versao_esperada" in d
            versao_esperada = str(d.get("versao_esperada") or "")
            usuario = str(session.get("username", "desconhecido"))
            detalhes_depois: dict[str, Any] = {
                "funcionario_id": fid,
                "data": data_registro,
                "status": status_dia,
                "entrada1": e1,
                "saida1": s1,
                "entrada2": e2,
                "saida2": s2,
                "entrada3": e3,
                "saida3": s3,
                "observacao": observacao,
            }

            sem_batidas = not any(
                valor and str(valor).strip() for valor in (e1, s1, e2, s2, e3, s3)
            )
            registro_antes = None
            alteracoes_auditoria: list[dict[str, str]] = []
            alteracoes_horario_status: list[dict[str, str]] = []
            resultado = None
            vai_excluir = False

            # BEGIN IMMEDIATE acontece antes da leitura: enquanto comparamos a
            # versao e gravamos, nenhuma batida do quiosque pode entrar no meio.
            with get_conn() as conn:
                conn.execute("BEGIN IMMEDIATE")
                raw_antes = conn.execute(
                    """
                    SELECT * FROM registros_ponto
                    WHERE funcionario_id=? AND data=?
                    """,
                    (fid, data_registro),
                ).fetchone()
                registro_antes = decrypt_ponto_row(raw_antes)
                registro_antes_auditoria = _audit_ponto_snapshot(registro_antes)
                alteracoes_auditoria = _audit_ponto_changes(
                    registro_antes_auditoria,
                    detalhes_depois,
                )
                alteracoes_horario_status = [
                    item
                    for item in alteracoes_auditoria
                    if item.get("campo") != "observacao"
                ]


                # Autosave sem mudanca nao gera log nem exige justificativa.
                if registro_antes and not alteracoes_auditoria:
                    return jsonify(
                        {
                            "ok": True,
                            "alterado": False,
                            "versao": str(registro_antes.get("integridade_hash") or ""),
                        }
                    )

                if not registro_antes and sem_batidas and status_dia == "Trabalho":
                    return jsonify({"ok": True, "alterado": False, "versao": ""})

                versao_atual = str(
                    (dict(raw_antes) if raw_antes else {}).get("integridade_hash") or ""
                )
                if versao_informada and versao_esperada != versao_atual:
                    return (
                        jsonify(
                            {
                                "error": "Este registro recebeu uma nova batida ou alteração. Os dados foram recarregados para evitar sobrescrita.",
                                "code": "registro_ponto_desatualizado",
                                "versao_atual": versao_atual,
                            }
                        ),
                        409,
                    )
                if registro_antes and not versao_informada:
                    return (
                        jsonify(
                            {
                                "error": "Recarregue o registro antes de alterá-lo.",
                                "code": "versao_ponto_obrigatoria",
                                "versao_atual": versao_atual,
                            }
                        ),
                        409,
                    )

                ajuste_manual = bool(
                    can_edit_all and registro_antes and alteracoes_horario_status
                )
                lancamento_manual_com_horario = bool(
                    can_edit_all
                    and not registro_antes
                    and any(
                        horario and horario != "FALTA"
                        for horario in (e1, s1, e2, s2, e3, s3)
                    )
                )
                exige_justificativa = ajuste_manual or lancamento_manual_com_horario
                if exige_justificativa and len(justificativa_alteracao) < 8:
                    return (
                        jsonify(
                            {
                                "error": "Informe a justificativa para incluir ou alterar o horário (mínimo de 8 caracteres).",
                                "code": "justificativa_alteracao_obrigatoria",
                                "alteracoes": alteracoes_auditoria,
                                "versao_atual": versao_atual,
                            }
                        ),
                        422,
                    )
                if ajuste_manual:
                    observacao = _manual_adjustment_observation(
                        observacao,
                        alteracoes_horario_status,
                        justificativa_alteracao,
                    )
                    detalhes_depois["observacao"] = observacao
                elif lancamento_manual_com_horario:
                    resumo_lancamento = (
                        "Lançamento manual. Justificativa: "
                        f"{justificativa_alteracao}"
                    )
                    observacao = (
                        f"{observacao} | {resumo_lancamento}"
                        if observacao
                        else resumo_lancamento
                    )
                    detalhes_depois["observacao"] = observacao

                vai_excluir = bool(
                    registro_antes and sem_batidas and status_dia == "Trabalho"
                )
                if ajuste_manual and vai_excluir:
                    for alteracao in alteracoes_horario_status:
                        campo = str(alteracao.get("campo") or "")
                        if campo in {
                            "entrada1",
                            "saida1",
                            "entrada2",
                            "saida2",
                            "entrada3",
                            "saida3",
                        }:
                            registrar_origem(
                                fid,
                                data_registro,
                                campo,
                                "",
                                "ajuste_manual",
                                detalhes={
                                    "horario_anterior": alteracao.get("antes") or "",
                                    "horario_novo": "",
                                },
                                evento="ajuste_manual_exclusao",
                                justificativa=justificativa_alteracao,
                                usuario=usuario,
                                conn=conn,
                            )
                registro_args = (
                    fid,
                    data_registro,
                    e1,
                    s1,
                    e2,
                    s2,
                    e3,
                    s3,
                    status_dia,
                    h50 / 60.0,
                    h100 / 60.0,
                    hf / 60.0,
                    observacao,
                )
                if versao_informada:
                    resultado = upsert_registro(
                        *registro_args,
                        usuario=usuario,
                        conn=conn,
                        expected_integrity_hash=versao_esperada,
                    )
                else:
                    resultado = upsert_registro(
                        *registro_args,
                        usuario=usuario,
                        conn=conn,
                    )

                if ajuste_manual or lancamento_manual_com_horario:
                    abrir_aceite(
                        conn,
                        fid,
                        data_registro,
                        horarios_de(registro_antes),
                        [str(v or "")[:5] for v in (e1, s1, e2, s2, e3, s3)],
                        justificativa_alteracao,
                        usuario,
                    )

                if ajuste_manual and not vai_excluir:
                    for alteracao in alteracoes_horario_status:
                        campo = str(alteracao.get("campo") or "")
                        if campo not in {
                            "entrada1",
                            "saida1",
                            "entrada2",
                            "saida2",
                            "entrada3",
                            "saida3",
                        }:
                            continue
                        registrar_origem(
                            fid,
                            data_registro,
                            campo,
                            alteracao.get("depois") or "",
                            "ajuste_manual",
                            detalhes={
                                "horario_anterior": alteracao.get("antes") or "",
                                "horario_novo": alteracao.get("depois") or "",
                            },
                            evento="ajuste_manual",
                            justificativa=justificativa_alteracao,
                            usuario=usuario,
                            conn=conn,
                        )
                elif not registro_antes and not vai_excluir:
                    for campo, horario in {
                        "entrada1": e1,
                        "saida1": s1,
                        "entrada2": e2,
                        "saida2": s2,
                        "entrada3": e3,
                        "saida3": s3,
                    }.items():
                        if horario and horario != "FALTA":
                            registrar_origem(
                                fid,
                                data_registro,
                                campo,
                                horario,
                                "lancamento_manual",
                                evento="lancamento_manual",
                                justificativa=justificativa_alteracao,
                                usuario=usuario,
                                conn=conn,
                            )

                acao_auditoria = (
                    "AJUSTE_MANUAL"
                    if ajuste_manual
                    else (
                        "DELETE"
                        if vai_excluir
                        else ("UPDATE" if registro_antes else "INSERT")
                    )
                )
                log_acao(
                    usuario,
                    acao_auditoria,
                    "registros_ponto",
                    registro_id=f"{fid}_{data_registro}",
                    detalhes={
                        **detalhes_depois,
                        "antes": registro_antes_auditoria,
                        "depois": detalhes_depois,
                        "alteracoes": alteracoes_auditoria,
                        "tipo_evento": (
                            "ajuste_manual"
                            if ajuste_manual
                            else (
                                "observacao" if registro_antes else "lancamento_manual"
                            )
                        ),
                        "operacao_manual": (
                            ("exclusao" if ajuste_manual and vai_excluir else "edicao")
                            if ajuste_manual
                            else ""
                        ),
                        "origem": "edicao_manual",
                        "justificativa_alteracao": (
                            justificativa_alteracao if exige_justificativa else ""
                        ),
                    },
                    conn=conn,
                    raise_on_error=True,
                )
                conn.commit()

            # A atualizacao analitica e derivada; uma falha nela nao desfaz nem
            # faz o cliente repetir uma gravacao oficial ja confirmada.
            if not registro_antes or any(
                item.get("campo") != "observacao" for item in alteracoes_auditoria
            ):
                referencia = datetime.strptime(data_registro, "%Y-%m-%d")
                try:
                    jobs_service.enqueue_analytics_refresh(
                        created_by=session.get("username", "system"),
                        source="ponto_mutation",
                        funcionario_id=fid,
                        mes=referencia.month,
                        ano=referencia.year,
                    )
                except Exception:
                    logger.exception(
                        "Ponto salvo, mas o refresh analitico nao foi enfileirado"
                    )

            return jsonify(
                {
                    "ok": True,
                    "alterado": True,
                    "removido": vai_excluir,
                    "versao": str((resultado or {}).get("integridade_hash") or ""),
                    "observacao": observacao if not vai_excluir else "",
                }
            )
        except PontoVersionConflict as exc:
            return (
                jsonify(
                    {
                        "error": str(exc),
                        "code": "registro_ponto_desatualizado",
                        "versao_atual": exc.current_version,
                    }
                ),
                409,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 409
        except Exception as e:
            import traceback

            tb = traceback.format_exc()
            logger.error("Erro ao salvar ponto: %s\n%s", str(e), tb)
            return jsonify({"error": "Erro interno ao salvar ponto."}), 500

    @app.route("/ponto/import")
    @login_required
    def ponto_import():
        if not _can_import_ponto():
            return access_denied()
        return render_template(
            "ponto_import.html",
            active="ponto_import",
        )

    @app.route("/ponto/pendencias")
    @login_required
    def ponto_pendencias():
        if not _can_import_ponto():
            return access_denied()
        return render_template(
            "ponto_pendencias.html",
            active="ponto_pendencias",
        )

    @app.route("/api/ponto/avisos/confirmar", methods=["POST"])
    @app.route("/api/v1/ponto/avisos/confirmar", methods=["POST"])
    @login_required
    def api_ponto_avisos_confirmar():
        """Gestor confirma que as marcacoes de um dia com aviso estao corretas.
        ---
        tags: [Ponto]
        security: [{CookieSession: []}]
        responses:
          200: {description: Dia confirmado}
          400: {description: Dados invalidos}
        """
        if not _can_import_ponto():
            return access_denied()
        from servicos.avisos_ponto_service import confirmar_aviso

        dados = request.get_json(silent=True) or {}
        try:
            fid = int(dados.get("funcionario_id") or 0)
            if not can_access_employee(get_conn(), fid):
                return access_denied()
            confirmar_aviso(fid, str(dados.get("data") or ""), session.get("username", "admin"))
        except (TypeError, ValueError) as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        return jsonify({"ok": True})

    @app.route("/ponto/arquivos-fiscais/<tipo>")
    @login_required
    def ponto_arquivo_fiscal(tipo: str):
        """AFD e AEJ de um periodo; so o administrador (inclui todos os CLT)."""
        if session.get("role") != "admin":
            return access_denied()
        from servicos.rep_service import gerar_aej, gerar_afd

        gerar = {"afd": gerar_afd, "aej": gerar_aej}.get(tipo)
        if gerar is None:
            return jsonify({"error": "Arquivo desconhecido."}), 404
        try:
            nome, conteudo = gerar(request.args.get("inicio", ""), request.args.get("fim", ""))
        except ValueError:
            return jsonify({"error": "Informe as datas inicial e final."}), 400
        resposta = make_response(conteudo)
        resposta.headers["Content-Type"] = "text/plain; charset=iso-8859-1"
        resposta.headers["Content-Disposition"] = f'attachment; filename="{nome}"'
        log_acao(session.get("username", "admin"), "ARQUIVO_FISCAL_GERADO", "rep_registros",
                 detalhes={"tipo": tipo, "arquivo": nome})
        return resposta

    @app.route("/api/ponto/import-preview", methods=["POST"])
    @login_required
    def api_ponto_import_preview():
        if not _can_import_ponto():
            return access_denied()
        f = request.files.get("file")
        if not f:
            return jsonify({"error": "Arquivo não enviado."}), 400
        try:
            text = decode_import_bytes(f.read())
            return jsonify(build_import_preview(text, f.filename or "Arquivo enviado"))
        except Exception as e:
            logger.exception("Erro no preview de importacao: %s", e)
            return jsonify({"error": "Erro ao processar arquivo."}), 500

    @app.route("/api/ponto/inconsistencias", methods=["GET"])
    @login_required
    def api_ponto_inconsistencias():
        if not _can_import_ponto():
            return access_denied()

        hoje = date.today()
        mes = request.args.get("mes", hoje.month, type=int)
        ano = request.args.get("ano", hoje.year, type=int)
        return jsonify(build_inconsistencias(mes, ano))

    @app.route("/api/ponto/pendencias", methods=["GET"])
    @login_required
    def api_ponto_pendencias():
        if not _can_import_ponto():
            return access_denied()

        hoje = date.today()
        mes = request.args.get("mes", hoje.month, type=int)
        ano = request.args.get("ano", hoje.year, type=int)
        return jsonify(build_ponto_pendencias(mes, ano))

    @app.route("/api/ponto/import-apply", methods=["POST"])
    @login_required
    def api_ponto_import_apply():
        if not _can_import_ponto():
            return access_denied()
        body = cast(dict[str, Any], request.json or {})
        items = cast(list[dict[str, Any]], body.get("items") or [])
        results = apply_import_items(
            items,
            usuario=session.get("username", "import"),
        )
        if results["processed"] > 0:
            periodos_afetados = {
                (
                    int(item["funcionario_id"]),
                    datetime.strptime(item["data"], "%Y-%m-%d").month,
                    datetime.strptime(item["data"], "%Y-%m-%d").year,
                )
                for item in results.get("items", [])
                if item.get("status") in {"created", "merged_facial"}
                and item.get("funcionario_id")
                and item.get("data")
            }
            for funcionario_id, mes, ano in periodos_afetados:
                try:
                    jobs_service.enqueue_analytics_refresh(
                        created_by=session.get("username", "system"),
                        source="ponto_import",
                        funcionario_id=funcionario_id,
                        mes=mes,
                        ano=ano,
                    )
                except Exception:
                    logger.exception(
                        "Importacao aplicada, mas refresh analitico nao enfileirado"
                    )
        log_acao(
            session.get("username", "desconhecido"),
            "IMPORT_PONTO",
            "registros_ponto",
            detalhes=results,
        )
        return jsonify({"ok": True, "results": results})
# pyright: reportUnusedFunction=false
