"""Validação uniforme de parâmetros de requisição (query string / JSON).

Qualquer conversão inválida levanta ``ParametroInvalido``, que as rotas
transformam em 400 — nunca em 500 (achado F-03 do pentest de 2026-12-12).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from flask import request


class ParametroInvalido(ValueError):
    """Parâmetro ausente, mal formatado ou fora do intervalo permitido."""

    def __init__(self, campo: str, detalhe: str):
        super().__init__(f"{campo}: {detalhe}")
        self.campo = campo
        self.detalhe = detalhe


def _fonte(fonte: Mapping[str, Any] | None) -> Mapping[str, Any]:
    return fonte if fonte is not None else request.args


def parse_int_arg(
    nome: str,
    *,
    fonte: Mapping[str, Any] | None = None,
    default: int | None = None,
    min_value: int | None = None,
    max_value: int | None = None,
) -> int | None:
    """Lê um inteiro opcional; vazio/ausente retorna ``default``."""
    bruto = _fonte(fonte).get(nome)
    if bruto in (None, ""):
        return default
    try:
        valor = int(str(bruto).strip())
    except (TypeError, ValueError):
        raise ParametroInvalido(nome, "deve ser um numero inteiro") from None
    if (min_value is not None and valor < min_value) or (
        max_value is not None and valor > max_value
    ):
        raise ParametroInvalido(
            nome, f"fora do intervalo permitido ({min_value} a {max_value})"
        )
    return valor


def parse_int_required(
    nome: str,
    *,
    fonte: Mapping[str, Any] | None = None,
    min_value: int | None = None,
    max_value: int | None = None,
) -> int:
    """Like :func:`parse_int_arg`, mas obrigatório."""
    valor = parse_int_arg(
        nome,
        fonte=fonte,
        default=None,
        min_value=min_value,
        max_value=max_value,
    )
    if valor is None:
        raise ParametroInvalido(nome, "e obrigatorio")
    return valor


def parse_date_arg(
    nome: str,
    *,
    fonte: Mapping[str, Any] | None = None,
    default: str | None = None,
) -> str | None:
    """Lê uma data ``YYYY-MM-DD``; vazia/ausente retorna ``default``."""
    bruto = str(_fonte(fonte).get(nome) or "").strip()
    if not bruto:
        return default
    try:
        dt = datetime.strptime(bruto, "%Y-%m-%d")
    except (TypeError, ValueError):
        raise ParametroInvalido(nome, "deve ser uma data valida (YYYY-MM-DD)") from None
    return dt.date().isoformat()


def periodo_mes_ano(
    *,
    fonte: Mapping[str, Any] | None = None,
    hoje: date | None = None,
) -> tuple[int, int]:
    """Par ``(mes, ano)`` com defaults do dia atual e limites de negócio."""
    hoje = hoje or date.today()
    mes = parse_int_arg(
        "mes", fonte=fonte, default=hoje.month, min_value=1, max_value=12
    )
    ano = parse_int_arg(
        "ano", fonte=fonte, default=hoje.year, min_value=2000, max_value=2100
    )
    return int(mes or hoje.month), int(ano or hoje.year)
