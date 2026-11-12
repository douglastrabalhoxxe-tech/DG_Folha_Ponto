"""Regras puras de precificacao e enquadramento comercial do Analytics."""

from __future__ import annotations

from typing import TypedDict


class SuportePrecificacao(TypedDict):
    nivel: str
    valor: float
    descricao: str


class ImplantacaoPrecificacao(TypedDict):
    valor: float
    horas_estimadas: int
    descricao: str


class PlanoPrecificacao(TypedDict):
    plano: str
    valor_referencia: float


def valor_unitario_precificacao(funcionarios: int) -> float:
    funcionarios = max(0, int(funcionarios or 0))
    if funcionarios <= 10:
        return 22.0
    if funcionarios <= 30:
        return 18.0
    if funcionarios <= 80:
        return 14.0
    return 10.0


def fator_complexidade_precificacao(
    funcionarios: int,
    usuarios: int,
    setores: int,
    documentos: int,
    alertas: int,
) -> float:
    fator = 1.0
    if int(funcionarios or 0) > 30:
        fator += 0.10
    if int(usuarios or 0) > 5:
        fator += 0.05
    if int(setores or 0) > 4:
        fator += 0.05
    if int(documentos or 0) > 0:
        fator += min(0.15, int(documentos or 0) * 0.02)
    if int(alertas or 0) > 10:
        fator += 0.08
    return round(fator, 2)


def suporte_precificacao(
    funcionarios: int, alertas: int, documentos: int
) -> SuportePrecificacao:
    if funcionarios <= 10 and alertas <= 5 and documentos <= 2:
        return {
            "nivel": "Essencial",
            "valor": 120.0,
            "descricao": "Suporte mensal leve para operação simples.",
        }
    if funcionarios <= 40:
        return {
            "nivel": "Acompanhado",
            "valor": 240.0,
            "descricao": "Suporte com revisão mensal de alertas e pendências.",
        }
    return {
        "nivel": "Consultivo",
        "valor": 420.0,
        "descricao": "Suporte próximo para maior volume e rotinas recorrentes.",
    }


def implantacao_precificacao(
    funcionarios: int,
    setores: int,
    modulos_ativos: int,
) -> ImplantacaoPrecificacao:
    funcionarios = max(0, int(funcionarios or 0))
    setores = max(0, int(setores or 0))
    modulos_ativos = max(0, int(modulos_ativos or 0))
    valor = 600.0 + funcionarios * 18.0 + setores * 80.0 + modulos_ativos * 120.0
    return {
        "valor": round(max(900.0, valor), 2),
        "horas_estimadas": max(
            4,
            min(24, 4 + setores + modulos_ativos + funcionarios // 15),
        ),
        "descricao": "Parametrização, importação inicial, treinamento e validação assistida.",
    }


def plano_recomendado_precificacao(
    funcionarios: int, valor_mensal: float
) -> PlanoPrecificacao:
    funcionarios = max(0, int(funcionarios or 0))
    valor_mensal = float(valor_mensal or 0)
    if funcionarios <= 10:
        return {"plano": "Entrada", "valor_referencia": max(490.0, valor_mensal)}
    if funcionarios <= 30:
        return {"plano": "Crescimento", "valor_referencia": max(790.0, valor_mensal)}
    if funcionarios <= 80:
        return {"plano": "Profissional", "valor_referencia": max(1290.0, valor_mensal)}
    return {"plano": "Custom", "valor_referencia": valor_mensal}
