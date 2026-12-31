"""13º salario: primeira parcela, segunda parcela e diferenca (Leis 4.090/1962 e 4.749/1965)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from nucleo.database import get_conn
from servicos.folha import cadastro, legal, verbas
from servicos.folha.comum import ZERO, Bloqueio, br, brl, centavos, comp, limites, meses_entre
from servicos.folha.contexto import ORDEM_13, Contexto, abrir, finalizar, media, remuneracao

PRAZOS = {"decimo1": (11, 30), "decimo2": (12, 20), "decimo3": (1, 10)}
MINIMO_DIAS = 15


def prazo(tipo: str, ano: int) -> date:
    """Ultimo dia permitido, antecipado quando cai no domingo."""
    mes, dia = PRAZOS[tipo]
    limite = date(ano + (tipo == "decimo3"), mes, dia)
    return limite - timedelta(days=1) if limite.weekday() == 6 else limite


def avos(ctx: Contexto, ano: int, ate: date) -> int:
    """Meses do ano com 15 dias ou mais de trabalho, sem contar falta sem justificativa."""
    fim = min(ate, date(ano, 12, 31))
    inicio = max(date(ano, 1, 1), ctx.admissao)
    with get_conn() as conn:
        faltas = [
            linha["data"][:7]
            for linha in conn.execute(
                "SELECT data FROM registros_ponto WHERE funcionario_id=? AND status_dia='Falta' "
                "AND data BETWEEN ? AND ?", (ctx.func["id"], inicio.isoformat(), fim.isoformat()),
            )
        ]
    total = 0
    for mes in meses_entre(comp(inicio), comp(fim)):
        primeiro, ultimo = limites(mes)
        dias = (min(ultimo, fim) - max(primeiro, inicio)).days + 1 - faltas.count(mes)
        total += dias >= MINIMO_DIAS
    return total


def pagos_antes(ctx: Contexto, ano: int) -> dict[str, Decimal]:
    """Parcelas do mesmo ano ja gravadas antes desta."""
    anteriores = ORDEM_13[: ORDEM_13.index(ctx.tipo)]
    partes = [c["resultado"]["decimo"] for c in ctx.outros(*anteriores) if c["resultado"]["decimo"]["ano"] == ano]
    return {campo: sum((Decimal(p[campo]) for p in partes), ZERO) for campo in ("bruto", "inss", "irrf")}


def linhas_finais(
    ctx: Contexto, ano: int, valor: Decimal, referencia: str, pagamento: date
) -> tuple[list[dict[str, Any]], dict[str, Any], Decimal]:
    """13º inteiro menos o que ja foi pago; INSS e imposto separados do salario."""
    antes = pagos_antes(ctx, ano)
    contribuicao = max(ZERO, legal.inss(valor, ctx.tabela("inss", f"{ano}-12")) - antes["inss"])
    dependentes, _filhos = cadastro.contar_dependentes(ctx.dependentes, comp(pagamento))
    total, explicacao = legal.irrf(
        valor, contribuicao=contribuicao + antes["inss"], dependentes=dependentes, pensao=ZERO,
        tabela=ctx.tabela("irrf", comp(pagamento)),
    )
    imposto = max(ZERO, total - antes["irrf"])
    ctx.memoria.append(f"13º: INSS de {brl(contribuicao)} calculado só sobre o 13º de {brl(valor)}. {explicacao}")
    if any(i["verba"] == verbas.PENSAO for i in cadastro.lancamentos_do_mes(ctx.func["id"], comp(pagamento))):
        ctx.avisos.append("Há pensão alimentícia. Confira se a decisão judicial também alcança o 13º.")
    linhas = [
        verbas.linha("3010", valor, referencia),
        verbas.linha("5300", antes["bruto"]),
        verbas.linha("5020", contribuicao, f"base {brl(valor)}"),
        verbas.linha("5030", imposto),
    ]
    resumo = {"ano": ano, "bruto": str(max(ZERO, valor - antes["bruto"])), "inss": str(contribuicao),
              "irrf": str(imposto)}
    return linhas, resumo, max(ZERO, valor - antes["bruto"])


def calcular(tipo: str, funcionario_id: int, ano: int, pagamento: date | None = None) -> dict[str, Any]:
    ctx = abrir(tipo, str(ano), funcionario_id)
    limite = prazo(tipo, ano)
    pagamento = pagamento or limite
    if ctx.outros("rescisao"):
        raise Bloqueio("A pessoa tem rescisão gravada: o 13º vai na rescisão.")
    if ctx.admissao.year > ano or ctx.admissao > pagamento:
        raise Bloqueio(f"A pessoa ainda não trabalhava na empresa em {ano}.")
    if pagamento > limite:
        ctx.avisos.append(f"O prazo desta parcela é {br(limite)}.")
    if tipo == "decimo1":
        if pagamento.year != ano:
            raise Bloqueio(f"A primeira parcela é paga dentro de {ano}.")
        # Quem entrou no ano recebe pelos meses ja trabalhados; os demais, metade do salario.
        contar_ate = pagamento if ctx.admissao.year == ano else date(ano, 12, 31)
        fim_media = date(ano, pagamento.month, 1) - timedelta(days=1)
        dia_salario = max(fim_media, ctx.admissao)
    else:
        contar_ate = date(ano, 12, 31)
        dia_salario = contar_ate
        fim_media = date(ano, 11, 30) if tipo == "decimo2" else contar_ate
    meses = avos(ctx, ano, contar_ate)
    if not meses:
        raise Bloqueio(f"Ainda não há mês com 15 dias de trabalho em {ano}.")
    base, _fixas = remuneracao(ctx, dia_salario)
    base += media(ctx, meses_entre(f"{ano}-01", comp(fim_media)) if fim_media.year == ano else [], base)
    valor = centavos(base * meses / 12)
    referencia = f"{meses}/12"
    ctx.memoria.append(f"13º: {brl(base)} × {meses}/12 = {brl(valor)}.")
    if tipo == "decimo1":
        metade = centavos(valor / 2)
        linhas = [verbas.linha("3000", metade, referencia)]
        resumo: dict[str, Any] = {"ano": ano, "bruto": str(metade), "inss": "0.00", "irrf": "0.00"}
        fgts = metade
        ctx.memoria.append("Primeira parcela: metade, sem INSS e sem imposto de renda.")
    else:
        linhas, resumo, fgts = linhas_finais(ctx, ano, valor, referencia, pagamento)
        if tipo == "decimo3" and not fgts:
            raise Bloqueio("Não há diferença de 13º a pagar.")
        if not any(i["codigo"] == "5300" and i["valor"] for i in linhas):
            ctx.avisos.append("Não há primeira parcela gravada. Confira se ela foi paga fora do sistema.")
    return finalizar(
        ctx, linhas, mes=comp(pagamento), pagamento=pagamento, irrf={}, fgts_base=fgts, extra={"decimo": resumo},
    )
