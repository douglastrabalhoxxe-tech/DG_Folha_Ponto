"""Batida facial do Portal autorizada exclusivamente pela sessao do usuario."""
from __future__ import annotations

import sqlite3
from functools import wraps
from typing import Any

from flask import Response, jsonify, request, send_file

from modelos.funcionarios_model import ler_foto_funcionario
from modelos.usuarios_model import PORTAL_PONTO_PERMISSION
from nucleo.auth import (
    PortalSessionInvalidError,
    get_validated_portal_funcionario_id,
    has_current_permission,
    is_portal_employee,
)
from servicos.avisos_ponto_service import anexar_avisos
from servicos.kiosk_offline_facial_service import (
    obter_modelo_portal_offline,
    provisionar_portal_offline,
)
from servicos.portal_ponto_service import (
    criar_contexto_portal,
    obter_dispositivo_portal,
    preparar_payload_portal,
    resultado_reconhecimento_portal,
)
from servicos.tablet_piloto_service import (
    AplicacaoPontoPrincipalError,
    BatidaFilaBloqueadaError,
    BatidaIdempotenciaConflitoError,
    BatidaRecenteError,
    ConfirmarSaidaError,
    SincronizacaoTemporariamenteIndisponivelError,
    funcionario_autorizado_piloto,
    ler_foto_biometria,
    obter_recibo_batida,
    reconhecer_rosto_piloto,
    registrar_batida,
    registrar_diagnosticos_dispositivo,
    registrar_lote_batidas,
)


def _json(data: dict[str, Any], status: int = 200) -> Response:
    response = jsonify(data)
    response.status_code = status
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    if status == 503:
        response.headers["Retry-After"] = "3"
    return response


def _payload() -> dict[str, Any]:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ValueError("Envie um objeto JSON valido.")
    return payload


def _receipt(batida: dict[str, Any]) -> dict[str, Any]:
    return {key: batida.get(key) for key in (
        "uuid_batida", "funcionario_id_sistema", "data_hora_local",
        "data_hora_servidor", "status_revisao", "origem", "horario_suspeito",
        "status_aplicacao", "registro_ponto_id", "campo_ponto",
        "mapeamento_observacao", "erro_aplicacao", "avisos", "nsr", "hash_marcacao",
    )}


def _portal_device_authorized() -> bool:
    """Fallback offline: sessao expirada, mas o navegador carrega a prova
    assinada do dispositivo (contexto do Portal persistido).

    A prova e a mesma autoridade usada pelo quiosque pareado: permite continuar
    sem internet e sincronizar depois. A face identifica o funcionario na
    prova da batida; a sessao so autoriza o telefone. A permissao de
    "bater no portal" continua sendo exigida quando a sessao esta valida.
    """
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return False
    if payload.get("identificador_unico") and payload.get("chave"):
        try:
            preparar_payload_portal(payload, legacy=False)
            return True
        except (PermissionError, ValueError):
            return False
    return False


def _session_employee_id() -> int:
    """Funcionario da sessao valida; 0 quando a chamada veio do fallback offline."""
    try:
        return int(get_validated_portal_funcionario_id() or 0)
    except PortalSessionInvalidError:
        return 0


def _portal_authorized(handler=None, *, offline: bool = True):
    """``offline=False``: a rota exige sessao valida (sem fallback da prova).

    SA-02: renovar a prova, baixar fotos e provisionar referencias faciais
    nunca acontece so com o token persistido no navegador.
    """
    if handler is None:
        return lambda inner: _portal_authorized(inner, offline=offline)

    @wraps(handler)
    def wrapped(*args, **kwargs):
        try:
            if not is_portal_employee() or get_validated_portal_funcionario_id() is None:
                raise PortalSessionInvalidError("Entre novamente no Portal do Funcionario.")
            if not has_current_permission(PORTAL_PONTO_PERMISSION):
                return _json({
                    "ok": False,
                    "error": "Bater no portal nao esta habilitado para este usuario.",
                    "code": "portal_ponto_nao_habilitado",
                }, 403)
            # A sessao autoriza o telefone; a face identifica quem bate o ponto.
            return handler(*args, **kwargs)
        except PortalSessionInvalidError as exc:
            # Sem sessao valida, a prova assinada do dispositivo mantem o
            # acesso offline (batidas, recibos, diagnosticos, modelos) ate expirar.
            if offline and _portal_device_authorized():
                return handler(*args, **kwargs)
            return _json({"ok": False, "error": str(exc), "code": "sessao_portal_invalida"}, 401)
        except PermissionError as exc:
            return _json({"ok": False, "error": str(exc), "code": "portal_contexto_invalido"}, 403)
        except ConfirmarSaidaError as exc:
            return _json({"ok": False, "error": str(exc), "code": "confirmar_saida"}, 409)
        except BatidaRecenteError as exc:
            return _json({"ok": False, "error": str(exc), "code": "batida_recente"}, 409)
        except BatidaIdempotenciaConflitoError as exc:
            return _json({
                "ok": False, "error": str(exc),
                "code": getattr(exc, "code", "uuid_conflitante"),
                "retryable": getattr(exc, "retryable", False),
                "fila_status": getattr(exc, "fila_status", ""),
                "intervencao_requerida": isinstance(exc, BatidaFilaBloqueadaError),
            }, 409)
        except AplicacaoPontoPrincipalError as exc:
            body: dict[str, Any] = {
                "ok": False, "error": str(exc), "code": "ponto_principal_indisponivel",
            }
            batida = getattr(exc, "batida", None)
            if isinstance(batida, dict):
                # A batida ja esta persistida no servidor: o cliente pode
                #limpar a fila local e mostrar o status real (ex.: dia completo).
                body["batida_registrada"] = True
                body["batida"] = _receipt(batida)
            return _json(body, 503)
        except SincronizacaoTemporariamenteIndisponivelError as exc:
            return _json({"ok": False, "error": str(exc), "code": "persistencia_temporariamente_ocupada"}, 503)
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                raise
            return _json({
                "ok": False, "error": "Persistencia temporariamente ocupada; tente novamente.",
                "code": "persistencia_temporariamente_ocupada",
            }, 503)
        except ValueError as exc:
            return _json({"ok": False, "error": str(exc), "code": "payload_invalido"}, 400)
    return wrapped


def init_portal_ponto_routes(app: Any) -> None:
    @app.route("/api/v1/portal/ponto/contexto", methods=["POST"])
    @_portal_authorized(offline=False)
    def api_portal_ponto_contexto():
        return _json({
            "ok": True,
            **criar_contexto_portal(_payload(), _session_employee_id()),
        })

    @app.route("/api/v1/portal/ponto/offline/provisionar", methods=["POST"])
    @_portal_authorized(offline=False)
    def api_portal_ponto_offline_provisionar():
        payload = _payload()
        # Autoridade do contexto (prova do navegador); a sessao e a permissao
        # ja foram conferidas por @_portal_authorized.
        preparar_payload_portal(payload)
        device = obter_dispositivo_portal(payload)
        # SA-03: o aparelho pessoal so recebe a referencia facial do proprio
        # funcionario; o roster completo fica restrito ao Kiosque Fixo.
        provisionamento = provisionar_portal_offline(
            device, payload, funcionario_id=_session_employee_id(),
        )
        return _json({"ok": True, "provisionamento": provisionamento})

    @app.route("/api/v1/portal/ponto/offline/modelos/<model_id>", methods=["POST"])
    @_portal_authorized
    def api_portal_ponto_offline_modelo(model_id: str):
        payload = _payload()
        # Autoridade do contexto do Portal antes de liberar o modelo.
        preparar_payload_portal(payload)
        try:
            path, metadata = obter_modelo_portal_offline(model_id)
        except ValueError as exc:
            return _json({"ok": False, "error": str(exc), "code": "modelo_invalido"}, 400)
        except RuntimeError as exc:
            return _json({"ok": False, "error": str(exc), "code": "modelo_indisponivel"}, 503)
        response = send_file(
            str(path),
            mimetype="application/octet-stream",
            as_attachment=False,
            conditional=True,
        )
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Model-SHA256"] = str(metadata["sha256"])
        response.headers["X-Model-Version"] = str(metadata["filename"])
        return response

    @app.route("/api/v1/portal/ponto/reconhecimento", methods=["POST"])
    @_portal_authorized
    def api_portal_ponto_reconhecimento():
        payload = preparar_payload_portal(_payload())
        result = reconhecer_rosto_piloto(payload)
        return _json({
            "ok": True,
            "resultado": resultado_reconhecimento_portal(result, _session_employee_id()),
        })

    @app.route("/api/v1/portal/ponto/batidas", methods=["POST"])
    @_portal_authorized
    def api_portal_ponto_batidas():
        payload = preparar_payload_portal(_payload())
        try:
            batida = registrar_batida(payload, origem_confiavel="portal")
        except sqlite3.IntegrityError as exc:
            if "UNIQUE constraint failed" not in str(exc):
                raise
            # A corrida pela mesma UUID volta ao resolvedor idempotente, que
            # tambem confere conteudo imutavel e exige o recibo oficial.
            batida = registrar_batida(payload, origem_confiavel="portal")
        return _json({"ok": True, "batida": _receipt(anexar_avisos(batida))})

    @app.route("/api/v1/portal/ponto/batidas/lote", methods=["POST"])
    @_portal_authorized
    def api_portal_ponto_lote():
        limit = int(app.config.get("TABLET_BATCH_MAX_CONTENT_LENGTH", 12 * 1024 * 1024))
        if request.content_length and request.content_length > limit:
            return _json({"ok": False, "error": "Lote de batidas excede o limite permitido."}, 413)
        result = registrar_lote_batidas(
            preparar_payload_portal(_payload()), origem_confiavel="portal",
        )
        for item in result.get("resultados", []):
            if isinstance(item.get("batida"), dict):
                item["batida"] = _receipt(item["batida"])
        response = _json({"ok": True, **result})
        if any(int(item.get("status") or 0) == 503 for item in result.get("resultados", [])):
            response.headers["Retry-After"] = "3"
        return response

    @app.route("/api/v1/portal/ponto/batidas/recibos", methods=["POST"])
    @_portal_authorized
    def api_portal_ponto_recibo():
        batida = obter_recibo_batida(preparar_payload_portal(_payload()))
        if not batida:
            return _json({"ok": False, "error": "Batida nao encontrada.", "code": "nao_encontrada"}, 404)
        return _json({"ok": True, "batida": _receipt(batida)})

    @app.route("/api/v1/portal/ponto/diagnosticos", methods=["POST"])
    @_portal_authorized
    def api_portal_ponto_diagnosticos():
        # Mesmo contrato do quiosque: eventos locais anonimizados sob a
        # autoridade do dispositivo do Portal (prova assinada do navegador).
        resultado = registrar_diagnosticos_dispositivo(preparar_payload_portal(_payload()))
        return _json({"ok": True, **resultado})

    @app.route("/api/v1/portal/ponto/foto/<int:funcionario_id>", methods=["GET"])
    @_portal_authorized(offline=False)
    def api_portal_ponto_foto(funcionario_id: int):
        preparar_payload_portal({
            "identificador_unico": request.headers.get("X-Device-Id", ""),
            "chave": request.headers.get("X-Device-Credential", ""),
        })
        if not funcionario_autorizado_piloto(funcionario_id):
            raise PermissionError("Funcionario nao autorizado para a batida.")
        # SA-03: foto de colega responde 404 (nao 403, que revoga o aparelho no cliente).
        if funcionario_id != _session_employee_id():
            return _json({"ok": False, "error": "Foto nao encontrada.", "code": "nao_encontrada"}, 404)
        foto = ler_foto_funcionario(funcionario_id) or ler_foto_biometria(funcionario_id)
        if not foto:
            return _json({"ok": False, "error": "Foto nao encontrada.", "code": "nao_encontrada"}, 404)
        return Response(
            foto["data"], mimetype=foto.get("mimetype", "image/jpeg"),
            headers={"Cache-Control": "private, no-store, max-age=0", "Pragma": "no-cache"},
        )
