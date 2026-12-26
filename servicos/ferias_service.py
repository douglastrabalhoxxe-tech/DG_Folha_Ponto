"""Ferias CLT: saldo por periodo aquisitivo, pedido, decisao e marcacao no ponto.

Nao vale para PJ e nao calcula valores a pagar.
"""

import calendar
import json
import threading
from datetime import date, timedelta
from typing import Any

from modelos.auditoria_model import log_acao
from modelos.feriados_model import is_feriado
from modelos.ponto_model import upsert_registro
from nucleo.database import get_conn
from nucleo.jornada import aplica_horario_fixo
from nucleo.ponto_integrity import decrypt_ponto_row
from nucleo.time_utils import utc_now_iso
from nucleo.validacao import parse_date_arg, parse_int_arg, parse_int_required
from servicos.avisos_ponto_service import CAMPOS
from servicos.ponto_service import calcular_mensalista_dia, periodo_esta_fechado
from servicos.rh_comum_service import Payload, carregar, data, data_br, funcionario, texto

# CLT art. 130: faltas injustificadas no periodo -> dias de ferias.
ESCALA_FALTAS = ((5, 30), (14, 24), (23, 18), (32, 12))
AVISO_PREVIO_DIAS = 30  # CLT art. 135
PRAZO_PROXIMO_DIAS = 60
ABONO_PRAZO_DIAS = 15  # CLT art. 143 par. 1
STATUS = "Férias"
ACOES = {
    "aprovar": (("pendente",), "aprovado"),
    "recusar": (("pendente",), "recusado"),
    "cancelar": (("pendente", "aprovado"), "cancelado"),
}
# Saldo e sobreposicao sao conferidos e gravados em passos separados.
_TRAVA = threading.Lock()


def direito_dias(faltas: int) -> int:
    return next((dias for limite, dias in ESCALA_FALTAS if faltas <= limite), 0)


def _aniversario(admissao: date, anos: int) -> date:
    try:
        return admissao.replace(year=admissao.year + anos)
    except ValueError:  # admissao em 29/02
        return date(admissao.year + anos, 3, 1)


def _ativas(funcionario_id: int) -> list[dict[str, Any]]:
    with get_conn() as conn:
        return [
            dict(linha)
            for linha in conn.execute(
                "SELECT * FROM ferias WHERE funcionario_id=? AND status IN ('pendente', 'aprovado')",
                (funcionario_id,),
            )
        ]


def periodos(func: dict[str, Any], hoje: date | None = None) -> list[dict[str, Any]]:
    """Periodos aquisitivos desde a admissao; vazio para PJ ou sem admissao."""
    hoje = hoje or date.today()
    if not aplica_horario_fixo(func):
        return []
    try:
        admissao = date.fromisoformat(str(func.get("data_admissao") or "")[:10])
    except ValueError:
        return []
    ativas = _ativas(func["id"])
    with get_conn() as conn:
        faltas = [
            linha["data"]
            for linha in conn.execute(
                "SELECT data FROM registros_ponto WHERE funcionario_id=? AND status_dia='Falta'",
                (func["id"],),
            )
        ]
    saida: list[dict[str, Any]] = []
    for ano in range(hoje.year - admissao.year + 1):
        inicio = _aniversario(admissao, ano)
        if inicio > hoje:
            break
        fim = (_aniversario(admissao, ano + 1) - timedelta(days=1)).isoformat()
        limite = _aniversario(admissao, ano + 2) - timedelta(days=1)
        ausencias = sum(inicio.isoformat() <= dia <= fim for dia in faltas)
        registros = [r for r in ativas if inicio.isoformat() <= r["periodo"] <= fim]
        direito = direito_dias(ausencias)
        saldo = direito - sum(r["dias"] + r["abono"] for r in registros)
        alerta = ""
        if saldo > 0 and limite < hoje:
            alerta = f"Prazo de concessão venceu em {data_br(limite.isoformat())}."
        elif saldo > 0 and (limite - hoje).days <= PRAZO_PROXIMO_DIAS:
            alerta = f"Prazo de concessão termina em {data_br(limite.isoformat())}."
        saida.append({
            "inicio": inicio.isoformat(), "fim": fim, "limite": limite.isoformat(),
            "faltas": ausencias, "direito": direito, "saldo": saldo,
            "registros": registros, "alerta": alerta,
        })
    return saida


def _periodo(func: dict[str, Any], referencia: str) -> dict[str, Any]:
    if not aplica_horario_fixo(func):
        raise ValueError("Férias valem só para funcionário CLT.")
    for periodo in periodos(func):
        if periodo["inicio"] <= referencia <= periodo["fim"]:
            return periodo
    raise ValueError("Período aquisitivo não encontrado; confira a data de admissão.")


def _avisos(periodo: dict[str, Any], inicio: date, fim: date) -> list[str]:
    avisos: list[str] = []
    if (inicio - date.today()).days < AVISO_PREVIO_DIAS:
        avisos.append(f"Aviso com menos de {AVISO_PREVIO_DIAS} dias de antecedência.")
    if fim.isoformat() > periodo["limite"]:
        avisos.append(f"Termina depois do prazo de concessão ({data_br(periodo['limite'])}).")
    elif periodo["alerta"]:
        avisos.append(periodo["alerta"])
    return avisos


def _checar_divisao(periodo: dict[str, Any], dias: int, restante: int) -> None:
    """CLT art. 134 par. 1: ate 3 periodos, um de 14 dias ou mais e os outros de 5 ou mais."""
    historicos = sum(r["historico"] for r in periodo["registros"])
    partes = [r["dias"] for r in periodo["registros"] if not r["historico"]] + [dias]
    if restante == 0 and (historicos or len(partes) == 1):
        return
    partes += [restante] if restante else []
    if (
        historicos + len(partes) > 3
        or min(partes) < 5
        or (not historicos and max(partes) < 14)
    ):
        raise ValueError(
            "Divisão não permitida: até 3 períodos, um com 14 dias ou mais e os outros com 5 ou mais."
        )


def _checar_inicio(periodo: dict[str, Any], inicio: date) -> None:
    if inicio < date.today():
        raise ValueError("A data de início já passou.")
    if inicio.isoformat() <= periodo["fim"]:
        raise ValueError("As férias só podem começar depois de completar o período aquisitivo.")
    for dia in (inicio + timedelta(days=1), inicio + timedelta(days=2)):
        if dia.weekday() == 6 or is_feriado(dia.isoformat()):
            raise ValueError("As férias não podem começar nos 2 dias antes de feriado ou domingo.")


def registrar(
    funcionario_id: int, payload: Payload, *, usuario: str, gestor: bool = False, ator_id: int | None = None
) -> dict[str, Any]:
    """Pedido (pendente) ou, pelo gestor, ferias ja tiradas (historico, sem mexer no ponto)."""
    func = funcionario(funcionario_id)
    historico = gestor and payload.get("historico") in (True, "1")
    if historico and ator_id == funcionario_id:
        raise PermissionError("Outra pessoa precisa registrar as suas férias.")
    inicio = data(payload, "inicio")
    dias = parse_int_required("dias", fonte=payload, min_value=1, max_value=30)
    abono = parse_int_arg("abono", fonte=payload, default=0, min_value=0, max_value=10) or 0
    fim = inicio + timedelta(days=dias - 1)
    avisos: list[str] = []
    with _TRAVA:
        periodo = _periodo(func, parse_date_arg("periodo", fonte=payload) or "")
        restante = periodo["saldo"] - dias - abono
        if restante < 0:
            raise ValueError(f"Saldo insuficiente: restam {max(0, periodo['saldo'])} dias neste período.")
        if abono + sum(r["abono"] for r in periodo["registros"]) > periodo["direito"] // 3:
            raise ValueError("O abono é de no máximo 1/3 dos dias de direito.")
        if any(r["inicio"] <= fim.isoformat() and r["fim"] >= inicio.isoformat() for r in _ativas(funcionario_id)):
            raise ValueError("Já existem férias pedidas ou aprovadas nessas datas.")
        if historico:
            if inicio > date.today():
                raise ValueError("Use o histórico só para férias que já começaram.")
        else:
            _checar_inicio(periodo, inicio)
            _checar_divisao(periodo, dias, restante)
            prazo_abono = date.fromisoformat(periodo["fim"]) - timedelta(days=ABONO_PRAZO_DIAS)
            if abono and date.today() > prazo_abono:
                aviso = f"O abono devia ser pedido até {data_br(prazo_abono.isoformat())}."
                if not gestor:
                    raise ValueError(aviso)
                avisos.append(aviso)
            avisos += _avisos(periodo, inicio, fim)
        agora = utc_now_iso()
        decisao = ("aprovado", usuario, agora) if historico else ("pendente", "", "")
        with get_conn() as conn:
            novo = conn.execute(
                "INSERT INTO ferias (funcionario_id, periodo, inicio, fim, dias, abono, historico, "
                "solicitado_por, solicitado_em, status, decidido_por, decidido_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (funcionario_id, periodo["inicio"], inicio.isoformat(), fim.isoformat(), dias, abono,
                 int(historico), usuario, agora, *decisao),
            ).lastrowid
            log_acao(
                usuario, "FERIAS_HISTORICO" if historico else "FERIAS_PEDIDO", "ferias", registro_id=novo,
                detalhes={"inicio": inicio.isoformat(), "dias": dias, "abono": abono}, conn=conn,
            )
            conn.commit()
    return {"id": novo, "avisos": avisos}


def _gravar_dia(func: dict[str, Any], dia: str, atual: dict[str, Any], status: str, usuario: str) -> None:
    batidas = [str(atual.get(campo) or "") for campo in CAMPOS]
    calculo = calcular_mensalista_dia(func, dia, *batidas, status)
    upsert_registro(
        func["id"], dia, *batidas, status,
        calculo["extras_50_min"] / 60.0, calculo["extras_100_min"] / 60.0, calculo["faltas_min"] / 60.0,
        str(atual.get("observacao") or ""), usuario=usuario,
    )


def _separar_dias(ferias: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Dias livres para marcar; dia com lancamento ou de mes fechado fica como esta."""
    with get_conn() as conn:
        ocupados = {
            linha["data"]
            for linha in conn.execute(
                "SELECT data FROM registros_ponto WHERE funcionario_id=? AND data BETWEEN ? AND ?",
                (ferias["funcionario_id"], ferias["inicio"], ferias["fim"]),
            )
        }
    livres: list[str] = []
    pulados: list[str] = []
    for passo in range(ferias["dias"]):
        dia = date.fromisoformat(ferias["inicio"]) + timedelta(days=passo)
        ocupado = dia.isoformat() in ocupados or periodo_esta_fechado(dia.month, dia.year)
        (pulados if ocupado else livres).append(dia.isoformat())
    return livres, pulados


def _desmarcar(func: dict[str, Any], ferias: dict[str, Any], usuario: str) -> list[str]:
    """Volta so os dias que a aprovacao marcou; batida feita nesse meio tempo permanece."""
    pulados: list[str] = []
    for dia in json.loads(ferias["dias_marcados"]):
        with get_conn() as conn:
            linha = conn.execute(
                "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?", (func["id"], dia)
            ).fetchone()
        if not linha or linha["status_dia"] != STATUS:
            continue
        if periodo_esta_fechado(int(dia[5:7]), int(dia[:4])):
            pulados.append(dia)
            continue
        _gravar_dia(func, dia, decrypt_ponto_row(linha) or {}, "Trabalho", usuario)
    return pulados


def decidir(ferias_id: int, acao: str, payload: Payload, *, usuario: str, ator_id: int | None) -> dict[str, Any]:
    if acao not in ACOES:
        raise ValueError("Ação inválida.")
    origem, status = ACOES[acao]
    motivo = texto(payload, "motivo", 500, 0 if acao == "aprovar" else 5)
    with _TRAVA:
        ferias = carregar("ferias", ferias_id)
        if ator_id == ferias["funcionario_id"]:
            raise PermissionError("Outra pessoa precisa decidir as suas férias.")
        if ferias["status"] not in origem:
            raise ValueError("Este pedido já foi decidido.")
        func = funcionario(ferias["funcionario_id"])
        marcar: list[str] = json.loads(ferias["dias_marcados"])
        pulados: list[str] = []
        avisos: list[str] = []
        if acao == "aprovar":
            periodo = _periodo(func, ferias["periodo"])
            if periodo["saldo"] < 0:
                raise ValueError("Saldo insuficiente: as faltas do período reduziram o direito.")
            avisos = _avisos(
                periodo, date.fromisoformat(ferias["inicio"]), date.fromisoformat(ferias["fim"])
            )
            marcar, pulados = _separar_dias(ferias)
        elif acao == "cancelar":
            pulados = _desmarcar(func, ferias, usuario)
        # A lista e gravada antes de marcar: se algo falhar no meio, o cancelamento ainda desfaz.
        with get_conn() as conn:
            conn.execute(
                "UPDATE ferias SET status=?, dias_marcados=?, decidido_por=?, decidido_em=?, motivo=? WHERE id=?",
                (status, json.dumps(marcar), usuario, utc_now_iso(), motivo, ferias_id),
            )
            log_acao(
                usuario, "FERIAS_" + status.upper(), "ferias", registro_id=ferias_id,
                detalhes={"motivo": motivo, "dias_nao_alterados": pulados}, conn=conn,
            )
            conn.commit()
        if acao == "aprovar":
            for dia in marcar:
                _gravar_dia(func, dia, {}, STATUS, usuario)
    return {"status": status, "funcionario_id": func["id"], "avisos": avisos, "dias_pulados": pulados}


def listar(funcs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pedidos das pessoas recebidas (ja filtradas por escopo), pendentes primeiro."""
    por_id = {func["id"]: func for func in funcs}
    with get_conn() as conn:
        linhas = conn.execute("SELECT * FROM ferias ORDER BY status<>'pendente', inicio DESC").fetchall()
    itens: list[dict[str, Any]] = [
        {**dict(linha), "nome": por_id[linha["funcionario_id"]]["nome"], "avisos": []}
        for linha in linhas
        if linha["funcionario_id"] in por_id
    ]
    for item in itens:
        if item["status"] == "pendente":
            try:
                item["avisos"] = _avisos(
                    _periodo(por_id[item["funcionario_id"]], item["periodo"]),
                    date.fromisoformat(item["inicio"]), date.fromisoformat(item["fim"]),
                )
            except ValueError as exc:  # admissao ou contrato mudou depois do pedido
                item["avisos"] = [str(exc)]
    return itens


def prazos(funcs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """O periodo mais antigo com prazo vencido ou perto de vencer, por pessoa."""
    saida: list[dict[str, Any]] = []
    for func in funcs:
        periodo = next((p for p in periodos(func) if p["alerta"]), None)
        if periodo:
            saida.append({**periodo, "funcionario_id": func["id"], "nome": func["nome"]})
    return saida


def calendario(itens: list[dict[str, Any]], mes: int, ano: int) -> list[list[dict[str, Any]]]:
    """Semanas do mes (domingo primeiro) com quem esta de ferias em cada dia."""
    aprovadas = [item for item in itens if item["status"] == "aprovado"]
    return [
        [
            {
                "dia": dia.day,
                "do_mes": dia.month == mes,
                "nomes": [i["nome"] for i in aprovadas if i["inicio"] <= dia.isoformat() <= i["fim"]],
            }
            for dia in semana
        ]
        for semana in calendar.Calendar(6).monthdatescalendar(ano, mes)
    ]
