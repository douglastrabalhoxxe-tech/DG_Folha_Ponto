"""Tela de empresas e limites das instâncias criadas por ela."""

from __future__ import annotations

from typing import Any

from flask import Flask, abort, flash, jsonify, make_response, redirect, render_template, request, session, url_for
from flask.typing import ResponseReturnValue

from nucleo import paths
from nucleo.api_response import api_v1_error
from nucleo.auth import is_admin, login_required
from servicos.empresas import configuracao, pedidos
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


def _bloquear_acao_do_servidor() -> ResponseReturnValue | None:
    if request.endpoint not in ACOES_DO_SERVIDOR:
        return None
    mensagem = "Esta ação é do servidor e não está disponível nesta empresa."
    return api_v1_error("acao_do_servidor", mensagem, status=403)


def _situacao(empresa: dict[str, Any]) -> dict[str, Any]:
    """Texto simples para a tela, sem os nomes internos da fila."""
    estado = empresa["status"]
    if estado == pedidos.ERRO:
        cor, texto = "danger", "Não foi criada"
    elif estado == pedidos.NOVA_SENHA:
        cor, texto = "warning", "Trocando a senha"
    elif estado != pedidos.CONCLUIDO:
        cor, texto = "warning", "Preparando"
    elif respondendo(empresa["port"]):
        cor, texto = "success", "No ar"
    else:
        cor, texto = "danger", "Fora do ar"
    return {
        "id": empresa["id"],
        "nome": empresa["empresa_nome"],
        "endereco": configuracao.endereco(empresa["tenant"], empresa["port"]),
        "criada": estado in pedidos.INSTALADAS,
        "pode_gerar_senha": estado in (pedidos.CONCLUIDO, pedidos.ERRO),
        "falhou": estado == pedidos.ERRO,
        "cor": cor,
        "situacao": texto,
        "mensagem": empresa["message"],
    }


def init_empresas_routes(app: Flask) -> None:
    painel = not paths.empresa_isolada()
    app.jinja_env.globals["painel_de_empresas"] = painel
    if not painel:
        app.before_request(_bloquear_acao_do_servidor)

    def _exigir_painel() -> None:
        if paths.empresa_isolada():
            abort(404)
        if not is_admin():
            abort(403)

    def _pagina(acesso: dict[str, Any] | None = None) -> ResponseReturnValue:
        resposta = make_response(
            render_template(
                "empresas.html",
                empresas=[_situacao(item) for item in pedidos.listar()],
                acesso=acesso,
                ligado=configuracao.supervisor_ligado(),
                dominio=configuracao.dominio(),
                nome_maximo=pedidos.NOME_MAXIMO,
            )
        )
        # A senha provisória aparece uma vez e não fica guardada no navegador.
        resposta.headers["Cache-Control"] = "no-store"
        return resposta

    def _acesso(empresa_id: int, senha: str) -> ResponseReturnValue:
        empresa = next(item for item in pedidos.listar() if item["id"] == empresa_id)
        return _pagina({**_situacao(empresa), "senha": senha})

    @app.route("/admin/empresas", methods=["GET", "POST"])
    @app.route("/admin/tenants", methods=["GET", "POST"])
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

    @app.route("/admin/empresas/situacao")
    @login_required
    def admin_empresas_situacao() -> ResponseReturnValue:
        _exigir_painel()
        return jsonify([_situacao(item) for item in pedidos.listar()])
