"""Tudo que uma conta da folha precisa saber de uma pessoa, lido uma vez so."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from modelos.feriados_model import is_feriado
from nucleo.database import get_conn
from nucleo.jornada import aplica_horario_fixo
from nucleo.money import as_decimal
from servicos import ponto_service
from servicos.folha import cadastro, configuracao, legal, tabelas, verbas
from servicos.folha.comum import ZERO, Bloqueio, br, brl, centavos, comp, comp_br, limites
from servicos.folha_valores_service import valores_mensalista
from servicos.rh_comum_service import funcionario

ATIVOS = ("conferencia", "aprovado", "pago")
ORDEM_13 = ("decimo1", "decimo2", "decimo3", "rescisao")
LIMITE_ATESTADO = 15  # depois disso quem paga e o INSS (Lei 8.213/1991, art. 60)


@dataclass
class Contexto:
    tipo: str
    referencia: str
    func: dict[str, Any]
    ficha: dict[str, Any]
    opcoes: dict[str, str]
    admissao: date
    salarios: list[dict[str, Any]]
    dependentes: list[dict[str, Any]]
    calculos: list[dict[str, Any]]
    bloqueios: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    memoria: list[str] = field(default_factory=list)
    tabelas: dict[int, str] = field(default_factory=dict)

    def tabela(self, tipo: str, mes: str) -> dict[str, Any]:
        """Tabela legal do mes; guarda quais foram usadas para exigir a conferencia."""
        item = tabelas.vigente(tipo, mes)
        self.tabelas[item["id"]] = f"{tabelas.NOMES[tipo]} desde {comp_br(item['inicio'])}"
        dados: dict[str, Any] = item["dados"]
        return dados

    def outros(self, *tipos: str) -> list[dict[str, Any]]:
        """Calculos em vigor dos tipos pedidos, sem contar este mesmo."""
        return [
            c for c in self.calculos
            if c["tipo"] in tipos and (c["tipo"], c["referencia"]) != (self.tipo, self.referencia)
        ]


def calculos_ativos(funcionario_id: int) -> list[dict[str, Any]]:
    marcas = ",".join("?" for _ in ATIVOS)
    with get_conn() as conn:
        linhas = conn.execute(
            f"SELECT * FROM folha_calculos WHERE funcionario_id=? AND status IN ({marcas}) ORDER BY id",
            (funcionario_id, *ATIVOS),
        ).fetchall()
    return [
        {**dict(linha), "resultado": cadastro.decifrar(linha["resultado"]),
         "parametros": cadastro.decifrar(linha["parametros"])}
        for linha in linhas
    ]


def abrir(tipo: str, referencia: str, funcionario_id: int) -> Contexto:
    func = funcionario(funcionario_id)
    ficha = cadastro.ficha(funcionario_id)
    if not aplica_horario_fixo(func):
        raise Bloqueio("A folha vale só para funcionário CLT com salário mensal.")
    if not ficha:
        raise Bloqueio("Complete a ficha da folha e confirme o contrato CLT.")
    try:
        admissao = date.fromisoformat(str(func.get("data_admissao") or "")[:10])
    except ValueError:
        raise Bloqueio("Informe a data de admissão no cadastro.") from None
    return Contexto(
        tipo=tipo, referencia=referencia, func=func, ficha=ficha,
        opcoes=configuracao.carregar()["opcoes"], admissao=admissao,
        salarios=cadastro.salarios(funcionario_id), dependentes=cadastro.dependentes(funcionario_id),
        calculos=calculos_ativos(funcionario_id),
    )


def remuneracao(ctx: Contexto, dia: date) -> tuple[Decimal, list[dict[str, Any]]]:
    """Salario do dia mais adicionais fixos, e as linhas que formam esse total."""
    salario = cadastro.salario_em(ctx.salarios, dia)
    if salario is None:
        raise Bloqueio(f"Informe na ficha da folha o salário em vigor em {br(dia)}.")
    linhas = [verbas.linha("1000", salario)]
    if ctx.ficha["periculosidade"]:
        linhas.append(verbas.linha("1010", centavos(salario * 30 / 100), "30% do salário"))
    grau = ctx.ficha["insalubridade"]
    if grau != "0":
        minimo = Decimal(ctx.tabela("salario_minimo", comp(dia))["valor"])
        linhas.append(verbas.linha("1020", centavos(minimo * int(grau) / 100), f"{grau}% do salário mínimo"))
    return sum((item["valor"] for item in linhas), ZERO), linhas


def _falta_inteira(day: Mapping[str, Any]) -> bool:
    return day["status_dia"] == "Falta" and day["faltas_min"] > 0


def dias_do_ponto(ctx: Contexto, inicio: date, fim: date) -> list[dict[str, Any]]:
    """Dias do ponto entre duas datas do mesmo mes."""
    return [
        day
        for day in ponto_service.build_ponto_days(ctx.func["id"], inicio.month, inicio.year, force_all=True)
        if inicio.isoformat() <= day["data"] <= fim.isoformat()
    ]


def variaveis(ctx: Contexto, inicio: date, fim: date, base: Decimal) -> list[dict[str, Any]]:
    """Extras, adicional noturno, faltas e reflexo no descanso, a partir do ponto."""
    func = {**ctx.func, "salario_mensal": float(base)}
    days = dias_do_ponto(ctx, inicio, fim)
    mes, ano = inicio.month, inicio.year

    def valores(lista: list[dict[str, Any]]) -> dict[str, Any]:
        return valores_mensalista(func, lista, mes, ano)

    conta = valores(days)
    faltosos = [day for day in days if _falta_inteira(day)]
    if ctx.opcoes["sabado"] == "100" and not conta["horas_no_banco"]:
        days = [
            {**day, "extras_50_min": 0, "extras_100_min": day["extras_100_min"] + day["extras_50_min"]}
            if date.fromisoformat(day["data"]).weekday() == 5 else day
            for day in days
        ]
        conta = valores(days)
    faltas = as_decimal(conta["desconto_faltas"])
    if ctx.opcoes["falta_dia"] == "dia30" and not conta["horas_no_banco"]:
        parciais = valores([{**day, "faltas_min": 0} if _falta_inteira(day) else day for day in days])
        faltas = as_decimal(parciais["desconto_faltas"]) + centavos(base / 30 * len(faltosos))

    def horas(campo: str) -> str:
        minutos = sum(day[campo] for day in days)
        return f"{minutos // 60}h{minutos % 60:02d}"

    linhas = [
        verbas.linha("1100", as_decimal(conta["pagamento_ext_50"]), horas("extras_50_min")),
        verbas.linha("1110", as_decimal(conta["pagamento_ext_100"]), horas("extras_100_min")),
        verbas.linha("1120", as_decimal(conta["pagamento_banco_vencido"])),
        verbas.linha("1140", as_decimal(conta["adicional_noturno"]), horas("noturno_min")),
    ]
    repousos = sum(day["dia_sem"] == "Dom" or is_feriado(day["data"]) for day in days)
    uteis = len(days) - repousos
    total = sum((item["valor"] for item in linhas), ZERO)
    if ctx.opcoes["dsr_das_extras"] == "sim" and uteis:
        linhas.append(verbas.linha(
            "1150", centavos(total / uteis * repousos), f"{repousos} descansos, {uteis} dias úteis"
        ))
    linhas.append(verbas.linha("5100", faltas, horas("faltas_min") if faltas else ""))
    if ctx.opcoes["dsr_na_falta"] == "sim" and not conta["horas_no_banco"]:
        # Um descanso por semana com falta, mais os feriados dessa semana.
        semanas = {date.fromisoformat(day["data"]).isocalendar()[:2] for day in faltosos}
        perdidos = len(semanas) + sum(
            is_feriado(day["data"]) and day["dia_sem"] != "Dom"
            and date.fromisoformat(day["data"]).isocalendar()[:2] in semanas
            for day in days
        )
        linhas.append(verbas.linha("5110", centavos(base / 30 * perdidos), f"{perdidos} dia(s)"))
    return linhas


def media(ctx: Contexto, meses: list[str], base: Decimal) -> Decimal:
    """Media mensal do que varia (extras, noturno e reflexo) nos meses informados."""
    total = ZERO
    contados = 0
    for mes in meses:
        inicio, fim = limites(mes)
        inicio = max(inicio, ctx.admissao)
        if inicio > fim:
            continue
        contados += 1
        do_mes = base if ctx.opcoes["media"] == "hora_atual" else remuneracao(ctx, fim)[0]
        total += sum((i["valor"] for i in variaveis(ctx, inicio, fim, do_mes) if i["provento"]), ZERO)
    if not contados or not total:
        return ZERO
    resultado = centavos(total / contados)
    ctx.memoria.append(f"Média de extras e adicional noturno em {contados} mês(es): {brl(resultado)} por mês.")
    return resultado


def conferir_atestados(ctx: Contexto, fim: date) -> None:
    desde = (fim - timedelta(days=60)).isoformat()
    with get_conn() as conn:
        dias = conn.execute(
            "SELECT COUNT(*) FROM registros_ponto WHERE funcionario_id=? AND status_dia='Atestado' "
            "AND data BETWEEN ? AND ?", (ctx.func["id"], desde, fim.isoformat()),
        ).fetchone()[0]
    if dias > LIMITE_ATESTADO:
        ctx.bloqueios.append(
            f"São {dias} dias de atestado em 60 dias. Pode haver afastamento pago pelo INSS: calcule com o contador."
        )


def imposto_do_mes(
    ctx: Contexto, grupo: str, rendimento: Decimal, contribuicao: Decimal, pensao: Decimal, pagamento: date
) -> tuple[Decimal, dict[str, Decimal]]:
    """Soma o que ja foi pago no mesmo mes e grupo; o imposto segue a data do pagamento."""
    antes = [
        c["resultado"]["irrf"][grupo]
        for c in ctx.calculos
        # A versao anterior deste mesmo calculo sera substituida: nao e outro pagamento.
        if (c["tipo"], c["referencia"]) != (ctx.tipo, ctx.referencia)
        and grupo in c["resultado"]["irrf"]
        and c["data_pagamento"][:7] == comp(pagamento)
        and (c["data_pagamento"], c["tipo"], c["referencia"]) < (pagamento.isoformat(), ctx.tipo, ctx.referencia)
    ]

    def somado(campo: str) -> Decimal:
        return sum((Decimal(item[campo]) for item in antes), ZERO)

    dependentes, _filhos = cadastro.contar_dependentes(ctx.dependentes, comp(pagamento))
    total, explicacao = legal.irrf(
        rendimento + somado("rendimento"), contribuicao=contribuicao + somado("inss"),
        dependentes=dependentes, pensao=pensao + somado("pensao"), tabela=ctx.tabela("irrf", comp(pagamento)),
    )
    imposto = max(ZERO, total - somado("imposto"))
    ctx.memoria.append(explicacao)
    if antes:
        ctx.memoria.append(
            f"Já havia {len(antes)} pagamento(s) no mesmo mês: retido antes {brl(somado('imposto'))}, "
            f"retido agora {brl(imposto)}."
        )
    return imposto, {"rendimento": rendimento, "inss": contribuicao, "pensao": pensao, "imposto": imposto}


def finalizar(
    ctx: Contexto, linhas: list[dict[str, Any]], *, mes: str, pagamento: date, fgts_base: Decimal,
    irrf: dict[str, Any], extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Junta tudo num retrato que nao depende mais do cadastro."""
    usadas = [item for item in linhas if item["valor"]]
    proventos = sum((i["valor"] for i in usadas if i["provento"]), ZERO)
    descontos = sum((i["valor"] for i in usadas if not i["provento"]), ZERO)
    if descontos > proventos:
        ctx.bloqueios.append(f"Os descontos passam dos valores a receber em R$ {brl(descontos - proventos)}.")
    aliquota = 2 if ctx.ficha["categoria"] == "103" else 8
    return {
        "nome": ctx.func["nome"], "cargo": ctx.func.get("cargo") or "", "matricula": ctx.ficha["matricula"],
        "cbo": ctx.ficha["cbo"], "admissao": ctx.admissao.isoformat(), "competencia": mes,
        "data_pagamento": pagamento.isoformat(),
        "linhas": [{**item, "valor": str(item["valor"])} for item in usadas],
        "proventos": str(proventos), "descontos": str(descontos), "liquido": str(proventos - descontos),
        "fgts_base": str(fgts_base), "fgts": str(centavos(fgts_base * aliquota / 100)),
        "irrf": {g: {campo: str(valor) for campo, valor in dados.items()} for g, dados in irrf.items()},
        "memoria": ctx.memoria, "avisos": ctx.avisos, "bloqueios": ctx.bloqueios,
        "tabelas": {str(numero): nome for numero, nome in ctx.tabelas.items()},
        "opcoes": ctx.opcoes, "versao_calculo": configuracao.VERSAO_CALCULO, **(extra or {}),
    }
