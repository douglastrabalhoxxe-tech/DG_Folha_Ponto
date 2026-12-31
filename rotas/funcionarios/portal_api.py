"""API do portal: início, mês, espelho, justificativas, vales, banco de horas e perfil."""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Callable
from datetime import date
from typing import Any, cast

from flask import Flask, jsonify, request, session
from flask.typing import ResponseReturnValue

from nucleo.path_utils import documentacao_root
from rotas.funcionarios.comum import (
    AnalyticsServiceProtocol,
    Record,
    _decorated_days,
    _json_object,
    _record,
    _session_str,
    _session_value,
    _to_int,
    get_assinatura,
    get_funcionario,
    get_session_funcionario_id,
    get_vales,
    is_admin,
    log_acao,
    login_required,
)
from rotas.funcionarios.contexto_portal import _build_funcionario_app_context, _build_portal_api_payload, _json_safe


def registrar_portal_api(
    app: Flask,
    analytics_service: AnalyticsServiceProtocol,
    _build_profile_readonly_context: Callable[[int], Record | None],
) -> None:
    """API do portal: início, mês, espelho, justificativas, vales, banco de horas e perfil."""

    def _portal_api_identity() -> tuple[
        int | None, str | None, ResponseReturnValue | None
    ]:
        """Resolve a identidade vinculada a conta do portal."""
        from nucleo.api_response import api_error
        if is_admin():
            return (
                None,
                None,
                api_error(
                    "acesso_negado",
                    "Administradores usam o painel, nao o portal do funcionario.",
                    status=403,
                ),
            )
        fid = get_session_funcionario_id()
        username = str(session.get("username") or "").strip()
        if not fid or not username:
            return (
                None,
                None,
                api_error(
                    "nao_autenticado",
                    "Sessao do portal invalida. Faca login novamente.",
                    status=401,
                ),
            )
        return int(fid), username, None

    def _portal_api_fid_and_period() -> tuple[
        int | None, int | None, int | None, ResponseReturnValue | None
    ]:
        """Resolve funcionario da sessao + mes/ano para APIs do portal."""
        from nucleo.api_response import api_error

        fid, _username, identity_error = _portal_api_identity()
        if identity_error:
            return None, None, None, identity_error
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if (
            not mes
            or not ano
            or not 1 <= int(mes) <= 12
            or not 2000 <= int(ano) <= 2100
        ):
            return (
                None,
                None,
                None,
                api_error(
                    "periodo_invalido",
                    "Informe mes (1-12) e ano validos.",
                    status=400,
                ),
            )
        return int(fid), int(mes), int(ano), None

    @app.route("/api/portal/home", methods=["GET"])
    @login_required
    def api_portal_home() -> ResponseReturnValue:
        """
        Dados da Home do portal do funcionario (JSON).
        ---
        tags:
          - Portal
        parameters:
          - name: mes
            in: query
            type: integer
            required: false
          - name: ano
            in: query
            type: integer
            required: false
        responses:
          200:
            description: Payload da home
          401:
            description: Nao autenticado
          403:
            description: Acesso negado
        """
        from nucleo.api_response import api_error

        fid, mes, ano, err = _portal_api_fid_and_period()
        if err:
            return err
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return api_error(
                "nao_encontrado", "Funcionario nao encontrado.", status=404
            )
        return jsonify(_build_portal_api_payload(context, view="home"))

    @app.route("/api/portal/mes", methods=["GET"])
    @login_required
    def api_portal_mes() -> ResponseReturnValue:
        """
        Dados do menu Mes do portal (status, espelho, avisos) em JSON.
        ---
        tags:
          - Portal
        parameters:
          - name: mes
            in: query
            type: integer
          - name: ano
            in: query
            type: integer
        responses:
          200:
            description: Payload do menu Mes
        """
        from nucleo.api_response import api_error

        fid, mes, ano, err = _portal_api_fid_and_period()
        if err:
            return err
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return api_error(
                "nao_encontrado", "Funcionario nao encontrado.", status=404
            )
        return jsonify(_build_portal_api_payload(context, view="mes"))

    @app.route("/api/portal/espelho", methods=["GET"])
    @login_required
    def api_portal_espelho() -> ResponseReturnValue:
        """
        Espelho do mes (dias, totais, ciencia, vales) em JSON.
        ---
        tags:
          - Portal
        parameters:
          - name: mes
            in: query
            type: integer
          - name: ano
            in: query
            type: integer
        responses:
          200:
            description: Espelho completo do periodo
        """
        import modelos.financeiro_model as financeiro_model
        import servicos.jornada_service as jornada_service
        from nucleo.api_response import api_error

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

        fid, mes, ano, err = _portal_api_fid_and_period()
        if err:
            return err
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return api_error(
                "nao_encontrado", "Funcionario nao encontrado.", status=404
            )

        vales = get_vales(fid, mes, ano)
        ajustes = get_ajustes(fid, mes, ano)
        fechamento = get_fechamento(fid, mes, ano) or {}
        assinatura = get_assinatura(fid, mes, ano)
        jornada = resumo_jornada_funcionario(fid, mes, ano)
        dias = _decorated_days(context.get("dias"))
        totais_context = _record(context.get("totais"))
        espelho_resumo: Record = {
            "total_horas": totais_context.get("total") or "00:00",
            "extras": totais_context.get("extras") or "00:00",
            "extras_50": totais_context.get("extras_50") or "00:00",
            "extras_100": totais_context.get("extras_100") or "00:00",
            "faltas": totais_context.get("faltas") or "00:00",
            "valor_final": context.get("valor_final_mes_formatado") or "R$ 0,00",
            "valor_final_num": context.get("valor_final_mes") or 0.0,
            "total_vales": context.get("total_vales_formatado") or "R$ 0,00",
            "total_vales_num": context.get("total_vales") or 0.0,
            "qtd_vales": len(vales),
            "qtd_ajustes": len(ajustes),
            "fechamento_status": fechamento.get("status") or "aberto",
            "jornada": _json_safe(jornada),
        }
        if not context.get("mostrar_valor_mes_portal"):
            espelho_resumo.pop("valor_final", None)
            espelho_resumo.pop("valor_final_num", None)
        dias_out: list[Record] = []
        for d in dias:
            dias_out.append(
                {
                    "data": d.get("data"),
                    "dia": d.get("dia") or d.get("dia_str"),
                    "dia_sem": d.get("dia_sem"),
                    "e1": d.get("e1"),
                    "s1": d.get("s1"),
                    "e2": d.get("e2"),
                    "s2": d.get("s2"),
                    "e3": d.get("e3"),
                    "s3": d.get("s3"),
                    "total": d.get("total"),
                    "total_min": d.get("total_min"),
                    "extras_50": d.get("extras_50"),
                    "extras_100": d.get("extras_100"),
                    "faltas": d.get("faltas"),
                    "status_dia": d.get("status_dia"),
                    "status_key": d.get("status_key"),
                    "marks_text": d.get("marks_text"),
                    "observacao": d.get("observacao") or "",
                    "is_weekend": d.get("is_weekend"),
                    "falta_t1": d.get("falta_t1"),
                    "falta_t2": d.get("falta_t2"),
                    "falta_t3": d.get("falta_t3"),
                }
            )
        return jsonify(
            {
                "ok": True,
                "view": "espelho",
                "funcionario": _record(
                    _build_portal_api_payload(context, view="mes")
                ).get("funcionario"),
                "periodo": {
                    "mes": mes,
                    "ano": ano,
                    "mes_nome": context.get("mes_nome"),
                },
                "resumo": espelho_resumo,
                "espelho_card": _json_safe(context.get("espelho_card") or {}),
                "status_fechamento_card": _json_safe(
                    context.get("status_fechamento_card") or {}
                ),
                "assinatura": _json_safe(
                    {
                        "assinado": bool(assinatura.get("assinado")),
                        "valida": bool(assinatura.get("valida")),
                        "assinado_em": str(assinatura.get("assinado_em") or "")[:19],
                        "assinado_por": assinatura.get("assinado_por") or "",
                        "autenticacao_metodo": assinatura.get("autenticacao_metodo")
                        or "",
                    }
                ),
                "dias": dias_out,
                "vales": _json_safe(vales),
                "ajustes": _json_safe(ajustes),
                "links": {
                    "espelho_html": _record(context.get("espelho_card")).get(
                        "url_espelho"
                    ),
                    "espelho_aceitar": _record(context.get("espelho_card")).get(
                        "url_espelho_aceitar"
                    ),
                    "relatorio": _record(context.get("espelho_card")).get(
                        "url_espelho_relatorio"
                    ),
                    "challenge": f"/api/relatorio/assinatura/{fid}/{mes}/{ano}/challenge",
                    "assinar": f"/api/relatorio/assinatura/{fid}/{mes}/{ano}",
                },
            }
        )

    @app.route("/api/portal/justificativas", methods=["GET", "POST"])
    @login_required
    def api_portal_justificativas() -> ResponseReturnValue:
        """
        Justificativa de ausencia com anexo — somente CLT mensalista.
        Reutiliza justificativas_ponto + fila de aprovacao do Analytics Gestao.
        """
        import re
        from pathlib import Path

        from werkzeug.utils import secure_filename

        import nucleo.field_crypto as field_crypto
        from nucleo.api_response import api_error, api_ok

        raw_fid = _session_value("funcionario_id")
        if not raw_fid:
            return api_error("apenas_funcionario", "Somente o funcionário.", status=403)
        fid = _to_int(raw_fid)
        func = get_funcionario(fid, force_all=True) or {}
        tipo = str(func.get("tipo_pagamento") or "hora").lower()
        is_clt = tipo in ("mensal", "mensalista", "clt") and not str(
            func.get("cnpj_terceirizado") or ""
        ).strip()

        svc = analytics_service
        hoje = date.today()

        if request.method == "GET":
            mes = request.args.get("mes", type=int) or hoje.month
            ano = request.args.get("ano", type=int) or hoje.year
            items = svc.listar_justificativas(mes, ano, {"funcionario_id": fid})
            return api_ok({"justificativas": _json_safe(items), "somente_clt": is_clt})

        # POST multipart ou JSON
        if request.content_type and "multipart/form-data" in (
            request.content_type or ""
        ):
            payload = dict(request.form)
            arquivo = request.files.get("anexo")
        else:
            payload = _json_object()
            arquivo = None

        data_dia = str(payload.get("data") or "").strip()
        descricao = str(payload.get("descricao") or payload.get("motivo") or "").strip()
        tipo_j = str(payload.get("tipo") or "atestado").strip() or "atestado"
        if not data_dia or len(data_dia) < 8:
            return api_error(
                "data", "Informe a data da ausência (AAAA-MM-DD).", status=400
            )
        if len(descricao) < 5:
            return api_error(
                "descricao", "Descreva o motivo (mínimo 5 caracteres).", status=400
            )

        from servicos.justificativa_service import TIPOS_AJUSTE

        if tipo_j not in TIPOS_AJUSTE and not is_clt:
            return api_error(
                "somente_clt",
                "Atestado e abono são só para CLT. Use o pedido de ajuste de horário.",
                status=403,
            )
        evidencia: dict[str, Any] = {}
        if tipo_j in TIPOS_AJUSTE:
            from servicos.ajuste_aceite_service import coletar_evidencia

            try:
                evidencia = coletar_evidencia(fid, data_dia, payload)
            except ValueError as exc:
                return api_error("identificacao", str(exc), status=400)

        anexo_path = ""
        if arquivo and arquivo.filename:
            allowed_ext = {
                "pdf",
                "jpg",
                "jpeg",
                "png",
                "webp",
                "heic",
                "doc",
                "docx",
                "xls",
                "xlsx",
                "txt",
            }
            original = secure_filename(arquivo.filename)
            ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
            if ext not in allowed_ext:
                return api_error(
                    "anexo",
                    "Tipo de arquivo não permitido (PDF/imagem/DOC).",
                    status=400,
                )
            base_dir = Path(__file__).resolve().parents[2]
            # Mesma raiz usada no Analytics Gestao
            doc_root = documentacao_root(base_dir)
            decrypt_text = cast(
                Callable[[object], str], field_crypto.decrypt_text
            )
            try:
                nome = (
                    decrypt_text(func.get("nome"))
                    if func.get("nome")
                    else f"func_{fid}"
                )
            except Exception:
                nome = str(func.get("nome") or f"func_{fid}")
            slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", nome)[:40] or f"func_{fid}"
            pasta = doc_root / f"{slug}_{fid}"
            pasta.mkdir(parents=True, exist_ok=True)
            # R-05: nome unico com criacao exclusiva e validacao do formato
            # real do conteudo, e nao apenas da extensao informada.
            from nucleo.anexos_seguranca import (
                AnexoInvalido,
                cifrar_anexo,
                nome_unico,
                permissao_restrita,
                validar_conteudo,
            )

            try:
                dest = nome_unico(pasta, ext, original)
            except AnexoInvalido as exc:
                return api_error("anexo", str(exc), status=400)
            arquivo.save(str(dest))
            try:
                validar_conteudo(dest, ext)
            except AnexoInvalido as exc:
                with contextlib.suppress(OSError):
                    dest.unlink()
                return api_error("anexo", str(exc), status=400)
            permissao_restrita(dest)
            cifrar_anexo(dest)
            try:
                anexo_path = str(dest.relative_to(base_dir))
            except ValueError:
                anexo_path = str(dest)

        horarios = payload.get("horarios") or payload
        result = svc.criar_justificativa(
            {
                "funcionario_id": fid,
                "data_fim": str(payload.get("data_fim") or ""),
                "horarios": horarios,
                "evidencia": evidencia,
                "data": data_dia,
                "tipo": tipo_j,
                "descricao": descricao,
                "status": "pendente",
                "anexo_path": anexo_path,
            },
            usuario=_session_str("username", "portal"),
        )
        # O servico pode responder com o registro criado ou com a lista do
        # periodo; ambos os formatos sao aceitos aqui.
        if isinstance(result, dict) and result.get("erro"):
            return api_error("justificativa", str(result["erro"]), status=400)
        import nucleo.database as database
        import servicos.portal_solicitacoes_service as portal_solicitacoes_service

        get_conn_receipt = cast(
            Callable[[], sqlite3.Connection], database.get_conn
        )
        create_receipt = cast(
            Callable[..., Record],
            portal_solicitacoes_service.create_receipt,
        )

        with get_conn_receipt() as receipt_conn:
            created = receipt_conn.execute(
                """
                SELECT id FROM justificativas_ponto
                WHERE funcionario_id=? AND data=? AND criado_por=?
                ORDER BY id DESC LIMIT 1
                """,
                (fid, data_dia, _session_str("username", "portal")),
            ).fetchone()
            receipt = (
                create_receipt(
                    receipt_conn,
                    tipo="justificativa",
                    referencia_id=_to_int(created["id"]),
                    funcionario_id=fid,
                )
                if created
                else {}
            )
            receipt_conn.commit()
        return api_ok(
            {
                "justificativas": _json_safe(result),
                "message": "Justificativa enviada ao RH. Aguarde aprovação.",
                "protocolo": receipt.get("protocolo", ""),
                "comprovante_token": receipt.get("token", ""),
            }
        )

    @app.route("/api/portal/vales/ciencia", methods=["GET", "POST"])
    @login_required
    def api_portal_vales_ciencia() -> ResponseReturnValue:
        """Consulta e registra a ciência individual de cada vale."""
        from modelos.ciencia_vales_model import (
            get_ciencia_vales,
            registrar_ciencia_vale,
        )
        from nucleo.api_response import api_error, api_ok

        raw_fid = _session_value("funcionario_id")
        if not raw_fid:
            return api_error("apenas_funcionario", "Somente o funcionário.", status=403)
        fid = _to_int(raw_fid)
        hoje = date.today()
        if request.method == "GET":
            mes = request.args.get("mes", type=int) or hoje.month
            ano = request.args.get("ano", type=int) or hoje.year
            return api_ok({"ciencia": get_ciencia_vales(fid, mes, ano)})
        payload = _json_object()
        mes = _to_int(payload.get("mes"), hoje.month)
        ano = _to_int(payload.get("ano"), hoje.year)
        vale_id = _to_int(payload.get("vale_id"))
        if vale_id <= 0:
            return api_error("vale_id", "Informe o vale que está sendo aceito.", status=400)
        if payload.get("aceito") not in (True, 1, "1", "true", "True", "sim", "on"):
            return api_error("termo", "Confirme a ciência deste vale.", status=400)
        try:
            item = registrar_ciencia_vale(
                fid,
                vale_id,
                mes,
                ano,
                assinado_por=session.get("username") or "",
                termo_versao=str(payload.get("termo_versao") or "vale-2.0"),
                observacao=str(payload.get("observacao") or "Ciência individual no portal"),
            )
        except ValueError as exc:
            return api_error("validacao", str(exc), status=400)
        return api_ok({"ciencia": item, "message": "Ciência deste vale registrada."})

    @app.route("/api/portal/banco-horas", methods=["GET"])
    @login_required
    def api_portal_banco_horas() -> ResponseReturnValue:
        """
        Banco de horas do colaborador (saldo acumulado, validade CLT, extrato).
        So retorna dados se banco_horas_ativo no cadastro.
        ---
        tags:
          - Portal
        parameters:
          - name: mes
            in: query
            type: integer
          - name: ano
            in: query
            type: integer
        responses:
          200:
            description: Extrato e saldo do banco de horas
        """
        from nucleo.api_response import api_ok
        from servicos.banco_horas_service import calcular_banco_horas

        fid, mes, ano, err = _portal_api_fid_and_period()
        if err:
            return err
        data = calcular_banco_horas(fid, mes, ano)
        if not data.get("ativo"):
            return api_ok(
                {
                    "ativo": False,
                    "message": "Banco de horas não está ativo para este funcionário.",
                    "politica": data.get("politica"),
                }
            )
        return api_ok({"banco_horas": _json_safe(data)})

    @app.route("/api/portal/perfil", methods=["GET"])
    @login_required
    def api_portal_perfil() -> ResponseReturnValue:
        """
        Perfil somente leitura do funcionario logado (historico, vales, projecao).
        ---
        tags:
          - Portal
        responses:
          200:
            description: Perfil e historico anual
        """
        from nucleo.api_response import api_error

        fid, mes, ano, err = _portal_api_fid_and_period()
        if err:
            return err
        profile = _build_profile_readonly_context(fid)
        if not profile:
            return api_error(
                "nao_encontrado", "Funcionario nao encontrado.", status=404
            )
        func = _record(profile.get("func"))
        func_pub: Record = {
            "id": func.get("id"),
            "nome": func.get("nome"),
            "cargo": func.get("cargo"),
            "departamento": func.get("departamento") or func.get("setor"),
            "status": func.get("status"),
            "tipo_pagamento": func.get("tipo_pagamento"),
            "data_admissao": func.get("data_admissao"),
            "relogio_id": func.get("relogio_id"),
            "cpf": func.get("cpf"),  # ja mascarado/criptografado conforme model
            "cnpj_terceirizado": func.get("cnpj_terceirizado"),
            "pix": func.get("pix"),
            "valor_hora": func.get("valor_hora"),
            "salario_mensal": func.get("salario_mensal"),
            "carga_horaria": func.get("carga_horaria"),
            "carga_horaria_mensal": func.get("carga_horaria_mensal"),
            "assinatura_digital_ativa": _to_int(
                func.get("assinatura_digital_ativa")
            ),
            "banco_horas_ativo": _to_int(func.get("banco_horas_ativo")),
        }
        return jsonify(
            {
                "ok": True,
                "view": "perfil",
                "ano_atual": profile.get("ano_atual"),
                "periodo_ref": {"mes": mes, "ano": ano},
                "funcionario": _json_safe(func_pub),
                "historico": _json_safe(profile.get("historico") or []),
                "vales_por_mes": _json_safe(profile.get("vales_por_mes") or []),
                "projecao_pagamento": _json_safe(profile.get("projecao_pagamento")),
            }
        )

    @app.route("/api/portal/onboarding", methods=["GET", "POST"])
    @login_required
    def api_portal_onboarding() -> ResponseReturnValue:
        """Consulta ou registra a decisao do guia de primeira entrada."""
        from modelos.portal_onboarding_model import (
            obter_estado_onboarding,
            registrar_decisao_onboarding,
        )
        from nucleo.api_response import api_error, api_ok

        fid, username, identity_error = _portal_api_identity()
        if identity_error:
            return identity_error

        if request.method == "GET":
            return api_ok({"onboarding": obter_estado_onboarding(username, fid)})

        payload = _json_object()
        action = str(payload.get("acao") or "").strip().lower()
        status_por_acao = {"concluir": "concluido", "pular": "pulado"}
        status = status_por_acao.get(action)
        if not status:
            return api_error(
                "acao_invalida",
                "Use a acao concluir ou pular.",
                status=400,
            )
        try:
            row = registrar_decisao_onboarding(username, fid, status)
        except ValueError as exc:
            return api_error("dados_invalidos", str(exc), status=400)

        log_acao(
            username,
            "PORTAL_ONBOARDING_" + status.upper(),
            "portal_onboarding",
            registro_id=row.get("id"),
            detalhes={
                "funcionario_id": int(fid),
                "status": status,
            },
        )
        return api_ok({"onboarding": obter_estado_onboarding(username, fid)})

    # As referencias explicitas documentam os handlers registrados pelos
    # decorators Flask e permitem que a analise strict reconheca o uso.
    _route_handlers = (
        api_portal_home,
        api_portal_mes,
        api_portal_espelho,
        api_portal_justificativas,
        api_portal_vales_ciencia,
        api_portal_banco_horas,
        api_portal_perfil,
        api_portal_onboarding,
    )
