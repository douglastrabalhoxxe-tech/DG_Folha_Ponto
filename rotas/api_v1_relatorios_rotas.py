"""Contratos v1 para relatorios, assinaturas e fechamento mensal."""

from __future__ import annotations

from typing import Any, cast

from nucleo.api_contract import publish_handler_result
from nucleo.application_handlers import application_handler
from nucleo.auth import login_required


def init_api_v1_relatorios_routes(app: Any):
    def call(endpoint: Any, resource: Any, *args: Any, transform: Any=None):
        return publish_handler_result(
            application_handler(app, endpoint),
            resource,
            *args,
            transform=transform,
        )

    def versionar_urls_aceite(data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data_map = cast(dict[str, Any], data)
        items = cast(list[Any], data_map.get("itens") or [])
        for item in items:
            if isinstance(item, dict):
                item_map = cast(dict[str, Any], item)
            else:
                continue
            if item_map.get("url_foto"):
                old_prefix = "/api/relatorio/assinatura/"
                old_url = str(item_map["url_foto"])
                parts = old_url.removeprefix(old_prefix).split("/")
                if old_url.startswith(old_prefix) and len(parts) == 4:
                    fid, mes, ano, _foto = parts
                    item_map["url_foto"] = (
                        f"/api/v1/relatorios/{fid}/{mes}/{ano}/assinatura/foto"
                    )
        return data_map

    @app.route(
        "/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/fechamento/pago",
        methods=["POST"],
    )
    @login_required
    def api_v1_relatorio_marcar_pago(fid: Any, mes: Any, ano: Any):
        """Marca o fechamento individual como pago.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Fechamento pago}
          403: {description: Sem permissao de fechamento}
          404: {description: Funcionario nao encontrado}
        """
        return call("api_relatorio_marcar_pago", "relatorios.fechamento", fid, mes, ano)

    @app.route(
        "/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/fechamento/liberacao-aceite",
        methods=["POST"],
    )
    @login_required
    def api_v1_relatorio_liberar_aceite(fid: Any, mes: Any, ano: Any):
        """Libera o espelho individual para aceite do funcionario.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Aceite liberado pelo RH}
          403: {description: Sem permissao de fechamento}
          404: {description: Funcionario nao encontrado}
        """
        return call(
            "api_relatorio_liberar_aceite",
            "relatorios.liberacao_aceite",
            fid,
            mes,
            ano,
        )

    @app.route(
        "/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/fechamento/revogacao-aceite",
        methods=["POST"],
    )
    @login_required
    def api_v1_relatorio_revogar_aceite(fid: Any, mes: Any, ano: Any):
        """Desfaz a liberacao do espelho ainda nao aceito pelo funcionario.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Liberacao de aceite desfeita}
          403: {description: Sem permissao de fechamento}
          409: {description: Espelho nao liberado ou ja aceito}
        """
        return call(
            "api_relatorio_revogar_aceite",
            "relatorios.revogacao_aceite",
            fid,
            mes,
            ano,
        )

    @app.route(
        "/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/fechamento/transferencia",
        methods=["POST"],
    )
    @login_required
    def api_v1_relatorio_transferir(fid: Any, mes: Any, ano: Any):
        """Transfere o saldo do fechamento para o mes seguinte.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Saldo transferido}
          403: {description: Sem permissao de fechamento}
          404: {description: Funcionario nao encontrado}
        """
        return call(
            "api_relatorio_transferir", "relatorios.transferencia", fid, mes, ano
        )

    @app.route(
        "/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/assinatura",
        methods=["POST"],
    )
    @login_required
    def api_v1_relatorio_assinar(fid: Any, mes: Any, ano: Any):
        """Registra o aceite facial do espelho pelo proprio funcionario.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Assinatura registrada}
          400: {description: Prova de identidade ou termo invalido}
          403: {description: Fora do escopo do funcionario}
        """
        return call("api_relatorio_assinar", "relatorios.assinatura", fid, mes, ano)

    @app.route(
        "/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/assinatura/challenge",
        methods=["GET"],
    )
    @login_required
    def api_v1_relatorio_assinatura_challenge(fid: Any, mes: Any, ano: Any):
        """Emite desafio temporario para autenticacao do aceite.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Desafio emitido}
          403: {description: Fora do escopo do funcionario}
          404: {description: Funcionario nao encontrado}
        """
        return call(
            "api_relatorio_assinatura_challenge",
            "relatorios.assinatura_challenge",
            fid,
            mes,
            ano,
        )

    @app.route(
        "/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/assinatura/foto",
        methods=["GET"],
    )
    @login_required
    def api_v1_relatorio_assinatura_foto(fid: Any, mes: Any, ano: Any):
        """Retorna a foto de auditoria do aceite.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        produces: [image/jpeg, image/png]
        responses:
          200: {description: Arquivo de imagem}
          403: {description: Sem permissao de auditoria}
          404: {description: Foto nao encontrada}
        """
        return call(
            "api_relatorio_assinatura_foto", "relatorios.assinatura_foto", fid, mes, ano
        )

    @app.route("/api/v1/relatorios/termo-ciencia", methods=["GET"])
    @login_required
    def api_v1_relatorio_termo_ciencia():
        """Retorna o termo de ciencia vigente.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Termo vigente}
        """
        return call("api_relatorio_termo_ciencia", "relatorios.termo_ciencia")

    @app.route("/api/v1/relatorios/aceites-eletronicos", methods=["GET"])
    @login_required
    def api_v1_relatorio_aceites_eletronicos():
        """Lista o estado dos aceites eletronicos do periodo.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer}
          - {name: ano, in: query, type: integer}
          - {name: apenas_obrigatorios, in: query, type: boolean}
        responses:
          200: {description: Aceites do periodo}
          400: {description: Periodo invalido}
        """
        return call(
            "api_relatorio_aceites_eletronicos",
            "relatorios.aceites",
            transform=versionar_urls_aceite,
        )

    @app.route("/api/v1/relatorios/fechamentos/pacote", methods=["GET"])
    @login_required
    def api_v1_relatorio_pacote_fechamento():
        """Baixa o pacote ZIP do fechamento mensal.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        produces: [application/zip]
        parameters:
          - {name: mes, in: query, type: integer, required: true}
          - {name: ano, in: query, type: integer, required: true}
        responses:
          200: {description: Arquivo ZIP}
          400: {description: Periodo invalido}
        """
        return call("api_relatorio_pacote_fechamento", "relatorios.pacote")

    @app.route("/api/v1/relatorios/fechamentos/guiado", methods=["GET"])
    @login_required
    def api_v1_relatorio_fechamento_guiado():
        """Retorna o checklist e cockpit do fechamento guiado.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer, required: true}
          - {name: ano, in: query, type: integer, required: true}
        responses:
          200: {description: Fechamento guiado}
          400: {description: Periodo invalido}
        """
        return call("api_relatorio_fechamento_guiado", "relatorios.fechamento_guiado")

    @app.route("/api/v1/relatorios/fechamentos/guiado/etapas", methods=["PUT"])
    @login_required
    def api_v1_relatorio_fechamento_guiado_etapa():
        """Atualiza uma etapa do fechamento guiado.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Etapa atualizada}
          400: {description: Etapa ou periodo invalido}
        """
        return call(
            "api_relatorio_fechamento_guiado_etapa",
            "relatorios.fechamento_etapa",
        )

    @app.route("/api/v1/relatorios/fechamentos/guiado/finalizacao", methods=["POST"])
    @login_required
    def api_v1_relatorio_fechamento_guiado_finalizar():
        """Finaliza o fechamento mensal guiado.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Fechamento finalizado}
          400: {description: Existem bloqueios ou dados invalidos}
        """
        return call(
            "api_relatorio_fechamento_guiado_finalizar",
            "relatorios.fechamento_finalizacao",
        )

    @app.route("/api/v1/relatorios/fechamentos/guiado/reabertura", methods=["POST"])
    @login_required
    def api_v1_relatorio_fechamento_guiado_reabrir():
        """Reabre um fechamento mensal com justificativa.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Fechamento reaberto}
          400: {description: Justificativa ou periodo invalido}
        """
        return call(
            "api_relatorio_fechamento_guiado_reabrir",
            "relatorios.fechamento_reabertura",
        )

    @app.route("/api/v1/relatorios/fechamentos/pacote-rh", methods=["GET"])
    @login_required
    def api_v1_relatorio_pacote_rh():
        """Baixa o pacote RH mensal em ZIP.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        produces: [application/zip]
        parameters:
          - {name: mes, in: query, type: integer, required: true}
          - {name: ano, in: query, type: integer, required: true}
        responses:
          200: {description: Arquivo ZIP}
          400: {description: Periodo invalido}
        """
        return call("api_relatorio_pacote_rh", "relatorios.pacote_rh")

    @app.route("/api/v1/relatorios/ciencia/falhas", methods=["GET"])
    @login_required
    def api_v1_relatorio_ciencia_falhas():
        """Resume falhas recentes de ciencia eletronica.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: dias, in: query, type: integer}
        responses:
          200: {description: Resumo de falhas}
        """
        return call("api_relatorio_ciencia_falhas", "relatorios.ciencia_falhas")

    @app.route("/api/v1/relatorios/fechamentos/exportacao-contabil", methods=["GET"])
    @login_required
    def api_v1_relatorio_export_contabil():
        """Baixa a exportacao contabil do periodo.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        produces: [application/vnd.openxmlformats-officedocument.spreadsheetml.sheet]
        parameters:
          - {name: mes, in: query, type: integer, required: true}
          - {name: ano, in: query, type: integer, required: true}
        responses:
          200: {description: Planilha contabil}
          400: {description: Periodo invalido}
        """
        return call("api_relatorio_export_contabil", "relatorios.exportacao_contabil")

    @app.route("/api/v1/relatorios/contestacoes", methods=["GET"])
    @login_required
    def api_v1_relatorio_contestacoes():
        """Lista contestacoes de espelho para tratamento do RH.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: mes, in: query, type: integer}
          - {name: ano, in: query, type: integer}
          - {name: status, in: query, type: string}
          - {name: abertas, in: query, type: boolean}
        responses:
          200: {description: Contestacoes encontradas}
        """
        return call("api_relatorio_contestacoes", "relatorios.contestacoes")

    @app.route("/api/v1/relatorios/contestacoes/<int:cid>", methods=["PATCH"])
    @login_required
    def api_v1_relatorio_contestacoes_tratar(cid: Any):
        """Registra o parecer do RH sobre uma contestacao.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        parameters:
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Contestacao tratada}
          400: {description: Parecer ou status invalido}
        """
        return call(
            "api_relatorio_contestacoes_tratar",
            "relatorios.contestacao",
            cid,
        )

    @app.route(
        "/api/v1/relatorios/<int:fid>/<int:mes>/<int:ano>/jornada",
        methods=["GET"],
    )
    @login_required
    def api_v1_jornada_resumo(fid: Any, mes: Any, ano: Any):
        """Retorna o resumo de jornada usado no relatorio mensal.
        ---
        tags: [Relatorios v1]
        security: [{CookieSession: []}, {BearerAuth: []}]
        responses:
          200: {description: Resumo da jornada}
          403: {description: Fora do escopo do usuario}
          404: {description: Funcionario nao encontrado}
        """
        return call("api_jornada_resumo", "relatorios.jornada", fid, mes, ano)

    return app
# pyright: reportUnusedFunction=false
