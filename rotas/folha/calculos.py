"""Folha do mes, simulacao, gravacao, aprovacao, holerite e planilha do contador."""

from flask import Flask, redirect, url_for
from flask.typing import ResponseReturnValue

from modelos.auditoria_model import log_acao
from nucleo.api_response import api_v1_ok
from nucleo.auth import get_session_funcionario_id
from servicos.folha import configuracao, documentos, registro
from servicos.folha.comum import competencia
from servicos.push_notification_service import notify_funcionario

from .comum import CONFERIR, GERIR, arquivo, baixar_holerite, logger, pagina, payload, request, rota, usuario


def _avisar(funcionario_id: int, titulo: str) -> None:
    """O calculo ja foi aprovado; falha no aviso nao desfaz. O aviso nao leva valor."""
    try:
        notify_funcionario(
            funcionario_id, tipo="holerite", titulo="Demonstrativo disponível",
            corpo=f"{titulo}: seu demonstrativo está no portal.", corpo_push="Abra o portal para conferir.",
            url="/app/funcionario/holerites",
        )
    except Exception:
        logger.exception("Falha ao avisar o funcionario no portal")


def init_calculos(app: Flask) -> None:
    @app.route("/folha")
    @rota(GERIR, CONFERIR, com_modulo_desligado=True)
    def folha() -> ResponseReturnValue:
        if not configuracao.ativa():
            return redirect(url_for("folha_configuracao"))
        mes = competencia(request.args.get("mes") or registro.mes_padrao())
        itens = registro.painel(mes)
        log_acao(usuario(), "VISUALIZACAO_FOLHA", "folha_calculos", detalhes={"mes": mes})
        return pagina(
            "folha/mes.html", mes=mes, itens=itens, totais=registro.totais(itens),
            aprovados=configuracao.carregar()["aprovados"],
        )

    @app.route("/folha/simular", methods=["POST"])
    @rota(GERIR)
    def folha_simular() -> ResponseReturnValue:
        dados = {campo: valor for campo, valor in request.form.items() if campo != "csrf_token"}
        return pagina(
            "folha/simulacao.html", pedido=dados, resultado=registro.simular(dados), tipos=configuracao.TIPOS
        )

    @app.route("/folha/calculos/<int:calculo_id>")
    @rota(GERIR, CONFERIR)
    def folha_calculo(calculo_id: int) -> ResponseReturnValue:
        calculo = registro.abrir(calculo_id)
        log_acao(usuario(), "VISUALIZACAO_FOLHA", "folha_calculos", registro_id=calculo_id)
        em_conferencia = calculo["status"] == "conferencia"
        return pagina(
            "folha/calculo.html", calculo=calculo, resultado=calculo["resultado"],
            pendencias=registro.pendencias_para_aprovar(calculo) if em_conferencia else [],
        )

    @app.route("/folha/calculos/<int:calculo_id>/holerite.pdf")
    @rota(GERIR, CONFERIR)
    def folha_holerite(calculo_id: int) -> ResponseReturnValue:
        return baixar_holerite(registro.abrir(calculo_id))

    @app.route("/folha/planilha.csv")
    @rota(GERIR, CONFERIR)
    def folha_planilha() -> ResponseReturnValue:
        mes = competencia(request.args.get("mes"))
        log_acao(usuario(), "DOWNLOAD_PLANILHA_FOLHA", "folha_calculos", detalhes={"mes": mes})
        return arquivo(documentos.planilha_do_contador(registro.do_mes(mes)), f"folha-{mes}.csv", "text/csv")

    @app.route("/api/v1/folha/calculos", methods=["POST"])
    @rota(GERIR)
    def api_v1_folha_gravar() -> ResponseReturnValue:
        """
        Grava o calculo de uma pessoa como nova versao.
        ---
        tags:
          - Folha
        responses:
          200:
            description: Calculo gravado
        """
        gravado = registro.gravar(payload(), usuario=usuario(), ator_id=get_session_funcionario_id())
        aviso = " ".join(["", "Atenção:", *gravado["avisos"]]) if gravado["avisos"] else ""
        return api_v1_ok(gravado, message=f"Cálculo gravado, versão {gravado['versao']}.{aviso}")

    @app.route("/api/v1/folha/mes", methods=["POST"])
    @rota(GERIR)
    def api_v1_folha_mes() -> ResponseReturnValue:
        """
        Grava a folha do mes de todos que estao sem pendencia.
        ---
        tags:
          - Folha
        responses:
          200:
            description: Folha gravada
        """
        dados = payload()
        resultado = registro.gravar_todos(
            competencia(dados.get("mes")), dados, usuario=usuario(), ator_id=get_session_funcionario_id()
        )
        mensagem = f"{len(resultado['feitos'])} cálculo(s) gravado(s)."
        if resultado["pendentes"]:
            mensagem += f" Atenção: {len(resultado['pendentes'])} pessoa(s) com pendência ficaram de fora."
        return api_v1_ok(resultado, message=mensagem)

    @app.route("/api/v1/folha/calculos/<int:calculo_id>/<acao>", methods=["POST"])
    @rota(GERIR)
    def api_v1_folha_avancar(calculo_id: int, acao: str) -> ResponseReturnValue:
        """
        Aprova, registra o pagamento ou cancela um calculo.
        ---
        tags:
          - Folha
        responses:
          200:
            description: Situacao alterada
        """
        feito = registro.avancar(
            calculo_id, acao, payload(), usuario=usuario(), ator_id=get_session_funcionario_id()
        )
        if feito["status"] == "aprovado":
            _avisar(feito["funcionario_id"], feito["titulo"])
        return api_v1_ok({"id": calculo_id, "status": feito["status"]}, message=f"Cálculo {feito['status']}.")
