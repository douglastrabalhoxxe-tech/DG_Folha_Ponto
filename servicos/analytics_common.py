import calendar
from collections.abc import Sequence
from datetime import date, datetime

MONTH_LABELS = [
    "",
    "jan",
    "fev",
    "mar",
    "abr",
    "mai",
    "jun",
    "jul",
    "ago",
    "set",
    "out",
    "nov",
    "dez",
]


def periodo_anterior(mes: int, ano: int) -> tuple[int, int]:
    return (12, ano - 1) if mes == 1 else (mes - 1, ano)


def periodo_seguinte(mes: int, ano: int) -> tuple[int, int]:
    return (1, ano + 1) if mes == 12 else (mes + 1, ano)


def formatar_periodo(mes: int, ano: int) -> str:
    return f"{MONTH_LABELS[mes]}/{ano}"


def normalizar_data_base(as_of_date: date | datetime | None = None) -> date:
    if isinstance(as_of_date, datetime):
        return as_of_date.date()
    if isinstance(as_of_date, date):
        return as_of_date
    return datetime.now().date()


def mes_em_aberto(
    mes: int,
    ano: int,
    as_of_date: date | datetime | None = None,
) -> bool:
    referencia = normalizar_data_base(as_of_date)
    if referencia.year != ano or referencia.month != mes:
        return False
    ultimo_dia = calendar.monthrange(ano, mes)[1]
    return referencia.day < ultimo_dia


def media_ponderada(valores: Sequence[int | float]) -> float:
    if not valores:
        return 0.0
    pesos = list(range(1, len(valores) + 1))
    total_pesos = sum(pesos)
    return sum(valor * peso for valor, peso in zip(valores, pesos, strict=False)) / total_pesos
