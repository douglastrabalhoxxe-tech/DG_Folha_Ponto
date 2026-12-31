"""Montagem dos dias, totais e navegação entre meses do aplicativo do funcionário."""

from __future__ import annotations

import calendar
from collections.abc import Iterator, Sequence
from datetime import date
from typing import cast

from flask import redirect, url_for
from flask.typing import ResponseReturnValue

from rotas.funcionarios.comum import (
    MESES_NOME,
    DecoratedDay,
    PontoDay,
    Record,
    _fmt_brl_app,
    _fmt_minutes_app,
    _fmt_pct_app,
    _to_float,
    _to_int,
    eh_mensalista,
    get_resumo_mes,
    get_session_funcionario_id,
    is_admin,
    redirect_to_portal,
)


def _build_resumo_salario_comparativo(
    fid: int, mes: int, ano: int, valor_atual: object
) -> Record:
    """Compara o bruto estimado do mês com o mês imediatamente anterior.

    Linguagem simples para o portal do funcionário (home/perfil).
    """
    valor_atual = _to_float(valor_atual)
    prev_mes = mes - 1
    prev_ano = ano
    if prev_mes < 1:
        prev_mes = 12
        prev_ano -= 1

    resumo_anterior: Record = next(
        (
            item
            for item in get_resumo_mes(prev_mes, prev_ano)
            if _to_int(item.get("id")) == fid
        ),
        cast(Record, {}),
    )
    valor_anterior = _to_float(resumo_anterior.get("valor_bruto"))
    tem_base = bool(resumo_anterior)
    # Os valores exibidos têm centavos. O ruído binário de 500.01 - 500
    # não pode classificar uma diferença real de R$ 0,01 como igualdade.
    delta = round(valor_atual - valor_anterior, 2)

    if valor_anterior > 0:
        percentual = (delta / valor_anterior) * 100.0
    elif valor_atual > 0 and tem_base:
        percentual = 100.0
    else:
        percentual = 0.0

    if not tem_base and valor_anterior == 0 and valor_atual == 0:
        direcao = "sem_base"
        tone = "secondary"
        frase = "Sem comparação com o mês passado"
        texto_simples = (
            "Ainda não há valor do mês passado para comparar. "
            f"O bruto estimado deste mês é {_fmt_brl_app(valor_atual)}."
        )
    elif abs(delta) < 0.01:
        direcao = "igual"
        tone = "secondary"
        frase = "Igual ao mês passado"
        texto_simples = (
            f"Seu bruto estimado deste mês é {_fmt_brl_app(valor_atual)} "
            f"— igual a {MESES_NOME[prev_mes]}/{prev_ano}."
        )
    elif delta > 0:
        direcao = "acima"
        tone = "success"
        frase = "Acima do mês passado"
        texto_simples = (
            f"Seu bruto estimado deste mês é {_fmt_brl_app(valor_atual)} "
            f"— {_fmt_brl_app(delta)} a mais que {MESES_NOME[prev_mes]}/{prev_ano}."
        )
    else:
        direcao = "abaixo"
        tone = "warning"
        frase = "Abaixo do mês passado"
        texto_simples = (
            f"Seu bruto estimado deste mês é {_fmt_brl_app(valor_atual)} "
            f"— {_fmt_brl_app(abs(delta))} a menos que {MESES_NOME[prev_mes]}/{prev_ano}."
        )

    return {
        "mes_atual": mes,
        "ano_atual": ano,
        "mes_atual_nome": MESES_NOME[mes],
        "mes_anterior": prev_mes,
        "ano_anterior": prev_ano,
        "mes_anterior_nome": MESES_NOME[prev_mes],
        "valor_atual": round(valor_atual, 2),
        "valor_atual_formatado": _fmt_brl_app(valor_atual),
        "valor_anterior": round(valor_anterior, 2),
        "valor_anterior_formatado": _fmt_brl_app(valor_anterior),
        "delta": round(delta, 2),
        "delta_abs": round(abs(delta), 2),
        "delta_formatado": _fmt_brl_app(abs(delta)),
        "delta_sinal": "+" if delta > 0.009 else ("-" if delta < -0.009 else ""),
        "percentual": round(percentual, 1),
        "percentual_formatado": _fmt_pct_app(percentual),
        "direcao": direcao,
        "tone": tone,
        "frase": frase,
        "texto_simples": texto_simples,
        "tem_base_anterior": tem_base,
        "tipo_valor": "bruto",
    }


def _ponto_totais_app(days: Sequence[PontoDay]) -> dict[str, str]:
    return {
        "total": _fmt_minutes_app(sum(d["total_min"] for d in days)),
        "extras": _fmt_minutes_app(
            sum(d["extras_50_min"] + d["extras_100_min"] for d in days)
        ),
        "extras_50": _fmt_minutes_app(sum(d["extras_50_min"] for d in days)),
        "extras_100": _fmt_minutes_app(sum(d["extras_100_min"] for d in days)),
        "faltas": _fmt_minutes_app(sum(d["faltas_min"] for d in days)),
        "noturno": _fmt_minutes_app(sum(d.get("noturno_min", 0) for d in days)),
    }


def _short_time(value: object) -> str:
    text = str(value or "").strip()
    if not text or text in {"00:00", "00:00:00"}:
        return ""
    if text.upper() == "FALTA":
        return "FALTA"
    parts = text.split(":")
    return ":".join(parts[:2]) if len(parts) >= 2 else text


def _decorate_app_day(
    day: PontoDay,
    today: date,
    tipo_pagamento: str = "hora",
    horario_fixo_aplicavel: bool | None = None,
) -> DecoratedDay:
    """
    Classifica o dia no calendario/alerta do portal.

    Observacao: build_ponto_days zera e1/s1 quando o turno e FALTA e expoe
    falta_t1/t2/t3. Sem considerar esses flags, dia com FALTA nos turnos
    virava 'sem-justificativa' e gerava alerta indevido (ex.: PJ/horista).
    """
    turnos = (
        (day.get("e1"), day.get("s1"), bool(day.get("falta_t1"))),
        (day.get("e2"), day.get("s2"), bool(day.get("falta_t2"))),
        (day.get("e3"), day.get("s3"), bool(day.get("falta_t3"))),
    )
    marks: list[str] = []
    time_marks: list[str] = []
    any_falta_turno = False
    incomplete_turno = False
    for entrada_raw, saida_raw, falta_flag in turnos:
        if (
            falta_flag
            or str(entrada_raw or "").strip().upper() == "FALTA"
            or str(saida_raw or "").strip().upper() == "FALTA"
        ):
            any_falta_turno = True
            marks.append("FALTA")
            continue
        entrada = _short_time(entrada_raw)
        saida = _short_time(saida_raw)
        if entrada:
            marks.append(entrada)
            time_marks.append(entrada)
        if saida:
            marks.append(saida)
            time_marks.append(saida)
        if bool(entrada) != bool(saida):
            incomplete_turno = True

    if horario_fixo_aplicavel is None:
        # Compatibilidade com chamadas legadas/testes que passam somente o tipo.
        horario_fixo_aplicavel = str(tipo_pagamento or "").strip().lower() == "mensal"

    data = date.fromisoformat(day["data"])
    is_future = data > today
    is_incomplete = incomplete_turno or (bool(time_marks) and len(time_marks) % 2 == 1)
    is_pending = data < today and is_incomplete
    is_in_progress = data == today and is_incomplete
    status_dia = day.get("status_dia") or "Trabalho"
    status_key = "completo"
    if status_dia != "Trabalho":
        # Falta / Ferias / Atestado / Folga / Feriado etc. ja estao justificados
        status_key = status_dia.lower().replace(" ", "-")
    elif is_pending:
        status_key = "incompleto"
    elif is_in_progress:
        status_key = "em-andamento"
    elif any_falta_turno and not time_marks:
        # RH marcou falta nos turnos (mesmo com status_dia ainda = Trabalho)
        status_key = "falta"
    elif not marks:
        # Fim de semana / futuro / hoje: cinza.
        # Horista/PJ: dia sem batida nao e pendencia (nao recebe por hora nao trabalhada).
        # Mensalista/CLT em dia util passado: pendencia de justificativa.
        if (
            day.get("is_weekend")
            or is_future
            or data == today
            or not eh_mensalista({"tipo_pagamento": tipo_pagamento})
        ):
            status_key = "sem-batida"
        else:
            status_key = "sem-justificativa"

    # O calendario resume o que foi efetivamente trabalhado. Uma falta em apenas
    # um turno continua nos detalhes e no total de faltas, mas nao pode esconder
    # as horas registradas nos demais turnos.
    calendar_label = (
        "FALTA"
        if status_key == "falta" and not time_marks
        else str(day.get("total") or "00:00")
    )

    return cast(
        DecoratedDay,
        {
            **day,
            "date_obj": data,
            "marks": marks,
            "marks_text": " | ".join(marks),
            "status_key": status_key,
            "is_incomplete": is_incomplete,
            "is_pending": is_pending,
            "is_in_progress": is_in_progress,
            "is_future": is_future,
            "any_falta_turno": any_falta_turno,
            "calendar_label": calendar_label,
            # O portal nao infere atraso por uma chegada tardia quando o contrato
            # mensal e de prestacao via CNPJ. Horas/faltas do fechamento mensal
            # continuam sendo exibidas normalmente.
            "horario_fixo_aplicavel": bool(horario_fixo_aplicavel),
            "pontualidade_aplicavel": bool(horario_fixo_aplicavel),
        },
    )


def _build_alerta_ponto_pendente(pendentes: Sequence[DecoratedDay]) -> Record:
    pendentes_ordenados = sorted(
        pendentes or [],
        key=lambda item: item["date_obj"],
    )
    itens: list[Record] = []
    for item in pendentes_ordenados[:4]:
        tipo = "Ponto incompleto" if item["is_pending"] else "Sem batida"
        detalhe = item["marks_text"] or "Sem registro de entrada/saída"
        itens.append(
            {
                "data": item["date_obj"].strftime("%d/%m/%Y"),
                "dia": item.get("dia_sem") or "",
                "tipo": tipo,
                "detalhe": detalhe,
            }
        )
    total = len(pendentes_ordenados)
    return {
        "ativo": total > 0,
        "total": total,
        "mensagem": (
            f"Você possui {total} dia(s) com ponto pendente. "
            "Dirija-se ao setor de RH o mais rápido possível para ajustar."
        ),
        "itens": itens,
    }


def _calendar_grid(
    dias_app: Sequence[DecoratedDay], mes: int, ano: int
) -> list[list[Record]]:
    por_data = {item["date_obj"]: item for item in dias_app}
    cal = calendar.Calendar(firstweekday=6)
    weeks: list[list[Record]] = []
    for week in cal.monthdatescalendar(ano, mes):
        cells: list[Record] = []
        for current in week:
            day = por_data.get(current)
            cells.append(
                {
                    "date": current,
                    "day": day,
                    "current_month": current.month == mes,
                }
            )
        weeks.append(cells)
    return weeks


def _month_link(fid: int, mes: int, ano: int, delta: int) -> str:
    month = mes + delta
    year = ano
    if month < 1:
        month = 12
        year -= 1
    elif month > 12:
        month = 1
        year += 1
    return url_for("meu_ponto_mobile", fid=fid, mes=month, ano=year)


def _funcionario_app_month_link(fid: int, mes: int, ano: int, delta: int) -> str:
    month = mes + delta
    year = ano
    if month < 1:
        month = 12
        year -= 1
    elif month > 12:
        month = 1
        year += 1
    return url_for("funcionario_app_home", fid=fid, mes=month, ano=year)


def _funcionario_app_perfil_month_link(
    fid: int, mes: int, ano: int, delta: int
) -> str:
    month = mes + delta
    year = ano
    if month < 1:
        month = 12
        year -= 1
    elif month > 12:
        month = 1
        year += 1
    return url_for("funcionario_app_perfil", fid=fid, mes=month, ano=year)


def _funcionario_app_mes_month_link(
    fid: int, mes: int, ano: int, delta: int
) -> str:
    month = mes + delta
    year = ano
    if month < 1:
        month = 12
        year -= 1
    elif month > 12:
        month = 1
        year += 1
    return url_for("funcionario_app_mes", fid=fid, mes=month, ano=year)


def _iter_months_reverse(mes: int, ano: int, total: int) -> Iterator[tuple[int, int]]:
    month = mes
    year = ano
    for _ in range(total):
        yield month, year
        month -= 1
        if month < 1:
            month = 12
            year -= 1


def _resolve_funcionario_app_fid(
    requested_fid: object | None = None,
) -> tuple[int | None, ResponseReturnValue | None]:
    session_fid = get_session_funcionario_id()
    if is_admin():
        return None, redirect(url_for("funcionario_app_facial_admin"))
    fid = _to_int(session_fid)
    if not fid:
        return None, redirect(url_for("login"))
    if requested_fid and _to_int(requested_fid) != fid:
        return None, redirect_to_portal(fid)
    return fid, None
