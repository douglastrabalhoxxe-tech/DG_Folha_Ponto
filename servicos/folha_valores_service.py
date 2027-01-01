"""Valores em dinheiro do mes do mensalista: uma conta so para espelho, pacote e folha."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from nucleo.jornada import divisor_da_hora
from servicos import banco_horas_service, ponto_service


def valor_hora_no_dia(func: Mapping[str, Any], dia: date) -> float:
    """Salario dividido pela regra do dia; mes fechado antes dela usa o cadastro."""
    if ponto_service.regra_do_mes(dia.month, dia.year) >= 3:
        divisor = divisor_da_hora(func, dia)
    else:
        divisor = float(func.get("carga_horaria_mensal") or 220)
    return float(func.get("salario_mensal") or 0) / divisor if divisor > 0 else 0.0


def valores_mensalista(
    func: Mapping[str, Any], days: Sequence[Mapping[str, Any]], mes: int, ano: int
) -> dict[str, Any]:
    """Extras, faltas e adicional, cada dia com o valor da hora daquele dia."""
    extra_50 = extra_100 = faltas = adicional = 0.0
    for day in days:
        valor_hora = valor_hora_no_dia(func, date.fromisoformat(day["data"]))
        extra_50 += day["extras_50_min"] / 60.0 * valor_hora * 1.5
        extra_100 += day["extras_100_min"] / 60.0 * valor_hora * 2.0
        faltas += day["faltas_min"] / 60.0 * valor_hora
        adicional += ponto_service.valor_adicional_noturno(
            day.get("adicional_noturno_min", 0), valor_hora
        )

    # Cada hora tem um destino so: quem tem banco guarda a extra e abate a falta la.
    # Domingo e feriado seguem pagos em dobro, salvo se o acordo coletivo permitir.
    destino = banco_horas_service.destino_das_horas(func, mes, ano)
    no_banco = destino.onde == banco_horas_service.GUARDADO
    if no_banco:
        extra_50 = faltas = 0.0
        if destino.domingo_no_banco:
            extra_100 = 0.0
    vencido_50, vencido_100 = banco_horas_service.creditos_vencidos_no_mes(func, mes, ano)
    hora_final = valor_hora_no_dia(func, banco_horas_service._month_end(mes, ano))
    banco_vencido = (vencido_50 * 1.5 + vencido_100 * 2.0) / 60.0 * hora_final
    return {
        "horas_no_banco": no_banco,
        "pagamento_ext_50": extra_50,
        "pagamento_ext_100": extra_100,
        "desconto_faltas": faltas,
        "banco_vencido_min": vencido_50 + vencido_100,
        "pagamento_banco_vencido": banco_vencido,
        "adicional_noturno": adicional,
        "valor_bruto": float(func.get("salario_mensal") or 0)
        + extra_50 + extra_100 + banco_vencido - faltas + adicional,
    }


def valores_horista(
    func: Mapping[str, Any], days: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """Horas trabalhadas x valor da hora: a extra ja entra na conta."""
    valor_hora = float(func.get("valor_hora") or 0)
    adicional = ponto_service.valor_adicional_noturno(
        sum(day.get("adicional_noturno_min", 0) for day in days), valor_hora
    )
    return {
        "horas_no_banco": False,
        "pagamento_ext_50": 0.0,
        "pagamento_ext_100": 0.0,
        "desconto_faltas": 0.0,
        "banco_vencido_min": 0,
        "pagamento_banco_vencido": 0.0,
        "adicional_noturno": adicional,
        "valor_bruto": sum(day["total_min"] for day in days) / 60.0 * valor_hora + adicional,
    }
