"""Relatorio de atrasos e saidas antecipadas do mes, so para CLT com horario definido."""

from datetime import date
from typing import Any

from modelos.feriados_model import is_feriado
from nucleo.database import get_conn
from nucleo.jornada import aplica_horario_fixo
from nucleo.utils import time_to_min
from servicos.avisos_ponto_service import CAMPOS
from servicos.fechamento_pacote_service import _csv_bytes
from servicos.ponto_import_service import expected_schedule_config
from servicos.ponto_service import aplicar_tolerancia

COLUNAS = [
    "funcionario", "data", "entrada_prevista", "entrada", "saida_prevista", "saida",
    "atraso_min", "saida_antecipada_min",
]


def _desvio(real: str, previsto: str) -> int:
    """Minutos depois (+) ou antes (-) do previsto, pela volta mais curta do relogio."""
    return (time_to_min(real) - time_to_min(previsto) + 720) % 1440 - 720


def _pontas(registro: dict[str, Any]) -> tuple[list[str], str, str] | None:
    """Marcacoes, primeira entrada e ultima saida; None se faltar batida ou houver turno de falta."""
    marcas = [str(registro.get(campo) or "")[:5] for campo in CAMPOS]
    turnos = [(marcas[i], marcas[i + 1]) for i in (0, 2, 4) if marcas[i] or marcas[i + 1]]
    if not turnos or any(not e or not s or "FALTA" in (e.upper(), s.upper()) for e, s in turnos):
        return None
    return [marca for turno in turnos for marca in turno], turnos[0][0], turnos[-1][1]


def _escalas() -> dict[int, dict[str, dict[str, tuple[str, str]]]]:
    """Por funcionario, os horarios de cada dia da semana desde cada data de inicio."""
    with get_conn() as conn:
        linhas = conn.execute(
            "SELECT funcionario_id, inicio, dias_semana, hora_entrada, hora_saida FROM escalas_funcionarios "
            "WHERE ativo=1 AND hora_entrada<>'' AND hora_saida<>'' ORDER BY atualizado_em, id"
        ).fetchall()
    escalas: dict[int, dict[str, dict[str, tuple[str, str]]]] = {}
    for linha in linhas:
        dias = escalas.setdefault(linha["funcionario_id"], {}).setdefault(linha["inicio"], {})
        for dia in str(linha["dias_semana"]).split(","):
            dias[dia.strip()] = (linha["hora_entrada"], linha["hora_saida"])
    return escalas


def relatorio(mes: int, ano: int, funcs: list[dict[str, Any]]) -> dict[str, Any]:
    """Compara com a escala da pessoa ou, sem ela, com a jornada configurada (seg. a sex.).

    O dia de hoje fica fora: ainda pode faltar batida.
    """
    config = expected_schedule_config()
    entrada1, saida1, entrada2, saida2 = (
        time_to_min(config[campo]) for campo in ("entrada1", "saida1", "entrada2", "saida2")
    )
    jornada = saida1 - entrada1 + saida2 - entrada2
    escalas = _escalas()
    clts = {func["id"]: func for func in funcs if aplica_horario_fixo(func)}
    with get_conn() as conn:
        registros = conn.execute(
            "SELECT * FROM registros_ponto WHERE mes=? AND ano=? AND data<? "
            "AND COALESCE(NULLIF(status_dia, ''), 'Trabalho')='Trabalho' ORDER BY data",
            (mes, ano, date.today().isoformat()),
        ).fetchall()
    itens: list[dict[str, Any]] = []
    totais: dict[int, dict[str, Any]] = {}
    conferir: set[str] = set()  # sem escala e com carga diferente da jornada configurada
    for linha in registros:
        func = clts.get(linha["funcionario_id"])
        pontas = _pontas(dict(linha))
        if not func or not pontas or is_feriado(linha["data"]):
            continue
        marcas, entrada, saida = pontas
        dia = date.fromisoformat(linha["data"]).weekday()
        carga = int(float(func.get("carga_horaria") or 8.0) * 60)
        versoes = escalas.get(func["id"], {})
        vigente = max((inicio for inicio in versoes if inicio <= linha["data"]), default="")
        previsto = versoes.get(vigente, {}).get(str(dia))
        if previsto:
            marcas = []  # a tolerancia por batida so conhece a jornada configurada
        elif dia > 4:
            continue
        else:
            previsto = (config["entrada1"], config["saida2"])
            if carga != jornada:
                conferir.add(func["nome"])
        atraso = max(0, _desvio(entrada, previsto[0]))
        antecipada = max(0, -_desvio(saida, previsto[1]))
        contam, _tolerados = aplicar_tolerancia(atraso + antecipada, marcas, carga)
        if not contam:
            continue
        itens.append({
            "funcionario": func["nome"], "data": linha["data"],
            "entrada_prevista": previsto[0][:5], "entrada": entrada,
            "saida_prevista": previsto[1][:5], "saida": saida,
            "atraso_min": atraso, "saida_antecipada_min": antecipada,
        })
        total = totais.setdefault(
            func["id"], {"funcionario": func["nome"], "dias": 0, "atraso_min": 0, "saida_antecipada_min": 0}
        )
        total["dias"] += 1
        total["atraso_min"] += atraso
        total["saida_antecipada_min"] += antecipada
    return {
        "itens": itens,
        "totais": sorted(totais.values(), key=lambda t: -(t["atraso_min"] + t["saida_antecipada_min"])),
        "conferir": sorted(conferir),
    }


def gerar_csv(itens: list[dict[str, Any]]) -> bytes:
    return _csv_bytes(itens, COLUNAS)
