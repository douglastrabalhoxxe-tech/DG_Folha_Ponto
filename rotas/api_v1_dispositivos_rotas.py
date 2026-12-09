"""Contratos v1 para tablets, facial, sincronizacao e artefatos APK."""

from __future__ import annotations

from typing import Any, cast

from nucleo.api_contract import publish_handler_result
from nucleo.application_handlers import application_handler


def _versionar_urls_dispositivo(value: Any) -> Any:
    """Atualiza links internos sem alterar os demais dados do dominio."""
    if isinstance(value, dict):
        value_map = cast(dict[Any, Any], value)
        return {
            key: _versionar_urls_dispositivo(item) for key, item in value_map.items()
        }
    if isinstance(value, list):
        return [_versionar_urls_dispositivo(item) for item in cast(list[Any], value)]
    if isinstance(value, str):
        return value.replace(
            "/api/tablet-piloto/",
            "/api/v1/dispositivos/",
        )
    return value


_ROUTES = (
    ("", ("GET", "POST"), "api_tablet_dispositivos", "dispositivos.colecao"),
    (
        "/<int:dispositivo_id>",
        ("PATCH",),
        "api_tablet_atualizar_dispositivo",
        "dispositivos.item",
    ),
    (
        "/<int:dispositivo_id>",
        ("DELETE",),
        "api_tablet_excluir_dispositivo",
        "dispositivos.item",
    ),
    (
        "/<int:dispositivo_id>/revogacao",
        ("POST",),
        "api_tablet_revogar_dispositivo",
        "dispositivos.revogacao",
    ),
    (
        "/<int:dispositivo_id>/gps",
        ("PATCH",),
        "api_tablet_configurar_gps",
        "dispositivos.gps",
    ),
    (
        "/<int:dispositivo_id>/terminal",
        ("PATCH",),
        "api_tablet_configurar_modo_terminal",
        "dispositivos.terminal",
    ),
    (
        "/<int:dispositivo_id>/credenciais",
        ("POST",),
        "api_tablet_regenerar_codigo",
        "dispositivos.credencial",
    ),
    (
        "/<int:dispositivo_id>/comandos/sincronizacao",
        ("POST",),
        "api_tablet_solicitar_sincronizacao",
        "dispositivos.comando_sincronizacao",
    ),
    (
        "/comandos/sincronizacao/proximo",
        ("POST",),
        "api_tablet_proximo_comando_sincronizacao",
        "dispositivos.comando_sincronizacao_pendente",
    ),
    (
        "/comandos/sincronizacao/<token>/resultado",
        ("POST",),
        "api_tablet_resultado_comando_sincronizacao",
        "dispositivos.comando_sincronizacao_resultado",
    ),
    (
        "/<int:dispositivo_id>/sincronizacoes/solicitacoes",
        ("POST",),
        "api_tablet_solicitar_sincronizacao",
        "dispositivos.solicitacao_sincronizacao",
    ),
    (
        "/sincronizacoes/comandos",
        ("POST",),
        "api_tablet_proximo_comando_sincronizacao",
        "dispositivos.comando_sincronizacao_pendente",
    ),
    (
        "/sincronizacoes/comandos/<int:comando_id>/resultado",
        ("POST",),
        "api_tablet_resultado_comando_sincronizacao_id",
        "dispositivos.comando_sincronizacao_resultado",
    ),
    (
        "/funcionarios",
        ("GET", "POST"),
        "api_tablet_funcionarios",
        "dispositivos.funcionarios",
    ),
    (
        "/funcionarios/terminal",
        ("GET",),
        "api_tablet_funcionarios_terminal",
        "dispositivos.funcionarios_terminal",
    ),
    (
        "/funcionarios/<int:funcionario_id>/revogacao",
        ("POST",),
        "api_tablet_revogar_funcionario",
        "dispositivos.funcionario_revogacao",
    ),
    (
        "/funcionarios/<int:funcionario_id>/foto",
        ("GET",),
        "api_tablet_funcionario_foto",
        "dispositivos.funcionario_foto",
    ),
    ("/pareamentos", ("POST",), "api_tablet_parear", "dispositivos.pareamento"),
    (
        "/offline/provisionamentos",
        ("POST",),
        "api_tablet_offline_provisionar",
        "dispositivos.offline_provisionamento",
    ),
    (
        "/offline/modelos/<model_id>",
        ("POST",),
        "api_tablet_offline_modelo",
        "dispositivos.offline_modelo",
    ),
    (
        "/biometrias",
        ("GET", "POST"),
        "api_tablet_biometrias",
        "dispositivos.biometrias",
    ),
    (
        "/biometrias/cadastro-quiosque",
        ("POST",),
        "api_tablet_biometria_cadastro_quiosque",
        "dispositivos.biometria_cadastro_quiosque",
    ),
    (
        "/biometrias/<int:funcionario_id>/foto",
        ("GET",),
        "api_tablet_biometria_foto",
        "dispositivos.biometria_foto",
    ),
    (
        "/biometrias/<int:funcionario_id>",
        ("DELETE",),
        "api_tablet_excluir_biometria",
        "dispositivos.biometria",
    ),
    ("/batidas", ("GET", "POST"), "api_tablet_batidas", "dispositivos.batidas"),
    (
        "/batidas/lote",
        ("POST",),
        "api_tablet_batidas_lote",
        "dispositivos.batidas_lote",
    ),
    (
        "/batidas/recibos",
        ("POST",),
        "api_tablet_batida_recibo",
        "dispositivos.batida_recibo",
    ),
    ("/batidas/hoje", ("GET",), "api_tablet_batidas_hoje", "dispositivos.batidas_hoje"),
    (
        "/diagnosticos",
        ("GET", "POST"),
        "api_tablet_diagnosticos",
        "dispositivos.diagnosticos",
    ),
    (
        "/batidas/<int:batida_id>/foto",
        ("GET",),
        "api_tablet_batida_foto_evidencia",
        "dispositivos.batida_foto",
    ),
    (
        "/batidas/<int:batida_id>/revisao",
        ("PATCH",),
        "api_tablet_revisar_batida",
        "dispositivos.batida_revisao",
    ),
    (
        "/batidas/<int:batida_id>",
        ("DELETE",),
        "api_tablet_excluir_batida",
        "dispositivos.batida",
    ),
    (
        "/divergencias-mapeamento",
        ("GET",),
        "api_tablet_divergencias_mapeamento",
        "dispositivos.divergencias",
    ),
    (
        "/divergencias-mapeamento/<int:batida_id>",
        ("PATCH",),
        "api_tablet_resolver_divergencia_mapeamento",
        "dispositivos.divergencia",
    ),
    (
        "/reconhecimento",
        ("POST",),
        "api_tablet_reconhecer",
        "dispositivos.reconhecimento",
    ),
    ("/resumo", ("GET",), "api_tablet_resumo", "dispositivos.resumo"),
    ("/eventos", ("GET",), "api_tablet_eventos", "dispositivos.eventos"),
    ("/sincronizacoes", ("POST",), "api_tablet_sync", "dispositivos.sincronizacao"),
    (
        "/sincronizacoes/logs",
        ("GET",),
        "api_tablet_sync_log",
        "dispositivos.sincronizacao_logs",
    ),
    (
        "/apks/historico",
        ("GET",),
        "api_tablet_apk_historico",
        "dispositivos.apk_historico",
    ),
    ("/apks/release", ("GET",), "api_tablet_apk_release", "dispositivos.apk_release"),
    (
        "/apks/release/simulacoes",
        ("POST",),
        "api_tablet_apk_release_simulacao",
        "dispositivos.apk_simulacao",
    ),
    (
        "/apks/release/aceites",
        ("POST",),
        "api_tablet_apk_release_aceite",
        "dispositivos.apk_aceite",
    ),
    ("/apks/download", ("GET",), "download_android_apk", "dispositivos.apk_download"),
    (
        "/apks/atualizacoes",
        ("POST",),
        "api_tablet_apk_atualizacao",
        "dispositivos.apk_atualizacao",
    ),
    (
        "/apks/atualizacoes/download",
        ("POST",),
        "download_android_apk_dispositivo",
        "dispositivos.apk_atualizacao_download",
    ),
    ("/comparacao", ("GET",), "api_tablet_comparacao", "dispositivos.comparacao"),
    (
        "/mesclas/simulacao",
        ("GET",),
        "api_tablet_mescla_simulacao",
        "dispositivos.mescla_simulacao",
    ),
    ("/mesclas", ("POST",), "api_tablet_mescla_aplicar", "dispositivos.mescla"),
)

_DEVICE_AUTH_ENDPOINTS = {
    "api_tablet_parear",
    "api_tablet_offline_provisionar",
    "api_tablet_offline_modelo",
    "api_tablet_funcionario_foto",
    "api_tablet_funcionarios_terminal",
    "api_tablet_biometria_foto",
    "api_tablet_biometria_cadastro_quiosque",
    "api_tablet_batidas",
    "api_tablet_batidas_lote",
    "api_tablet_batida_recibo",
    "api_tablet_diagnosticos",
    "api_tablet_reconhecer",
    "api_tablet_sync",
    "api_tablet_apk_atualizacao",
    "download_android_apk_dispositivo",
    "api_tablet_proximo_comando_sincronizacao",
    "api_tablet_resultado_comando_sincronizacao",
    "api_tablet_resultado_comando_sincronizacao_id",
}


def _swagger_doc(methods: Any, path: Any):
    method_label = ", ".join(methods)
    security = (
        "[]"
        if path in {
            "/pareamentos",
            "/reconhecimento",
            "/batidas",
            "/batidas/lote",
            "/sincronizacoes",
        }
        else "[{CookieSession: []}, {BearerAuth: []}]"
    )
    return f"""Contrato versionado de dispositivo ({method_label}).
    ---
    tags: [Dispositivos v1]
    security: {security}
    responses:
      200: {{description: Operacao concluida}}
      400: {{description: Dados invalidos}}
      401: {{description: Autenticacao obrigatoria}}
      403: {{description: Dispositivo ou usuario sem permissao}}
      404: {{description: Recurso nao encontrado}}
      409: {{description: Conflito de estado}}
    """


def init_api_v1_dispositivos_routes(app: Any):
    for index, (suffix, methods, internal_endpoint, resource) in enumerate(_ROUTES):
        path = f"/api/v1/dispositivos{suffix}"

        def view(_endpoint: Any=internal_endpoint, _resource: Any=resource, **kwargs: Any):
            return publish_handler_result(
                application_handler(app, _endpoint),
                _resource,
                transform=_versionar_urls_dispositivo,
                **kwargs,
            )

        view.__name__ = f"api_v1_dispositivos_{index}"
        view.__doc__ = _swagger_doc(methods, suffix)
        view._device_csrf_exempt = internal_endpoint in _DEVICE_AUTH_ENDPOINTS
        app.add_url_rule(
            path,
            endpoint=view.__name__,
            view_func=view,
            methods=list(methods),
        )

    return app
