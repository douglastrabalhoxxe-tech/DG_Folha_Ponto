"""Contas de INSS, imposto de renda e salario-familia. Sem banco: so numeros e tabela."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from servicos.folha.comum import ZERO, brl, centavos


def inss(base: Decimal, tabela: Mapping[str, Any]) -> Decimal:
    """Cada parte do salario paga a aliquota da sua faixa, ate o teto."""
    total = Decimal(0)
    anterior = Decimal(0)
    for limite, aliquota in tabela["faixas"]:
        parte = min(base, Decimal(limite)) - anterior
        if parte <= 0:
            break
        total += parte * Decimal(aliquota) / 100
        anterior = Decimal(limite)
    return centavos(total)


def _pela_tabela(base: Decimal, tabela: Mapping[str, Any]) -> Decimal:
    faixa = next(f for f in tabela["faixas"] if not f[0] or base <= Decimal(f[0]))
    return max(ZERO, centavos(base * Decimal(faixa[1]) / 100 - Decimal(faixa[2])))


def reducao(rendimento: Decimal, imposto: Decimal, regra: Mapping[str, str]) -> Decimal:
    """Reducao da Lei 15.270/2025, olhando o rendimento antes das deducoes."""
    if rendimento <= Decimal(regra["ate"]):
        valor = Decimal(regra["maximo"])
    elif rendimento <= Decimal(regra["limite"]):
        valor = centavos(Decimal(regra["constante"]) - Decimal(regra["fator"]) * rendimento)
    else:
        return ZERO
    return max(ZERO, min(valor, imposto))


def irrf(
    rendimento: Decimal, *, contribuicao: Decimal, dependentes: int, pensao: Decimal, tabela: Mapping[str, Any]
) -> tuple[Decimal, str]:
    """Imposto e explicacao. Usa a deducao que for melhor para o empregado."""
    legais = contribuicao + pensao + Decimal(tabela["dependente"]) * dependentes
    simplificado = Decimal(tabela["simplificado"])
    deducao = max(legais, simplificado)
    base = max(ZERO, rendimento - deducao)
    bruto = _pela_tabela(base, tabela)
    abatimento = reducao(rendimento, bruto, tabela["reducao"])
    nome = "INSS, dependentes e pensão" if legais >= simplificado else "desconto simplificado"
    explicacao = (
        f"Imposto de renda: rendimento {brl(rendimento)} menos {brl(deducao)} ({nome}) = base {brl(base)}. "
        f"Pela tabela {brl(bruto)}, menos redução {brl(abatimento)} = {brl(bruto - abatimento)}."
    )
    return bruto - abatimento, explicacao


def salario_familia(
    remuneracao: Decimal, filhos: int, proporcao: Decimal, tabela: Mapping[str, str]
) -> Decimal:
    if not filhos or remuneracao > Decimal(tabela["limite"]):
        return ZERO
    return centavos(Decimal(tabela["cota"]) * filhos * proporcao)
