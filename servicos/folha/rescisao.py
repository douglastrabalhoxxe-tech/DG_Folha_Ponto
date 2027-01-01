"""Rescisao: saldo, aviso, 13º, ferias e estimativa da multa do FGTS, conforme o motivo."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from nucleo.database import get_conn
from servicos import banco_horas_service, ferias_service
from servicos.folha import verbas
from servicos.folha.comum import ZERO, Bloqueio, br, brl, centavos, comp, dinheiro, limites, meses_entre, somar_meses
from servicos.folha.contexto import Contexto, abrir, finalizar, media, remuneracao
from servicos.folha.decimo import avos, linhas_finais
from servicos.folha.mensal import linhas_do_mes
from servicos.folha_valores_service import valor_hora_no_dia
from servicos.rh_comum_service import Payload, data

MOTIVOS = {
    "sem_justa_causa": "Dispensa sem justa causa",
    "pedido": "Pedido de demissão",
    "acordo": "Acordo entre as partes (CLT, art. 484-A)",
    "justa_causa": "Dispensa por justa causa",
    "termino": "Fim do contrato por prazo determinado",
}
AVISOS = {
    "indenizado": "Indenizado pela empresa",
    "trabalhado": "Trabalhado",
    "descontado": "Não cumprido pelo empregado",
    "dispensado": "Empresa dispensou o cumprimento",
    "nenhum": "Não se aplica",
}
PERMITIDOS = {
    "sem_justa_causa": ("indenizado", "trabalhado"),
    "acordo": ("indenizado", "trabalhado"),
    "pedido": ("trabalhado", "descontado", "dispensado"),
    "justa_causa": ("nenhum",),
    "termino": ("nenhum",),
}
MULTA = {"sem_justa_causa": 40, "acordo": 20}
PRAZO_DIAS = 10


def ler_parametros(payload: Payload) -> dict[str, str]:
    motivo, aviso = str(payload.get("motivo_saida") or ""), str(payload.get("aviso") or "")
    if motivo not in MOTIVOS:
        raise ValueError("Escolha o motivo da saída.")
    if aviso not in PERMITIDOS[motivo]:
        opcoes = " ou ".join(AVISOS[a].lower() for a in PERMITIDOS[motivo])
        raise ValueError(f"Aviso prévio para este motivo: {opcoes}.")
    saldo = payload.get("saldo_fgts")
    return {
        "saida": data(payload, "saida").isoformat(), "motivo_saida": motivo, "aviso": aviso,
        "saldo_fgts": str(dinheiro(saldo, "Saldo do FGTS", zero=True)) if saldo not in (None, "") else "",
    }


def dias_de_aviso(admissao: date, saida: date) -> int:
    """30 dias mais 3 por ano completo, ate 90 (Lei 12.506/2011)."""
    anos = 0
    while anos < 20 and somar_meses(admissao, 12 * (anos + 1)) <= saida + timedelta(days=1):
        anos += 1
    return 30 + 3 * anos


def avos_de_ferias(inicio: date, fim: date) -> int:
    """Meses do periodo aquisitivo; sobra de 15 dias ou mais conta como mes (CLT, art. 146)."""
    completos = 0
    while somar_meses(inicio, completos + 1) <= fim + timedelta(days=1):
        completos += 1
    sobra = (fim - somar_meses(inicio, completos)).days + 1
    return min(12, completos + (sobra >= 15))


def _ferias(ctx: Contexto, base: Decimal, saida: date, projetada: date, motivo: str) -> list[dict[str, Any]]:
    vencidas = dobra = proporcionais = ZERO
    if motivo == "justa_causa":
        projetada = saida
    for periodo in ferias_service.periodos(ctx.func, hoje=projetada):
        inicio, fim = date.fromisoformat(periodo["inicio"]), date.fromisoformat(periodo["fim"])
        if fim <= projetada:
            valor = centavos(base * max(0, periodo["saldo"]) / 30)
            vencidas += valor
            if date.fromisoformat(periodo["limite"]) < saida:
                dobra += valor
            if valor:
                ctx.memoria.append(
                    f"Férias vencidas de {br(inicio)} a {br(fim)}: {periodo['saldo']} dias = {brl(valor)}."
                )
        elif motivo != "justa_causa":
            meses = avos_de_ferias(inicio, projetada)
            proporcionais = centavos(base * periodo["direito"] / 30 * meses / 12)
            ctx.memoria.append(
                f"Férias proporcionais: {meses}/12 de {periodo['direito']} dias = {brl(proporcionais)}."
            )
    return [
        verbas.linha("4010", vencidas), verbas.linha("4020", dobra), verbas.linha("4030", proporcionais),
        verbas.linha("4040", centavos((vencidas + dobra + proporcionais) / 3)),
    ]


def _conferir_ferias_marcadas(ctx: Contexto, saida: date) -> None:
    with get_conn() as conn:
        aberta = conn.execute(
            "SELECT 1 FROM ferias WHERE funcionario_id=? AND (status='pendente' OR (status='aprovado' AND fim>?))",
            (ctx.func["id"], saida.isoformat()),
        ).fetchone()
    if aberta:
        ctx.bloqueios.append("Há férias pedidas ou marcadas para depois da saída. Decida ou cancele antes.")


def _saldo_do_banco(ctx: Contexto, saida: date, base: Decimal) -> Decimal:
    """Horas guardadas e nao usadas sao pagas como extra na saida (CLT, art. 59, par. 3)."""
    dados = banco_horas_service.calcular_banco_horas(
        ctx.func["id"], saida.month, saida.year, force_all=True, mesmo_inativo=True
    )
    fim_do_mes = limites(comp(saida))[1].isoformat()
    # O que vence no proprio mes ja foi pago nas linhas do ponto.
    abertos = [c for c in dados["creditos_abertos"] if c["pagavel"] and c["expira_em"] > fim_do_mes]
    if dados["saldo_devedor_min"]:
        ctx.avisos.append("O banco de horas está devedor. O desconto não foi feito: decida com o contador.")
    minutos = sum(c["minutos"] for c in abertos)
    em_dobro = sum(c["minutos_100"] for c in abertos)
    hora = valor_hora_no_dia({**ctx.func, "salario_mensal": float(base)}, saida)
    pesados = Decimal(minutos - em_dobro) * 3 / 2 + em_dobro * 2
    return centavos(pesados / 60 * Decimal(str(hora)))


def calcular(funcionario_id: int, parametros: dict[str, str], pagamento: date | None = None) -> dict[str, Any]:
    ctx = abrir("rescisao", "saida", funcionario_id)
    saida, motivo, aviso = date.fromisoformat(parametros["saida"]), parametros["motivo_saida"], parametros["aviso"]
    if saida < ctx.admissao:
        raise Bloqueio("A saída é antes da admissão.")
    if any(c["referencia"] >= comp(saida) for c in ctx.outros("mensal")):
        raise Bloqueio("Já existe folha mensal gravada no mês da saída ou depois. Cancele essa folha antes.")
    limite = saida + timedelta(days=PRAZO_DIAS)
    pagamento = pagamento or limite
    if pagamento > limite:
        ctx.avisos.append(f"O prazo para pagar é {br(limite)}. Depois disso há multa de um salário (CLT, art. 477).")
    _conferir_ferias_marcadas(ctx, saida)

    fixo, _fixas = remuneracao(ctx, saida)
    banco = [verbas.linha("1130", _saldo_do_banco(ctx, saida, fixo))]
    linhas, dados = linhas_do_mes(ctx, max(limites(comp(saida))[0], ctx.admissao), saida, pagamento, banco)
    anteriores = meses_entre(comp(somar_meses(limites(comp(saida))[0], -12)), comp(saida))[:-1]
    base = fixo + media(ctx, anteriores, fixo)

    dias_aviso = dias_de_aviso(ctx.admissao, saida)
    projetada = saida
    if aviso == "indenizado":
        projetada = saida + timedelta(days=dias_aviso)
        valor = centavos(base * dias_aviso / 30)
        if motivo == "acordo":
            valor = centavos(valor / 2)
        linhas.append(verbas.linha("4000", valor, f"{dias_aviso} dias" + (", metade" if motivo == "acordo" else "")))
        ctx.memoria.append(f"Aviso prévio de {dias_aviso} dias sobre {brl(base)}. Conta o tempo até {br(projetada)}.")
    elif aviso == "descontado":
        linhas.append(verbas.linha("5310", fixo, "30 dias"))
    elif aviso == "trabalhado" and dias_aviso > 30 and motivo != "pedido":
        ctx.avisos.append(f"O aviso legal é de {dias_aviso} dias. Confira se os dias além de 30 foram cumpridos ou pagos.")

    meses = 0 if motivo == "justa_causa" else avos(ctx, saida.year, projetada)
    if projetada.year > saida.year:
        meses += avos(ctx, projetada.year, projetada)
    decimo = centavos(base * meses / 12)
    ctx.memoria.append(f"13º proporcional: {brl(base)} × {meses}/12 = {brl(decimo)}.")
    do_decimo, resumo, fgts_decimo = linhas_finais(ctx, saida.year, decimo, f"{meses}/12", pagamento)
    linhas += do_decimo + _ferias(ctx, base, saida, projetada, motivo)

    compensado = sum((i["valor"] for i in linhas if i["codigo"] in verbas.ADIANTAMENTOS), ZERO)
    if compensado > fixo:
        ctx.bloqueios.append("Os descontos por adiantamento passam de um salário (CLT, art. 477, § 5º).")

    fgts_base = verbas.base([i for i in linhas if i["codigo"] != "3010"], "fgts") + fgts_decimo
    fgts_base += dados["fgts_ferias"]
    extra: dict[str, Any] = {
        "decimo": resumo, "motivo_saida": MOTIVOS[motivo], "aviso": AVISOS[aviso], "saida": br(saida),
        "multa_fgts": "", "multa_percentual": MULTA.get(motivo, 0),
    }
    if motivo in MULTA:
        if parametros["saldo_fgts"]:
            # A multa nao conta o deposito sobre o aviso indenizado (TST, OJ 42 da SDI-1).
            sem_aviso = fgts_base - sum((i["valor"] for i in linhas if i["codigo"] == "4000"), ZERO)
            aliquota = 2 if ctx.ficha["categoria"] == "103" else 8
            total = Decimal(parametros["saldo_fgts"]) + centavos(sem_aviso * aliquota / 100)
            extra["multa_fgts"] = str(centavos(total * MULTA[motivo] / 100))
        else:
            ctx.bloqueios.append("Informe o saldo do FGTS para fins de rescisão, tirado do FGTS Digital.")
    return finalizar(
        ctx, linhas, mes=comp(saida), pagamento=pagamento, fgts_base=fgts_base,
        irrf={"mensal": dados["irrf"]}, extra=extra,
    )
