import calendar
import configparser
import contextlib
import io
import re
import sqlite3
from collections.abc import Callable
from datetime import date
from html import escape
from typing import Any, cast

from flask import g, has_request_context

from modelos.feriados_model import is_feriado
from modelos.funcionarios_model import get_funcionario
from modelos.ponto_model import get_registros_mes
from nucleo import paths
from nucleo.jornada import aplica_horario_fixo, eh_mensalista
from nucleo.noturno import noturnos_fictos, noturnos_no_fim, reducao_min, segmentos
from nucleo.utils import calc_day_total_min, time_to_min
from servicos.ponto_origem_service import listar_origens_periodo, resumo_origens

CONFIG_PATH = paths.config_file()


def _uma_vez_por_requisicao[T](chave: object, calcular: Callable[[], T]) -> T:
    """Fora de uma requisicao (jobs) nada e guardado, para nunca ficar velho."""
    if not has_request_context():
        return calcular()
    guardados = g.setdefault("_ponto_service", {})
    if chave not in guardados:
        guardados[chave] = calcular()
    return cast(T, guardados[chave])


def esquecer_valores_da_requisicao() -> None:
    with contextlib.suppress(RuntimeError):  # sem contexto do Flask
        g.pop("_ponto_service", None)


def periodo_esta_fechado(mes: int, ano: int) -> bool:
    from servicos.fechamento_guiado_service import periodo_esta_fechado as fechado

    try:
        return fechado(mes, ano)
    except sqlite3.OperationalError:  # tabela de fechamento ainda nao criada
        return False


def _regra_do_mes(mes: int, ano: int) -> int:
    """Mes fechado conserva a regra com que foi finalizado; mes aberto usa a atual."""
    from servicos.fechamento_guiado_service import REGRA_CALCULO_ATUAL, regra_da_finalizacao

    return _uma_vez_por_requisicao(
        ("regra_do_mes", mes, ano),
        lambda: regra_da_finalizacao(mes, ano) if periodo_esta_fechado(mes, ano) else REGRA_CALCULO_ATUAL,
    )


def _horario_previsto(carga_min: int) -> list[int] | None:
    """Batidas do horario cadastrado, em minutos; None se nao soma a carga do dia."""
    from servicos.ponto_import_service import expected_schedule_config

    horario = _uma_vez_por_requisicao("horario_esperado", expected_schedule_config)
    previstos = [time_to_min(horario[k]) for k in ("entrada1", "saida1", "entrada2", "saida2")]
    jornada = previstos[1] - previstos[0] + previstos[3] - previstos[2]
    return previstos if jornada == carga_min else None


def _turno_previsto_min(falta_t1: bool, falta_t2: bool, carga_min: int) -> int:
    """Duracao cadastrada dos turnos com FALTA; 0 quando nao ha como medir."""
    previstos = _horario_previsto(carga_min)
    if previstos is None:
        return 0
    return falta_t1 * (previstos[1] - previstos[0]) + falta_t2 * (previstos[3] - previstos[2])


def _desvios_por_marcacao(
    marcacoes: list[str], carga_min: int
) -> list[int] | None:
    """Desvio de cada batida contra o horario esperado; None se nao se aplica."""
    previstos = _horario_previsto(carga_min)
    if len(marcacoes) != 4 or previstos is None:
        return None
    return [abs(time_to_min(m) - p) for m, p in zip(marcacoes, previstos, strict=True)]


def _row_to_dict(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    if isinstance(row, dict):
        return cast(dict[str, Any], row)
    return cast(dict[str, Any], dict(row))


def _is_falta_turno(val: Any):
    """Retorna True se o campo representa falta de turno."""
    return str(val).strip().upper() == "FALTA"


def _status_key(value: Any):
    return str(value or "Trabalho").strip().casefold()


def _is_holiday_status(value: Any):
    """Reconhece o feriado gravado no ponto mesmo sem cadastro no calendario."""
    return _status_key(value).startswith("feriado")


def percentual_noturno() -> float:
    """Adicional noturno em %, ajustavel por convencao; minimo legal de 20."""
    return _uma_vez_por_requisicao("percentual_noturno", _ler_percentual_noturno)


def _ler_percentual_noturno() -> float:
    cfg = configparser.ConfigParser()
    cfg.read(CONFIG_PATH, encoding="utf-8")
    try:
        valor = float(cfg.get("jornada", "adicional_noturno_percentual", fallback="20"))
    except (ValueError, configparser.Error):
        valor = 20.0
    return max(20.0, valor)


def valor_adicional_noturno(minutos_ponderados: Any, valor_hora: float) -> float:
    return (
        float(minutos_ponderados or 0) / 60.0 * valor_hora * percentual_noturno() / 100.0
    )


def aplicar_tolerancia(
    valor_min: int, marcacoes: list[str], carga_min: int
) -> tuple[int, int]:
    """CLT art. 58 par. 1: ate 5 min por marcacao e 10 min no dia.

    Devolve (minutos que contam, minutos tolerados). Sem horario esperado
    compativel com a carga nao ha como medir cada batida: tolera so 5 no dia.
    """
    desvios = _desvios_por_marcacao(marcacoes, carga_min)
    sem_horario = desvios is None
    dentro = valor_min <= 5 if sem_horario else max(desvios or [0]) <= 5 and sum(desvios or []) <= 10
    if valor_min > 0 and dentro and valor_min <= 10:
        return 0, valor_min
    return valor_min, 0


def _tolerancia_observacao(day: Any) -> str:
    """Texto aditivo para o espelho; vazio quando nada foi abatido."""
    tolerancia = day.get("tolerancia_aplicada_min") or {}
    partes = []
    extras = int(tolerancia.get("extras") or 0)
    faltas = int(tolerancia.get("faltas") or 0)
    if extras > 0:
        partes.append(f"extras {extras} min")
    if faltas > 0:
        partes.append(f"faltas {faltas} min")
    return f"Tolerância: {'; '.join(partes)}" if partes else ""


def calcular_mensalista_dia(
    func: Any,
    data_str: Any,
    e1_raw: Any,
    s1_raw: Any,
    e2_raw: Any,
    s2_raw: Any,
    e3_raw: Any,
    s3_raw: Any,
    status_dia: Any="Trabalho",
) -> dict[str, Any]:
    """Calcula total, extras e faltas de um dia mensalista em minutos."""
    carga_horaria_min = (
        int(float(func.get("carga_horaria") or 8.0) * 60) if func else 480
    )
    dt = date.fromisoformat(data_str)
    weekday = dt.weekday()
    is_saturday = weekday == 5
    is_sunday = weekday == 6
    status_key = _status_key(status_dia)
    is_holiday = is_feriado(data_str) or _is_holiday_status(status_dia)
    is_100_percent_day = is_sunday or is_holiday

    falta_t1 = _is_falta_turno(e1_raw)
    falta_t2 = _is_falta_turno(e2_raw)
    falta_t3 = _is_falta_turno(e3_raw)

    e1 = "" if falta_t1 else (e1_raw or "")
    s1 = "" if falta_t1 else (s1_raw or "")
    e2 = "" if falta_t2 else (e2_raw or "")
    s2 = "" if falta_t2 else (s2_raw or "")
    e3 = "" if falta_t3 else (e3_raw or "")
    s3 = "" if falta_t3 else (s3_raw or "")

    # So o mes finalizado antes da regra noturna fica sem virada de dia nem noturno.
    regra = _regra_do_mes(dt.month, dt.year)
    regra_atual = regra >= 1
    t1 = calc_day_total_min(e1, s1, "", "", "", "", regra_atual)
    t2 = calc_day_total_min("", "", e2, s2, "", "", regra_atual)
    t3 = calc_day_total_min("", "", "", "", e3, s3, regra_atual)
    trechos = (
        segmentos([(e1, s1), (e2, s2), (e3, s3)])
        # So CLT mensalista: PJ e horista nao recebem adicional nem hora reduzida.
        if regra_atual and aplica_horario_fixo(func) and status_key != "falta"
        else []
    )
    total = t1 + t2 + t3 + reducao_min(trechos)
    total_trabalhado = total

    if status_key == "falta":
        total = 0
    elif (
        status_key not in {"trabalho", "feriado", "folga", "dsr", "descanso"}
        and not is_saturday
        and not is_100_percent_day
    ):
        total = carga_horaria_min

    extras_50_min = 0
    extras_100_min = 0
    faltas_min = 0
    tolerancia_extras_min = 0
    tolerancia_faltas_min = 0

    if is_100_percent_day:
        if total > 0:
            extras_100_min = total
    elif is_saturday:
        if total > 0:
            extras_50_min = total
    else:
        if status_key == "falta":
            faltas_min = carga_horaria_min
        elif status_key == "trabalho":
            tem_registro = any([e1, s1, e2, s2, e3, s3])
            turno_falta_min = 0
            turno_descontado_min = 0
            # Desde a regra 2 o turno com falta e descontado, so para CLT mensalista.
            # Para PJ, e em mes ja fechado, ele segue contando como cumprido.
            desconta_turno = regra >= 2 and aplica_horario_fixo(func)
            if desconta_turno:
                # Falta e extra nao se abatem: o turno trabalhado e comparado so com
                # o horario dele. Sem horario compativel, vale o total do dia.
                turno_descontado_min = _turno_previsto_min(falta_t1, falta_t2, carga_horaria_min)
                turno_falta_min = turno_descontado_min
            elif falta_t1 or falta_t2 or falta_t3:
                num_faltas = sum([falta_t1, falta_t2, falta_t3])
                num_turnos = max(
                    1,
                    sum([bool(e1 or s1), bool(e2 or s2), bool(e3 or s3)]) + num_faltas,
                )
                turno_falta_min = int(carga_horaria_min * num_faltas / num_turnos)
            if tem_registro or falta_t1 or falta_t2 or falta_t3:
                total_efetivo = total + turno_falta_min
                if total_efetivo > carga_horaria_min:
                    extras_50_min = total_efetivo - carga_horaria_min
                elif total_efetivo < carga_horaria_min:
                    # Antes da regra 2, um minuto a menos descontava o turno inteiro.
                    faltas_min = carga_horaria_min - (total_efetivo if regra >= 2 else total)

            marcacoes = [str(v) for v in [e1, s1, e2, s2, e3, s3] if v]
            if regra_atual:
                extras_50_min, tolerancia_extras_min = aplicar_tolerancia(
                    extras_50_min, marcacoes, carga_horaria_min
                )
                faltas_min, tolerancia_faltas_min = aplicar_tolerancia(
                    faltas_min, marcacoes, carga_horaria_min
                )
                faltas_min += turno_descontado_min
            else:  # regra antiga, so para nao alterar mes ja fechado
                limite = min(len(marcacoes) * 5, 10)
                if 0 < extras_50_min <= limite:
                    extras_50_min, tolerancia_extras_min = 0, extras_50_min
                if 0 < faltas_min <= limite:
                    faltas_min, tolerancia_faltas_min = 0, faltas_min

    # Status de abono troca o total pela carga: nao ha trabalho noturno.
    if total != total_trabalhado:
        trechos = []
    noturno_min = noturnos_fictos(trechos)
    # Minutos ponderados para o adicional: hora extra noturna em cascata
    # (valor x 1,2 x 1,5 ou x 2,0), por isso o extra noturno pesa de novo.
    ponderado = float(noturno_min)
    if eh_mensalista(func):
        if extras_100_min:
            ponderado += noturnos_no_fim(trechos, extras_100_min)
        else:
            ponderado += noturnos_no_fim(trechos, extras_50_min) * 0.5

    return {
        "reducao_noturna_min": noturno_min - sum(m for m, n in trechos if n),
        "noturno_min": noturno_min,
        "adicional_noturno_min": round(ponderado),
        "e1": e1,
        "s1": s1,
        "e2": e2,
        "s2": s2,
        "e3": e3,
        "s3": s3,
        "falta_t1": falta_t1,
        "falta_t2": falta_t2,
        "falta_t3": falta_t3,
        "t1": t1,
        "t2": t2,
        "t3": t3,
        "total": total,
        "extras_50_min": extras_50_min,
        "extras_100_min": extras_100_min,
        "faltas_min": faltas_min,
        "tolerancia_aplicada_min": {
            "extras": tolerancia_extras_min,
            "faltas": tolerancia_faltas_min,
        },
    }


def build_ponto_days(
    funcionario_id: Any, mes: Any, ano: Any, force_all: Any = False
) -> list[dict[str, Any]]:
    """Return a list of day-dicts for every day in the given month."""
    registros = get_registros_mes(funcionario_id, mes, ano, force_all=force_all)
    func = _row_to_dict(get_funcionario(funcionario_id, force_all=force_all))
    carga_horaria_min = (
        int(float(func.get("carga_horaria") or 8.0) * 60) if func else 480
    )
    num_days = calendar.monthrange(ano, mes)[1]
    data_inicio = date(ano, mes, 1).isoformat()
    data_fim = date(ano, mes, num_days).isoformat()
    origens_periodo = listar_origens_periodo(funcionario_id, data_inicio, data_fim)
    dias_semana_pt = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]

    days: list[dict[str, Any]] = []
    for d in range(1, num_days + 1):
        dt = date(ano, mes, d)
        data_str = dt.strftime("%Y-%m-%d")
        reg: dict[str, Any] = registros.get(data_str) or {}
        weekday = dt.weekday()  # 0=Seg … 6=Dom
        dia_sem = dias_semana_pt[weekday]
        is_weekend = weekday >= 5
        is_saturday = weekday == 5
        is_sunday = weekday == 6
        e1_raw = reg.get("entrada1", "") or ""
        s1_raw = reg.get("saida1", "") or ""
        e2_raw = reg.get("entrada2", "") or ""
        s2_raw = reg.get("saida2", "") or ""
        e3_raw = reg.get("entrada3", "") or ""
        s3_raw = reg.get("saida3", "") or ""
        status_dia = reg.get("status_dia", "Trabalho")
        status_key = _status_key(status_dia)
        is_holiday = is_feriado(data_str) or _is_holiday_status(status_dia)
        is_100_percent_day = is_sunday or is_holiday
        observacao = reg.get("observacao", "") or ""
        origens = origens_periodo.get(data_str, {})
        linhas_origem = resumo_origens(origens)
        integridade_status = reg.get("integridade_status", "")
        integridade_ok = reg.get("integridade_ok", True)
        versao = str(reg.get("integridade_hash") or "")

        mensalista_calc = calcular_mensalista_dia(
            func, data_str, e1_raw, s1_raw, e2_raw, s2_raw, e3_raw, s3_raw, status_dia
        )
        e1 = mensalista_calc["e1"]
        s1 = mensalista_calc["s1"]
        e2 = mensalista_calc["e2"]
        s2 = mensalista_calc["s2"]
        e3 = mensalista_calc["e3"]
        s3 = mensalista_calc["s3"]
        falta_t1 = mensalista_calc["falta_t1"]
        falta_t2 = mensalista_calc["falta_t2"]
        falta_t3 = mensalista_calc["falta_t3"]
        t1 = mensalista_calc["t1"]
        t2 = mensalista_calc["t2"]
        t3 = mensalista_calc["t3"]
        total = t1 + t2 + t3 + mensalista_calc["reducao_noturna_min"]
        t12 = t1 + t2

        # Dia de abono (férias, atestado etc.) em dia útil conta como carga normal
        if status_key == "falta":
            total = 0
        elif (
            status_key not in {"trabalho", "feriado", "folga", "dsr", "descanso"}
            and not is_saturday
            and not is_100_percent_day
        ):
            total = carga_horaria_min

        if eh_mensalista(func):
            extras_50_min = mensalista_calc["extras_50_min"]
            extras_100_min = mensalista_calc["extras_100_min"]
            faltas_min = mensalista_calc["faltas_min"]
            tolerancia_aplicada_min = mensalista_calc["tolerancia_aplicada_min"]
        else:
            extras_50_min = 0
            extras_100_min = 0
            faltas_min = 0
            tolerancia_aplicada_min = {"extras": 0, "faltas": 0}

        def fmt(t: Any):
            if t > 0:
                h, m = int(t) // 60, int(t) % 60
                return f"{h:02d}:{m:02d}"
            return "00:00"

        def hms(v: Any):
            if not v:
                return ""
            value = str(v)
            if value.upper() == "FALTA":
                return value
            parts = value.split(":")
            if len(parts) >= 3:
                return ":".join(parts[:3])
            if len(parts) == 2:
                return f"{parts[0]}:{parts[1]}:00"
            return value

        days.append(
            {
                "dia": d,
                "dia_str": f"{d:02d}",
                "dia_sem": dia_sem,
                "data": data_str,
                "is_weekend": is_weekend,
                "e1": hms(e1),
                "s1": hms(s1),
                "e2": hms(e2),
                "s2": hms(s2),
                "e3": hms(e3),
                "s3": hms(s3),
                "falta_t1": falta_t1,
                "falta_t2": falta_t2,
                "falta_t3": falta_t3,
                "status_dia": status_dia,
                "observacao": observacao,
                "origens": origens,
                "origens_resumo": linhas_origem,
                "tem_registro": bool(reg),
                "versao": versao,
                "integridade_status": integridade_status,
                "integridade_ok": integridade_ok,
                "t1": fmt(t1),
                "t2": fmt(t2),
                "t3": fmt(t3),
                "t12": fmt(t12),
                "total": fmt(total),
                "extras_50": fmt(extras_50_min),
                "extras_100": fmt(extras_100_min),
                "faltas": fmt(faltas_min),
                "t1_min": t1,
                "t2_min": t2,
                "t3_min": t3,
                "total_min": total,
                "extras_50_min": extras_50_min,
                "extras_100_min": extras_100_min,
                "faltas_min": faltas_min,
                "tolerancia_aplicada_min": tolerancia_aplicada_min,
                "noturno": fmt(mensalista_calc["noturno_min"]),
                "noturno_min": mensalista_calc["noturno_min"],
                "adicional_noturno_min": mensalista_calc["adicional_noturno_min"],
            }
        )
    return days


def exportar_ponto_pdf(func: Any, days: Any, totais: Any, mes: Any, ano: Any):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Table, TableStyle

    meses = [
        "",
        "janeiro",
        "fevereiro",
        "marco",
        "abril",
        "maio",
        "junho",
        "julho",
        "agosto",
        "setembro",
        "outubro",
        "novembro",
        "dezembro",
    ]

    def clean_time(value: Any):
        if not value or value in {"00:00", "00:00:00"}:
            return "--:--"
        text = str(value)
        parts = text.split(":")
        if len(parts) >= 2:
            return f"{parts[0]}:{parts[1]}"
        return text

    def format_obs(day: Any):
        text = str(day.get("observacao") or "")
        parts = [part.strip() for part in text.split(" | ") if part.strip()]
        parts = [
            part for part in parts
            if not re.search(r"\bponto m[oó]vel\b", part, flags=re.IGNORECASE)
            and not part.casefold().startswith("importado do relógio ponto")
            and not re.search(r"\bponto por facial\b", part, flags=re.IGNORECASE)
            and not re.search(r"\bquiosque fixo\b", part, flags=re.IGNORECASE)
        ]
        lines = list(day.get("origens_resumo") or []) + parts
        tolerancia_texto = _tolerancia_observacao(day)
        if tolerancia_texto:
            lines.append(tolerancia_texto)
        return "<br/>".join(escape(line) for line in lines)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=0.5 * cm,
        leftMargin=0.5 * cm,
        topMargin=0.45 * cm,
        bottomMargin=0.45 * cm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PontoTitle",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=8.2,
        leading=9.2,
        alignment=TA_CENTER,
        spaceAfter=2,
    )
    obs_style = ParagraphStyle(
        "PontoObs",
        parent=styles["BodyText"],
        fontSize=5.8,
        leading=6.2,
        wordWrap="CJK",
    )

    funcionario = cast(dict[str, Any], func or {})
    nome = funcionario.get("nome") or "Funcionario"
    cargo = funcionario.get("cargo") or ""
    story: list[Flowable] = [
        Paragraph(
            f"Registro de Ponto - {nome} {('- ' + cargo) if cargo else ''} - {meses[mes]} de {ano}",
            title_style,
        ),
    ]

    rows: list[list[object]] = [
        [
            "Dia",
            "Status",
            "1 Turno",
            "",
            "",
            "",
            "2 Turno",
            "",
            "",
            "",
            "3 Turno",
            "",
            "",
            "",
            "Resumo",
            "",
            "",
            "",
            "Observacao",
        ],
        [
            "",
            "",
            "F",
            "Ent.",
            "Saida",
            "Total",
            "F",
            "Ent.",
            "Saida",
            "Total",
            "F",
            "Ent.",
            "Saida",
            "Total",
            "Total",
            "Ext50",
            "Ext100",
            "Falta",
            "",
        ],
    ]

    for d in days:
        rows.append(
            [
                f"{int(d['dia']):02d}\n{d['dia_sem']}",
                d.get("status_dia") or "Trabalho",
                "F" if d.get("falta_t1") else "",
                clean_time(d.get("e1")),
                clean_time(d.get("s1")),
                clean_time(d.get("t1")),
                "F" if d.get("falta_t2") else "",
                clean_time(d.get("e2")),
                clean_time(d.get("s2")),
                clean_time(d.get("t2")),
                "F" if d.get("falta_t3") else "",
                clean_time(d.get("e3")),
                clean_time(d.get("s3")),
                clean_time(d.get("t3")),
                clean_time(d.get("total")),
                clean_time(d.get("extras_50")),
                clean_time(d.get("extras_100")),
                clean_time(d.get("faltas")),
                Paragraph(format_obs(d), obs_style),
            ]
        )

    rows.append(
        [
            "",
            "Totais",
            "",
            "",
            "",
            totais.get("t1", "00:00"),
            "",
            "",
            "",
            totais.get("t2", "00:00"),
            "",
            "",
            "",
            totais.get("t3", "00:00"),
            totais.get("total", "00:00"),
            totais.get("extras_50", "00:00"),
            totais.get("extras_100", "00:00"),
            totais.get("faltas", "00:00"),
            "",
        ]
    )

    page_width = landscape(A4)[0] - doc.leftMargin - doc.rightMargin
    fixed_widths = [
        0.70 * cm,
        1.30 * cm,
        0.38 * cm,
        1.12 * cm,
        1.12 * cm,
        0.98 * cm,
        0.38 * cm,
        1.12 * cm,
        1.12 * cm,
        0.98 * cm,
        0.38 * cm,
        1.12 * cm,
        1.12 * cm,
        0.98 * cm,
        0.92 * cm,
        0.86 * cm,
        0.90 * cm,
        0.80 * cm,
    ]
    obs_width = page_width - sum(fixed_widths)
    table = Table(
        rows,
        colWidths=fixed_widths + [obs_width],
        rowHeights=[10.0, 10.4] + [None] * len(days) + [12.0],
        repeatRows=2,
        hAlign="LEFT",
        splitByRow=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("SPAN", (0, 0), (0, 1)),
                ("SPAN", (1, 0), (1, 1)),
                ("SPAN", (2, 0), (5, 0)),
                ("SPAN", (6, 0), (9, 0)),
                ("SPAN", (10, 0), (13, 0)),
                ("SPAN", (14, 0), (17, 0)),
                ("SPAN", (18, 0), (18, 1)),
                ("BACKGROUND", (0, 0), (-1, 1), colors.HexColor("#eef1f4")),
                ("TEXTCOLOR", (0, 0), (-1, 1), colors.black),
                ("FONTNAME", (0, 0), (-1, 1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 1), 5.9),
                ("FONTSIZE", (0, 2), (-1, -1), 6.25),
                ("LEADING", (0, 0), (-1, -1), 6.35),
                ("ALIGN", (0, 0), (-2, -1), "CENTER"),
                ("ALIGN", (1, 2), (1, -1), "LEFT"),
                ("ALIGN", (18, 2), (18, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.20, colors.HexColor("#555b64")),
                ("LINEBEFORE", (2, 0), (2, -1), 0.55, colors.HexColor("#20242a")),
                ("LINEBEFORE", (6, 0), (6, -1), 0.55, colors.HexColor("#20242a")),
                ("LINEBEFORE", (10, 0), (10, -1), 0.55, colors.HexColor("#20242a")),
                ("LINEBEFORE", (14, 0), (14, -1), 0.55, colors.HexColor("#20242a")),
                ("LINEBEFORE", (18, 0), (18, -1), 0.55, colors.HexColor("#20242a")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f8f9fa")),
                ("TOPPADDING", (0, 0), (-1, -1), 0.4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0.4),
                ("LEFTPADDING", (0, 0), (-1, -1), 1.0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 1.0),
            ]
        )
    )

    story.append(table)
    noturno_total = sum(d.get("noturno_min", 0) for d in days)
    if noturno_total:
        story.append(
            Paragraph(
                f"Horas noturnas (hora reduzida de 52min30s): "
                f"{noturno_total // 60:02d}:{noturno_total % 60:02d}",
                obs_style,
            )
        )
    doc.build(story)
    return buffer.getvalue()
