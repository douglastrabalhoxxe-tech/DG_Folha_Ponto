"""Regras centrais para diferenciar pagamento mensal e horario fixo.

Um prestador com CNPJ pode receber um valor mensal e continuar sujeito ao
fechamento mensal (horas extras e faltas). O CNPJ afasta somente os indicadores
baseados em um horario fixo de chegada, como atraso e pontualidade.
"""

from datetime import date
from typing import Protocol

from nucleo import jornada_legal

# Antes disso a extra de quem tem banco era paga no mes, alem de guardada.
INICIO_BANCO_SEM_PAGAR = date(2026, 12, 1)


class _RecordLike(Protocol):
    def __getitem__(self, key: str, /) -> object: ...


def _record_value(
    record: _RecordLike | None, key: str, default: object = ""
) -> object:
    if not record:
        return default
    try:
        return record[key]
    except (KeyError, IndexError, TypeError):
        return default


def eh_mensalista(funcionario: _RecordLike | None) -> bool:
    """Pagamento mensal, com ou sem CNPJ terceirizado."""
    tipo = str(_record_value(funcionario, "tipo_pagamento") or "").strip().lower()
    return tipo in {"mensal", "mensalista", "clt"}


def tem_cnpj_terceirizado(funcionario: _RecordLike | None) -> bool:
    """Reconhece CNPJ tanto pelo valor descriptografado quanto pelo blind index."""
    return any(
        str(_record_value(funcionario, field) or "").strip()
        for field in ("cnpj_terceirizado_hash", "cnpj_terceirizado")
    )


def aplica_horario_fixo(funcionario: _RecordLike | None) -> bool:
    """Indica se atraso e pontualidade por horario de entrada sao aplicaveis."""
    return eh_mensalista(funcionario) and not tem_cnpj_terceirizado(funcionario)


def divisor_da_hora(funcionario: _RecordLike | None, dia: date) -> float:
    """Horas por mes que dividem o salario para achar o valor da hora no dia.

    Desde 16/12/2026 o CLT usa no maximo o divisor legal da data (EC 141/2026).
    PJ mensal e datas anteriores seguem a carga mensal do cadastro.
    """
    carga = float(str(_record_value(funcionario, "carga_horaria_mensal") or 220))
    if carga > 0 and dia >= jornada_legal.VIGENCIA_42H and aplica_horario_fixo(funcionario):
        return jornada_legal.divisor_efetivo(dia, carga)
    return carga


def sql_divisor_da_hora(func: str = "f", data: str = "fp.data_registro") -> str:
    """Mesma regra de ``divisor_da_hora`` para os custos somados em SQL."""
    clt = f"COALESCE({func}.cnpj_terceirizado_hash, '') = ''"
    carga = f"COALESCE(NULLIF({func}.carga_horaria_mensal, 0), 220)"
    return f"""MIN({carga}, CASE
        WHEN {clt} AND {data} >= '{jornada_legal.VIGENCIA_40H}' THEN {jornada_legal.DIVISOR_40H}
        WHEN {clt} AND {data} >= '{jornada_legal.VIGENCIA_42H}' THEN {jornada_legal.DIVISOR_42H}
        ELSE {carga} END)"""


def sql_extra_vai_para_o_banco(
    func: str = "f", data: str = "fp.data_registro", domingo: bool = False
) -> str:
    """Hora de quem tem banco ativo nao e custo do mes: fica guardada."""
    acordo = (
        " AND EXISTS (SELECT 1 FROM banco_horas_config WHERE domingo_no_banco = 1)"
        if domingo
        else ""
    )
    return (
        f"(COALESCE({func}.banco_horas_ativo, 0) = 1 "
        f"AND {data} >= '{INICIO_BANCO_SEM_PAGAR}'{acordo})"
    )
