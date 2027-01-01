"""Painel de empresas e limites das instâncias criadas por ele.

O mesmo programa roda de três jeitos: o sistema principal, uma empresa ou o
painel. As telas de empresas só existem no painel, e o painel só tem elas.
"""

from __future__ import annotations

from typing import Any

from flask import Flask, abort, flash, jsonify, make_response, redirect, render_template, request, session, url_for
from flask.typing import ResponseReturnValue

from modelos.auditoria_model import log_acao
from nucleo import paths
from nucleo.api_response import api_v1_error
from nucleo.auth import is_super_admin, login_required
from nucleo.time_utils import to_local
from servicos.empresas import backup, configuracao, pedidos
from servicos.empresas.supervisor import respondendo

# Ações que mexem no servidor inteiro, e não só na empresa: todas as empresas
# usam o mesmo programa, então elas ficam só na instalação principal.
ACOES_DO_SERVIDOR = frozenset(
    {
        "api_config_paths_post",
        "api_config_shortcuts_post",
        "api_full_backup_create",
        "api_full_backup_restore",
        "api_full_backup_restore_cancel",
        "api_full_backup_upload",
    }
)


# Tudo o que o painel atende. O resto do sistema de ponto não existe nele.
TELAS_DO_PAINEL = frozenset(
    {
        "admin_empresas",
        "admin_empresas_acesso",
        "admin_empresas_codigo",
        "admin_empresas_mudar",
        "admin_empresas_situacao",
        "api_v1_conta_senha",
        "conta_seguranca",
        "health",
        "login",
        "logout",
        "ready",
        "static",
    }
)
_ENTRADAS = frozenset({"index", "dashboard"})


def _so_telas_do_painel() -> ResponseReturnValue | None:
    if request.endpoint in _ENTRADAS:
        return redirect(url_for("admin_empresas"))
    if request.endpoint not in TELAS_DO_PAINEL:
        abort(404)
    return None


def _bloquear_acao_do_servidor() -> ResponseReturnValue | None:
    if request.endpoint not in ACOES_DO_SERVIDOR:
        return None
    mensagem = "Esta ação é do servidor e não está disponível nesta empresa."
    return api_v1_error("acao_do_servidor", mensagem, status=403)


# Botões que a tela mostra em cada situação.
_ACOES = {
    pedidos.CONCLUIDO: ["abrir", "senha", "suspender"],
    pedidos.NOVA_SENHA: ["abrir"],
    pedidos.SUSPENSA: ["reativar"],
    pedidos.ERRO: ["repetir", "descartar"],
}
_MUDANCAS = {
    "suspender": (pedidos.suspender, "Empresa suspensa. Nenhum dado foi apagado."),
    "reativar": (pedidos.reativar, "Empresa reativada. Ela volta ao ar em instantes."),
    "descartar": (pedidos.descartar, "Pedido descartado."),
}


def _texto_do_backup(empresa: dict[str, Any]) -> str:
    if empresa["status"] not in (*pedidos.INSTALADAS, pedidos.SUSPENSA):
        return ""
    feito = backup.ultimo(empresa["tenant"])
    return f"Backup: {to_local(feito):%d/%m/%Y %H:%M}" if feito else "Ainda sem backup"


def _situacao(empresa: dict[str, Any]) -> dict[str, Any]:
    """Texto simples para a tela, sem os nomes internos da fila."""
    estado = empresa["status"]
    no_ar = estado in (pedidos.CONCLUIDO, pedidos.SUSPENSA) and respondendo(empresa["port"])
    if estado == pedidos.ERRO:
        cor, texto = "danger", "Não foi criada"
    elif estado == pedidos.SUSPENSA:
        cor, texto = ("warning", "Suspendendo") if no_ar else ("secondary", "Suspensa")
    elif estado == pedidos.NOVA_SENHA:
        cor, texto = "warning", "Trocando a senha"
    elif estado != pedidos.CONCLUIDO:
        cor, texto = "warning", "Preparando"
    elif no_ar:
        cor, texto = "success", "No ar"
    else:
        cor, texto = "danger", "Fora do ar"
    return {
        "id": empresa["id"],
        "nome": empresa["empresa_nome"],
        "endereco": configuracao.endereco(empresa["tenant"], empresa["port"]),
        "backup": _texto_do_backup(empresa),
        "acoes": _ACOES.get(estado, []),
        "cor": cor,
        "situacao": texto,
        "mensagem": empresa["message"],
    }


def init_empresas_routes(app: Flask) -> None:
    painel = paths.empresa_isolada() == configuracao.PAINEL
    app.jinja_env.globals["painel_de_empresas"] = painel
    app.jinja_env.globals["endereco_do_painel"] = (
        str if paths.empresa_isolada() else configuracao.endereco_do_painel
    )
    if painel:
        app.before_request(_so_telas_do_painel)
    elif paths.empresa_isolada():
        app.before_request(_bloquear_acao_do_servidor)

    def _exigir_painel() -> None:
        if not painel:
            abort(404)
        if not is_super_admin():
            abort(403)

    def _pagina(acesso: dict[str, Any] | None = None, codigo: str = "") -> ResponseReturnValue:
        resposta = make_response(
            render_template(
                "empresas.html",
                empresas=[_situacao(item) for item in pedidos.listar()],
                acesso=acesso,
                ligado=configuracao.supervisor_ligado(),
                dominio=configuracao.dominio(),
                codigo=codigo,
                tem_codigo=backup.tem_codigo(),
                nome_maximo=pedidos.NOME_MAXIMO,
            )
        )
        # Senha e código aparecem uma vez e não ficam guardados no navegador.
        resposta.headers["Cache-Control"] = "no-store"
        return resposta

    def _acesso(empresa_id: int, senha: str) -> ResponseReturnValue:
        empresa = next(item for item in pedidos.listar() if item["id"] == empresa_id)
        codigo = "" if backup.tem_codigo() else _novo_codigo()
        return _pagina({**_situacao(empresa), "senha": senha}, codigo)

    def _novo_codigo() -> str:
        codigo = backup.gerar_codigo()
        log_acao(str(session.get("username") or ""), "GERAR_CODIGO_DE_RECUPERACAO", "empresas")
        return codigo

    @app.route("/admin/tenants")
    @login_required
    def admin_tenants() -> ResponseReturnValue:
        """Endereço antigo, no sistema principal: leva ao painel."""
        if paths.empresa_isolada() or not configuracao.endereco_do_painel():
            abort(404)
        if not is_super_admin():
            abort(403)
        return redirect(configuracao.endereco_do_painel())

    @app.route("/admin/empresas", methods=["GET", "POST"])
    @login_required
    def admin_empresas() -> ResponseReturnValue:
        _exigir_painel()
        if request.method == "GET":
            return _pagina()
        try:
            if not configuracao.supervisor_ligado():
                raise ValueError("A criação de empresas está desligada neste servidor.")
            empresa_id, senha = pedidos.criar(
                request.form.get("nome", ""), str(session.get("username") or "")
            )
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("admin_empresas"))
        return _acesso(empresa_id, senha)

    @app.route("/admin/empresas/<int:empresa_id>/acesso", methods=["POST"])
    @login_required
    def admin_empresas_acesso(empresa_id: int) -> ResponseReturnValue:
        _exigir_painel()
        try:
            senha = pedidos.novo_acesso(empresa_id, str(session.get("username") or ""))
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("admin_empresas"))
        return _acesso(empresa_id, senha)

    @app.route("/admin/empresas/<int:empresa_id>/<acao>", methods=["POST"])
    @login_required
    def admin_empresas_mudar(empresa_id: int, acao: str) -> ResponseReturnValue:
        _exigir_painel()
        if acao not in _MUDANCAS:
            abort(404)
        mudar, aviso = _MUDANCAS[acao]
        try:
            mudar(empresa_id, str(session.get("username") or ""))
        except ValueError as exc:
            flash(str(exc), "danger")
        else:
            flash(aviso, "success")
        return redirect(url_for("admin_empresas"))

    @app.route("/admin/empresas/codigo", methods=["POST"])
    @login_required
    def admin_empresas_codigo() -> ResponseReturnValue:
        _exigir_painel()
        return _pagina(codigo=_novo_codigo())

    @app.route("/admin/empresas/situacao")
    @login_required
    def admin_empresas_situacao() -> ResponseReturnValue:
        _exigir_painel()
        return jsonify([_situacao(item) for item in pedidos.listar()])
