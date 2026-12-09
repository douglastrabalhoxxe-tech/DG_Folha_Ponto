import json
import time
from pathlib import Path
from typing import Any, cast

from flask import (
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    stream_with_context,
    url_for,
)

from modelos.empresa_model import get_empresa
from modelos.funcionarios_model import ler_foto_funcionario
from modelos.usuarios_model import PORTAL_PONTO_PERMISSION
from nucleo.auth import (
    PortalSessionInvalidError,
    access_denied,
    get_validated_portal_funcionario_id,
    has_current_permission,
    has_permission,
    is_portal_employee,
    login_required,
    require_validated_session_permission,
)
from nucleo.database import is_demo_mode_enabled
from servicos.android_apk_service import android_apk_info, carregar_android_assetlinks
from servicos.apk_release_service import (
    obter_controle_release_apk,
    registrar_aceite_release_apk,
    registrar_simulacao_release_apk,
)
from servicos.kiosk_offline_facial_service import (
    obter_modelo_kiosk_offline,
    provisionar_kiosk_offline,
)
from servicos.tablet_piloto_service import (
    AplicacaoPontoPrincipalError,
    BatidaFilaBloqueadaError,
    BatidaIdempotenciaConflitoError,
    BatidaRecenteError,
    ComandoSincronizacaoConflitoError,
    SincronizacaoTemporariamenteIndisponivelError,
    aplicar_mescla_controlada_piloto,
    atualizar_dispositivo,
    atualizar_revisao_batida,
    autorizar_funcionario,
    cadastrar_biometria_facial,
    comparar_com_ponto_oficial,
    configurar_gps_dispositivo,
    configurar_modo_terminal,
    criar_dispositivo,
    excluir_batida,
    excluir_biometria,
    excluir_dispositivo,
    funcionario_autorizado_piloto,
    ler_foto_biometria,
    listar_apk_historico,
    listar_batidas,
    listar_biometrias,
    listar_diagnosticos_dispositivo,
    listar_dispositivos,
    listar_divergencias_mapeamento,
    listar_eventos_batidas_desde,
    listar_funcionarios_piloto,
    listar_funcionarios_terminal,
    listar_quem_bateu_hoje,
    listar_sync_logs,
    obter_comando_sincronizacao_pendente,
    obter_cursor_eventos_batidas,
    obter_foto_evidencia_batida,
    obter_recibo_batida,
    parear_dispositivo,
    reconhecer_rosto_piloto,
    regenerar_codigo_pareamento,
    registrar_batida,
    registrar_diagnosticos_dispositivo,
    registrar_lote_batidas,
    registrar_resultado_comando_sincronizacao,
    registrar_sync,
    resolver_divergencia_mapeamento,
    resumo_piloto,
    revogar_dispositivo,
    simular_mescla_piloto,
    solicitar_sincronizacao_dispositivo,
    validar_dispositivo_pareado,
    validar_dispositivo_quiosque_fixo,
)


def _funcionario_piloto_demo():
    # A página pública nunca deve consultar ou serializar uma identidade real.
    # O fallback existe apenas para a demonstração isolada e usa dados fixos.
    if not is_demo_mode_enabled():
        return None
    return {
        "id": "demo-funcionario",
        "nome": "Funcionário demonstrativo",
        "cargo": "Colaborador demonstrativo",
        "departamento": "Ambiente de demonstração",
    }


def init_tablet_routes(app: Any):
    def _foto_access_required():
        # Credencial propria do aparelho nao depende de cookie administrativo.
        identificador = request.headers.get("X-Device-Id", "")
        chave = request.headers.get("X-Device-Credential", "")
        if identificador and chave and validar_dispositivo_pareado(identificador, chave):
            return None
        return require_validated_session_permission("tablet.manage")

    def _admin_required():
        if not has_permission("tablet.manage"):
            return access_denied()
        return None

    def _escopo_batida_portal():
        if not is_portal_employee():
            return None, not bool(session.get("logged_in")), None
        try:
            funcionario_id = get_validated_portal_funcionario_id()
        except PortalSessionInvalidError as exc:
            return (
                None,
                False,
                (
                    jsonify(
                        {
                            "error": str(exc),
                            "code": "sessao_portal_invalida",
                        }
                    ),
                    401,
                ),
            )
        if not has_current_permission(PORTAL_PONTO_PERMISSION):
            return (
                None,
                False,
                access_denied(
                    "Bater ponto pelo portal nao esta habilitado para este usuario",
                    detail="Solicite ao RH/Admin a permissao Bater ponto pelo portal.",
                    error_code="portal_ponto_nao_habilitado",
                ),
            )
        return funcionario_id, False, None

    def _batida_portal_dto(batida: Any) -> Any:
        if not isinstance(batida, dict):
            return batida
        campos = (
            "uuid_batida",
            "funcionario_id_sistema",
            "data_hora_local",
            "data_hora_servidor",
            "status_revisao",
            "origem",
            "horario_suspeito",
            "status_aplicacao",
            "registro_ponto_id",
            "campo_ponto",
        )
        batida_map = cast(dict[str, Any], batida)
        return {campo: batida_map.get(campo) for campo in campos}

    def _resultado_lote_portal_dto(resultado: Any) -> dict[str, Any]:
        projetado = cast(dict[str, Any], dict(resultado or {}))
        resultados: list[Any] = []
        for item in cast(list[Any], projetado.get("resultados", [])):
            if not isinstance(item, dict):
                resultados.append(item)
                continue
            item_map = cast(dict[str, Any], dict(cast(dict[Any, Any], item)))
            if item_map.get("batida") is not None:
                item_map["batida"] = _batida_portal_dto(item_map.get("batida"))
            resultados.append(item_map)
        projetado["resultados"] = resultados
        return projetado

    @app.route("/.well-known/assetlinks.json")
    def android_assetlinks():
        try:
            payload = carregar_android_assetlinks()
        except (OSError, ValueError) as exc:
            app.logger.error("Falha ao carregar Android Asset Links: %s", exc)
            return jsonify({"error": "Android Asset Links nao configurado."}), 503

        response = jsonify(payload)
        response.headers["Cache-Control"] = "public, max-age=300"
        return response

    @app.route("/apk")
    def download_portal_apk_publico():
        apk = android_apk_info("portal")
        if not apk["available"]:
            return jsonify({"error": "APK do Portal do Funcionario indisponivel."}), 404

        response = send_file(
            str(apk["path"]),
            as_attachment=True,
            download_name=str(apk["filename"]),
            mimetype="application/vnd.android.package-archive",
            conditional=True,
        )
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["X-APK-SHA256"] = apk["sha256"]
        response.headers["X-APK-Version"] = apk["version"]
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.route("/tablet/apk/android/download")
    @login_required
    def download_android_apk():
        denied = _admin_required()
        if denied:
            return denied

        apk_type = str(request.args.get("apk") or "portal").strip().lower()
        if apk_type not in {"portal", "ponto"}:
            return jsonify({"error": "Tipo de APK invalido."}), 400

        apk = android_apk_info(apk_type)
        if not apk["available"]:
            return jsonify({"error": "APK Android nao encontrado."}), 404

        response = send_file(
            str(apk["path"]),
            as_attachment=True,
            download_name=str(apk["filename"]),
            mimetype="application/vnd.android.package-archive",
            conditional=True,
        )
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["X-APK-SHA256"] = apk["sha256"]
        return response

    @app.route("/api/tablet-piloto/apk-atualizacao", methods=["POST"])
    def api_tablet_apk_atualizacao():
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        identificador = str(payload.get("identificador_unico") or "").strip()
        chave = str(payload.get("chave") or "").strip()
        if not validar_dispositivo_pareado(identificador, chave):
            return jsonify({"error": "Dispositivo nao autorizado."}), 403

        apk = android_apk_info("ponto")
        try:
            instalada_codigo = int(payload.get("app_version_code") or 0)
        except (TypeError, ValueError):
            instalada_codigo = 0
        return jsonify(
            {
                "ok": True,
                "atualizacao": {
                    "disponivel": bool(
                        apk.get("available")
                        and int(str(apk.get("version_code") or 0)) > instalada_codigo
                    ),
                    "version": apk["version"],
                    "version_code": apk["version_code"],
                    "sha256": apk["sha256"],
                    "size_bytes": apk["size_bytes"],
                },
            }
        )

    @app.route("/api/tablet-piloto/apk-atualizacao/download", methods=["POST"])
    def download_android_apk_dispositivo():
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        identificador = str(payload.get("identificador_unico") or "").strip()
        chave = str(payload.get("chave") or "").strip()
        if not validar_dispositivo_pareado(identificador, chave):
            return jsonify({"error": "Dispositivo nao autorizado."}), 403

        apk = android_apk_info("ponto")
        if not apk["available"]:
            return jsonify({"error": "APK Android nao encontrado."}), 404
        response = send_file(
            str(apk["path"]),
            as_attachment=True,
            download_name=str(apk["filename"]),
            mimetype="application/vnd.android.package-archive",
            conditional=True,
        )
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["X-APK-SHA256"] = apk["sha256"]
        response.headers["X-APK-Version"] = apk["version"]
        return response

    @app.route("/tablet/ponto")
    def tablet_ponto():
        portal_ponto_mode = is_portal_employee()
        if request.args.get("origem") == "portal" and not portal_ponto_mode:
            return redirect(url_for("login"))
        if portal_ponto_mode:
            try:
                get_validated_portal_funcionario_id()
            except PortalSessionInvalidError:
                return access_denied(
                    "Sessao do portal invalida ou expirada",
                    detail="Entre novamente no portal para bater o ponto.",
                    error_code="sessao_portal_invalida",
                )
            if not has_current_permission(PORTAL_PONTO_PERMISSION):
                return access_denied(
                    "Bater ponto pelo portal nao esta habilitado para este usuario",
                    detail="Solicite ao RH/Admin a permissao Bater ponto pelo portal.",
                    error_code="portal_ponto_nao_habilitado",
                )
        response = Response(render_template(
            "tablet_ponto.html",
            empresa=get_empresa(),
            funcionario_demo=_funcionario_piloto_demo(),
            android_apk_ponto=android_apk_info("ponto"),
            portal_ponto_mode=portal_ponto_mode,
        ), mimetype="text/html")
        response.headers["X-Tablet-Ponto-Mode"] = (
            "portal" if portal_ponto_mode else "terminal"
        )
        if portal_ponto_mode:
            response.headers["Cache-Control"] = "private, no-store, max-age=0"
        return response

    @app.route("/tablet/piloto")
    @login_required
    def tablet_piloto_admin():
        denied = _admin_required()
        if denied:
            return denied
        return render_template(
            "tablet_piloto_admin.html",
            active="tablet_piloto",
            android_apk_portal=android_apk_info("portal"),
            android_apk_ponto=android_apk_info("ponto"),
        )

    @app.route("/batidas")
    @login_required
    def batidas():
        """Consulta de batidas por dia (padrao) e funcionario."""
        denied = _admin_required()
        if denied:
            return denied
        return render_template(
            "batidas.html",
            active="batidas",
            empresa=get_empresa(),
        )

    @app.route("/api/tablet-piloto/dispositivos", methods=["GET", "POST"])
    @login_required
    def api_tablet_dispositivos():
        denied = _admin_required()
        if denied:
            return denied
        if request.method == "GET":
            return jsonify({"ok": True, "dispositivos": listar_dispositivos()})
        try:
            result = criar_dispositivo(request.get_json(silent=True) or {})
            return jsonify({"ok": True, **result})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route(
        "/api/tablet-piloto/dispositivos/<int:dispositivo_id>/comandos/sincronizacao",
        methods=["POST"],
    )
    @login_required
    def api_tablet_solicitar_sincronizacao(dispositivo_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        try:
            resultado = solicitar_sincronizacao_dispositivo(
                dispositivo_id,
                solicitado_por=session.get("username") or "admin",
            )
        except ComandoSincronizacaoConflitoError as exc:
            return jsonify({"error": str(exc)}), 409
        if not resultado:
            return jsonify({"error": "Dispositivo nao encontrado."}), 404
        return jsonify({"ok": True, **resultado})

    @app.route(
        "/api/tablet-piloto/comandos/sincronizacao/proximo",
        methods=["POST"],
    )
    def api_tablet_proximo_comando_sincronizacao():
        try:
            comando = obter_comando_sincronizacao_pendente(
                request.get_json(silent=True) or {}
            )
            return jsonify({"ok": True, "comando": comando})
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    api_tablet_proximo_comando_sincronizacao._device_csrf_exempt = True

    @app.route(
        "/api/tablet-piloto/comandos/sincronizacao/<token>/resultado",
        methods=["POST"],
    )
    def api_tablet_resultado_comando_sincronizacao(token: Any):
        try:
            comando = registrar_resultado_comando_sincronizacao(
                token,
                request.get_json(silent=True) or {},
            )
            if not comando:
                return jsonify({"error": "Comando nao encontrado."}), 404
            return jsonify({"ok": True, "comando": comando})
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except ComandoSincronizacaoConflitoError as exc:
            return jsonify({"error": str(exc)}), 409
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    api_tablet_resultado_comando_sincronizacao._device_csrf_exempt = True

    @app.route(
        "/api/tablet-piloto/comandos/sincronizacao/<int:comando_id>/resultado-id",
        methods=["POST"],
    )
    def api_tablet_resultado_comando_sincronizacao_id(comando_id: Any):
        body = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            comando = registrar_resultado_comando_sincronizacao(
                body.get("token"),
                body,
                comando_id=comando_id,
            )
            if not comando:
                return jsonify({"error": "Comando nao encontrado."}), 404
            return jsonify({"ok": True, "comando": comando})
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except ComandoSincronizacaoConflitoError as exc:
            return jsonify({"error": str(exc)}), 409
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    api_tablet_resultado_comando_sincronizacao_id._device_csrf_exempt = True

    @app.route(
        "/api/tablet-piloto/dispositivos/<int:dispositivo_id>/revogar", methods=["POST"]
    )
    @login_required
    def api_tablet_revogar_dispositivo(dispositivo_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        if not revogar_dispositivo(dispositivo_id):
            return jsonify({"error": "Dispositivo nao encontrado."}), 404
        return jsonify({"ok": True})

    @app.route(
        "/api/tablet-piloto/dispositivos/<int:dispositivo_id>/gps", methods=["POST"]
    )
    @login_required
    def api_tablet_configurar_gps(dispositivo_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        body = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            dispositivo = configurar_gps_dispositivo(
                dispositivo_id,
                body.get("gps_modo"),
                redefinir=body.get("redefinir") is True,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if not dispositivo:
            return jsonify({"error": "Dispositivo nao encontrado."}), 404
        return jsonify({"ok": True, "dispositivo": dispositivo})

    @app.route(
        "/api/tablet-piloto/dispositivos/<int:dispositivo_id>/terminal",
        methods=["POST"],
    )
    @login_required
    def api_tablet_configurar_modo_terminal(dispositivo_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        body = cast(dict[str, Any], request.get_json(silent=True) or {})
        if not isinstance(body.get("modo_kiosk"), bool):
            return (
                jsonify({"error": "Informe modo_kiosk como verdadeiro ou falso."}),
                400,
            )
        dispositivo = configurar_modo_terminal(
            dispositivo_id,
            body["modo_kiosk"],
        )
        if not dispositivo:
            return jsonify({"error": "Dispositivo nao encontrado."}), 404
        return jsonify({"ok": True, "dispositivo": dispositivo})

    @app.route(
        "/api/tablet-piloto/dispositivos/<int:dispositivo_id>/codigo", methods=["POST"]
    )
    @login_required
    def api_tablet_regenerar_codigo(dispositivo_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        try:
            payload = cast(dict[str, Any], request.get_json(silent=True) or {})
            result = regenerar_codigo_pareamento(
                dispositivo_id,
                payload.get("codigo"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if not result:
            return jsonify({"error": "Dispositivo nao encontrado."}), 404
        return jsonify({"ok": True, **result})

    @app.route(
        "/api/tablet-piloto/dispositivos/<int:dispositivo_id>", methods=["PATCH"]
    )
    @login_required
    def api_tablet_atualizar_dispositivo(dispositivo_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        try:
            dispositivo = atualizar_dispositivo(
                dispositivo_id,
                request.get_json(silent=True) or {},
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if not dispositivo:
            return jsonify({"error": "Dispositivo nao encontrado."}), 404
        return jsonify({"ok": True, "dispositivo": dispositivo})

    @app.route(
        "/api/tablet-piloto/dispositivos/<int:dispositivo_id>", methods=["DELETE"]
    )
    @login_required
    def api_tablet_excluir_dispositivo(dispositivo_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        try:
            if not excluir_dispositivo(dispositivo_id):
                return jsonify({"error": "Dispositivo nao encontrado."}), 404
            return jsonify({"ok": True})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/funcionarios", methods=["GET", "POST"])
    @login_required
    def api_tablet_funcionarios():
        denied = _admin_required()
        if denied:
            return denied
        if request.method == "GET":
            return jsonify({"ok": True, "funcionarios": listar_funcionarios_piloto()})
        body = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            funcionario = autorizar_funcionario(body.get("funcionario_id"))
            return jsonify({"ok": True, "funcionario": funcionario})
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/funcionarios-terminal", methods=["GET"])
    def api_tablet_funcionarios_terminal():
        """Lista atualizada de funcionarios ativos para Kiosque Fixo pareado."""
        identificador = request.headers.get("X-Device-Id", "")
        chave = request.headers.get("X-Device-Credential", "")
        if not validar_dispositivo_quiosque_fixo(identificador, chave):
            return access_denied()
        response = jsonify({"ok": True, "funcionarios": listar_funcionarios_terminal()})
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return response

    @app.route(
        "/api/tablet-piloto/funcionarios/<int:funcionario_id>/revogar",
        methods=["POST"],
    )
    @login_required
    def api_tablet_revogar_funcionario(funcionario_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        from servicos.facial_cleanup_service import request_facial_cleanup

        cleanup = request_facial_cleanup(
            funcionario_id,
            actor=session.get("username", "system"),
            reason="revogacao_manual",
        )
        funcionario = cleanup.get("resultado")
        if not funcionario:
            return (
                jsonify({"error": "Funcionario nao autorizado no ponto mobile."}),
                404,
            )
        return jsonify({"ok": True, "funcionario": funcionario})

    @app.route("/api/tablet-piloto/parear", methods=["POST"])
    def api_tablet_parear():
        """
        Parear dispositivo do terminal/kiosque.
        ---
        tags:
          - Tablet
        parameters:
          - name: body
            in: body
            required: true
            schema:
              type: object
              properties:
                codigo:
                  type: string
                nome:
                  type: string
        responses:
          200:
            description: Dispositivo pareado
          400:
            description: Payload invalido
          403:
            description: Codigo invalido
        """
        from nucleo.api_response import api_error

        try:
            response = jsonify(
                {
                    "ok": True,
                    **parear_dispositivo(
                        request.get_json(silent=True) or {},
                        ip_origem=request.remote_addr or "",
                    ),
                }
            )
            response.headers["Cache-Control"] = "no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
            return response
        except PermissionError as exc:
            return api_error("acesso_negado", str(exc), status=403)
        except ValueError as exc:
            return api_error("payload_invalido", str(exc), status=400)

    @app.route("/api/tablet-piloto/offline/provisionar", methods=["POST"])
    def api_tablet_offline_provisionar():
        """Provisiona YuNet/SFace apenas para um quiosque fixo autenticado."""

        try:
            provisionamento = provisionar_kiosk_offline(
                request.get_json(silent=True) or {}
            )
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 503
        response = jsonify({"ok": True, "provisionamento": provisionamento})
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return response

    @app.route("/api/tablet-piloto/offline/modelos/<model_id>", methods=["POST"])
    def api_tablet_offline_modelo(model_id: Any):
        """Entrega o modelo oficial somente ao quiosque fixo pareado."""

        try:
            path, metadata = obter_modelo_kiosk_offline(
                request.get_json(silent=True) or {},
                model_id,
            )
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 503
        response = send_file(
            path,
            mimetype="application/octet-stream",
            as_attachment=False,
            conditional=True,
        )
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Model-SHA256"] = metadata["sha256"]
        response.headers["X-Model-Version"] = metadata["filename"]
        return response

    @app.route("/tablet/sw.js")
    def tablet_service_worker():
        response = send_file(
            Path(app.static_folder) / "tablet_piloto_sw.js",
            mimetype="text/javascript",
            conditional=True,
        )
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Service-Worker-Allowed"] = "/tablet/"
        return response

    @app.route("/api/tablet-piloto/biometrias", methods=["GET", "POST"])
    @login_required
    def api_tablet_biometrias():
        """
        Listar ou cadastrar biometrias faciais do terminal.
        ---
        tags:
          - Tablet
        responses:
          200:
            description: Lista ou cadastro OK
        """
        from nucleo.api_response import api_error

        denied = _admin_required()
        if denied:
            return denied
        if request.method == "GET":
            return jsonify({"ok": True, "biometrias": listar_biometrias()})
        body = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            item = cadastrar_biometria_facial(
                body.get("funcionario_id"),
                body.get("foto_data_url"),
                foto_movimento_data_url=body.get("foto_movimento_data_url"),
                prova_vida_acao=body.get("prova_vida_acao"),
                origem=session.get("username", "admin"),
            )
            return jsonify({"ok": True, "biometria": item})
        except (TypeError, ValueError) as exc:
            return api_error("validacao", str(exc), status=400)

    @app.route("/api/tablet-piloto/biometrias/cadastro-quiosque", methods=["POST"])
    def api_tablet_biometria_cadastro_quiosque():
        """Cadastra ou substitui a foto facial usando credencial de Kiosk Fixo."""
        from nucleo.api_response import api_error

        body = cast(dict[str, Any], request.get_json(silent=True) or {})
        identificador = body.get("identificador_unico")
        chave = body.get("chave")
        if not validar_dispositivo_quiosque_fixo(identificador, chave):
            return access_denied()
        try:
            item = cadastrar_biometria_facial(
                body.get("funcionario_id_sistema"),
                body.get("foto_data_url"),
                origem="kiosque_fixo",
            )
        except (TypeError, ValueError) as exc:
            return api_error("validacao", str(exc), status=400)
        response = jsonify({"ok": True, "biometria": item})
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return response

    @app.route(
        "/api/tablet-piloto/biometrias/<int:funcionario_id>/foto", methods=["GET"]
    )
    def api_tablet_biometria_foto(funcionario_id: Any):
        denied = _foto_access_required()
        if denied is not None:
            return denied
        foto = ler_foto_biometria(funcionario_id)
        if not foto:
            return jsonify({"error": "Foto nao encontrada."}), 404
        return Response(
            foto.get("data", b""),
            mimetype=foto.get("mimetype", "application/octet-stream"),
            headers={
                "Content-Disposition": f"inline; filename={foto.get('download_name', 'foto.bin')}",
                "Cache-Control": "private, no-store, max-age=0",
                "Pragma": "no-cache",
            },
        )

    @app.route(
        "/api/tablet-piloto/funcionarios/<int:funcionario_id>/foto", methods=["GET"]
    )
    def api_tablet_funcionario_foto(funcionario_id: Any):
        if not funcionario_autorizado_piloto(funcionario_id):
            return jsonify({"error": "Funcionario nao autorizado no piloto."}), 403
        denied = _foto_access_required()
        if denied is not None:
            return denied
        foto = ler_foto_funcionario(funcionario_id)
        if not foto:
            return jsonify({"error": "Foto nao encontrada."}), 404
        return Response(
            foto["data"],
            mimetype=foto["mimetype"],
            headers={
                "Content-Disposition": f"inline; filename={foto['download_name']}",
                "Cache-Control": "private, no-store, max-age=0",
                "Pragma": "no-cache",
            },
        )

    @app.route("/api/tablet-piloto/biometrias/<int:funcionario_id>", methods=["DELETE"])
    @login_required
    def api_tablet_excluir_biometria(funcionario_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        if not excluir_biometria(funcionario_id):
            return jsonify({"error": "Biometria nao encontrada."}), 404
        return jsonify({"ok": True})

    @app.route("/api/tablet-piloto/batidas", methods=["GET", "POST"])
    def api_tablet_batidas():
        if request.method == "GET":
            denied = require_validated_session_permission("tablet.manage")
            if denied is not None:
                return denied
            dia = request.args.get("data", "").strip()
            try:
                itens = listar_batidas(
                    request.args.get("limit", 100, type=int),
                    dias=request.args.get("dias", default=None, type=int),
                    data=dia or None,
                    funcionario_id=request.args.get("funcionario_id", type=int),
                )
            except ValueError as exc:
                return jsonify({"error": f"Data invalida: {exc}"}), 400
            return jsonify({"ok": True, "batidas": itens})

        portal_funcionario_id, device_only, denied = _escopo_batida_portal()
        if denied:
            return denied
        # A origem e derivada da sessao; o cliente nao pode se declarar portal.
        origem_confiavel = "portal" if portal_funcionario_id is not None else "tablet"
        # A identidade da batida vem do reconhecimento facial vinculado ao token,
        # nao do titular da sessao usada para abrir o Portal neste aparelho.
        payload_batida = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            batida = registrar_batida(
                payload_batida,
                origem_confiavel=origem_confiavel,
                exigir_modo_kiosk=device_only,
            )
            if portal_funcionario_id is not None:
                batida = _batida_portal_dto(batida)
            return jsonify({"ok": True, "batida": batida})
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except BatidaRecenteError as exc:
            return jsonify({"error": str(exc), "code": "batida_recente"}), 409
        except BatidaIdempotenciaConflitoError as exc:
            bloqueada = isinstance(exc, BatidaFilaBloqueadaError)
            return (
                jsonify(
                    {
                        "error": str(exc),
                        "code": getattr(exc, "code", "uuid_conflitante"),
                        "retryable": getattr(exc, "retryable", False),
                        "fila_status": getattr(exc, "fila_status", ""),
                        "intervencao_requerida": bloqueada,
                    }
                ),
                409,
            )
        except AplicacaoPontoPrincipalError as exc:
            return (
                jsonify({"error": str(exc), "code": "ponto_principal_indisponivel"}),
                503,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                # Duas entregas simultaneas da mesma UUID sao idempotentes:
                # devolve o registro que venceu a corrida em vez de exigir
                # outra batida do funcionario.
                try:
                    # Repassa pelo resolvedor idempotente, em vez de apenas
                    # consultar o recibo: se a requisicao que perdeu a corrida
                    # trazia outro conteudo para a mesma UUID, ela tambem deve
                    # receber o bloqueio nao-reenviavel.
                    batida = registrar_batida(
                        payload_batida,
                        origem_confiavel=origem_confiavel,
                        exigir_modo_kiosk=device_only,
                    )
                    if portal_funcionario_id is not None:
                        batida = _batida_portal_dto(batida)
                except BatidaIdempotenciaConflitoError as conflict_exc:
                    return (
                        jsonify(
                            {
                                "error": str(conflict_exc),
                                "code": getattr(
                                    conflict_exc, "code", "uuid_conflitante"
                                ),
                                "retryable": getattr(
                                    conflict_exc, "retryable", False
                                ),
                                "fila_status": getattr(conflict_exc, "fila_status", ""),
                                "intervencao_requerida": isinstance(
                                    conflict_exc, BatidaFilaBloqueadaError
                                ),
                            }
                        ),
                        409,
                    )
                except AplicacaoPontoPrincipalError as receipt_exc:
                    return (
                        jsonify(
                            {
                                "error": str(receipt_exc),
                                "code": "ponto_principal_indisponivel",
                            }
                        ),
                        503,
                    )
                if batida:
                    return jsonify({"ok": True, "batida": batida})
                return (
                    jsonify(
                        {
                            "error": "Conflito ao registrar a batida.",
                            "code": "uuid_conflitante",
                        }
                    ),
                    409,
                )
            raise

    @app.route("/api/tablet-piloto/batidas/lote", methods=["POST"])
    def api_tablet_batidas_lote():
        portal_funcionario_id, device_only, denied = _escopo_batida_portal()
        if denied:
            return denied
        limite_lote_bytes = int(
            app.config.get("TABLET_BATCH_MAX_CONTENT_LENGTH", 12 * 1024 * 1024)
        )
        if request.content_length and request.content_length > limite_lote_bytes:
            return jsonify({"error": "Lote de batidas excede o limite permitido."}), 413
        try:
            payload_lote = request.get_json(silent=True) or {}
            resultado = registrar_lote_batidas(
                payload_lote,
                origem_confiavel=(
                    "portal" if portal_funcionario_id is not None else "tablet"
                ),
                exigir_modo_kiosk=device_only,
            )
            if portal_funcionario_id is not None:
                resultado = _resultado_lote_portal_dto(resultado)
            response = jsonify({"ok": True, **resultado})
            if any(
                isinstance(item, dict) and int(item.get("status") or 0) == 503
                for item in resultado.get("resultados", [])
            ):
                response.headers["Retry-After"] = "3"
            return response
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except SincronizacaoTemporariamenteIndisponivelError as exc:
            response = jsonify(
                {
                    "error": str(exc),
                    "code": "persistencia_temporariamente_ocupada",
                }
            )
            response.status_code = 503
            response.headers["Retry-After"] = "3"
            return response
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    api_tablet_batidas_lote._device_csrf_exempt = True

    @app.route("/api/tablet-piloto/eventos", methods=["GET"])
    @login_required
    def api_tablet_eventos():
        denied = _admin_required()
        if denied:
            return denied

        cursor_raw = request.headers.get("Last-Event-ID") or request.args.get("cursor")
        try:
            cursor = (
                max(0, int(cursor_raw))
                if cursor_raw not in (None, "")
                else obter_cursor_eventos_batidas()
            )
        except (TypeError, ValueError):
            return jsonify({"error": "Cursor de eventos invalido."}), 400

        duracao = max(
            5.0,
            min(float(app.config.get("TABLET_SSE_DURATION_SECONDS", 25)), 30.0),
        )
        intervalo = max(
            0.5,
            min(float(app.config.get("TABLET_SSE_POLL_SECONDS", 2)), 5.0),
        )
        heartbeat = max(
            5.0,
            min(float(app.config.get("TABLET_SSE_HEARTBEAT_SECONDS", 10)), 20.0),
        )

        def stream():
            nonlocal cursor
            inicio = time.monotonic()
            ultimo_heartbeat = inicio
            conectado = json.dumps({"cursor": cursor})
            yield f"retry: 3000\nevent: conectado\ndata: {conectado}\n\n"
            while time.monotonic() - inicio < duracao:
                eventos = listar_eventos_batidas_desde(cursor, limit=50)
                for evento in eventos:
                    cursor = int(evento["id"])
                    evento_json = json.dumps(
                        evento,
                        ensure_ascii=True,
                        separators=(",", ":"),
                    )
                    yield f"id: {cursor}\nevent: batida\ndata: {evento_json}\n\n"
                agora = time.monotonic()
                if agora - ultimo_heartbeat >= heartbeat:
                    yield f": heartbeat {int(agora)}\n\n"
                    ultimo_heartbeat = agora
                restante = duracao - (agora - inicio)
                time.sleep(min(intervalo, restante))
            yield "event: reconectar\ndata: {}\n\n"

        response = Response(
            stream_with_context(stream()),
            mimetype="text/event-stream",
        )
        response.headers["Cache-Control"] = "no-cache, no-store, max-age=0"
        response.headers["X-Accel-Buffering"] = "no"
        return response

    @app.route("/api/tablet-piloto/batidas-hoje", methods=["GET"])
    @login_required
    def api_tablet_batidas_hoje():
        """Mapa ao vivo: quem bateu ponto hoje (pessoas únicas + última batida)."""
        if not has_permission("tablet.manage"):
            return access_denied()
        payload = listar_quem_bateu_hoje(
            limit=request.args.get("limit", 200, type=int),
        )
        return jsonify({"ok": True, **payload})

    @app.route("/api/tablet-piloto/batidas/recibos", methods=["POST"])
    def api_tablet_batida_recibo():
        portal_funcionario_id, device_only, denied = _escopo_batida_portal()
        if denied:
            return denied
        try:
            batida = obter_recibo_batida(
                request.get_json(silent=True) or {},
                exigir_modo_kiosk=device_only,
            )
            if not batida:
                return (
                    jsonify(
                        {"error": "Batida nao encontrada.", "code": "nao_encontrada"}
                    ),
                    404,
                )
            if portal_funcionario_id is not None:
                batida = _batida_portal_dto(batida)
            return jsonify({"ok": True, "batida": batida})
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except AplicacaoPontoPrincipalError as exc:
            return (
                jsonify({"error": str(exc), "code": "ponto_principal_indisponivel"}),
                503,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/diagnosticos", methods=["GET", "POST"])
    def api_tablet_diagnosticos():
        if request.method == "GET":
            denied = require_validated_session_permission("tablet.manage")
            if denied is not None:
                return denied
            return jsonify(
                {
                    "ok": True,
                    "diagnosticos": listar_diagnosticos_dispositivo(
                        request.args.get("limit", 100, type=int)
                    ),
                }
            )
        try:
            resultado = registrar_diagnosticos_dispositivo(
                request.get_json(silent=True) or {}
            )
            return jsonify({"ok": True, **resultado})
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/divergencias-mapeamento", methods=["GET"])
    @login_required
    def api_tablet_divergencias_mapeamento():
        denied = _admin_required()
        if denied:
            return denied
        return jsonify(
            {
                "ok": True,
                "divergencias": listar_divergencias_mapeamento(
                    request.args.get("limit", 100, type=int)
                ),
            }
        )

    @app.route(
        "/api/tablet-piloto/divergencias-mapeamento/<int:batida_id>/resolver",
        methods=["POST"],
    )
    @login_required
    def api_tablet_resolver_divergencia_mapeamento(batida_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        try:
            payload = cast(dict[str, Any], request.get_json(silent=True) or {})
            item = resolver_divergencia_mapeamento(
                batida_id,
                payload.get("campo"),
                usuario=session.get("username", "admin"),
            )
            if not item:
                return jsonify({"error": "Batida não encontrada."}), 404
            return jsonify({"ok": True, "batida": item})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/batidas/<int:batida_id>/foto", methods=["GET"])
    def api_tablet_batida_foto_evidencia(batida_id: Any):
        """Foto capturada na batida offline: evidencia para o RH conferir."""
        denied = require_validated_session_permission("tablet.manage")
        if denied is not None:
            return denied
        foto = obter_foto_evidencia_batida(batida_id)
        if not foto:
            return (
                jsonify(
                    {
                        "error": "Foto da batida nao encontrada.",
                        "code": "nao_encontrada",
                    }
                ),
                404,
            )
        return Response(
            foto["data"],
            mimetype=foto["mimetype"],
            headers={
                "Cache-Control": "private, no-store, max-age=0",
                "Pragma": "no-cache",
            },
        )

    @app.route("/api/tablet-piloto/batidas/<int:batida_id>/revisao", methods=["POST"])
    @login_required
    def api_tablet_revisar_batida(batida_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        try:
            item = atualizar_revisao_batida(
                batida_id,
                request.get_json(silent=True) or {},
                origem=session.get("username", "admin"),
            )
            if not item:
                return jsonify({"error": "Batida nao encontrada."}), 404
            return jsonify({"ok": True, "batida": item})
        except AplicacaoPontoPrincipalError as exc:
            return (
                jsonify({"error": str(exc), "code": "ponto_principal_indisponivel"}),
                503,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/batidas/<int:batida_id>", methods=["DELETE"])
    @login_required
    def api_tablet_excluir_batida(batida_id: Any):
        denied = _admin_required()
        if denied:
            return denied
        item = excluir_batida(batida_id, origem=session.get("username", "admin"))
        if not item:
            return jsonify({"error": "Batida nao encontrada."}), 404
        return jsonify({"ok": True, "batida": item})

    @app.route("/api/tablet-piloto/reconhecer", methods=["POST"])
    def api_tablet_reconhecer():
        try:
            return jsonify(
                {
                    "ok": True,
                    "resultado": reconhecer_rosto_piloto(
                        request.get_json(silent=True) or {}
                    ),
                }
            )
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/resumo", methods=["GET"])
    @login_required
    def api_tablet_resumo():
        denied = _admin_required()
        if denied:
            return denied
        return jsonify({"ok": True, "resumo": resumo_piloto()})

    @app.route("/api/tablet-piloto/sync-log", methods=["GET"])
    @login_required
    def api_tablet_sync_log():
        denied = _admin_required()
        if denied:
            return denied
        return jsonify(
            {
                "ok": True,
                "sync_logs": listar_sync_logs(request.args.get("limit", 50, type=int)),
            }
        )

    @app.route("/api/tablet-piloto/apk-historico", methods=["GET"])
    @login_required
    def api_tablet_apk_historico():
        denied = _admin_required()
        if denied:
            return denied
        return jsonify(
            {
                "ok": True,
                "historico": listar_apk_historico(
                    dispositivo_id=request.args.get(
                        "dispositivo_id", default=None, type=int
                    ),
                    limit=request.args.get("limit", 50, type=int),
                ),
            }
        )

    @app.route("/api/tablet-piloto/apk-release", methods=["GET"])
    @login_required
    def api_tablet_apk_release():
        denied = _admin_required()
        if denied:
            return denied
        return jsonify({"ok": True, "release": obter_controle_release_apk()})

    @app.route("/api/tablet-piloto/apk-release/simulacao", methods=["POST"])
    @login_required
    def api_tablet_apk_release_simulacao():
        denied = _admin_required()
        if denied:
            return denied
        try:
            item = registrar_simulacao_release_apk(
                request.get_json(silent=True) or {},
                origem=session.get("username") or "admin",
            )
            return jsonify(
                {"ok": True, "simulacao": item, "release": obter_controle_release_apk()}
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/apk-release/aceite", methods=["POST"])
    @login_required
    def api_tablet_apk_release_aceite():
        denied = _admin_required()
        if denied:
            return denied
        try:
            item = registrar_aceite_release_apk(
                request.get_json(silent=True) or {},
                origem=session.get("username") or "admin",
            )
            return jsonify(
                {"ok": True, "aceite": item, "release": obter_controle_release_apk()}
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/comparacao", methods=["GET"])
    @login_required
    def api_tablet_comparacao():
        denied = _admin_required()
        if denied:
            return denied
        try:
            data = comparar_com_ponto_oficial(
                request.args.get("mes"), request.args.get("ano")
            )
            return jsonify({"ok": True, **data})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/mescla-simulacao", methods=["GET"])
    @login_required
    def api_tablet_mescla_simulacao():
        denied = _admin_required()
        if denied:
            return denied
        try:
            data = simular_mescla_piloto(
                request.args.get("mes"), request.args.get("ano")
            )
            return jsonify({"ok": True, **data})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/tablet-piloto/mescla-aplicar", methods=["POST"])
    @login_required
    def api_tablet_mescla_aplicar():
        denied = _admin_required()
        if denied:
            return denied
        try:
            aplicar_mescla_controlada_piloto(request.get_json(silent=True) or {})
            return jsonify({"ok": True})
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403

    @app.route("/api/tablet-piloto/sync", methods=["POST"])
    def api_tablet_sync():
        try:
            item = registrar_sync(
                request.get_json(silent=True) or {},
                ip_origem=request.remote_addr or "",
            )
            return jsonify({"ok": True, "sync": item})
        except PermissionError as exc:
            return jsonify({"error": str(exc)}), 403
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
# pyright: reportUnusedFunction=false
