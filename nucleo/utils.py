import sqlite3
from collections.abc import Iterable, Mapping
from typing import Any


def time_to_min(t: object) -> int:
    if not t or str(t).strip() in ('', '--:--', '--', '-', 'None'):
        return 0
    try:
        parts = str(t).strip().split(':')
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return 0


def min_to_hms(total_min: int | float) -> str:
    total_min = max(0, int(round(total_min)))
    h = total_min // 60
    m = total_min % 60
    return f"{h:02d}:{m:02d}:00"


def min_to_decimal(total_min: int | float) -> float:
    return total_min / 60.0


# Acima disso, saida antes da entrada e tratada como erro de digitacao.
MAX_TURNO_VIRADA_MIN = 14 * 60


def calc_turn_min(entrada: object, saida: object, vira_dia: bool = True) -> int:
    if not entrada or not saida:
        return 0
    em = time_to_min(entrada)
    sm = time_to_min(saida)
    if sm >= em:
        return sm - em
    duracao = sm + 1440 - em
    return duracao if vira_dia and 0 < duracao <= MAX_TURNO_VIRADA_MIN else 0


def calc_day_total_min(
    e1: object,
    s1: object,
    e2: object,
    s2: object,
    e3: object,
    s3: object,
    vira_dia: bool = True,
) -> int:
    return (calc_turn_min(e1, s1, vira_dia)
            + calc_turn_min(e2, s2, vira_dia)
            + calc_turn_min(e3, s3, vira_dia))


def fmt_brl(v: object) -> str:
    try:
        val = float(str(v or 0))
    except (ValueError, TypeError):
        val = 0.0
    return f"R$ {val:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')


def hms_total_to_min(hms: str | None) -> int:
    if not hms or hms in ("00:00", "00:00:00"):
        return 0
    try:
        parts = hms.split(':')
        return int(parts[0]) * 60 + int(parts[1])
    except Exception:
        return 0


def row_to_dict(
    row: sqlite3.Row | Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    if row is None:
        return None
    if isinstance(row, dict):
        return row
    return dict(row)


def row_has_key(row: sqlite3.Row | Mapping[str, Any], key: str) -> bool:
    """Indica se `row` possui a coluna/chave informada.

    Necessario porque `sqlite3.Row.__contains__` testa os VALORES da linha,
    nao os nomes das colunas: `key in row` nao equivale a `key in row.keys()`
    e retornaria falso para uma coluna existente cujo valor seja diferente.
    """
    return key in dict(row)


def rows_to_list(
    rows: Iterable[sqlite3.Row | Mapping[str, Any] | None],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for row in rows:
        item = row_to_dict(row)
        if item is not None:
            result.append(item)
    return result

def validar_cpf(cpf: object) -> bool:
    cpf = ''.join(filter(str.isdigit, str(cpf)))
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    sum1 = sum(int(cpf[i]) * (10 - i) for i in range(9))
    d1 = 11 - (sum1 % 11)
    d1 = 0 if d1 >= 10 else d1
    if int(cpf[9]) != d1:
        return False
    sum2 = sum(int(cpf[i]) * (11 - i) for i in range(10))
    d2 = 11 - (sum2 % 11)
    d2 = 0 if d2 >= 10 else d2
    return int(cpf[10]) == d2

def validar_cnpj(cnpj: object) -> bool:
    cnpj = ''.join(filter(str.isdigit, str(cnpj)))
    if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
        return False
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    soma1 = sum(int(cnpj[i]) * pesos1[i] for i in range(12))
    d1 = 0 if soma1 % 11 < 2 else 11 - (soma1 % 11)
    if int(cnpj[12]) != d1:
        return False
    pesos2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    soma2 = sum(int(cnpj[i]) * pesos2[i] for i in range(13))
    d2 = 0 if soma2 % 11 < 2 else 11 - (soma2 % 11)
    return int(cnpj[13]) == d2
