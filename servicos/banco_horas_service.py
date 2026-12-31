"""
Banco de horas — regras parametrizadas com base na CLT.

Referencia legal (orientativa; validar com juridico da empresa):

- CLT art. 59, §2º: compensacao de jornada mediante acordo/convencao.
- CLT art. 59, §5º (Reforma 13.467/2017): acordo **individual escrito** —
  compensacao no prazo maximo de **6 meses**.
- CLT art. 59, §6º: acordo ou convencao **coletiva** — prazo maximo de **1 ano**.
- Horas nao compensadas no prazo devem ser **pagas** como extras (nao ficam
  indefinidamente no banco).

Motor:
- Movimento mensal automatico a partir do ponto (`resumo_jornada_funcionario`).
- Ajustes manuais do RH (`banco_horas_ajustes`).
- Creditos com validade FIFO; debitos consomem creditos mais antigos primeiro.
- Desde 12/2026 a extra guardada nao e paga no mes (servicos/folha_valores_service):
  o credito que vence sem uso vira linha `expiracao` e e pago como extra na folha
  do mes em que venceu. A falta sai so do banco. Credito de mes anterior a isso,
  ou de horista, ja foi pago na epoca e so pode virar folga.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from typing import Any, NamedTuple, cast

from modelos.auditoria_model import log_acao
from modelos.funcionarios_model import get_funcionario
from nucleo import jornada_legal
from nucleo.access_scope import can_access_employee
from nucleo.database import get_conn, get_current_user
from nucleo.jornada import INICIO_BANCO_SEM_PAGAR
from nucleo.utils import row_to_dict
from servicos import ponto_service
from servicos.fechamento_guiado_service import assert_periodo_editavel
from servicos.jornada_service import resumo_jornada_funcionario

PAGO_NO_MES = "pago_no_mes"  # extra paga e tambem guardada (regra antiga) ou horista
GUARDADO = "guardado"  # so no banco
SEM_BANCO = "sem_banco"  # extra paga e falta descontada no salario


class Destino(NamedTuple):
    onde: str
    validade_meses: int
    domingo_no_banco: bool  # falso: domingo e feriado sao pagos em dobro no mes


def _fmt_minutos(total_min: int) -> str:
    sinal = "-" if total_min < 0 else ""
    total_min = abs(int(round(total_min or 0)))
    return f"{sinal}{total_min // 60:02d}:{total_min % 60:02d}"


def _month_end(mes: int, ano: int) -> date:
    return date(ano, mes, calendar.monthrange(ano, mes)[1])


def _month_start(mes: int, ano: int) -> date:
    return date(ano, mes, 1)


def _add_months(d: date, months: int) -> date:
    """Soma meses civis; se o dia nao existir, usa o ultimo dia do mes alvo."""
    m0 = d.month - 1 + int(months)
    y = d.year + m0 // 12
    m = m0 % 12 + 1
    last = calendar.monthrange(y, m)[1]
    return date(y, m, min(d.day, last))


def _parse_admissao(raw: str) -> date | None:
    text = str(raw or "").strip()[:10]
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _iter_months(start: date, end: date):
    cur = date(start.year, start.month, 1)
    last = date(end.year, end.month, 1)
    while cur <= last:
        yield cur.month, cur.year
        cur = _add_months(cur, 1)


def regras_banco_horas_vigentes(data_referencia=None) -> dict[str, Any]:
    """Regras legais da jornada aplicaveis ao saldo na data informada."""
    return {
        "limite_semanal_horas": jornada_legal.limite_semanal_horas(data_referencia),
        "divisor_salario_hora": jornada_legal.divisor_salario_hora(data_referencia),
        "exige_dois_reposos": jornada_legal.exige_dois_reposos(data_referencia),
        "periodo_saldo_banco_horas": jornada_legal.periodo_saldo_banco_horas(
            data_referencia
        ),
        "inicio_vigencia_42h": jornada_legal.VIGENCIA_42H.isoformat(),
        "inicio_vigencia_40h": jornada_legal.VIGENCIA_40H.isoformat(),
    }


def get_politica_banco_horas(data_referencia=None) -> dict[str, Any]:
    """Politica da empresa (prazo de compensacao alinhado ao art. 59 CLT).

    A vigencia da EC 141/2026 e informada como metadado: o saldo apurado ate
    15/12/2026 permanece segundo o acordo e as horas posteriores observam os
    novos limites, sem recalculo de lancamentos antigos.
    """
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM banco_horas_config WHERE id=1").fetchone()
    if not row:
        tipo = "individual"
        validade = 6
        obs = ""
        atualizado_em = ""
        atualizado_por = ""
        domingo = False
    else:
        tipo = str(row["tipo_acordo"] or "individual").strip().lower()
        if tipo not in ("individual", "coletivo"):
            tipo = "individual"
        validade = int(row["validade_meses"] or (6 if tipo == "individual" else 12))
        obs = str(row["observacao"] or "")
        domingo = bool(row["domingo_no_banco"])
        atualizado_em = str(row["atualizado_em"] or "")
        atualizado_por = str(row["atualizado_por"] or "")

    # Defaults legais se validade absurda
    if validade < 1:
        validade = 6 if tipo == "individual" else 12
    if validade > 12 and tipo == "individual":
        # Acordo individual: teto legal tipico de 6 meses; permite override ate 12
        # so se RH registrar explicitamente (CCT costuma ser coletivo).
        pass
    if validade > 24:
        validade = 24

    if tipo == "coletivo":
        base_legal = "CLT art. 59, §6º — acordo ou convenção coletiva: compensação em até 12 meses."
        prazo_legal_max = 12
    else:
        base_legal = (
            "CLT art. 59, §5º — acordo individual escrito: compensação em até 6 meses."
        )
        prazo_legal_max = 6

    alerta_legal = ""
    if tipo == "individual" and validade > 6:
        alerta_legal = (
            "Validade configurada acima de 6 meses com acordo individual — "
            "revise com o jurídico (teto usual do §5º é 6 meses)."
        )
    if tipo == "coletivo" and validade > 12:
        alerta_legal = "Validade acima de 12 meses — confira o instrumento coletivo e o §6º da CLT."

    return {
        "tipo_acordo": tipo,
        "validade_meses": validade,
        "domingo_no_banco": domingo,
        "prazo_legal_max_meses": prazo_legal_max,
        "base_legal": base_legal,
        "observacao": obs,
        "alerta_legal": alerta_legal,
        "atualizado_em": atualizado_em,
        "atualizado_por": atualizado_por,
        "nota_geral": (
            "Horas não compensadas dentro do prazo devem ser pagas como extraordinárias. "
            "O banco não substitui limites diários/semanais de jornada nem o instrumento "
            "coletivo ou individual firmado com o trabalhador."
        ),
        **regras_banco_horas_vigentes(data_referencia),
        "nota_vigencia": (
            "Saldo até 15/12/2026 segundo o acordo; horas a partir de 16/12/2026 "
            "seguem os limites da EC 141/2026 (42h/210 até 15/12/2027, depois 40h/200), "
            "sem recalcular o já apurado."
        ),
    }


def save_politica_banco_horas(
    *,
    tipo_acordo: str = "individual",
    validade_meses: int | None = None,
    observacao: str = "",
    atualizado_por: str = "",
    domingo_no_banco: bool | None = None,
) -> dict[str, Any]:
    tipo = str(tipo_acordo or "individual").strip().lower()
    if tipo not in ("individual", "coletivo"):
        raise ValueError("tipo_acordo deve ser 'individual' ou 'coletivo'.")
    validade = (6 if tipo == "individual" else 12) if validade_meses is None else int(validade_meses)
    if not 1 <= validade <= 24:
        raise ValueError("validade_meses deve estar entre 1 e 24.")
    if domingo_no_banco is None:  # quem nao informa mantem o que esta gravado
        domingo_no_banco = bool(get_politica_banco_horas()["domingo_no_banco"])
    if domingo_no_banco and tipo != "coletivo":
        raise ValueError("Domingo e feriado só entram no banco com acordo coletivo que permita.")
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO banco_horas_config (
                id, tipo_acordo, validade_meses, observacao, atualizado_em, atualizado_por,
                domingo_no_banco
            ) VALUES (1, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                tipo_acordo=excluded.tipo_acordo,
                validade_meses=excluded.validade_meses,
                observacao=excluded.observacao,
                atualizado_em=excluded.atualizado_em,
                atualizado_por=excluded.atualizado_por,
                domingo_no_banco=excluded.domingo_no_banco
            """,
            (
                tipo,
                validade,
                str(observacao or "")[:2000],
                now,
                str(atualizado_por or "")[:120],
                int(domingo_no_banco),
            ),
        )
        log_acao(
            atualizado_por or get_current_user() or "system",
            "BANCO_HORAS_POLITICA_ATUALIZADA",
            "banco_horas_config",
            registro_id=1,
            detalhes={
                "tipo_acordo": tipo,
                "validade_meses": validade,
                "domingo_no_banco": domingo_no_banco,
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
    return get_politica_banco_horas()


def listar_ajustes(
    funcionario_id: int, mes: int | None = None, ano: int | None = None
):
    q = "SELECT * FROM banco_horas_ajustes WHERE funcionario_id=?"
    params: list[Any] = [int(funcionario_id)]
    if mes is not None:
        q += " AND mes=?"
        params.append(int(mes))
    if ano is not None:
        q += " AND ano=?"
        params.append(int(ano))
    q += " ORDER BY ano, mes, id"
    with get_conn() as conn:
        rows = conn.execute(q, params).fetchall()
    return [dict(r) for r in rows]


def add_ajuste(
    funcionario_id: int,
    *,
    mes: int,
    ano: int,
    minutos: int,
    tipo: str = "ajuste_rh",
    descricao: str = "",
    criado_por: str = "",
) -> dict[str, Any]:
    if not 1 <= int(mes) <= 12:
        raise ValueError("Mês inválido.")
    if not 2000 <= int(ano) <= 2100:
        raise ValueError("Ano inválido.")
    assert_periodo_editavel(mes=mes, ano=ano)
    minutos = int(minutos)
    if minutos == 0:
        raise ValueError("Informe minutos diferentes de zero.")
    tipo = str(tipo or "ajuste_rh").strip().lower()[:40] or "ajuste_rh"
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not can_access_employee(conn, int(funcionario_id)):
            raise PermissionError("Funcionario fora do seu escopo de acesso.")
        cur = conn.execute(
            """
            INSERT INTO banco_horas_ajustes (
                funcionario_id, mes, ano, minutos, tipo, descricao, criado_em, criado_por
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(funcionario_id),
                int(mes),
                int(ano),
                minutos,
                tipo,
                str(descricao or "")[:500],
                now,
                str(criado_por or "")[:120],
            ),
        )
        rid = int(cur.lastrowid or 0)
        log_acao(
            criado_por or get_current_user() or "system",
            "BANCO_HORAS_AJUSTE_CRIADO",
            "banco_horas_ajustes",
            registro_id=rid,
            detalhes={
                "funcionario_id": int(funcionario_id),
                "mes": int(mes),
                "ano": int(ano),
                "minutos": minutos,
                "tipo": tipo,
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
    return {
        "id": rid,
        "funcionario_id": int(funcionario_id),
        "mes": int(mes),
        "ano": int(ano),
        "minutos": minutos,
        "tipo": tipo,
        "descricao": descricao,
        "criado_em": now,
        "criado_por": criado_por,
    }


def _ajustes_por_mes(funcionario_id: int) -> dict[tuple[int, int], int]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT mes, ano, COALESCE(SUM(minutos), 0) AS total
            FROM banco_horas_ajustes
            WHERE funcionario_id=?
            GROUP BY ano, mes
            """,
            (int(funcionario_id),),
        ).fetchall()
    return {(int(r["mes"]), int(r["ano"])): int(r["total"] or 0) for r in rows}


def destino_das_horas(func: Any, mes: int, ano: int) -> Destino:
    """Onde ficam as extras e faltas do mes, e as regras do banco para elas.

    Mes fechado usa o que foi gravado ao finalizar; mes aberto, o cadastro atual.
    """
    politica = get_politica_banco_horas()
    validade, domingo = int(politica["validade_meses"]), bool(politica["domingo_no_banco"])
    regra = ponto_service.regra_do_mes(mes, ano)
    if (
        date(ano, mes, 1) < INICIO_BANCO_SEM_PAGAR
        or regra < 3
        or (func.get("tipo_pagamento") or "hora") != "mensal"
    ):
        return Destino(PAGO_NO_MES, validade, True)
    if ponto_service.periodo_esta_fechado(mes, ano):
        with get_conn() as conn:
            row = conn.execute(
                "SELECT validade_meses, domingo_no_banco FROM banco_horas_fechamento "
                "WHERE funcionario_id=? AND mes=? AND ano=?",
                (int(func["id"]), mes, ano),
            ).fetchone()
        if row is None:
            return Destino(SEM_BANCO, validade, False)
        return Destino(GUARDADO, int(row["validade_meses"]), bool(row["domingo_no_banco"]))
    ativo = int(func.get("banco_horas_ativo") or 0) == 1
    return Destino(GUARDADO if ativo else SEM_BANCO, validade, domingo)


def creditos_vencidos_no_mes(func: Any, mes: int, ano: int) -> tuple[int, int]:
    """Minutos de 50% e de 100% que vencem no mes sem uso e entram na folha."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT MIN(validade_meses) AS menor FROM banco_horas_fechamento WHERE funcionario_id=?",
            (int(func["id"]),),
        ).fetchone()
    prazos = [int(row["menor"])] if row["menor"] else []
    if int(func.get("banco_horas_ativo") or 0) == 1:
        prazos.append(int(get_politica_banco_horas()["validade_meses"]))
    inicio = _month_end(INICIO_BANCO_SEM_PAGAR.month, INICIO_BANCO_SEM_PAGAR.year)
    if not prazos or _month_end(mes, ano) < _add_months(inicio, min(prazos)):
        return 0, 0  # nada guardado pela regra nova pode ter vencido ainda
    dados = calcular_banco_horas(
        int(func["id"]), mes, ano, force_all=True, mesmo_inativo=True
    )
    return dados["vencido_no_mes_50_min"], dados["vencido_no_mes_100_min"]


def calcular_banco_horas(
    funcionario_id: int,
    mes: int,
    ano: int,
    *,
    force_all: bool = False,
    mesmo_inativo: bool = False,
) -> dict[str, Any]:
    """
    Calcula saldo acumulado, extrato e creditos a vencer ate o fim do mes/ano.
    """
    # force_all: calculo interno/RH nao depende do papel da sessao Flask
    func = row_to_dict(get_funcionario(funcionario_id, force_all=True))
    if not func:
        return {"ativo": False, "erro": "funcionario_nao_encontrado"}

    ativo = int(func.get("banco_horas_ativo") or 0) == 1
    politica = get_politica_banco_horas()
    if not ativo and not mesmo_inativo:
        return {
            "ativo": False,
            "funcionario_id": int(funcionario_id),
            "mes": int(mes),
            "ano": int(ano),
            "politica": politica,
            "saldo_acumulado_min": 0,
            "saldo_acumulado_fmt": "desativado",
            "extrato": [],
        }

    validade = int(politica["validade_meses"])
    ref_end = _month_end(mes, ano)
    hoje = date.today()
    # Se o mes de referencia e o corrente, corta na data de hoje para estimativa
    as_of = min(ref_end, hoje) if (mes == hoje.month and ano == hoje.year) else ref_end

    adm = _parse_admissao(func.get("data_admissao") or "")
    # Janela: validade + margem para FIFO correto (ate 36 meses ou desde admissao)
    lookback_start = _add_months(_month_start(mes, ano), -(max(validade + 12, 24)))
    if adm and adm > lookback_start:
        lookback_start = date(adm.year, adm.month, 1)

    ajustes_map = _ajustes_por_mes(funcionario_id)
    tipo_pag = func.get("tipo_pagamento") or "hora"

    # creditos: {restante, expira_em, mes, ano}
    credits: list[dict[str, Any]] = []
    saldo_devedor = 0
    extrato: list[dict[str, Any]] = []
    total_creditos_gerados = 0
    total_debitos = 0
    total_expirado = 0
    total_ajustes = 0
    saldo_mes_ref = 0
    movimento_mes_ref = 0

    vencidos: list[tuple[date, int, int]] = []  # (vencimento, a 50%, a 100%)

    def _expire_before(day: date):
        nonlocal total_expirado
        for c in credits:
            if c["restante"] <= 0:
                continue
            if c["expira_em"] < day:
                q = int(c["restante"])
                c["restante"] = 0
                total_expirado += q
                if c["pagavel"]:
                    vencidos.append((c["expira_em"], q - min(c["a_100"], q), min(c["a_100"], q)))
                extrato.append(
                    {
                        "tipo": "expiracao",
                        "mes": c["mes"],
                        "ano": c["ano"],
                        "data_ref": c["expira_em"].isoformat(),
                        "minutos": -q,
                        "minutos_fmt": _fmt_minutos(-q),
                        "descricao": (
                            f"Crédito de {c['mes']:02d}/{c['ano']} expirou sem compensação "
                            f"(prazo {c['validade']} mes(es) — art. 59 CLT). "
                            + (
                                f"Pago como extra na folha de {c['expira_em']:%m/%Y}."
                                if c["pagavel"]
                                else "Já pago no mês em que foi feito."
                            )
                        ),
                        "saldo_apos_min": None,
                    }
                )

    for m, a in _iter_months(lookback_start, _month_start(mes, ano)):
        month_end = _month_end(m, a)
        # Expira creditos cujo prazo terminou antes do fim deste mes
        _expire_before(month_end)

        resumo = (
            resumo_jornada_funcionario(funcionario_id, m, a, force_all=force_all) or {}
        )
        # Usa saldo "bruto" do periodo mesmo com flag (recalcula logica)
        destino, validade_mes, domingo_no_banco = destino_das_horas(func, m, a)
        extras_100 = int(str(resumo.get("extras_100_min") or 0)) if domingo_no_banco else 0
        extras = int(str(resumo.get("extras_50_min") or 0)) + extras_100
        faltas = int(str(resumo.get("faltas_min") or 0))
        tipo_pag = resumo.get("tipo_pagamento") or func.get("tipo_pagamento") or "hora"
        if tipo_pag == "mensal":
            bruto = extras - faltas
        else:
            bruto = int(str(resumo.get("trabalhado_min") or 0)) - int(
                str(resumo.get("esperado_min") or 0)
            )

        if destino == SEM_BANCO:
            bruto = 0

        aj = int(ajustes_map.get((m, a), 0))
        total_ajustes += aj
        movimento = bruto + aj
        if m == int(mes) and a == int(ano):
            saldo_mes_ref = bruto
            movimento_mes_ref = movimento

        if movimento > 0:
            total_creditos_gerados += movimento
            restante_mov = movimento
            # Credito primeiro abate devedor
            if saldo_devedor > 0:
                abate = min(restante_mov, saldo_devedor)
                saldo_devedor -= abate
                restante_mov -= abate
                extrato.append(
                    {
                        "tipo": "abate_devedor",
                        "mes": m,
                        "ano": a,
                        "data_ref": month_end.isoformat(),
                        "minutos": abate,
                        "minutos_fmt": _fmt_minutos(abate),
                        "descricao": "Compensação de saldo devedor com crédito do período",
                        "saldo_apos_min": None,
                    }
                )
            if restante_mov > 0:
                expira_em = _add_months(month_end, validade_mes)
                credits.append(
                    {
                        "restante": restante_mov,
                        "original": restante_mov,
                        "expira_em": expira_em,
                        "validade": validade_mes,
                        "pagavel": destino != PAGO_NO_MES,
                        # O uso consome primeiro as horas de 50%.
                        "a_100": min(extras_100, restante_mov)
                        if destino == GUARDADO
                        else 0,
                        "mes": m,
                        "ano": a,
                    }
                )
                desc_aj = f" (inclui ajuste RH {_fmt_minutos(aj)})" if aj else ""
                extrato.append(
                    {
                        "tipo": "credito",
                        "mes": m,
                        "ano": a,
                        "data_ref": month_end.isoformat(),
                        "minutos": restante_mov,
                        "minutos_fmt": _fmt_minutos(restante_mov),
                        "descricao": (
                            f"Crédito do período {m:02d}/{a}{desc_aj}. "
                            f"Compensar até {expira_em.strftime('%d/%m/%Y')}."
                        ),
                        "expira_em": expira_em.isoformat(),
                        "saldo_apos_min": None,
                    }
                )
        elif movimento < 0:
            debito = -movimento
            total_debitos += debito
            restante = debito
            consumido = 0
            for c in credits:
                if restante <= 0:
                    break
                if c["restante"] <= 0:
                    continue
                take = min(restante, c["restante"])
                c["restante"] -= take
                restante -= take
                consumido += take
            if consumido:
                extrato.append(
                    {
                        "tipo": "debito_compensado",
                        "mes": m,
                        "ano": a,
                        "data_ref": month_end.isoformat(),
                        "minutos": -consumido,
                        "minutos_fmt": _fmt_minutos(-consumido),
                        "descricao": (
                            f"Débito do período {m:02d}/{a} compensado com créditos anteriores (FIFO)"
                            + (f"; ajuste RH {_fmt_minutos(aj)}" if aj else "")
                        ),
                        "saldo_apos_min": None,
                    }
                )
            if restante > 0:
                saldo_devedor += restante
                extrato.append(
                    {
                        "tipo": "debito",
                        "mes": m,
                        "ano": a,
                        "data_ref": month_end.isoformat(),
                        "minutos": -restante,
                        "minutos_fmt": _fmt_minutos(-restante),
                        "descricao": (
                            f"Saldo devedor do período {m:02d}/{a} "
                            "(faltas/jornada abaixo do esperado sem crédito suficiente)"
                        ),
                        "saldo_apos_min": None,
                    }
                )
        elif aj != 0:
            # movimento zero apos ponto mas havia ajuste? ja incluido em movimento
            pass

    # O que vence no proprio mes ja entra na folha dele, mesmo antes do ultimo dia.
    vencendo = vencidos + [
        (c["expira_em"], c["restante"] - min(c["a_100"], c["restante"]), min(c["a_100"], c["restante"]))
        for c in credits
        if c["pagavel"] and c["restante"] > 0
    ]
    no_mes = [v for v in vencendo if (v[0].month, v[0].year) == (int(mes), int(ano))]

    # Credito valido enquanto as_of <= expira_em. Expira se expira_em < as_of.
    _expire_before(as_of)

    creditos_validos: list[dict[str, Any]] = []
    saldo_credito = 0
    a_vencer_30 = 0
    limite_30 = as_of + timedelta(days=30)
    for c in credits:
        if c["restante"] <= 0:
            continue
        saldo_credito += c["restante"]
        item: dict[str, int | str] = {
            "mes": c["mes"],
            "ano": c["ano"],
            "minutos": c["restante"],
            "minutos_fmt": _fmt_minutos(c["restante"]),
            "expira_em": c["expira_em"].isoformat(),
            "expira_em_fmt": c["expira_em"].strftime("%d/%m/%Y"),
            "dias_restantes": (c["expira_em"] - as_of).days,
        }
        creditos_validos.append(item)
        if c["expira_em"] <= limite_30:
            a_vencer_30 += c["restante"]

    saldo_acumulado = saldo_credito - saldo_devedor
    if saldo_acumulado > 0:
        situacao = "positivo"
        tone = "success"
    elif saldo_acumulado < 0:
        situacao = "negativo"
        tone = "danger"
    else:
        situacao = "zerado"
        tone = "secondary"

    resumo_mes = (
        resumo_jornada_funcionario(funcionario_id, mes, ano, force_all=force_all) or {}
    )

    return {
        "ativo": ativo,
        "vencido_no_mes_50_min": sum(v[1] for v in no_mes),
        "vencido_no_mes_100_min": sum(v[2] for v in no_mes),
        "funcionario_id": int(funcionario_id),
        "mes": int(mes),
        "ano": int(ano),
        "as_of": as_of.isoformat(),
        "politica": politica,
        "saldo_mes_min": int(saldo_mes_ref),
        "saldo_mes_fmt": _fmt_minutos(int(saldo_mes_ref)),
        "movimento_mes_min": int(movimento_mes_ref),
        "movimento_mes_fmt": _fmt_minutos(int(movimento_mes_ref)),
        "saldo_acumulado_min": int(saldo_acumulado),
        "saldo_acumulado_fmt": _fmt_minutos(int(saldo_acumulado)),
        "saldo_creditos_min": int(saldo_credito),
        "saldo_creditos_fmt": _fmt_minutos(int(saldo_credito)),
        "saldo_devedor_min": int(saldo_devedor),
        "saldo_devedor_fmt": _fmt_minutos(int(saldo_devedor)),
        "a_vencer_30_dias_min": int(a_vencer_30),
        "a_vencer_30_dias_fmt": _fmt_minutos(int(a_vencer_30)),
        "total_expirado_min": int(total_expirado),
        "total_expirado_fmt": _fmt_minutos(int(total_expirado)),
        "total_creditos_gerados_min": int(total_creditos_gerados),
        "total_debitos_min": int(total_debitos),
        "total_ajustes_min": int(total_ajustes),
        "situacao": situacao,
        "tone": tone,
        "creditos_abertos": creditos_validos,
        "extrato": list(reversed(extrato[-24:])),  # mais recentes primeiro, ate 24
        "extrato_completo_qtd": len(extrato),
        "periodo_mes": {
            "esperado_fmt": resumo_mes.get("esperado_fmt") or "00:00",
            "trabalhado_fmt": resumo_mes.get("trabalhado_fmt") or "00:00",
            "extras_50_min": int(str(resumo_mes.get("extras_50_min") or 0)),
            "extras_100_min": int(str(resumo_mes.get("extras_100_min") or 0)),
            "faltas_min": int(str(resumo_mes.get("faltas_min") or 0)),
            "tipo_pagamento": resumo_mes.get("tipo_pagamento") or tipo_pag,
        },
        "nota": (
            f"Saldo acumulado com validade de {validade} mes(es) "
            f"({politica['tipo_acordo']}). {politica['base_legal']} "
            "Créditos não compensados no prazo devem ser pagos como hora extra."
        ),
    }


def portal_banco_horas_card(
    funcionario_id: int, mes: int, ano: int
) -> dict[str, Any] | None:
    """Payload para o card do portal; None se banco desativado."""
    data = calcular_banco_horas(funcionario_id, mes, ano)
    if not data.get("ativo"):
        return None
    pol = cast(dict[str, Any], data.get("politica") or {})
    periodo_mes = cast(dict[str, Any], data.get("periodo_mes") or {})
    return {
        "ativo": True,
        "mes": mes,
        "ano": ano,
        "mes_label": f"{mes:02d}/{ano}",
        "saldo_fmt": data.get("saldo_acumulado_fmt"),
        "saldo_min": data.get("saldo_acumulado_min"),
        "saldo_mes_fmt": data.get("saldo_mes_fmt"),
        "saldo_mes_min": data.get("saldo_mes_min"),
        "esperado_fmt": periodo_mes.get("esperado_fmt"),
        "trabalhado_fmt": periodo_mes.get("trabalhado_fmt"),
        "extras_50_fmt": _fmt_minutos(
            int(periodo_mes.get("extras_50_min") or 0)
        ),
        "extras_100_fmt": _fmt_minutos(
            int(periodo_mes.get("extras_100_min") or 0)
        ),
        "faltas_fmt": _fmt_minutos(
            int(periodo_mes.get("faltas_min") or 0)
        ),
        "situacao": data.get("situacao"),
        "tone": data.get("tone"),
        "tipo_pagamento": periodo_mes.get("tipo_pagamento"),
        "validade_meses": pol.get("validade_meses"),
        "tipo_acordo": pol.get("tipo_acordo"),
        "base_legal": pol.get("base_legal"),
        "a_vencer_30_dias_fmt": data.get("a_vencer_30_dias_fmt"),
        "a_vencer_30_dias_min": data.get("a_vencer_30_dias_min"),
        "total_expirado_fmt": data.get("total_expirado_fmt"),
        "saldo_devedor_fmt": data.get("saldo_devedor_fmt"),
        "creditos_abertos": data.get("creditos_abertos") or [],
        "extrato": data.get("extrato") or [],
        "nota": data.get("nota"),
        "alerta_legal": pol.get("alerta_legal") or "",
    }
