"""Tabelas legais com data de vigencia, fonte e quem conferiu.

Mes sem tabela valida nao e calculado. INSS, salario-familia e salario minimo mudam todo
ano e sempre tem fim; a do imposto de renda vale ate uma nova lei, por isso pode ficar sem fim.
"""

from __future__ import annotations

import json
import sqlite3
from decimal import Decimal, InvalidOperation
from typing import Any

from modelos.auditoria_model import log_acao
from nucleo.database import get_conn
from nucleo.time_utils import utc_now_iso
from servicos.folha.comum import Bloqueio, competencia, dinheiro
from servicos.rh_comum_service import Payload, texto

NOMES = {
    "inss": "INSS do empregado",
    "irrf": "Imposto de renda na fonte",
    "salario_familia": "Salário-família",
    "salario_minimo": "Salário mínimo",
}
FAIXAS = {"inss": 4, "irrf": 5}

# Valores publicados para 2026 (consulta em 2026-12-31). A do INSS de 2027 ainda nao saiu.
PORTARIA_2026 = "Portaria Interministerial MPS/MF 13/2026"
OFICIAIS: tuple[tuple[str, str, str, dict[str, Any], str], ...] = (
    ("inss", "2026-01", "2026-12",
     {"faixas": [["1621.00", "7.5"], ["2902.84", "9"], ["4354.27", "12"], ["8475.55", "14"]]}, PORTARIA_2026),
    ("salario_familia", "2026-01", "2026-12", {"cota": "67.54", "limite": "1980.38"}, PORTARIA_2026),
    ("salario_minimo", "2026-01", "2026-12", {"valor": "1621.00"}, "Salário mínimo nacional de 2026"),
    ("salario_minimo", "2027-01", "2027-12", {"valor": "1743.00"}, "Decreto 13.219/2026"),
    ("irrf", "2026-01", "",
     {
         "faixas": [["2428.80", "0", "0"], ["2826.65", "7.5", "182.16"], ["3751.05", "15", "394.16"],
                    ["4664.68", "22.5", "675.49"], ["", "27.5", "908.73"]],
         "dependente": "189.59", "simplificado": "607.20",
         "reducao": {"ate": "5000.00", "maximo": "312.89", "limite": "7350.00",
                     "constante": "978.62", "fator": "0.133145"},
     }, "Receita Federal, tabela mensal de 2026, e Lei 15.270/2025"),
)


def semear(conn: sqlite3.Connection) -> None:
    """Grava as tabelas de fabrica, ainda sem conferencia de uma pessoa."""
    for tipo, inicio, fim, dados, fonte in OFICIAIS:
        conn.execute(
            "INSERT INTO folha_tabelas (tipo, inicio, fim, dados, fonte, criado_por, criado_em) "
            "VALUES (?, ?, ?, ?, ?, 'sistema', ?)",
            (tipo, inicio, fim, json.dumps(dados), fonte, utc_now_iso()),
        )


def listar() -> list[dict[str, Any]]:
    with get_conn() as conn:
        linhas = conn.execute("SELECT * FROM folha_tabelas ORDER BY tipo, inicio DESC, id DESC").fetchall()
    return [{**dict(linha), "nome": NOMES[linha["tipo"]], "dados": json.loads(linha["dados"])} for linha in linhas]


def vigente(tipo: str, mes: str) -> dict[str, Any]:
    """Tabela da competencia (AAAA-MM); a mais nova substitui a anterior do mesmo inicio."""
    with get_conn() as conn:
        linha = conn.execute(
            "SELECT * FROM folha_tabelas WHERE tipo=? AND inicio<=? AND (fim='' OR fim>=?) "
            "ORDER BY inicio DESC, id DESC LIMIT 1",
            (tipo, mes, mes),
        ).fetchone()
    if not linha:
        raise Bloqueio(f"Falta a tabela de {NOMES[tipo]} válida para {mes[5:]}/{mes[:4]}.")
    return {**dict(linha), "dados": json.loads(linha["dados"])}


def _percentual(payload: Payload, campo: str) -> str:
    try:
        valor = Decimal(str(payload.get(campo) or "0").strip().replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"{campo}: percentual inválido.") from None
    if not valor.is_finite() or not 0 <= valor <= 100:
        raise ValueError(f"{campo}: use de 0 a 100.")
    return str(valor)


def _faixas(tipo: str, payload: Payload) -> list[list[str]]:
    total = FAIXAS[tipo]
    faixas: list[list[str]] = []
    anterior = Decimal(0)
    for numero in range(1, total + 1):
        ultima_aberta = tipo == "irrf" and numero == total
        limite = "" if ultima_aberta else str(dinheiro(payload.get(f"limite_{numero}"), f"Limite da faixa {numero}"))
        if limite and Decimal(limite) <= anterior:
            raise ValueError("Os limites das faixas precisam ser crescentes.")
        anterior = Decimal(limite or 0)
        faixa = [limite, _percentual(payload, f"aliquota_{numero}")]
        if tipo == "irrf":
            faixa.append(str(dinheiro(payload.get(f"deducao_{numero}"), f"Dedução da faixa {numero}", zero=True)))
        faixas.append(faixa)
    return faixas


def _dados(tipo: str, payload: Payload) -> dict[str, Any]:
    def valor(campo: str, rotulo: str) -> str:
        return str(dinheiro(payload.get(campo), rotulo))

    if tipo == "salario_minimo":
        return {"valor": valor("valor", "Salário mínimo")}
    if tipo == "salario_familia":
        return {"cota": valor("cota", "Cota por filho"), "limite": valor("limite", "Limite de remuneração")}
    dados: dict[str, Any] = {"faixas": _faixas(tipo, payload)}
    if tipo == "irrf":
        try:
            fator = Decimal(str(payload.get("fator") or "").strip().replace(",", "."))
        except InvalidOperation:
            raise ValueError("Fator da redução inválido.") from None
        if not fator.is_finite() or not 0 < fator < 1:
            raise ValueError("Fator da redução: use um número entre 0 e 1.")
        dados.update(
            dependente=valor("dependente", "Dedução por dependente"),
            simplificado=valor("simplificado", "Desconto simplificado"),
            reducao={
                "ate": valor("reducao_ate", "Isenção até"), "maximo": valor("reducao_maximo", "Redução máxima"),
                "limite": valor("reducao_limite", "Limite da redução"),
                "constante": valor("reducao_constante", "Constante da redução"), "fator": str(fator),
            },
        )
    return dados


def cadastrar(payload: Payload, *, usuario: str) -> int:
    tipo = str(payload.get("tipo") or "")
    if tipo not in NOMES:
        raise ValueError("Escolha o tipo da tabela.")
    inicio = competencia(payload.get("inicio"), "Início")
    fim = competencia(payload.get("fim"), "Fim") if payload.get("fim") else ""
    if fim and fim < inicio:
        raise ValueError("O fim precisa ser depois do início.")
    if not fim and tipo != "irrf":
        raise ValueError("Informe o último mês de validade.")
    fonte = texto(payload, "fonte", 300, 5)
    dados = _dados(tipo, payload)
    with get_conn() as conn:
        novo = conn.execute(
            "INSERT INTO folha_tabelas (tipo, inicio, fim, dados, fonte, criado_por, criado_em) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (tipo, inicio, fim, json.dumps(dados), fonte, usuario, utc_now_iso()),
        ).lastrowid
        log_acao(usuario, "FOLHA_TABELA_CADASTRADA", "folha_tabelas", registro_id=novo,
                 detalhes={"tipo": tipo, "inicio": inicio, "fim": fim, "fonte": fonte}, conn=conn)
        conn.commit()
    return int(novo or 0)


def conferir(tabela_id: int, *, usuario: str) -> None:
    """Marca que uma pessoa comparou a tabela com a publicacao oficial."""
    with get_conn() as conn:
        alterou = conn.execute(
            "UPDATE folha_tabelas SET conferido_por=?, conferido_em=? WHERE id=? AND conferido_em=''",
            (usuario, utc_now_iso(), tabela_id),
        ).rowcount
        if not alterou:
            raise ValueError("Tabela não encontrada ou já conferida.")
        log_acao(usuario, "FOLHA_TABELA_CONFERIDA", "folha_tabelas", registro_id=tabela_id, conn=conn)
        conn.commit()
