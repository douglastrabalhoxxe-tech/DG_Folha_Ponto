import calendar
import io
import re
from datetime import date
from html import escape
from typing import Any, cast

from modelos.feriados_model import is_feriado
from modelos.funcionarios_model import get_funcionario
from modelos.ponto_model import get_registros_mes
from nucleo.jornada import eh_mensalista
from nucleo.utils import calc_day_total_min
from servicos.ponto_origem_service import listar_origens_periodo, resumo_origens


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


def aplicar_tolerancia(valor_min: int, num_marcacoes: int) -> tuple[int, int]:
    """Retorna (valor_apos_tolerancia, abatimento), sem mudar a regra atual."""
    tolerance_min = min(num_marcacoes * 5, 10)
    if 0 < valor_min <= tolerance_min:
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

    t1 = calc_day_total_min(e1, s1, "", "", "", "")
    t2 = calc_day_total_min("", "", e2, s2, "", "")
    t3 = calc_day_total_min("", "", "", "", e3, s3)
    total = t1 + t2 + t3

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
            if falta_t1 or falta_t2 or falta_t3:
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
                    faltas_min = (
                        carga_horaria_min - total
                        if not (falta_t1 or falta_t2 or falta_t3)
                        else turno_falta_min
                        + max(0, carga_horaria_min - turno_falta_min - total)
                    )

            num_marcacoes = sum(bool(v) for v in [e1, s1, e2, s2, e3, s3])
            extras_50_min, tolerancia_extras_min = aplicar_tolerancia(
                extras_50_min, num_marcacoes
            )
            faltas_min, tolerancia_faltas_min = aplicar_tolerancia(
                faltas_min, num_marcacoes
            )

    return {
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
        total = t1 + t2 + t3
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
    doc.build(story)
    return buffer.getvalue()
