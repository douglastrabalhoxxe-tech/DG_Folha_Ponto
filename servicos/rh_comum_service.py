"""Leituras e validacoes comuns dos modulos de RH, sempre dentro do escopo de quem acessa."""

from collections.abc import Mapping
from datetime import date
from typing import Any

from modelos.funcionarios_model import get_funcionario
from nucleo.database import get_conn
from nucleo.validacao import ParametroInvalido, parse_date_arg, parse_int_required

Payload = Mapping[str, Any]


def funcionario(funcionario_id: int) -> dict[str, Any]:
    """Gestor so alcanca o proprio escopo; no portal, so a propria pessoa."""
    func = get_funcionario(funcionario_id, force_all=True)
    if not func:
        raise PermissionError("Funcionário não encontrado ou fora do seu acesso.")
    return dict(func)


def carregar(tabela: str, registro_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        linha = conn.execute(f"SELECT * FROM {tabela} WHERE id=?", (registro_id,)).fetchone()
    if not linha:
        raise ValueError("Registro não encontrado.")
    funcionario(linha["funcionario_id"])
    return dict(linha)


def texto(payload: Payload, campo: str, maximo: int, minimo: int = 0) -> str:
    valor = str(payload.get(campo) or "").strip()
    if not minimo <= len(valor) <= maximo:
        raise ParametroInvalido(campo, f"use de {minimo} a {maximo} caracteres")
    return valor


def data(payload: Payload, campo: str) -> date:
    valor = parse_date_arg(campo, fonte=payload)
    if not valor:
        raise ParametroInvalido(campo, "e obrigatorio")
    return date.fromisoformat(valor)


def identificador(payload: Payload, campo: str) -> int:
    return parse_int_required(campo, fonte=payload, min_value=1, max_value=2**31)


def data_br(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"
