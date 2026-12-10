import base64
import contextlib
import ipaddress
import json
import secrets
from datetime import datetime
from io import BytesIO
from typing import Any, cast

from flask import jsonify, make_response, render_template, request, send_file, session

from modelos.assinatura_model import (
    assinar_espelho,
    get_assinatura,
    get_assinatura_foto_record,
    ler_foto_assinatura,
    listar_logs_aceite_espelho,
    listar_status_aceites_espelho,
)
from modelos.contestacao_model import (
    listar_contestacoes,
    tratar_contestacao,
)
from modelos.empresa_model import get_empresa
from modelos.financeiro_model import (
    fechamento_aceite_liberado,
    get_ajustes,
    get_fechamento,
    liberar_fechamento_aceite,
    marcar_fechamento_pago,
    proximo_mes,
    revogar_fechamento_aceite,
    transferir_saldo_proximo_mes,
)
from modelos.funcionarios_model import get_funcionario, get_funcionarios
from modelos.usuarios_model import RELATORIOS_ACEITE_FOTO_VIEW_PERMISSION
from modelos.vales_model import get_vales
from nucleo.auth import (
    access_denied,
    has_current_permission,
    has_permission,
    is_super_admin,
    login_required,
)
from nucleo.signature_photo_crypto import SignaturePhotoError
from nucleo.utils import fmt_brl, row_to_dict, rows_to_list
from servicos import ponto_service
from servicos.fechamento_guiado_service import (
    atualizar_etapa_fechamento,
    finalizar_fechamento_guiado,
    obter_fechamento_guiado,
    reabrir_fechamento_guiado,
)
from servicos.fechamento_pacote_service import (
    gerar_export_contabil,
    gerar_pacote_fechamento_mensal,
)
from servicos.jornada_service import resumo_jornada_funcionario
from servicos.push_notification_service import notify_contestacao_atualizada

_ACEITE_LOG_MOTIVO_MAX_CHARS = 500


def _normalizar_ip_publico(value: Any):
    """Retorna somente um IP global valido; descarta loopback, rede local e proxy."""
    raw = str(value or "").strip().strip("[]")
    if not raw:
        return ""
    try:
        parsed = ipaddress.ip_address(raw)
    except ValueError:
        return ""
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
        parsed = parsed.ipv4_mapped
    return parsed.compressed if parsed.is_global else ""


def _primeiro_ip_publico(*values: Any):
    for value in values:
        normalized = _normalizar_ip_publico(value)
        if normalized:
            return normalized
    return ""


def _normalizar_motivo_log_aceite(detalhes: Any):
    """Extrai uma mensagem curta e segura do JSON de auditoria do aceite."""
    if not detalhes:
        return ""
    payload = detalhes
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (TypeError, ValueError):
            return ""
    if not isinstance(payload, dict):
        return ""
    payload_map = cast(dict[str, Any], payload)

    motivo = payload_map.get("erro") or payload_map.get("motivo") or ""
    if not isinstance(motivo, str):
        return ""
    # Remove controles, normaliza quebras/espaços e evita respostas excessivas.
    legivel = "".join(ch for ch in motivo if ch.isprintable() or ch.isspace())
    return " ".join(legivel.split())[:_ACEITE_LOG_MOTIVO_MAX_CHARS]


def init_relatorios_routes(app: Any):
    def _ip_publico_observado():
        """
        Confia nos cabecalhos de origem somente quando a conexao imediata veio
        de um proxy explicitamente confiavel (cloudflared local em producao).
        """
        proxy_original = cast(
            dict[str, Any], request.environ.get("werkzeug.proxy_fix.orig") or {}
        )
        peer_ip = (
            str(proxy_original.get("REMOTE_ADDR") or "").strip()
        ) or str(request.remote_addr or "").strip()
        trusted_proxies = {
            str(item or "").strip()
            for item in app.config.get("TRUSTED_PROXY_IPS", set())
            if str(item or "").strip()
        }

        if peer_ip in trusted_proxies:
            forwarded_for = (
                request.headers.get("X-Forwarded-For") or ""
            ).split(",", 1)[0].strip()
            return _primeiro_ip_publico(
                request.headers.get("CF-Connecting-IP"),
                request.headers.get("True-Client-IP"),
                forwarded_for,
                request.remote_addr,
            )

        return _normalizar_ip_publico(request.remote_addr)

    def _can_view_all_reports():
        return (
            is_super_admin()
            or has_permission("relatorios.view")
            or has_permission("relatorios.close")
            or has_permission("fechamento.manage")
        )

    def _can_close_reports():
        return (
            is_super_admin()
            or has_permission("relatorios.close")
            or has_permission("fechamento.manage")
        )

    def _can_manage_guided_closing():
        return has_permission("fechamento.manage") or has_permission("relatorios.close")

    def _is_employee_self_access():
        return bool(session.get("funcionario_id") and session.get("role") != "admin")

    def _can_access_report(fid: Any):
        return _can_view_all_reports() or (
            _is_employee_self_access() and session.get("funcionario_id") == fid
        )

    def _can_sign_report(fid: Any):
        return _is_employee_self_access() and session.get("funcionario_id") == fid

    def _b64url_encode(raw: Any):
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    def _assinatura_session_key(fid: Any, mes: Any, ano: Any):
        return f"assinatura_espelho_challenge:{int(fid)}:{int(mes)}:{int(ano)}"

    def _validar_autenticacao_aparelho(
        payload: Any, fid: Any, mes: Any, ano: Any
    ) -> dict[str, Any]:
        payload_map = cast(dict[str, Any], payload)
        autenticacao_value: Any = (
            payload_map.get("autenticacao_aparelho")
            or payload_map.get("authenticator")
            or {}
        )
        autenticacao = cast(dict[str, Any], autenticacao_value)
        expected_challenge = session.pop(_assinatura_session_key(fid, mes, ano), None)
        if not expected_challenge:
            raise ValueError(
                "Autenticacao do aparelho obrigatoria. Abra o aceite novamente."
            )

        # O aceite comprova sessao, desafio de uso unico e identidade facial.
        # Nao e apresentado como WebAuthn porque nao ha credencial publica
        # registrada neste fluxo.
        auth_type = str(
            autenticacao.get("type") or autenticacao.get("tipo") or ""
        ).strip()
        if auth_type in {
            "session_challenge",
            "session_fallback",
            "mobile_fallback",
        }:
            if autenticacao.get("challenge") != expected_challenge:
                raise ValueError("Autenticacao do aparelho expirada ou invalida.")
            if not payload_map.get("foto_data_url"):
                raise ValueError("Foto facial obrigatoria para o aceite.")
            return {
                "tipo": "session_challenge",
                "credential_id": "",
                "client_data": {
                    "type": "session_challenge",
                    "challenge": expected_challenge,
                    "motivo": str(autenticacao.get("motivo") or "")[:240],
                },
                "raw_id": "",
            }

        raise ValueError(
            "Aceite exige sessão autenticada, desafio de uso único e foto facial."
        )

    def _calcular_financeiro_relatorio(
        fid: Any, mes: Any, ano: Any, force_all: Any = False
    ) -> dict[str, Any] | None:
        func = row_to_dict(get_funcionario(fid, force_all=force_all))
        if func is None:
            return None
        days = ponto_service.build_ponto_days(fid, mes, ano, force_all=force_all)
        vales = rows_to_list(get_vales(fid, mes, ano, force_all=force_all))
        ajustes = get_ajustes(fid, mes, ano)
        t_vales = sum(float(v["valor"]) for v in vales)
        t_ajustes = sum(
            (
                float(a["valor"] or 0)
                if a.get("tipo") == "credito"
                else -float(a["valor"] or 0)
            )
            for a in ajustes
            if a is not None
        )
        t_min = sum(d["total_min"] for d in days)
        ext_50 = sum(d["extras_50_min"] for d in days)
        ext_100 = sum(d["extras_100_min"] for d in days)
        falt = sum(d["faltas_min"] for d in days)

        if (func.get("tipo_pagamento") or "hora") == "mensal":
            v_hora = float(func.get("salario_mensal") or 0) / float(
                func.get("carga_horaria_mensal") or 220.0
            )
            p50 = (ext_50 / 60.0) * v_hora * 1.5
            p100 = (ext_100 / 60.0) * v_hora * 2.0
            df = (falt / 60.0) * v_hora
            vb = float(func.get("salario_mensal") or 0) + p50 + p100 - df
        else:
            p50, p100, df = 0, 0, 0
            vb = (t_min / 60.0) * float(func.get("valor_hora") or 0)

        return {
            "func": func,
            "days": days,
            "vales": vales,
            "ajustes": ajustes,
            "total_vales": t_vales,
            "total_ajustes": t_ajustes,
            "total_min": t_min,
            "extras_50_min": ext_50,
            "extras_100_min": ext_100,
            "faltas_min": falt,
            "pagamento_ext_50": p50,
            "pagamento_ext_100": p100,
            "desconto_faltas": df,
            "valor_bruto": vb,
            "valor_final": vb - t_vales + t_ajustes,
        }

    @app.route("/relatorios")
    @login_required
    def relatorios():
        if not _can_view_all_reports() and not _is_employee_self_access():
            return access_denied()
        if _can_view_all_reports():
            # Select de relatorio: somente ativos (inativos nao precisam de lancamento rotineiro)
            funcs = rows_to_list(get_funcionarios(apenas_ativos=True, force_all=True))
        else:
            fid = session.get("funcionario_id")
            func = get_funcionario(fid) if fid else None
            funcs = [row_to_dict(func)] if func else []
        return render_template(
            "relatorios.html",
            active="relatorios",
            funcionarios=funcs,
            empresa=get_empresa(),
            can_close_reports=_can_close_reports(),
            can_manage_guided_closing=_can_manage_guided_closing(),
        )

    @app.route("/relatorios/fechamento")
    @login_required
    def relatorios_fechamento_guiado():
        if not _can_manage_guided_closing():
            return access_denied()
        mes = request.args.get("mes", type=int) or datetime.now().month
        ano = request.args.get("ano", type=int) or datetime.now().year
        try:
            fechamento = obter_fechamento_guiado(mes, ano)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return render_template(
            "fechamento_guiado.html",
            active="fechamento_guiado",
            fechamento=fechamento,
        )

    @app.route("/relatorio/imprimir/<int:fid>/<int:mes>/<int:ano>")
    @login_required
    def relatorio_imprimir(fid: Any, mes: Any, ano: Any):
        if not _can_access_report(fid):
            return access_denied()
        # Mesmo relatorio mensal oficial, na mesma WebView do APK (sem target=_blank)
        force_all = _can_view_all_reports()
        dados = _calcular_financeiro_relatorio(fid, mes, ano, force_all=force_all)
        if not dados:
            return "Funcionário não encontrado", 404

        def fmt_hms(m: Any):
            return f"{int(m)//60:02d}:{int(m)%60:02d}" if m > 0 else "00:00"

        meses = [
            "",
            "JAN",
            "FEV",
            "MAR",
            "ABR",
            "MAI",
            "JUN",
            "JUL",
            "AGO",
            "SET",
            "OUT",
            "NOV",
            "DEZ",
        ]
        fechamento = get_fechamento(fid, mes, ano)
        aceite_liberado = bool(
            fechamento and fechamento.get("aceite_liberado_em")
        )
        assinatura = cast(dict[str, Any], get_assinatura(fid, mes, ano))
        assinatura_dispositivo: dict[str, Any] = {}
        dispositivo_raw = (assinatura or {}).get("dispositivo_info") or ""
        if dispositivo_raw:
            try:
                parsed: Any = (
                    json.loads(dispositivo_raw)
                    if isinstance(dispositivo_raw, str)
                    else dict(cast(dict[Any, Any], dispositivo_raw))
                )
            except Exception as exc:
                # L3: log detalhado do erro (mensagem ao usuario preservada).
                from nucleo.error_logger import log_exception
                log_exception(exc, {"origem": "relatorios", "etapa": "parse_dispositivo"})
                parsed = {}
            if isinstance(parsed, dict):
                assinatura_dispositivo = cast(dict[str, Any], parsed)
                assinatura_dispositivo["ip_origem_publico"] = _primeiro_ip_publico(
                    assinatura_dispositivo.get("ip_origem_publico"),
                    assinatura_dispositivo.get("ip_publico"),
                    assinatura.get("ip_address"),
                )
                assinatura_dispositivo.setdefault(
                    "modelo",
                    assinatura_dispositivo.get("modelo")
                    or assinatura_dispositivo.get("device_model")
                    or "",
                )
                gps_value = assinatura_dispositivo.get("gps")
                if gps_value is not None and not isinstance(gps_value, dict):
                    assinatura_dispositivo["gps"] = {
                        "raw": str(gps_value)[:200]
                    }
        jornada = resumo_jornada_funcionario(fid, mes, ano, force_all=force_all)
        mes_destino, ano_destino = proximo_mes(mes, ano)
        portal_employee = (
            _is_employee_self_access() and session.get("funcionario_id") == fid
        )
        return render_template(
            "relatorio_unified.html",
            func=dados["func"],
            days=dados["days"],
            vales=dados["vales"],
            ajustes=dados["ajustes"],
            total_ajustes=dados["total_ajustes"],
            fechamento=fechamento,
            assinatura=assinatura,
            jornada=jornada,
            mes_destino=mes_destino,
            ano_destino=ano_destino,
            empresa=get_empresa(),
            mes=mes,
            ano=ano,
            mes_abrev=meses[mes],
            total_horas_fmt=fmt_hms(dados["total_min"]),
            extras_50_fmt=fmt_hms(dados["extras_50_min"]),
            extras_100_fmt=fmt_hms(dados["extras_100_min"]),
            faltas_fmt=fmt_hms(dados["faltas_min"]),
            salario_base=float(dados["func"].get("salario_mensal") or 0),
            pagamento_ext_50=dados["pagamento_ext_50"],
            pagamento_ext_100=dados["pagamento_ext_100"],
            desconto_faltas=dados["desconto_faltas"],
            valor_bruto=dados["valor_bruto"],
            valor_final=dados["valor_final"],
            fmt_brl=fmt_brl,
            can_close_reports=_can_close_reports() and not portal_employee,
            can_sign_report=_can_sign_report(fid) and aceite_liberado,
            aceite_liberado=aceite_liberado,
            aceite_liberado_em=(
                fechamento.get("aceite_liberado_em") if fechamento else ""
            ),
            aceite_liberado_por=(
                fechamento.get("aceite_liberado_por") if fechamento else ""
            ),
            portal_employee=portal_employee,
            auto_aceitar=request.args.get("aceitar") in ("1", "true", "yes"),
            assinatura_dispositivo=assinatura_dispositivo,
        )

    @app.route(
        "/api/relatorio/fechamento/<int:fid>/<int:mes>/<int:ano>/pago", methods=["POST"]
    )
    @login_required
    def api_relatorio_marcar_pago(fid: Any, mes: Any, ano: Any):
        if not _can_close_reports():
            return access_denied()
        dados = _calcular_financeiro_relatorio(fid, mes, ano, force_all=True)
        if not dados:
            return jsonify({"error": "Funcionário não encontrado"}), 404
        try:
            fechamento = marcar_fechamento_pago(
                fid,
                mes,
                ano,
                dados["valor_final"],
                usuario=session.get("username", "desconhecido"),
                observacao="Fechamento marcado como pago pelo relatório.",
            )
        except PermissionError:
            return access_denied()
        return jsonify({"ok": True, "fechamento": fechamento})

    @app.route(
        "/api/relatorio/fechamento/<int:fid>/<int:mes>/<int:ano>/liberar-aceite",
        methods=["POST"],
    )
    @login_required
    def api_relatorio_liberar_aceite(fid: Any, mes: Any, ano: Any):
        if not _can_close_reports():
            return access_denied()
        dados = _calcular_financeiro_relatorio(fid, mes, ano, force_all=True)
        if not dados:
            return jsonify({"error": "Funcionário não encontrado"}), 404
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            fechamento = liberar_fechamento_aceite(
                fid,
                mes,
                ano,
                dados["valor_final"],
                usuario=session.get("username", "desconhecido"),
                observacao=str(payload.get("observacao") or "").strip(),
            )
        except PermissionError:
            return access_denied()
        return jsonify({"ok": True, "fechamento": fechamento})

    @app.route(
        "/api/relatorio/fechamento/<int:fid>/<int:mes>/<int:ano>/revogar-aceite",
        methods=["POST"],
    )
    @login_required
    def api_relatorio_revogar_aceite(fid: Any, mes: Any, ano: Any):
        if not _can_close_reports():
            return access_denied()
        if not get_funcionario(fid):
            return jsonify({"error": "Funcionário não encontrado"}), 404

        assinatura = cast(dict[str, Any], get_assinatura(fid, mes, ano))
        if assinatura.get("assinado"):
            return (
                jsonify(
                    {
                        "error": (
                            "O funcionário já aceitou este espelho. "
                            "A liberação não pode ser desfeita."
                        )
                    }
                ),
                409,
            )

        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            fechamento = revogar_fechamento_aceite(
                fid,
                mes,
                ano,
                usuario=session.get("username", "desconhecido"),
                observacao=str(payload.get("observacao") or "").strip(),
            )
        except PermissionError:
            return access_denied()
        if not fechamento:
            return jsonify({"error": "Este espelho não está liberado para aceite."}), 409
        return jsonify({"ok": True, "fechamento": fechamento})

    @app.route(
        "/api/relatorio/fechamento/<int:fid>/<int:mes>/<int:ano>/transferir",
        methods=["POST"],
    )
    @login_required
    def api_relatorio_transferir(fid: Any, mes: Any, ano: Any):
        if not _can_close_reports():
            return access_denied()
        dados = _calcular_financeiro_relatorio(fid, mes, ano, force_all=True)
        if not dados:
            return jsonify({"error": "Funcionário não encontrado"}), 404
        try:
            fechamento, ajuste = transferir_saldo_proximo_mes(
                fid,
                mes,
                ano,
                dados["valor_final"],
                usuario=session.get("username", "desconhecido"),
            )
        except PermissionError:
            return access_denied()
        return jsonify({"ok": True, "fechamento": fechamento, "ajuste": ajuste})

    @app.route(
        "/api/relatorio/assinatura/<int:fid>/<int:mes>/<int:ano>", methods=["POST"]
    )
    @login_required
    def api_relatorio_assinar(fid: Any, mes: Any, ano: Any):
        if not _can_sign_report(fid):
            return access_denied()
        if not get_funcionario(fid):
            return jsonify({"error": "Funcionário não encontrado"}), 404
        if not fechamento_aceite_liberado(fid, mes, ano):
            return jsonify({"error": "Aceite ainda não liberado pelo RH."}), 403
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            autenticacao = _validar_autenticacao_aparelho(payload, fid, mes, ano)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        auth_metodo = "session_challenge_mais_foto_biometrica"
        dispositivo_value: Any = (
            payload.get("dispositivo") or payload.get("dispositivo_info") or {}
        )
        if not isinstance(dispositivo_value, dict):
            dispositivo_info: dict[str, Any] = {
                "raw": str(dispositivo_value)[:500]
            }
        else:
            dispositivo_info = cast(dict[str, Any], dispositivo_value)
        ip_publico = _ip_publico_observado()
        dispositivo_info = {
            **dispositivo_info,
            "ip_publico": ip_publico,
            "ip_origem_publico": ip_publico,
            "ip_conexao_servidor": request.remote_addr or "",
            "user_agent_servidor": (request.headers.get("User-Agent") or "")[:400],
            "accept_language": (request.headers.get("Accept-Language") or "")[:120],
        }
        termo_aceito = payload.get("termo_aceito") in (
            True,
            1,
            "1",
            "true",
            "True",
            "on",
            "yes",
            "sim",
        )
        termo_versao = str(payload.get("termo_versao") or "").strip()
        try:
            assinatura = assinar_espelho(
                fid,
                mes,
                ano,
                usuario=session.get("username", "desconhecido"),
                role=session.get("role", ""),
                ip_address=ip_publico,
                user_agent=request.headers.get("User-Agent", ""),
                observacao=payload.get("observacao", ""),
                autenticacao_metodo=auth_metodo,
                autenticacao_payload=autenticacao,
                foto_data_url=payload.get("foto_data_url", ""),
                dispositivo_info=dispositivo_info,
                termo_aceito=termo_aceito,
                termo_versao=termo_versao,
            )
        except ValueError as exc:
            with contextlib.suppress(Exception):
                from modelos.assinatura_model import registrar_log_aceite_espelho

                registrar_log_aceite_espelho(
                    funcionario_id=fid,
                    mes=mes,
                    ano=ano,
                    evento="ACEITE_FALHA",
                    status="erro",
                    assinado_por=session.get("username", ""),
                    ip_address=ip_publico,
                    user_agent=request.headers.get("User-Agent", ""),
                    autenticacao_metodo=auth_metodo,
                    dispositivo_info=dispositivo_info,
                    detalhes={"erro": str(exc)},
                )
            return jsonify({"error": str(exc)}), 400
        except SignaturePhotoError:
            with contextlib.suppress(Exception):
                from modelos.assinatura_model import registrar_log_aceite_espelho

                registrar_log_aceite_espelho(
                    funcionario_id=fid,
                    mes=mes,
                    ano=ano,
                    evento="ACEITE_FALHA",
                    status="armazenamento_indisponivel",
                    assinado_por=session.get("username", ""),
                    ip_address=ip_publico,
                    user_agent=request.headers.get("User-Agent", ""),
                    autenticacao_metodo=auth_metodo,
                    dispositivo_info=dispositivo_info,
                    detalhes={"erro": "armazenamento_facial_indisponivel"},
                )
            return jsonify(
                {"error": "Nao foi possivel proteger a foto agora. Tente novamente."}
            ), 503
        assinatura_publica = dict(assinatura)
        assinatura_publica.pop("foto_path", None)
        assinatura_publica.pop("foto_hash", None)
        return jsonify({"ok": True, "assinatura": assinatura_publica})

    @app.route("/api/relatorio/termo-ciencia", methods=["GET"])
    @login_required
    def api_relatorio_termo_ciencia():
        """Termo de ciencia vigente (texto + versao) para o aceite do espelho."""
        from servicos.termo_ciencia_service import get_termo_ciencia

        return jsonify({"ok": True, "termo": get_termo_ciencia()})

    @app.route(
        "/api/relatorio/assinatura/<int:fid>/<int:mes>/<int:ano>/challenge",
        methods=["GET"],
    )
    @login_required
    def api_relatorio_assinatura_challenge(fid: Any, mes: Any, ano: Any):
        if not _can_sign_report(fid):
            return access_denied()
        func = get_funcionario(fid)
        if not func:
            return jsonify({"error": "Funcionário não encontrado"}), 404
        if not fechamento_aceite_liberado(fid, mes, ano):
            return jsonify({"error": "Aceite ainda não liberado pelo RH."}), 403
        challenge = _b64url_encode(secrets.token_bytes(32))
        session[_assinatura_session_key(fid, mes, ano)] = challenge
        return jsonify(
            {
                "ok": True,
                "challenge": challenge,
                "rp_name": "Folha de Ponto",
                "user_id": _b64url_encode(f"funcionario:{fid}".encode()),
                "user_name": session.get("username") or str(fid),
                "display_name": func.get("nome") or session.get("username") or str(fid),
                "timeout": 60000,
                "metodo": "session_challenge_mais_foto_biometrica",
            }
        )

    def _can_view_aceites_eletronicos():
        return (
            session.get("role") == "admin"
            or has_permission("relatorios.view")
            or has_permission("relatorios.close")
            or has_permission("fechamento.manage")
        )

    def _can_view_assinatura_foto():
        return is_super_admin() or has_current_permission(
            RELATORIOS_ACEITE_FOTO_VIEW_PERMISSION
        )

    def _audit_assinatura_foto(
        assinatura: dict[str, Any],
        *,
        status: str,
    ) -> bool:
        from modelos.auditoria_model import log_acao

        return bool(
            log_acao(
                str(session.get("username") or "desconhecido"),
                "VISUALIZACAO_FOTO_ACEITE",
                "assinaturas_espelho_ponto",
                registro_id=int(assinatura.get("id") or 0) or None,
                detalhes={
                    "funcionario_id": int(assinatura.get("funcionario_id") or 0),
                    "mes": int(assinatura.get("mes") or 0),
                    "ano": int(assinatura.get("ano") or 0),
                    "status": str(status or "indefinido")[:40],
                },
                raise_on_error=True,
            )
        )

    @app.route("/aceites-eletronicos")
    @login_required
    def aceites_eletronicos_page():
        """Painel RH: ciencia digital / aceite do espelho por funcionario e mes."""
        if not _can_view_aceites_eletronicos():
            return access_denied(
                "O usuário não tem permissão para isso",
                detail="Contate o setor de RH/Admin para obter acesso.",
            )
        hoje = datetime.now()
        mes = request.args.get("mes", type=int) or hoje.month
        ano = request.args.get("ano", type=int) or hoje.year
        if not 1 <= int(mes) <= 12 or not 2000 <= int(ano) <= 2100:
            mes, ano = hoje.month, hoje.year
        return render_template(
            "aceites_eletronicos.html",
            active="aceites_eletronicos",
            mes=int(mes),
            ano=int(ano),
        )

    @app.route("/api/relatorio/aceites-eletronicos", methods=["GET"])
    @login_required
    def api_relatorio_aceites_eletronicos():
        if not _can_view_aceites_eletronicos():
            return access_denied()
        hoje = datetime.now()
        mes = request.args.get("mes", type=int) or hoje.month
        ano = request.args.get("ano", type=int) or hoje.year
        if not 1 <= int(mes) <= 12 or not 2000 <= int(ano) <= 2100:
            return jsonify({"error": "Periodo invalido"}), 400
        apenas = request.args.get("apenas_obrigatorios", "1") not in (
            "0",
            "false",
            "no",
        )
        dados = cast(
            dict[str, Any],
            listar_status_aceites_espelho(mes, ano, apenas_obrigatorios=apenas),
        )
        logs = listar_logs_aceite_espelho(mes=mes, ano=ano, limit=40)
        can_view_photo = _can_view_assinatura_foto()
        for raw_item in cast(list[dict[str, Any]], dados.get("itens") or []):
            raw_item.pop("foto_path", None)
            raw_item.pop("foto_hash", None)
            if not can_view_photo:
                raw_item["url_foto"] = ""
        # Enriquece logs com nome quando possivel
        dados_itens = cast(list[dict[str, Any]], dados["itens"])
        nomes = {int(i["funcionario_id"]): i["nome"] for i in dados_itens}
        logs_out: list[dict[str, Any]] = []
        for log in logs:
            item = dict(log)
            fid = int(item.get("funcionario_id") or 0)
            item["nome"] = nomes.get(fid) or f"#{fid}"
            item["assinado_em"] = (
                item.get("assinado_em") or item.get("criado_em") or ""
            )[:19]
            item["motivo"] = _normalizar_motivo_log_aceite(item.get("detalhes"))
            item.pop("foto_path", None)
            item.pop("foto_hash", None)
            logs_out.append(item)
        return jsonify({"ok": True, **dados, "logs": logs_out})

    @app.route(
        "/api/relatorio/assinatura/<int:fid>/<int:mes>/<int:ano>/foto", methods=["GET"]
    )
    @login_required
    def api_relatorio_assinatura_foto(fid: Any, mes: Any, ano: Any):
        """Foto facial do aceite — somente RH/admin."""
        if not _can_view_assinatura_foto():
            return access_denied()
        assinatura = get_assinatura_foto_record(fid, mes, ano)
        if not assinatura:
            return jsonify({"error": "Aceite nao encontrado"}), 404
        try:
            photo = ler_foto_assinatura(assinatura)
        except SignaturePhotoError:
            with contextlib.suppress(Exception):
                _audit_assinatura_foto(assinatura, status="integridade_falhou")
            return jsonify(
                {"error": "Foto temporariamente indisponivel. Acione o suporte."}
            ), 503
        if photo is None:
            return jsonify({"error": "Foto nao disponivel"}), 404
        try:
            if not _audit_assinatura_foto(assinatura, status="entregue"):
                raise RuntimeError("Auditoria recusou a visualizacao da foto.")
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "relatorios", "etapa": "auditoria_foto"})
            return jsonify(
                {"error": "Foto indisponivel porque a auditoria nao respondeu."}
            ), 503
        response = send_file(
            BytesIO(photo.data),
            mimetype=photo.mimetype,
            max_age=0,
            conditional=False,
            etag=False,
        )
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return response

    @app.route("/api/relatorio/fechamento/pacote", methods=["GET"])
    @login_required
    def api_relatorio_pacote_fechamento():
        if not _can_close_reports():
            return access_denied()
        try:
            mes = request.args.get("mes", type=int)
            ano = request.args.get("ano", type=int)
            if not mes or not ano:
                raise ValueError("Informe mes e ano.")
            pacote = gerar_pacote_fechamento_mensal(mes, ano, force_all=True)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        response = make_response(pacote["content"])
        response.headers["Content-Type"] = "application/zip"
        response.headers["Content-Disposition"] = (
            f"attachment;filename={pacote['filename']}"
        )
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        return response

    @app.route("/api/relatorio/fechamento-guiado", methods=["GET"])
    @login_required
    def api_relatorio_fechamento_guiado():
        if not _can_manage_guided_closing():
            return access_denied()
        try:
            mes = request.args.get("mes", type=int)
            ano = request.args.get("ano", type=int)
            if not mes or not ano:
                raise ValueError("Informe mes e ano.")
            return jsonify(
                {"ok": True, "fechamento": obter_fechamento_guiado(mes, ano)}
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/relatorio/fechamento-guiado/etapa", methods=["PUT"])
    @login_required
    def api_relatorio_fechamento_guiado_etapa():
        if not _can_manage_guided_closing():
            return access_denied()
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            fechamento = atualizar_etapa_fechamento(
                payload.get("mes"),
                payload.get("ano"),
                str(payload.get("etapa_key") or ""),
                payload.get("status"),
                comentario=payload.get("comentario", ""),
                usuario=session.get("username", "system"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"ok": True, "fechamento": fechamento})

    @app.route("/api/relatorio/fechamento-guiado/finalizar", methods=["POST"])
    @login_required
    def api_relatorio_fechamento_guiado_finalizar():
        if not _can_manage_guided_closing():
            return access_denied()
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            fechamento = finalizar_fechamento_guiado(
                payload.get("mes"),
                payload.get("ano"),
                usuario=session.get("username", "system"),
                observacao=payload.get("observacao", ""),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"ok": True, "fechamento": fechamento})

    @app.route("/api/relatorio/fechamento-guiado/reabrir", methods=["POST"])
    @login_required
    def api_relatorio_fechamento_guiado_reabrir():
        if not _can_manage_guided_closing():
            return access_denied()
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            fechamento = reabrir_fechamento_guiado(
                payload.get("mes"),
                payload.get("ano"),
                usuario=session.get("username", "system"),
                observacao=payload.get("observacao", ""),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"ok": True, "fechamento": fechamento})

    @app.route("/api/relatorio/fechamento/pacote-rh", methods=["GET"])
    @login_required
    def api_relatorio_pacote_rh():
        """ZIP: export contabil + ciencia + contestacoes do mes."""
        from io import BytesIO

        from flask import send_file

        from servicos.pacote_rh_service import gerar_pacote_rh_mes

        if not (
            session.get("role") == "admin"
            or has_permission("relatorios.view")
            or has_permission("relatorios.close")
            or has_permission("fechamento.manage")
        ):
            return access_denied()
        try:
            mes = request.args.get("mes", type=int)
            ano = request.args.get("ano", type=int)
            if not mes or not ano:
                raise ValueError("Informe mes e ano.")
            pacote = gerar_pacote_rh_mes(mes, ano)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "relatorios", "etapa": "pacote_rh"})
            return jsonify({"error": f"Falha ao gerar pacote: {exc}"}), 500
        data = pacote["data"]
        content_type = pacote["content_type"]
        filename = pacote["filename"]
        if not isinstance(data, bytes):
            return jsonify({"error": "Pacote RH retornou conteudo invalido."}), 500
        if not isinstance(content_type, str) or not isinstance(filename, str):
            return jsonify({"error": "Metadados do pacote RH sao invalidos."}), 500
        return send_file(
            BytesIO(data),
            mimetype=content_type,
            as_attachment=True,
            download_name=filename,
        )

    @app.route("/api/relatorio/ciencia/falhas", methods=["GET"])
    @login_required
    def api_relatorio_ciencia_falhas():
        from servicos.ciencia_stats_service import resumo_falhas_ciencia

        if not (
            session.get("role") == "admin"
            or has_permission("relatorios.view")
            or has_permission("system.metrics")
        ):
            return access_denied()
        dias = request.args.get("dias", default=7, type=int)
        return jsonify(resumo_falhas_ciencia(dias=dias))

    @app.route("/api/relatorio/fechamento/export-contabil", methods=["GET"])
    @login_required
    def api_relatorio_export_contabil():
        if not (
            _can_close_reports()
            or _can_manage_guided_closing()
            or _can_view_all_reports()
        ):
            return access_denied()
        try:
            mes = request.args.get("mes", type=int)
            ano = request.args.get("ano", type=int)
            if not mes or not ano:
                raise ValueError("Informe mes e ano.")
            export = gerar_export_contabil(mes, ano, force_all=True)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        response = make_response(export["content"])
        response.headers["Content-Type"] = export["content_type"]
        response.headers["Content-Disposition"] = (
            f"attachment;filename={export['filename']}"
        )
        return response

    @app.route("/api/relatorio/contestacoes", methods=["GET"])
    @login_required
    def api_relatorio_contestacoes():
        if not (
            _can_manage_guided_closing()
            or has_permission("ponto.view")
            or has_permission("relatorios.view")
        ):
            return access_denied()
        items = listar_contestacoes(
            mes=request.args.get("mes", type=int),
            ano=request.args.get("ano", type=int),
            status=request.args.get("status") or None,
            apenas_abertas=request.args.get("abertas") in ("1", "true", "yes"),
        )
        return jsonify({"ok": True, "contestacoes": items})

    @app.route("/api/relatorio/contestacoes/<int:cid>/tratar", methods=["POST"])
    @login_required
    def api_relatorio_contestacoes_tratar(cid: Any):
        if not (_can_manage_guided_closing() or has_permission("ponto.view")):
            return access_denied()
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            item = tratar_contestacao(
                cid,
                status=payload.get("status") or "",
                parecer_rh=payload.get("parecer_rh") or "",
                tratado_por=session.get("username") or "",
            )
        except PermissionError:
            return access_denied()
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        with contextlib.suppress(Exception):
            notify_contestacao_atualizada(
                int(item["funcionario_id"]),
                int(item["mes"]),
                int(item["ano"]),
                str(item.get("status") or ""),
                str(item.get("parecer_rh") or ""),
                contestacao_id=int(item["id"]),
            )
        return jsonify({"ok": True, "contestacao": item})

    @app.route("/api/jornada/<int:fid>/<int:mes>/<int:ano>")
    @login_required
    def api_jornada_resumo(fid: Any, mes: Any, ano: Any):
        if not _can_access_report(fid):
            return access_denied()
        resumo = resumo_jornada_funcionario(fid, mes, ano)
        if not resumo:
            return jsonify({"error": "Funcionário não encontrado"}), 404
        return jsonify(resumo)
# pyright: reportUnusedFunction=false
