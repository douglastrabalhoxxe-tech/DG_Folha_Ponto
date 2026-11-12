"""Regras centrais para diferenciar pagamento mensal e horario fixo.

Um prestador com CNPJ pode receber um valor mensal e continuar sujeito ao
fechamento mensal (horas extras e faltas). O CNPJ afasta somente os indicadores
baseados em um horario fixo de chegada, como atraso e pontualidade.
"""

from typing import Protocol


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
