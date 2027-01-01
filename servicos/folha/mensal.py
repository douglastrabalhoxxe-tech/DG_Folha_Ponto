"""Folha do mes: salario, ponto, vales, lancamentos, INSS, imposto de renda e FGTS."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from modelos.feriados_model import is_feriado
from nucleo.database import get_conn
from servicos.folha import cadastro, legal, verbas
from servicos.folha.comum import ZERO, Bloqueio, br, brl, centavos, comp, comp_br, limites, somar_meses
from servicos.folha.contexto import (
    Contexto,
    abrir,
    conferir_atestados,
    finalizar,
    imposto_do_mes,
    remuneracao,
    variaveis,
)


def _util(dia: date) -> bool:
    return dia.weekday() != 6 and not is_feriado(dia.isoformat())


def dia_de_pagamento(mes: str, regra: str) -> date:
    """Quinto dia util do mes seguinte (CLT, art. 459; sabado conta) ou ultimo dia util do mes."""
    if regra == "ultimo_util":
        dia = limites(mes)[1]
        while not _util(dia):
            dia -= timedelta(days=1)
        return dia
    dia = somar_meses(limites(mes)[0], 1)
    uteis = int(_util(dia))
    while uteis < 5:
        dia += timedelta(days=1)
        uteis += _util(dia)
    return dia


def _dias_de_ferias(ctx: Contexto, inicio: date, fim: date) -> int:
    """Dias de ferias aprovadas no intervalo; cada uma precisa do seu recibo gravado."""
    with get_conn() as conn:
        linhas = conn.execute(
            "SELECT id, inicio, fim FROM ferias WHERE funcionario_id=? AND status='aprovado' "
            "AND inicio<=? AND fim>=? ORDER BY inicio",
            (ctx.func["id"], fim.isoformat(), inicio.isoformat()),
        ).fetchall()
    recibos = {c["referencia"] for c in ctx.calculos if c["tipo"] == "ferias"}
    dias = 0
    for linha in linhas:
        if str(linha["id"]) not in recibos:
            ctx.bloqueios.append(
                f"Grave primeiro o recibo das férias que começam em {br(date.fromisoformat(linha['inicio']))}."
            )
        de, ate = max(date.fromisoformat(linha["inicio"]), inicio), min(date.fromisoformat(linha["fim"]), fim)
        dias += (ate - de).days + 1
    return dias


def _dias_pagos(inicio: date, fim: date, ferias: int, regra: str) -> tuple[int, int, int]:
    """(dias a pagar, dias de contrato, divisor) no mes."""
    ultimo = limites(comp(inicio))[1]
    corridos = (fim - inicio).days + 1
    if regra == "calendario":
        return corridos - ferias, corridos, ultimo.day
    # Mes comercial de 30 dias: quem trabalhou ate o ultimo dia recebe ate o dia 30.
    contrato = 30 if fim == ultimo else min(fim.day, 30)
    contrato = max(1, contrato - inicio.day + 1)
    return max(contrato - ferias, min(1, corridos - ferias)), contrato, 30


def _ferias_na_competencia(ctx: Contexto, mes: str) -> dict[str, Decimal]:
    partes = [
        c["resultado"]["por_mes"][mes]
        for c in ctx.calculos if c["tipo"] == "ferias" and mes in c["resultado"]["por_mes"]
    ]
    return {campo: sum((Decimal(p[campo]) for p in partes), ZERO) for campo in ("base", "inss", "fgts")}


def linhas_do_mes(
    ctx: Contexto, inicio: date, fim: date, pagamento: date, extras: Sequence[dict[str, Any]] = ()
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Linhas do mes entre duas datas, ja com INSS e imposto; serve a folha e a rescisao."""
    mes = comp(inicio)
    base, fixas = remuneracao(ctx, fim)
    ferias = _dias_de_ferias(ctx, inicio, fim)
    dias, contrato, divisor = _dias_pagos(inicio, fim, ferias, ctx.opcoes["proporcional"])
    conferir_atestados(ctx, fim)
    linhas = [
        {**item, "valor": centavos(item["valor"] * dias / divisor),
         "referencia": f"{dias} dias" if item["codigo"] == "1000" else item["referencia"]}
        for item in fixas
    ]
    pago = sum((item["valor"] for item in linhas), ZERO)
    salario = linhas[0]["valor"]
    ctx.memoria.append(
        f"Salário e adicionais fixos: {brl(base)} por mês. A pagar {dias} de {divisor} dias = {brl(pago)}."
        + (f" Os {ferias} dias de férias estão no recibo de férias." if ferias else "")
    )
    do_ponto = variaveis(ctx, inicio, fim, base)
    falta = next(item for item in do_ponto if item["codigo"] == "5100")
    falta["valor"] = min(falta["valor"], pago)
    linhas += [*do_ponto, *extras]

    for item in cadastro.vales_e_ajustes(ctx.func["id"], mes):
        if item["verba"]:
            linhas.append(verbas.linha(item["verba"], item["valor"], item["descricao"]))
        else:
            ctx.bloqueios.append(f"Escolha o tipo do lançamento “{item['descricao']}”, de R$ {brl(item['valor'])}.")
    for item in cadastro.lancamentos_do_mes(ctx.func["id"], mes):
        linhas.append(verbas.linha(item["verba"], Decimal(item["valor"]), item["descricao"]))

    custo = centavos(Decimal(ctx.ficha["vt_custo"]) * dias / divisor)
    linhas.append(verbas.linha("5200", min(custo, centavos(salario * 6 / 100)), "até 6% do salário"))

    recibo = _ferias_na_competencia(ctx, mes)
    total_inss = verbas.base(linhas, "inss") + recibo["base"]
    contribuicao = max(ZERO, legal.inss(total_inss, ctx.tabela("inss", mes)) - recibo["inss"])
    linhas.append(verbas.linha("5000", contribuicao, f"base {brl(total_inss)}"))
    ctx.memoria.append(
        f"INSS: base {brl(total_inss)}, desconto {brl(contribuicao)}"
        + (f", depois de tirar {brl(recibo['inss'])} já descontado nas férias." if ferias else ".")
    )

    _irrf, filhos = cadastro.contar_dependentes(ctx.dependentes, mes)
    if filhos:
        proporcao = Decimal(contrato) / divisor
        cota = legal.salario_familia(total_inss, filhos, proporcao, ctx.tabela("salario_familia", mes))
        linhas.append(verbas.linha("1400", cota, f"{filhos} filho(s)"))

    pensao = sum((i["valor"] for i in linhas if i["codigo"] == verbas.PENSAO), ZERO)
    imposto, retido = imposto_do_mes(ctx, "mensal", verbas.base(linhas, "irrf"), contribuicao, pensao, pagamento)
    linhas.append(verbas.linha("5010", imposto))

    consignado = sum((i["valor"] for i in linhas if i["codigo"] == verbas.CONSIGNADO), ZERO)
    disponivel = sum((i["valor"] for i in linhas if i["provento"]), ZERO) - contribuicao - imposto - pensao
    if consignado > disponivel * 35 / 100:
        ctx.avisos.append("O empréstimo consignado passa de 35% do valor disponível. Confira o limite.")
    minimo = Decimal(ctx.tabela("salario_minimo", mes)["valor"])
    if base < minimo:
        ctx.avisos.append(f"O salário está abaixo do mínimo de R$ {brl(minimo)}. Vale só para jornada reduzida.")
    cadastro_ponto = Decimal(str(ctx.func.get("salario_mensal") or 0))
    if cadastro_ponto != cadastro.salario_em(ctx.salarios, fim):
        ctx.avisos.append("O salário da ficha é diferente do cadastro usado no ponto.")
    return linhas, {"irrf": retido, "fgts_ferias": recibo["fgts"]}


def calcular(funcionario_id: int, mes: str, pagamento: date | None = None) -> dict[str, Any]:
    ctx = abrir("mensal", mes, funcionario_id)
    inicio, fim = limites(mes)
    if ctx.admissao > fim:
        raise Bloqueio(f"A admissão é depois de {comp_br(mes)}.")
    if any(comp(date.fromisoformat(c["parametros"]["saida"])) <= mes for c in ctx.outros("rescisao")):
        raise Bloqueio("A pessoa tem rescisão gravada neste mês ou antes: o salário vai na rescisão.")
    pagamento = pagamento or dia_de_pagamento(mes, ctx.opcoes["pagamento"])
    linhas, dados = linhas_do_mes(ctx, max(inicio, ctx.admissao), fim, pagamento)
    if pagamento > dia_de_pagamento(mes, "quinto_util"):
        ctx.avisos.append("O pagamento está depois do quinto dia útil do mês seguinte.")
    return finalizar(
        ctx, linhas, mes=mes, pagamento=pagamento, irrf={"mensal": dados["irrf"]},
        fgts_base=verbas.base(linhas, "fgts") + dados["fgts_ferias"],
    )
