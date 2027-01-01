"""Lista de verbas e em quais contas cada uma entra (INSS, imposto de renda e FGTS).

As incidencias aparecem na tela de configuracao para o contador conferir.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from servicos.folha.comum import ZERO


@dataclass(frozen=True)
class Verba:
    codigo: str
    nome: str
    provento: bool
    inss: bool = False
    irrf: bool = False
    fgts: bool = False
    manual: bool = False  # pode ser lancada ou escolhida por uma pessoa


def _tudo(codigo: str, nome: str, manual: bool = False) -> Verba:
    return Verba(codigo, nome, True, True, True, True, manual)


def _desconto(codigo: str, nome: str, manual: bool = False) -> Verba:
    return Verba(codigo, nome, False, manual=manual)


LISTA = (
    _tudo("1000", "Salário"),
    _tudo("1010", "Adicional de periculosidade"),
    _tudo("1020", "Adicional de insalubridade"),
    _tudo("1100", "Horas extras 50%"),
    _tudo("1110", "Horas extras 100%"),
    _tudo("1120", "Banco de horas vencido"),
    _tudo("1130", "Saldo do banco de horas na saída"),
    _tudo("1140", "Adicional noturno"),
    _tudo("1150", "Descanso semanal sobre extras e adicional noturno"),
    _tudo("1200", "Gratificação ou prêmio com incidência", True),
    _tudo("1210", "Comissão", True),
    _tudo("1220", "Diferença de salário", True),
    Verba("1300", "Reembolso de despesa", True, manual=True),
    Verba("1310", "Outro valor sem incidência", True, manual=True),
    Verba("1400", "Salário-família", True),
    _tudo("2000", "Férias"),
    _tudo("2010", "1/3 de férias"),
    Verba("2020", "Abono de férias (dias vendidos)", True),
    Verba("2030", "1/3 do abono de férias", True),
    Verba("3000", "13º salário, primeira parcela", True, fgts=True),
    _tudo("3010", "13º salário"),
    Verba("4000", "Aviso prévio indenizado", True, fgts=True),
    Verba("4010", "Férias vencidas indenizadas", True),
    Verba("4020", "Dobra de férias vencidas indenizadas", True),
    Verba("4030", "Férias proporcionais indenizadas", True),
    Verba("4040", "1/3 de férias indenizadas", True),
    _desconto("5000", "INSS"),
    _desconto("5010", "Imposto de renda"),
    _desconto("5020", "INSS do 13º"),
    _desconto("5030", "Imposto de renda do 13º"),
    Verba("5100", "Faltas e atrasos", False, True, True, True),
    Verba("5110", "Descanso semanal perdido por falta", False, True, True, True),
    _desconto("5200", "Vale-transporte"),
    _desconto("5210", "Adiantamento de salário ou vale", True),
    _desconto("5220", "Plano de saúde ou odontológico", True),
    _desconto("5230", "Vale-refeição ou alimentação", True),
    _desconto("5240", "Empréstimo consignado", True),
    _desconto("5250", "Pensão alimentícia", True),
    _desconto("5260", "Contribuição sindical autorizada", True),
    _desconto("5270", "Outro desconto autorizado", True),
    _desconto("5300", "13º já pago antes"),
    _desconto("5310", "Aviso prévio não cumprido"),
)
VERBAS = {verba.codigo: verba for verba in LISTA}
PENSAO = "5250"
CONSIGNADO = "5240"
ADIANTAMENTOS = ("5210", "5270", "5310")


def manuais(provento: bool | None = None) -> list[Verba]:
    return [v for v in LISTA if v.manual and provento in (None, v.provento)]


def escolhida(codigo: object, provento: bool | None = None) -> Verba:
    for verba in manuais(provento):
        if verba.codigo == str(codigo or ""):
            return verba
    raise ValueError("Escolha um tipo de verba da lista.")


def linha(codigo: str, valor: Decimal, referencia: str = "") -> dict[str, Any]:
    return {"codigo": codigo, "nome": VERBAS[codigo].nome, "referencia": referencia,
            "provento": VERBAS[codigo].provento, "valor": valor}


def base(linhas: list[dict[str, Any]], imposto: str) -> Decimal:
    """Soma do que entra em ``imposto`` (inss, irrf ou fgts), menos o que sai."""
    total = ZERO
    for item in linhas:
        verba = VERBAS[item["codigo"]]
        if getattr(verba, imposto):
            total += item["valor"] if verba.provento else -item["valor"]
    return max(ZERO, total)
