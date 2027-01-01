"""Telas e APIs de ferias, documentos, equipamentos, locais permitidos e atrasos.

A area de gestao respeita permissao e escopo; o portal so mostra dados da propria pessoa.
"""

import io
import logging
from collections.abc import Callable
from functools import wraps
from typing import Any

from flask import Flask, Response, redirect, render_template, request, send_file, session, url_for
from flask.typing import ResponseReturnValue

from modelos.funcionarios_model import get_funcionario, get_funcionarios
from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import (
    access_denied,
    get_session_funcionario_id,
    has_permission,
    is_portal_employee,
    login_required,
)
from nucleo.jornada import aplica_horario_fixo
from nucleo.time_utils import local_today
from nucleo.validacao import parse_int_arg, periodo_mes_ano
from servicos import (
    atrasos_service,
    cerca_service,
    documentos_rh_service,
    equipamentos_service,
    ferias_service,
)
from servicos.folha import configuracao
from servicos.push_notification_service import notify_funcionario
from servicos.rh_comum_service import data_br, identificador

from .funcionarios_rotas import _build_funcionario_app_context, _resolve_funcionario_app_fid

logger = logging.getLogger(__name__)
View = Callable[..., ResponseReturnValue]


def _rota(permissao: str = "") -> Callable[[View], View]:
    """Exige login e permissao (vazia = portal) e devolve erro de validacao como 4xx."""

    def decorar(handler: View) -> View:
        @wraps(handler)
        @login_required
        def dentro(*args: Any, **kwargs: Any) -> ResponseReturnValue:
            if not (has_permission(permissao) if permissao else is_portal_employee()):
                return access_denied()
            try:
                return handler(*args, **kwargs)
            except PermissionError as exc:
                return api_v1_error("fora_do_acesso", str(exc), status=403)
            except (ValueError, OverflowError) as exc:
                return api_v1_error("dados_invalidos", str(exc), status=400)

        return dentro

    return decorar


def _payload() -> dict[str, Any]:
    dados = request.get_json(silent=True)
    return dados if isinstance(dados, dict) else {}


def _usuario() -> str:
    return str(session.get("username") or "system")


def _equipe(*, com_inativos: bool = False) -> list[dict[str, Any]]:
    """Funcionarios no escopo de quem acessa; registros e relatorios incluem quem ja saiu."""
    return [dict(func) for func in get_funcionarios(apenas_ativos=not com_inativos, force_all=True)]


def _notificar(funcionario_id: int, tipo: str, titulo: str, corpo: str) -> None:
    """O pedido ja foi gravado; falha no aviso nao desfaz."""
    try:
        notify_funcionario(funcionario_id, tipo=tipo, titulo=titulo, corpo=corpo, url="/app/funcionario/rh")
    except Exception:
        logger.exception("Falha ao avisar o funcionario no portal")


def _mensagem(texto: str, avisos: list[str]) -> str:
    return " ".join([texto, *(f"Atenção: {aviso}" for aviso in avisos)])


def _pdf(conteudo: bytes, nome: str) -> Response:
    return send_file(io.BytesIO(conteudo), mimetype="application/pdf", as_attachment=True, download_name=nome)


def _baixar_documento(documento_id: int) -> ResponseReturnValue:
    try:
        conteudo, nome = documentos_rh_service.abrir(documento_id)
    except (PermissionError, ValueError):
        return "Documento não encontrado", 404
    # Sempre como anexo: arquivo enviado por terceiro nunca abre dentro do sistema.
    return send_file(io.BytesIO(conteudo), as_attachment=True, download_name=nome)


def init_rh_routes(app: Flask) -> None:
    _init_ferias(app)
    _init_documentos(app)
    _init_equipamentos(app)
    _init_jornada(app)
    _init_portal(app)


def _init_ferias(app: Flask) -> None:
    @app.route("/rh/ferias")
    @_rota("funcionarios.manage")
    def rh_ferias() -> ResponseReturnValue:
        mes, ano = periodo_mes_ano()
        fid = parse_int_arg("fid")
        clts = [func for func in _equipe() if aplica_horario_fixo(func)]
        escolhido = next((func for func in clts if func["id"] == fid), None)
        itens = ferias_service.listar(clts)
        return render_template(
            "rh_ferias.html", active="funcionarios", mes=mes, ano=ano, funcionarios=clts,
            escolhido=escolhido, periodos=ferias_service.periodos(escolhido) if escolhido else [],
            itens=itens, prazos=ferias_service.prazos(clts),
            semanas=ferias_service.calendario(itens, mes, ano),
        )

    @app.route("/api/v1/rh/ferias", methods=["POST"])
    @_rota("funcionarios.manage")
    def api_v1_rh_ferias() -> ResponseReturnValue:
        """
        Pedido de ferias feito pela gestao ou registro de ferias ja tiradas.
        ---
        tags:
          - RH
        responses:
          200:
            description: Ferias registradas
        """
        dados = _payload()
        resultado = ferias_service.registrar(
            identificador(dados, "funcionario_id"), dados, usuario=_usuario(), gestor=True,
            ator_id=get_session_funcionario_id(),
        )
        return api_v1_ok(resultado, message=_mensagem("Férias registradas.", resultado["avisos"]))

    @app.route("/api/v1/rh/ferias/<int:ferias_id>/<acao>", methods=["POST"])
    @_rota("funcionarios.manage")
    def api_v1_rh_ferias_decidir(ferias_id: int, acao: str) -> ResponseReturnValue:
        """
        Aprova, recusa ou cancela ferias.
        ---
        tags:
          - RH
        responses:
          200:
            description: Decisao registrada
        """
        dados = _payload()
        resultado = ferias_service.decidir(
            ferias_id, acao, dados, usuario=_usuario(), ator_id=get_session_funcionario_id()
        )
        avisos = list(resultado["avisos"])
        if resultado["dias_pulados"]:
            dias = ", ".join(data_br(dia) for dia in resultado["dias_pulados"])
            avisos.append(f"dias com lançamento ou de mês fechado não foram alterados: {dias}.")
        _notificar(
            resultado["funcionario_id"], "ferias", "Férias",
            f"Seu pedido de férias foi {resultado['status']}. {dados.get('motivo') or ''}".strip(),
        )
        return api_v1_ok(resultado, message=_mensagem(f"Férias: {resultado['status']}.", avisos))


def _init_documentos(app: Flask) -> None:
    @app.route("/rh/documentos")
    @_rota("funcionarios.manage")
    def rh_documentos() -> ResponseReturnValue:
        return render_template(
            "rh_documentos.html", active="funcionarios", funcionarios=_equipe(),
            itens=documentos_rh_service.listar(_equipe(com_inativos=True)), hoje=local_today().isoformat(),
        )

    @app.route("/rh/documentos/<int:documento_id>/arquivo")
    @_rota("funcionarios.manage")
    def rh_documento_arquivo(documento_id: int) -> ResponseReturnValue:
        return _baixar_documento(documento_id)

    @app.route("/api/v1/rh/documentos", methods=["POST"])
    @_rota("funcionarios.manage")
    def api_v1_rh_documentos() -> ResponseReturnValue:
        """
        Pede um documento a um ou mais funcionarios.
        ---
        tags:
          - RH
        responses:
          200:
            description: Pedidos criados
        """
        dados = _payload()
        ids = documentos_rh_service.solicitar(dados, usuario=_usuario())
        for fid in ids:
            _notificar(fid, "documento", "Documento pedido", f"O RH pediu: {str(dados.get('titulo')).strip()}.")
        return api_v1_ok({"funcionarios": ids}, message=f"Pedido enviado para {len(ids)} pessoa(s).")

    @app.route("/api/v1/rh/documentos/<int:documento_id>/<acao>", methods=["POST"])
    @_rota("funcionarios.manage")
    def api_v1_rh_documento_decidir(documento_id: int, acao: str) -> ResponseReturnValue:
        """
        Aprova ou recusa o documento enviado.
        ---
        tags:
          - RH
        responses:
          200:
            description: Decisao registrada
        """
        documento = documentos_rh_service.decidir(documento_id, acao, _payload(), usuario=_usuario())
        _notificar(
            documento["funcionario_id"], "documento", "Documento conferido",
            f"{documento['titulo']}: {documento['status']}. {documento['motivo']}".strip(),
        )
        return api_v1_ok({"status": documento["status"]}, message=f"Documento {documento['status']}.")


def _init_equipamentos(app: Flask) -> None:
    @app.route("/rh/equipamentos")
    @_rota("funcionarios.manage")
    def rh_equipamentos() -> ResponseReturnValue:
        return render_template(
            "rh_equipamentos.html", active="funcionarios", funcionarios=_equipe(),
            equipamentos=equipamentos_service.listar_equipamentos(),
            entregas=equipamentos_service.listar_entregas(_equipe(com_inativos=True)),
            hoje=local_today().isoformat(),
        )

    @app.route("/rh/equipamentos/<int:funcionario_id>/ficha.pdf")
    @_rota("funcionarios.manage")
    def rh_equipamentos_ficha(funcionario_id: int) -> ResponseReturnValue:
        return _pdf(equipamentos_service.gerar_ficha_pdf(funcionario_id), "ficha-equipamentos.pdf")

    @app.route("/api/v1/rh/equipamentos", methods=["POST"])
    @_rota("funcionarios.manage")
    def api_v1_rh_equipamentos() -> ResponseReturnValue:
        """
        Cadastra ou altera um equipamento do catalogo.
        ---
        tags:
          - RH
        responses:
          200:
            description: Equipamento salvo
        """
        item_id = equipamentos_service.salvar_equipamento(_payload(), usuario=_usuario())
        return api_v1_ok({"id": item_id}, message="Equipamento salvo.")

    @app.route("/api/v1/rh/equipamentos/entregas", methods=["POST"])
    @_rota("funcionarios.manage")
    def api_v1_rh_entregas() -> ResponseReturnValue:
        """
        Registra a entrega de um equipamento a um funcionario.
        ---
        tags:
          - RH
        responses:
          200:
            description: Entrega registrada
        """
        entrega = equipamentos_service.entregar(_payload(), usuario=_usuario())
        _notificar(
            entrega["funcionario_id"], "equipamento", "Equipamento entregue",
            f"Confirme no portal que recebeu: {entrega['nome']}.",
        )
        return api_v1_ok(entrega, message=_mensagem("Entrega registrada.", entrega["avisos"]))

    @app.route("/api/v1/rh/equipamentos/entregas/<int:entrega_id>/<acao>", methods=["POST"])
    @_rota("funcionarios.manage")
    def api_v1_rh_entrega_baixar(entrega_id: int, acao: str) -> ResponseReturnValue:
        """
        Registra a devolucao ou cancela uma entrega, sem apagar o historico.
        ---
        tags:
          - RH
        responses:
          200:
            description: Entrega encerrada
        """
        equipamentos_service.baixar(entrega_id, acao, _payload(), usuario=_usuario())
        return api_v1_ok({"id": entrega_id}, message="Entrega encerrada.")


def _init_jornada(app: Flask) -> None:
    @app.route("/rh/locais")
    @_rota("ponto.import")
    def rh_locais() -> ResponseReturnValue:
        mes, ano = periodo_mes_ano()
        return render_template(
            "rh_locais.html", active="ponto", mes=mes, ano=ano, locais=cerca_service.listar_locais(),
            batidas=cerca_service.batidas_fora(mes, ano, _equipe(com_inativos=True)),
        )

    @app.route("/api/v1/rh/locais", methods=["POST"])
    @_rota("config.manage")
    def api_v1_rh_locais() -> ResponseReturnValue:
        """
        Cadastra ou altera um local permitido para bater ponto.
        ---
        tags:
          - RH
        responses:
          200:
            description: Local salvo
        """
        local_id = cerca_service.salvar_local(_payload(), usuario=_usuario())
        return api_v1_ok({"id": local_id}, message="Local salvo.")

    def _relatorio_atrasos() -> dict[str, Any]:
        mes, ano = periodo_mes_ano()
        fid = parse_int_arg("fid")
        equipe = [func for func in _equipe(com_inativos=True) if aplica_horario_fixo(func)]
        escolhidos = [func for func in equipe if fid in (None, func["id"])]
        dados = atrasos_service.relatorio(mes, ano, escolhidos)
        return {**dados, "mes": mes, "ano": ano, "fid": fid, "funcionarios": equipe}

    @app.route("/rh/atrasos")
    @_rota("ponto.import")
    def rh_atrasos() -> ResponseReturnValue:
        return render_template("rh_atrasos.html", active="ponto", **_relatorio_atrasos())

    @app.route("/rh/atrasos.csv")
    @_rota("ponto.import")
    def rh_atrasos_csv() -> ResponseReturnValue:
        dados = _relatorio_atrasos()
        nome = f"atrasos-{dados['ano']}-{dados['mes']:02d}.csv"
        return send_file(
            io.BytesIO(atrasos_service.gerar_csv(dados["itens"])),
            mimetype="text/csv", as_attachment=True, download_name=nome,
        )


def _init_portal(app: Flask) -> None:
    @app.route("/app/funcionario/rh")
    @login_required
    def funcionario_app_rh() -> ResponseReturnValue:
        """Ferias, documentos e equipamentos do funcionario autenticado."""
        fid, denied = _resolve_funcionario_app_fid()
        if denied or not fid:
            return denied or redirect(url_for("login"))
        context = _build_funcionario_app_context(fid)
        if not context:
            return "Funcionário não encontrado", 404
        func = dict(get_funcionario(fid) or {})
        return render_template(
            "funcionario_app_rh.html", active="portal_funcionario", app_active="rh",
            folha_ativa=configuracao.ativa() and aplica_horario_fixo(func),
            is_clt=aplica_horario_fixo(func), periodos=ferias_service.periodos(func),
            ferias=ferias_service.listar([func]), documentos=documentos_rh_service.listar([func]),
            entregas=equipamentos_service.listar_entregas([func]), **context,
        )

    @app.route("/app/funcionario/rh/documentos/<int:documento_id>")
    @_rota()
    def funcionario_app_documento(documento_id: int) -> ResponseReturnValue:
        return _baixar_documento(documento_id)

    @app.route("/api/v1/portal/rh/ferias", methods=["POST"])
    @_rota()
    def api_v1_portal_rh_ferias() -> ResponseReturnValue:
        """
        Pedido de ferias do funcionario autenticado.
        ---
        tags:
          - Portal
        responses:
          200:
            description: Pedido enviado ao RH
        """
        resultado = ferias_service.registrar(int(get_session_funcionario_id() or 0), _payload(), usuario=_usuario())
        return api_v1_ok(resultado, message=_mensagem("Pedido enviado ao RH.", resultado["avisos"]))

    @app.route("/api/v1/portal/rh/documentos/<int:documento_id>", methods=["POST"])
    @_rota()
    def api_v1_portal_rh_documento(documento_id: int) -> ResponseReturnValue:
        """
        Envia o arquivo de um documento pedido (multipart, campo arquivo).
        ---
        tags:
          - Portal
        responses:
          200:
            description: Documento recebido
        """
        documentos_rh_service.enviar(documento_id, request.files.get("arquivo"), usuario=_usuario())
        return api_v1_ok({"id": documento_id}, message="Documento enviado.")

    @app.route("/api/v1/portal/rh/equipamentos/<int:entrega_id>/ciencia", methods=["POST"])
    @_rota()
    def api_v1_portal_rh_ciencia(entrega_id: int) -> ResponseReturnValue:
        """
        Confirma o recebimento do equipamento com foto do rosto e GPS.
        ---
        tags:
          - Portal
        responses:
          200:
            description: Recebimento confirmado
        """
        comprovante = equipamentos_service.confirmar_recebimento(
            entrega_id, _payload(), usuario=_usuario(), ip=request.remote_addr or ""
        )
        return api_v1_ok({"comprovante": comprovante}, message="Recebimento confirmado.")
