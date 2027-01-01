"""Turnos de cada funcionario CLT, guardados em ``escalas_funcionarios``.

Cada conjunto de turnos vale a partir de ``inicio`` e substitui o anterior por
inteiro. O antigo continua guardado, para o calculo dos dias em que ele valia.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from statistics import median
from typing import Any

from modelos.auditoria_model import log_acao
from modelos.funcionarios_model import get_funcionario, get_funcionarios
from nucleo.database import get_conn
from nucleo.jornada import aplica_horario_fixo
from nucleo.noturno import reducao_min, segmentos
from nucleo.utils import calc_turn_min, time_to_min

CAMPOS = ("entrada1", "saida1", "entrada2", "saida2")
DIAS_DA_SUGESTAO = 60
MINIMO_DE_DIAS = 5
_HORA = re.compile(r"([01]\d|2[0-3]):[0-5]\d")

Turno = tuple[str, str]


def _pares(linha: Any) -> list[Turno]:
    """Um turno so usa a entrada e a saida; o segundo fica vazio."""
    if not linha["saida1"]:
        return [(linha["hora_entrada"], linha["hora_saida"]), ("", "")]
    return [(linha["hora_entrada"], linha["saida1"]), (linha["entrada2"], linha["hora_saida"])]


def _versao_vigente(funcionario_id: int, dia: str) -> list[Any]:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM escalas_funcionarios WHERE funcionario_id=? AND ativo=1 AND inicio<>'' "
            "AND inicio=(SELECT MAX(inicio) FROM escalas_funcionarios "
            "WHERE funcionario_id=? AND ativo=1 AND inicio<=?) ORDER BY id",
            (funcionario_id, funcionario_id, dia),
        ).fetchall()


def duracoes_previstas(funcionario_id: int, dia: str, carga_min: int) -> list[int] | None:
    """Minutos do 1o e do 2o turno naquele dia; None se nao houver turnos cadastrados.

    No turno noturno a carga pode ter sido cadastrada em horas de relogio ou ja
    com a hora reduzida: vale a medida que mais se aproxima dela.
    """
    semana = str(date.fromisoformat(dia).weekday())
    for linha in _versao_vigente(funcionario_id, dia):
        if semana in linha["dias_semana"].split(","):
            pares = _pares(linha)
            relogio = [calc_turn_min(*par) for par in pares]
            reduzida = [m + reducao_min(segmentos([par])) for m, par in zip(relogio, pares, strict=True)]
            return min(relogio, reduzida, key=lambda medida: abs(sum(medida) - carga_min))
    return None


def turnos_por_dia(ids: Iterable[int], dias: Iterable[date]) -> dict[int, dict[str, list[Turno]]]:
    """Turnos de cada dia, com lista vazia na folga; fica fora o dia sem turnos cadastrados."""
    escolhidos = list(ids)
    with get_conn() as conn:
        linhas = conn.execute(
            "SELECT * FROM escalas_funcionarios WHERE ativo=1 AND inicio<>'' "
            f"AND funcionario_id IN ({','.join('?' * len(escolhidos))}) ORDER BY id",
            escolhidos,
        ).fetchall()
    versoes: dict[int, dict[str, list[Any]]] = {}
    for linha in linhas:
        versoes.setdefault(linha["funcionario_id"], {}).setdefault(linha["inicio"], []).append(linha)
    previstos: dict[int, dict[str, list[Turno]]] = {}
    for dia in dias:
        iso, semana = dia.isoformat(), str(dia.weekday())
        for fid, por_inicio in versoes.items():
            vigente = max((inicio for inicio in por_inicio if inicio <= iso), default=None)
            if vigente:
                previstos.setdefault(fid, {})[iso] = next(
                    (_pares(linha) for linha in por_inicio[vigente] if semana in linha["dias_semana"].split(",")), []
                )
    return previstos


def _validar(grupos: object) -> list[dict[str, Any]]:
    if not isinstance(grupos, list) or not grupos:
        raise ValueError("Informe os turnos de pelo menos um dia da semana.")
    usados: set[int] = set()
    validos: list[dict[str, Any]] = []
    for grupo in grupos:
        dias = sorted({int(dia) for dia in grupo.get("dias") or []})
        if not dias or not set(dias) <= set(range(7)):
            raise ValueError("Escolha os dias da semana de cada horário.")
        if usados & set(dias):
            raise ValueError("O mesmo dia da semana está em dois horários.")
        usados |= set(dias)
        horas = [str(grupo.get(campo) or "").strip()[:5] for campo in CAMPOS]
        preenchidas = horas if any(horas[2:]) else horas[:2]
        if not all(_HORA.fullmatch(hora) for hora in preenchidas):
            raise ValueError("Preencha a entrada e a saída de cada turno.")
        minutos = [calc_turn_min(*par) for par in (horas[:2], horas[2:])]
        if not minutos[0] or (any(horas[2:]) and not minutos[1]):
            raise ValueError("A saída precisa ser depois da entrada em cada turno.")
        pausa = (time_to_min(horas[2]) - time_to_min(horas[1])) % 1440 if horas[2] else 0
        if sum(minutos) + pausa > 1440:
            raise ValueError("O 2º turno precisa começar depois do 1º.")
        validos.append({"dias": dias, **dict(zip(CAMPOS, horas, strict=True)), "pausa": pausa, "total": sum(minutos)})
    return validos


def _mes_fechado_desde(inicio: str) -> bool:
    with get_conn() as conn:
        return bool(conn.execute(
            "SELECT 1 FROM fechamento_mensal_guiado WHERE status='fechado' AND ano*100+mes>=? LIMIT 1",
            (int(inicio[:4]) * 100 + int(inicio[5:7]),),
        ).fetchone())


def inicio_sugerido(hoje: date) -> str:
    """Primeiro dia do mes anterior ou, se ele ja estiver fechado, do mes seguinte ao ultimo fechado."""
    inicio = (hoje.replace(day=1) - timedelta(days=1)).replace(day=1)
    while _mes_fechado_desde(inicio.isoformat()):
        inicio = (inicio + timedelta(days=32)).replace(day=1)
    return inicio.isoformat()


def _clt(funcionario_id: int) -> dict[str, Any]:
    linha = get_funcionario(funcionario_id, force_all=True)
    if not linha:
        raise LookupError("Funcionário não encontrado.")
    func = dict(linha)
    if not aplica_horario_fixo(func):
        raise ValueError("Os turnos valem só para CLT mensalista.")
    return func


def salvar_turnos(funcionario_id: int, inicio: object, grupos: object, usuario: str) -> dict[str, Any]:
    """Grava os turnos a partir de ``inicio``, no lugar de tudo o que valeria dessa data em diante."""
    _clt(funcionario_id)
    try:
        desde = date.fromisoformat(str(inicio or "")).isoformat()
    except ValueError as exc:
        raise ValueError("Informe a data em que os turnos começam a valer.") from exc
    validos = _validar(grupos)
    if _mes_fechado_desde(desde):
        raise ValueError("Essa data alcança um mês já fechado. Escolha uma data depois do último mês fechado.")
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "DELETE FROM escalas_funcionarios WHERE funcionario_id=? AND inicio<>'' AND inicio>=?",
            (funcionario_id, desde),
        )
        for grupo in validos:
            dias = ",".join(map(str, grupo["dias"]))
            um_turno = not grupo["entrada2"]
            conn.execute(
                "INSERT INTO escalas_funcionarios (funcionario_id, nome, tipo, hora_entrada, saida1, entrada2, "
                "hora_saida, intervalo_min, carga_diaria_horas, carga_semanal_horas, dias_semana, inicio) "
                "VALUES (?, ?, 'turnos', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    funcionario_id, f"Turnos {desde} ({dias})", grupo["entrada1"],
                    "" if um_turno else grupo["saida1"], grupo["entrada2"],
                    grupo["saida1"] if um_turno else grupo["saida2"], grupo["pausa"],
                    round(grupo["total"] / 60, 2),
                    round(sum(g["total"] * len(g["dias"]) for g in validos) / 60, 2), dias, desde,
                ),
            )
        log_acao(
            usuario, "TURNOS_FUNCIONARIO", "escalas_funcionarios", registro_id=funcionario_id,
            detalhes={"inicio": desde, "turnos": [{k: g[k] for k in ("dias", *CAMPOS)} for g in validos]},
            conn=conn,
        )
        conn.commit()
    return obter_turnos(funcionario_id)


def obter_turnos(funcionario_id: int) -> dict[str, Any]:
    func = _clt(funcionario_id)
    hoje = date.today()
    # O que foi cadastrado por ultimo, mesmo que ainda va comecar a valer.
    linhas = _versao_vigente(funcionario_id, "9999-12-31")
    grupos = [
        {
            "dias": [int(dia) for dia in linha["dias_semana"].split(",")],
            **dict(zip(CAMPOS, [hora for par in _pares(linha) for hora in par], strict=True)),
        }
        for linha in linhas
    ]
    return {
        "funcionario_id": funcionario_id,
        "carga_min": int(float(func.get("carga_horaria") or 8.0) * 60),
        "inicio": linhas[0]["inicio"] if linhas else "",
        "inicio_sugerido": inicio_sugerido(hoje),
        "turnos": grupos,
        "sugestao": _sugestoes([funcionario_id], hoje).get(funcionario_id, []),
    }


def _tipico(horarios: list[list[str]]) -> list[str]:
    """Mediana de cada marcacao, em passos de 5 minutos, sem se perder na meia-noite."""
    tipicas = []
    for coluna in zip(*horarios, strict=True):
        base = time_to_min(coluna[0])
        desvios = [(time_to_min(hora) - base + 720) % 1440 - 720 for hora in coluna]
        minuto = round((base + median(desvios)) / 5) * 5 % 1440
        tipicas.append(f"{minuto // 60:02d}:{minuto % 60:02d}")
    return tipicas


def _distante(a: list[str], b: list[str]) -> bool:
    return any(abs((time_to_min(x) - time_to_min(y) + 720) % 1440 - 720) > 30 for x, y in zip(a, b, strict=True))


def _sugerir(dias: list[tuple[int, list[str]]]) -> list[dict[str, Any]]:
    """Horario mais comum; um dia da semana so fica separado se destoar mais de 30 minutos."""
    if not dias:
        return []
    marcas = Counter(len(horas) for _dia, horas in dias).most_common(1)[0][0]
    dias = [item for item in dias if len(item[1]) == marcas]
    if len(dias) < MINIMO_DE_DIAS:
        return []
    geral = _tipico([horas for _dia, horas in dias])
    por_dia: defaultdict[int, list[list[str]]] = defaultdict(list)
    for dia, horas in dias:
        por_dia[dia].append(horas)
    grupos: defaultdict[tuple[str, ...], list[int]] = defaultdict(list)
    for dia, horarios in sorted(por_dia.items()):
        if len(horarios) < 2:  # um dia avulso nao diz o horario da pessoa
            continue
        proprio = _tipico(horarios)
        grupos[tuple(proprio if _distante(proprio, geral) else geral)].append(dia)
    return [
        {"dias": semana, **dict(zip(CAMPOS, (*horas, "", "")[:4], strict=True))}
        for horas, semana in grupos.items()
    ]


def _sugestoes(ids: Iterable[int], hoje: date) -> dict[int, list[dict[str, Any]]]:
    """Turnos provaveis pelas batidas completas dos ultimos dias; nada e gravado."""
    escolhidos = list(ids)
    with get_conn() as conn:
        linhas = conn.execute(
            "SELECT funcionario_id, data, entrada1, saida1, entrada2, saida2 FROM registros_ponto "
            "WHERE data>=? AND data<? AND COALESCE(NULLIF(status_dia, ''), 'Trabalho')='Trabalho' "
            f"AND COALESCE(entrada3, '')='' AND funcionario_id IN ({','.join('?' * len(escolhidos))})",
            ((hoje - timedelta(days=DIAS_DA_SUGESTAO)).isoformat(), hoje.isoformat(), *escolhidos),
        ).fetchall()
    dias: defaultdict[int, list[tuple[int, list[str]]]] = defaultdict(list)
    for linha in linhas:
        horas = [str(linha[campo] or "")[:5] for campo in CAMPOS]
        completas = horas if any(horas[2:]) else horas[:2]
        if all(_HORA.fullmatch(hora) for hora in completas):
            dias[linha["funcionario_id"]].append((date.fromisoformat(linha["data"]).weekday(), completas))
    return {fid: _sugerir(dias[fid]) for fid in escolhidos}


def funcionarios_sem_turnos() -> list[dict[str, Any]]:
    """CLT ativos sem turnos cadastrados, com a sugestao para o RH so confirmar."""
    with get_conn() as conn:
        com_turnos = {
            linha[0] for linha in conn.execute(
                "SELECT DISTINCT funcionario_id FROM escalas_funcionarios WHERE ativo=1 AND inicio<>''"
            )
        }
    faltam = [
        func for func in map(dict, get_funcionarios(apenas_ativos=True, force_all=True))
        if aplica_horario_fixo(func) and func["id"] not in com_turnos
    ]
    sugestoes = _sugestoes([func["id"] for func in faltam], date.today())
    return [
        {
            "funcionario_id": func["id"], "nome": func["nome"],
            "carga_min": int(float(func.get("carga_horaria") or 8.0) * 60), "sugestao": sugestoes[func["id"]],
        }
        for func in faltam
    ]
