"""Ficha CLT, historico de salario, dependentes, lancamentos e tipo de cada vale.

Tudo que revela dinheiro ou familia e gravado cifrado. Nada e apagado: registro
errado e encerrado ou cancelado, e o historico permanece.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

from modelos.auditoria_model import log_acao
from modelos.financeiro_model import get_ajustes
from modelos.vales_model import get_vales
from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_text, encrypt_text
from nucleo.jornada import aplica_horario_fixo
from nucleo.money import as_decimal
from nucleo.time_utils import local_today, utc_now_iso
from servicos.folha import verbas
from servicos.folha.comum import comp, competencia, dinheiro, limites, somar_meses
from servicos.rh_comum_service import Payload, data, funcionario, texto

CATEGORIAS = {"101": "Empregado", "103": "Aprendiz"}
INSALUBRIDADE = ("0", "10", "20", "40")
IDADE_SALARIO_FAMILIA = 14


def cifrar(dados: dict[str, Any]) -> str:
    return encrypt_text(json.dumps(dados, ensure_ascii=False))


def decifrar(valor: str) -> dict[str, Any]:
    dados: dict[str, Any] = json.loads(decrypt_text(valor))
    return dados


def _linhas(tabela: str, funcionario_id: int, ordem: str) -> list[dict[str, Any]]:
    with get_conn() as conn:
        return [
            dict(linha)
            for linha in conn.execute(
                f"SELECT * FROM {tabela} WHERE funcionario_id=? ORDER BY {ordem}", (funcionario_id,)
            )
        ]


def ficha(funcionario_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        linha = conn.execute("SELECT dados FROM folha_fichas WHERE funcionario_id=?", (funcionario_id,)).fetchone()
    return decifrar(linha["dados"]) if linha else None


def _exigir_clt(funcionario_id: int) -> dict[str, Any]:
    func = funcionario(funcionario_id)
    if not aplica_horario_fixo(func):
        raise ValueError("A folha vale só para funcionário CLT com salário mensal.")
    return func


def salvar_ficha(funcionario_id: int, payload: Payload, *, usuario: str) -> None:
    _exigir_clt(funcionario_id)
    if payload.get("clt") != "1":
        raise ValueError("Confirme que a pessoa tem contrato CLT.")
    categoria = str(payload.get("categoria") or "")
    insalubridade = str(payload.get("insalubridade") or "0")
    cbo = "".join(c for c in str(payload.get("cbo") or "") if c.isdigit())
    if categoria not in CATEGORIAS:
        raise ValueError("Escolha a categoria.")
    if insalubridade not in INSALUBRIDADE:
        raise ValueError("Grau de insalubridade inválido.")
    if len(cbo) not in (0, 6):
        raise ValueError("O CBO tem 6 números.")
    periculosidade = payload.get("periculosidade") == "1"
    if periculosidade and insalubridade != "0":
        raise ValueError("Escolha periculosidade ou insalubridade: a lei não paga as duas juntas.")
    dados = {
        "clt": True, "categoria": categoria, "matricula": texto(payload, "matricula", 30), "cbo": cbo,
        "periculosidade": periculosidade, "insalubridade": insalubridade,
        "vt_custo": str(dinheiro(payload.get("vt_custo"), "Custo do vale-transporte", zero=True)),
    }
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO folha_fichas (funcionario_id, dados, atualizado_por, atualizado_em) "
            "VALUES (?, ?, ?, ?)",
            (funcionario_id, cifrar(dados), usuario, utc_now_iso()),
        )
        log_acao(usuario, "FOLHA_FICHA_SALVA", "folha_fichas", registro_id=funcionario_id, conn=conn)
        conn.commit()


def salarios(funcionario_id: int) -> list[dict[str, Any]]:
    return [
        {**linha, "valor": Decimal(decrypt_text(linha["valor"]))}
        for linha in _linhas("folha_salarios", funcionario_id, "vigencia DESC, id DESC")
    ]


def salario_em(historico: list[dict[str, Any]], dia: date) -> Decimal | None:
    return next((s["valor"] for s in historico if s["vigencia"] <= dia.isoformat()), None)


def registrar_salario(funcionario_id: int, payload: Payload, *, usuario: str) -> None:
    func = _exigir_clt(funcionario_id)
    vigencia = data(payload, "vigencia")
    # Reajuste no meio do mes exigiria duas contas no mesmo mes, que ainda nao existem.
    if vigencia.day != 1 and vigencia.isoformat() != str(func.get("data_admissao") or "")[:10]:
        raise ValueError("Use o dia 1º do mês, ou a data de admissão no primeiro salário.")
    valor = dinheiro(payload.get("valor"), "Salário")
    motivo = texto(payload, "motivo", 200, 3)
    with get_conn() as conn:
        novo = conn.execute(
            "INSERT INTO folha_salarios (funcionario_id, vigencia, valor, motivo, criado_por, criado_em) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (funcionario_id, vigencia.isoformat(), encrypt_text(str(valor)), motivo, usuario, utc_now_iso()),
        ).lastrowid
        log_acao(usuario, "FOLHA_SALARIO_REGISTRADO", "folha_salarios", registro_id=novo,
                 detalhes={"vigencia": vigencia.isoformat()}, conn=conn)
        conn.commit()


def dependentes(funcionario_id: int) -> list[dict[str, Any]]:
    return [
        {**linha, **decifrar(linha["dados"])}
        for linha in _linhas("folha_dependentes", funcionario_id, "id")
    ]


def salvar_dependente(funcionario_id: int, payload: Payload, *, usuario: str) -> None:
    """So o que a conta pede: nome, nascimento e para que serve. Sem documento nem saude."""
    _exigir_clt(funcionario_id)
    nascimento = data(payload, "nascimento")
    if nascimento > local_today():
        raise ValueError("A data de nascimento está no futuro.")
    dados = {
        "nome": texto(payload, "nome", 120, 2), "nascimento": nascimento.isoformat(),
        "irrf": payload.get("irrf") == "1", "salario_familia": payload.get("salario_familia") == "1",
    }
    if not (dados["irrf"] or dados["salario_familia"]):
        raise ValueError("Marque imposto de renda, salário-família ou os dois.")
    inicio = competencia(payload.get("inicio"), "Válido desde")
    with get_conn() as conn:
        novo = conn.execute(
            "INSERT INTO folha_dependentes (funcionario_id, dados, inicio, criado_por, criado_em) "
            "VALUES (?, ?, ?, ?, ?)",
            (funcionario_id, cifrar(dados), inicio, usuario, utc_now_iso()),
        ).lastrowid
        log_acao(usuario, "FOLHA_DEPENDENTE_INCLUIDO", "folha_dependentes", registro_id=novo, conn=conn)
        conn.commit()


def _encerrar(tabela: str, registro_id: int, fim: str, usuario: str, acao: str) -> None:
    with get_conn() as conn:
        linha = conn.execute(f"SELECT * FROM {tabela} WHERE id=?", (registro_id,)).fetchone()
        if not linha or dict(linha).get("cancelado"):
            raise ValueError("Registro não encontrado ou já cancelado.")
        funcionario(linha["funcionario_id"])
        if fim < linha["inicio"]:
            raise ValueError("O último mês precisa ser igual ou depois do início.")
        conn.execute(f"UPDATE {tabela} SET fim=? WHERE id=?", (fim, registro_id))
        log_acao(usuario, acao, tabela, registro_id=registro_id,
                 detalhes={"fim": fim, "fim_anterior": linha["fim"]}, conn=conn)
        conn.commit()


def encerrar_dependente(dependente_id: int, payload: Payload, *, usuario: str) -> None:
    fim = competencia(payload.get("fim"), "Último mês")
    _encerrar("folha_dependentes", dependente_id, fim, usuario, "FOLHA_DEPENDENTE_ENCERRADO")


def contar_dependentes(lista: list[dict[str, Any]], mes: str) -> tuple[int, int]:
    """(imposto de renda, salario-familia). O filho conta ate o mes em que faz 14 anos."""
    validos = [d for d in lista if d["inicio"] <= mes and (not d["fim"] or mes <= d["fim"])]
    filhos = sum(
        d["salario_familia"]
        and mes <= comp(somar_meses(date.fromisoformat(d["nascimento"]), 12 * IDADE_SALARIO_FAMILIA))
        for d in validos
    )
    return sum(d["irrf"] for d in validos), filhos


def lancamentos(funcionario_id: int) -> list[dict[str, Any]]:
    return [
        {**linha, **decifrar(linha["dados"]), "nome": verbas.VERBAS[linha["verba"]].nome}
        for linha in _linhas("folha_lancamentos", funcionario_id, "inicio DESC, id DESC")
    ]


def lancar(funcionario_id: int, payload: Payload, *, usuario: str) -> None:
    _exigir_clt(funcionario_id)
    verba = verbas.escolhida(payload.get("verba"))
    inicio = competencia(payload.get("inicio"))
    todo_mes = payload.get("repete") == "1"
    dados = {
        "valor": str(dinheiro(payload.get("valor"), "Valor")),
        "descricao": texto(payload, "descricao", 200, 3),
    }
    with get_conn() as conn:
        novo = conn.execute(
            "INSERT INTO folha_lancamentos (funcionario_id, verba, inicio, fim, dados, criado_por, criado_em) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (funcionario_id, verba.codigo, inicio, "" if todo_mes else inicio, cifrar(dados), usuario, utc_now_iso()),
        ).lastrowid
        log_acao(usuario, "FOLHA_LANCAMENTO_INCLUIDO", "folha_lancamentos", registro_id=novo,
                 detalhes={"verba": verba.codigo, "inicio": inicio}, conn=conn)
        conn.commit()


def encerrar_lancamento(lancamento_id: int, payload: Payload, *, usuario: str) -> None:
    fim = competencia(payload.get("fim"), "Último mês")
    _encerrar("folha_lancamentos", lancamento_id, fim, usuario, "FOLHA_LANCAMENTO_ENCERRADO")


def cancelar_lancamento(lancamento_id: int, *, usuario: str) -> None:
    with get_conn() as conn:
        linha = conn.execute(
            "SELECT funcionario_id FROM folha_lancamentos WHERE id=? AND cancelado=0", (lancamento_id,)
        ).fetchone()
        if not linha:
            raise ValueError("Lançamento não encontrado ou já cancelado.")
        funcionario(linha["funcionario_id"])
        conn.execute("UPDATE folha_lancamentos SET cancelado=1 WHERE id=?", (lancamento_id,))
        log_acao(usuario, "FOLHA_LANCAMENTO_CANCELADO", "folha_lancamentos", registro_id=lancamento_id, conn=conn)
        conn.commit()


def lancamentos_do_mes(funcionario_id: int, mes: str) -> list[dict[str, Any]]:
    return [
        item for item in lancamentos(funcionario_id)
        if not item["cancelado"] and item["inicio"] <= mes and (not item["fim"] or mes <= item["fim"])
    ]


def vales_e_ajustes(funcionario_id: int, mes: str) -> list[dict[str, Any]]:
    """Vales e ajustes do mes com o tipo escolhido; ``verba`` vazia impede o calculo."""
    inicio, _fim = limites(mes)
    itens = [
        {"origem": "vale", "id": v["id"], "valor": as_decimal(v["valor"]), "provento": False,
         "descricao": v.get("descricao") or "Vale"}
        for v in get_vales(funcionario_id, inicio.month, inicio.year, force_all=True)
    ] + [
        {"origem": "ajuste", "id": a["id"], "valor": as_decimal(a["valor"]),
         "provento": a["tipo"] == "credito", "descricao": a.get("descricao") or "Ajuste"}
        for a in get_ajustes(funcionario_id, inicio.month, inicio.year) if a
    ]
    with get_conn() as conn:
        tipos = {
            (linha["origem"], linha["origem_id"]): linha["verba"]
            for linha in conn.execute("SELECT * FROM folha_classificacoes")
        }
    return [{**item, "verba": tipos.get((item["origem"], item["id"]), "")} for item in itens]


def classificar(funcionario_id: int, payload: Payload, *, usuario: str) -> None:
    funcionario(funcionario_id)
    mes = competencia(payload.get("mes"))
    origem, origem_id = str(payload.get("origem") or ""), str(payload.get("origem_id") or "")
    item = next(
        (i for i in vales_e_ajustes(funcionario_id, mes) if (i["origem"], str(i["id"])) == (origem, origem_id)), None
    )
    if not item:
        raise ValueError("Vale ou ajuste não encontrado neste mês.")
    verba = verbas.escolhida(payload.get("verba"), item["provento"])
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO folha_classificacoes (origem, origem_id, verba) VALUES (?, ?, ?)",
            (origem, item["id"], verba.codigo),
        )
        log_acao(usuario, "FOLHA_VALE_CLASSIFICADO", "folha_classificacoes", registro_id=item["id"],
                 detalhes={"origem": origem, "verba": verba.codigo}, conn=conn)
        conn.commit()
