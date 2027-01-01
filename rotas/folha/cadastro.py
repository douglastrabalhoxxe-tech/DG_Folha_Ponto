"""Ficha da folha de cada pessoa: contrato, salario, dependentes, lancamentos e calculos."""

from flask import Flask
from flask.typing import ResponseReturnValue

from modelos.auditoria_model import log_acao
from nucleo.api_response import api_v1_ok
from servicos import ferias_service
from servicos.folha import cadastro, configuracao, registro, rescisao, verbas
from servicos.folha.comum import competencia

from .comum import GERIR, pagina, payload, request, rota, usuario

SALVAR = {
    "ficha": (cadastro.salvar_ficha, "Ficha salva."),
    "salario": (cadastro.registrar_salario, "Salário registrado."),
    "dependente": (cadastro.salvar_dependente, "Dependente incluído."),
    "lancamento": (cadastro.lancar, "Lançamento incluído."),
    "classificar": (cadastro.classificar, "Tipo do vale salvo."),
}


def init_cadastro(app: Flask) -> None:
    @app.route("/folha/funcionario/<int:funcionario_id>")
    @rota(GERIR)
    def folha_funcionario(funcionario_id: int) -> ResponseReturnValue:
        func = cadastro.funcionario(funcionario_id)
        mes = competencia(request.args.get("mes") or registro.mes_padrao())
        log_acao(usuario(), "VISUALIZACAO_FOLHA", "folha_fichas", registro_id=funcionario_id)
        return pagina(
            "folha/funcionario.html", func=func, mes=mes, ficha=cadastro.ficha(funcionario_id),
            salarios=cadastro.salarios(funcionario_id), dependentes=cadastro.dependentes(funcionario_id),
            lancamentos=cadastro.lancamentos(funcionario_id), vales=cadastro.vales_e_ajustes(funcionario_id, mes),
            ferias=[f for f in ferias_service.listar([func]) if f["status"] == "aprovado"],
            calculos=registro.do_funcionario(funcionario_id), categorias=cadastro.CATEGORIAS,
            graus=cadastro.INSALUBRIDADE, verbas=verbas, tipos=configuracao.TIPOS, motivos=rescisao.MOTIVOS,
            avisos_previos=rescisao.AVISOS,
        )

    @app.route("/api/v1/folha/funcionarios/<int:funcionario_id>/<acao>", methods=["POST"])
    @rota(GERIR)
    def api_v1_folha_funcionario(funcionario_id: int, acao: str) -> ResponseReturnValue:
        """
        Salva ficha, salario, dependente, lancamento ou tipo de um vale.
        ---
        tags:
          - Folha
        responses:
          200:
            description: Dados salvos
        """
        if acao not in SALVAR:
            raise ValueError("Ação inválida.")
        salvar, mensagem = SALVAR[acao]
        salvar(funcionario_id, payload(), usuario=usuario())
        return api_v1_ok({"funcionario_id": funcionario_id}, message=mensagem)

    @app.route("/api/v1/folha/dependentes/<int:dependente_id>/encerrar", methods=["POST"])
    @rota(GERIR)
    def api_v1_folha_dependente(dependente_id: int) -> ResponseReturnValue:
        """
        Informa o ultimo mes em que o dependente conta.
        ---
        tags:
          - Folha
        responses:
          200:
            description: Dependente encerrado
        """
        cadastro.encerrar_dependente(dependente_id, payload(), usuario=usuario())
        return api_v1_ok({"id": dependente_id}, message="Dependente encerrado.")

    @app.route("/api/v1/folha/lancamentos/<int:lancamento_id>/<acao>", methods=["POST"])
    @rota(GERIR)
    def api_v1_folha_lancamento(lancamento_id: int, acao: str) -> ResponseReturnValue:
        """
        Encerra um lancamento que se repete ou cancela um lancamento errado.
        ---
        tags:
          - Folha
        responses:
          200:
            description: Lancamento alterado
        """
        if acao == "encerrar":
            cadastro.encerrar_lancamento(lancamento_id, payload(), usuario=usuario())
        elif acao == "cancelar":
            cadastro.cancelar_lancamento(lancamento_id, usuario=usuario())
        else:
            raise ValueError("Ação inválida.")
        return api_v1_ok({"id": lancamento_id}, message="Lançamento alterado.")
