"""Datas, valores e erros usados em toda a folha."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from nucleo.money import CENT, as_decimal

ZERO = Decimal("0.00")
_MILHAR = re.compile(r"^\d{1,3}(\.\d{3})+$")


class Bloqueio(ValueError):
    """O caso nao pode ser calculado com seguranca; a pessoa fica fora ate resolver."""


def centavos(valor: Decimal) -> Decimal:
    return valor.quantize(CENT, rounding=ROUND_HALF_UP)


def dinheiro(bruto: object, rotulo: str, *, zero: bool = False) -> Decimal:
    texto = str(bruto if bruto is not None else "").strip()
    if not texto:
        if zero:
            return ZERO
        raise ValueError(f"{rotulo}: informe o valor.")
    if _MILHAR.match(texto):  # "1.500" e mil e quinhentos, nao um e cinquenta
        texto = texto.replace(".", "")
    try:
        valor = as_decimal(texto)
    except ValueError:
        raise ValueError(f"{rotulo}: valor inválido.") from None
    if not valor.is_finite() or valor < 0 or valor > 10_000_000 or (valor == 0 and not zero):
        raise ValueError(f"{rotulo}: valor inválido.")
    return valor


def competencia(bruto: object, rotulo: str = "Mês") -> str:
    texto = str(bruto or "").strip()
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", texto):
        raise ValueError(f"{rotulo}: use ano e mês, como 2026-12.")
    return texto


def comp(dia: date) -> str:
    return f"{dia:%Y-%m}"


def comp_br(mes: str) -> str:
    return f"{mes[5:]}/{mes[:4]}"


def limites(mes: str) -> tuple[date, date]:
    ano, numero = int(mes[:4]), int(mes[5:])
    return date(ano, numero, 1), date(ano, numero, calendar.monthrange(ano, numero)[1])


def somar_meses(dia: date, meses: int) -> date:
    """Mesmo dia, meses depois; dia que nao existe vira o primeiro do mes seguinte."""
    indice = dia.year * 12 + dia.month - 1 + meses
    ano, mes = divmod(indice, 12)
    try:
        return date(ano, mes + 1, dia.day)
    except ValueError:
        return date(ano, mes + 1, 28) + timedelta(days=calendar.monthrange(ano, mes + 1)[1] - 27)


def meses_entre(inicio: str, fim: str) -> list[str]:
    saida: list[str] = []
    dia = limites(inicio)[0]
    while comp(dia) <= fim:
        saida.append(comp(dia))
        dia = somar_meses(dia, 1)
    return saida


def br(dia: date) -> str:
    return f"{dia:%d/%m/%Y}"


def brl(valor: Decimal) -> str:
    return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
