"""Recibo de ferias ja aprovadas: dias, 1/3, abono, INSS por mes e imposto separado."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from servicos.folha import legal, verbas
from servicos.folha.comum import ZERO, Bloqueio, br, brl, centavos, comp, limites, meses_entre, somar_meses
from servicos.folha.contexto import abrir, finalizar, imposto_do_mes, media, remuneracao
from servicos.rh_comum_service import carregar


def _por_mes(inicio: date, fim: date, tributavel: Decimal) -> dict[str, Decimal]:
    """Divide o valor pelos dias de cada mes; os centavos que sobram ficam no ultimo."""
    dias = (fim - inicio).days + 1
    meses = meses_entre(comp(inicio), comp(fim))
    saida: dict[str, Decimal] = {}
    for mes in meses:
        primeiro, ultimo = limites(mes)
        no_mes = (min(fim, ultimo) - max(inicio, primeiro)).days + 1
        saida[mes] = centavos(tributavel * no_mes / dias)
    saida[meses[-1]] += tributavel - sum(saida.values(), ZERO)
    return saida


def calcular(ferias_id: int, pagamento: date | None = None) -> dict[str, Any]:
    registro = carregar("ferias", ferias_id)
    ctx = abrir("ferias", str(ferias_id), registro["funcionario_id"])
    if registro["status"] != "aprovado":
        raise Bloqueio("As férias precisam estar aprovadas.")
    inicio, fim = date.fromisoformat(registro["inicio"]), date.fromisoformat(registro["fim"])
    periodo = date.fromisoformat(registro["periodo"])
    # Ferias fora do prazo sao pagas em dobro (CLT, art. 137) e a parte dobrada tem regra propria.
    if fim >= somar_meses(periodo, 24):
        raise Bloqueio("As férias passam do prazo de concessão. O pagamento em dobro precisa ser feito com o contador.")
    limite = inicio - timedelta(days=2)
    pagamento = pagamento or limite
    if pagamento > limite:
        ctx.avisos.append(f"O prazo para pagar é {br(limite)}, 2 dias antes do início.")
    base, _fixas = remuneracao(ctx, inicio)
    base += media(ctx, meses_entre(comp(periodo), comp(somar_meses(periodo, 11))), base)
    dias, abono = registro["dias"], registro["abono"]
    valor = centavos(base * dias / 30)
    terco = centavos(valor / 3)
    valor_abono = centavos(base * abono / 30)
    ctx.memoria.append(
        f"Férias: {brl(base)} ÷ 30 × {dias} dias = {brl(valor)}, mais 1/3 = {brl(terco)}."
        + (f" Abono: {abono} dias vendidos = {brl(valor_abono)} e 1/3, sem descontos." if abono else "")
    )
    por_mes: dict[str, dict[str, str]] = {}
    contribuicao = ZERO
    for mes, parte in _por_mes(inicio, fim, valor + terco).items():
        do_mes = legal.inss(parte, ctx.tabela("inss", mes))
        contribuicao += do_mes
        por_mes[mes] = {"base": str(parte), "inss": str(do_mes), "fgts": str(parte)}
        ctx.memoria.append(f"INSS de {mes[5:]}/{mes[:4]}: base {brl(parte)}, desconto {brl(do_mes)}.")
    imposto, retido = imposto_do_mes(ctx, "ferias", valor + terco, contribuicao, ZERO, pagamento)
    ctx.memoria.append("O FGTS destas férias entra na folha de cada mês.")
    linhas = [
        verbas.linha("2000", valor, f"{dias} dias"), verbas.linha("2010", terco),
        verbas.linha("2020", valor_abono, f"{abono} dias"), verbas.linha("2030", centavos(valor_abono / 3)),
        verbas.linha("5000", contribuicao), verbas.linha("5010", imposto),
    ]
    return finalizar(
        ctx, linhas, mes=comp(inicio), pagamento=pagamento, irrf={"ferias": retido}, fgts_base=ZERO,
        extra={"por_mes": por_mes, "periodo": f"{br(inicio)} a {br(fim)}"},
    )
