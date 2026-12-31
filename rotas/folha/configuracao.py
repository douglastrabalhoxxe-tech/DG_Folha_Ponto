"""Ligar o modulo, regras, tabelas legais e aprovacao do contador."""

from flask import Flask
from flask.typing import ResponseReturnValue

from nucleo.api_response import api_v1_ok
from servicos.folha import configuracao, tabelas, verbas

from .comum import CONFERIR, GERIR, pagina, payload, rota, usuario


def init_configuracao(app: Flask) -> None:
    @app.route("/folha/configuracao")
    @rota(CONFERIR, GERIR, com_modulo_desligado=True)
    def folha_configuracao() -> ResponseReturnValue:
        return pagina(
            "folha/configuracao.html", config=configuracao.carregar(), opcoes=configuracao.OPCOES,
            tipos=configuracao.TIPOS, tabelas=tabelas.listar(), nomes_tabelas=tabelas.NOMES,
            faixas=tabelas.FAIXAS, verbas=verbas.LISTA,
        )

    @app.route("/api/v1/folha/configuracao/<acao>", methods=["POST"])
    @rota(CONFERIR, com_modulo_desligado=True)
    def api_v1_folha_configuracao(acao: str) -> ResponseReturnValue:
        """
        Liga ou desliga a folha, salva as regras e aprova um tipo de calculo.
        ---
        tags:
          - Folha
        responses:
          200:
            description: Configuracao salva
        """
        dados = payload()
        if acao in ("ligar", "desligar"):
            configuracao.ligar(acao == "ligar", usuario=usuario())
            mensagem = "Folha ligada." if acao == "ligar" else "Folha desligada. Nada foi apagado."
        elif acao == "regras":
            mudou = configuracao.salvar_opcoes(dados, usuario=usuario())
            mensagem = "Regras salvas." + (" As aprovações do contador precisam ser refeitas." if mudou else "")
        elif acao == "aprovar":
            configuracao.aprovar_tipo(str(dados.get("tipo") or ""), dados, usuario=usuario())
            mensagem = "Tipo de cálculo aprovado."
        elif acao == "reprovar":
            configuracao.retirar_aprovacao(str(dados.get("tipo") or ""), usuario=usuario())
            mensagem = "Aprovação retirada."
        else:
            raise ValueError("Ação inválida.")
        return api_v1_ok({"acao": acao}, message=mensagem)

    @app.route("/api/v1/folha/tabelas", methods=["POST"])
    @rota(CONFERIR, com_modulo_desligado=True)
    def api_v1_folha_tabelas() -> ResponseReturnValue:
        """
        Cadastra uma tabela legal com vigencia e fonte.
        ---
        tags:
          - Folha
        responses:
          200:
            description: Tabela cadastrada
        """
        return api_v1_ok(
            {"id": tabelas.cadastrar(payload(), usuario=usuario())},
            message="Tabela cadastrada. Confira os valores com a publicação oficial.",
        )

    @app.route("/api/v1/folha/tabelas/<int:tabela_id>/conferir", methods=["POST"])
    @rota(CONFERIR, com_modulo_desligado=True)
    def api_v1_folha_tabela_conferir(tabela_id: int) -> ResponseReturnValue:
        """
        Marca que a tabela foi comparada com a publicacao oficial.
        ---
        tags:
          - Folha
        responses:
          200:
            description: Tabela conferida
        """
        tabelas.conferir(tabela_id, usuario=usuario())
        return api_v1_ok({"id": tabela_id}, message="Tabela marcada como conferida.")
