from __future__ import annotations

import calendar
import logging
import os
import sqlite3
import traceback
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any, Literal, ParamSpec, Protocol, TypedDict, TypeVar, cast

from flask import (
    Flask,
    Response,
    render_template,
    request,
    jsonify,
    redirect,
    url_for,
    session,
)
from flask.typing import ResponseReturnValue

import modelos.assinatura_model as assinatura_model
import modelos.auditoria_model as auditoria_model
import modelos.funcionarios_model as funcionarios_model
import modelos.usuarios_model as usuarios_model
import modelos.vales_model as vales_model
import nucleo.auth as auth
import nucleo.jornada as jornada
import nucleo.utils as utils
from nucleo.path_utils import documentacao_root
from rotas.auth_rotas import get_limiter
import servicos.dashboard_service as dashboard_service
from modelos.funcionarios_model import add_funcionario
from modelos.usuarios_model import (
    PORTAL_OCULTAR_VALOR_MES_PERMISSION,
    PORTAL_PONTO_PERMISSION,
)
from nucleo.security_integrity import LoginBlockedError, PasswordPolicyError
from servicos.analytics_service import AnalyticsService
from servicos.jobs_service import jobs_service
from servicos.funcionario_timeline_service import FuncionarioTimelineService
from servicos import ponto_service
from datetime import date, datetime

P = ParamSpec("P")
R = TypeVar("R")
Record = dict[str, object]


def _portal_login_limit(view: Callable[..., Any]) -> Callable[..., Any]:
    limiter: Any = get_limiter()
    if limiter is None:
        return view
    return limiter.limit(os.getenv("FOLHA_PONTO_PORTAL_LOGIN_RATE", "8 per minute"))(view)


class PontoDay(TypedDict):
    dia: int
    dia_str: str
    dia_sem: str
    data: str
    e1: str
    s1: str
    e2: str
    s2: str
    e3: str
    s3: str
    falta_t1: bool
    falta_t2: bool
    falta_t3: bool
    total: str
    total_min: int
    extras_50: str
    extras_50_min: int
    extras_100: str
    extras_100_min: int
    faltas: str
    faltas_min: int
    status_dia: str
    observacao: str
    is_weekend: bool


class DecoratedDay(PontoDay):
    date_obj: date
    marks: list[str]
    marks_text: str
    status_key: str
    is_incomplete: bool
    is_pending: bool
    is_in_progress: bool
    is_future: bool
    any_falta_turno: bool
    calendar_label: str
    horario_fixo_aplicavel: bool
    pontualidade_aplicavel: bool


class LoginRequiredProtocol(Protocol):
    def __call__(self, func: Callable[P, R]) -> Callable[P, R]: ...


class AccessDeniedProtocol(Protocol):
    def __call__(
        self,
        message: str | None = None,
        *,
        detail: str | None = None,
        error_code: str = "Acesso negado",
    ) -> ResponseReturnValue: ...


class RedirectToPortalProtocol(Protocol):
    def __call__(self, funcionario_id: int | None = None) -> Response: ...


class GetFuncionarioProtocol(Protocol):
    def __call__(
        self,
        fid: int,
        force_all: bool = False,
        *,
        system_access: bool = False,
    ) -> Record | None: ...


class GetFuncionariosProtocol(Protocol):
    def __call__(
        self,
        apenas_ativos: bool = False,
        force_all: bool = False,
        *,
        system_access: bool = False,
    ) -> list[Record]: ...


class GetValesProtocol(Protocol):
    def __call__(
        self,
        funcionario_id: int | None = None,
        mes: int | None = None,
        ano: int | None = None,
        force_all: bool = False,
    ) -> list[Record]: ...


class UpdateFuncionarioProtocol(Protocol):
    def __call__(
        self,
        fid: int,
        nome: str,
        cpf: str,
        cnpj_terc: str,
        pix: str,
        cargo: str,
        valor_hora: int | float | str,
        data_admissao: str,
        status: str,
        tipo_pagamento: str = "hora",
        salario_mensal: int | float | str = 0,
        carga_horaria: int | float = 8.0,
        carga_horaria_mensal: int | float = 220.0,
        departamento: str = "Administrativo",
        relogio_id: int | str | None = None,
        assinatura_digital_ativa: bool | int | str = 0,
        banco_horas_ativo: bool | int | str = 0,
        *,
        actor: str | None = None,
    ) -> None: ...


class LogAcaoProtocol(Protocol):
    def __call__(
        self,
        usuario: str,
        acao: str,
        tabela: str,
        registro_id: object | None = None,
        detalhes: Mapping[str, object] | None = None,
        *,
        conn: sqlite3.Connection | None = None,
        raise_on_error: bool = False,
    ) -> bool: ...


class AnalyticsServiceProtocol(Protocol):
    def obter_projecao_pagamento_proximo_mes(
        self,
        referencia_mes: int,
        referencia_ano: int,
        filters: Mapping[str, object] | None = None,
    ) -> Record: ...

    def listar_justificativas(
        self, mes: int, ano: int, filters: Mapping[str, object] | None = None
    ) -> list[Record]: ...

    def criar_justificativa(
        self, payload: Mapping[str, object], usuario: str = "system"
    ) -> Record: ...


class TimelineServiceProtocol(Protocol):
    def obter_timeline_funcionario(
        self,
        funcionario_id: int,
        *,
        mes: int | None = None,
        ano: int | None = None,
        limite: int = 120,
        limite_meses: int = 1,
    ) -> Record | None: ...


class JobsServiceProtocol(Protocol):
    def enqueue_analytics_refresh(
        self, *, created_by: str, source: str
    ) -> object: ...


login_required = cast(LoginRequiredProtocol, getattr(auth, "login_required"))
is_admin = cast(Callable[[], bool], getattr(auth, "is_admin"))
has_permission = cast(Callable[[str], bool], getattr(auth, "has_permission"))
has_current_permission = cast(Callable[[str], bool], getattr(auth, "has_current_permission"))
is_portal_employee = cast(Callable[[], bool], getattr(auth, "is_portal_employee"))
access_denied = cast(AccessDeniedProtocol, getattr(auth, "access_denied"))
can_change_privileged_role = cast(
    Callable[[object | None, object | None], bool],
    getattr(auth, "can_change_privileged_role"),
)
deny_privilege_change = cast(
    Callable[..., ResponseReturnValue],
    getattr(auth, "deny_privilege_change"),
)
get_session_funcionario_id = cast(
    Callable[[], int | None], getattr(auth, "get_session_funcionario_id")
)
redirect_to_portal = cast(
    RedirectToPortalProtocol, getattr(auth, "redirect_to_portal")
)
redirect_after_login = cast(
    Callable[[], Response], getattr(auth, "redirect_after_login")
)
get_funcionario = cast(
    GetFuncionarioProtocol, getattr(funcionarios_model, "get_funcionario")
)
get_funcionarios = cast(
    GetFuncionariosProtocol, getattr(funcionarios_model, "get_funcionarios")
)
delete_funcionario = cast(
    Callable[..., None], getattr(funcionarios_model, "delete_funcionario")
)
excluir_foto_funcionario = cast(
    Callable[[int], bool], getattr(funcionarios_model, "excluir_foto_funcionario")
)
ler_foto_funcionario = cast(
    Callable[[int], dict[str, bytes | str] | None],
    getattr(funcionarios_model, "ler_foto_funcionario"),
)
salvar_foto_funcionario = cast(
    Callable[[int, str], dict[str, int | str]],
    getattr(funcionarios_model, "salvar_foto_funcionario"),
)
update_funcionario = cast(
    UpdateFuncionarioProtocol, getattr(funcionarios_model, "update_funcionario")
)
add_usuario = cast(Callable[..., int], getattr(usuarios_model, "add_usuario"))
update_usuario = cast(Callable[..., None], getattr(usuarios_model, "update_usuario"))
get_usuario_by_func = cast(
    Callable[[int], Record | None], getattr(usuarios_model, "get_usuario_by_func")
)
get_usuario_by_id = cast(
    Callable[[int], Record | None], getattr(usuarios_model, "get_usuario_by_id")
)
verificar_login = cast(
    Callable[..., Record | Literal[False]],
    getattr(usuarios_model, "verificar_login"),
)
log_acao = cast(LogAcaoProtocol, getattr(auditoria_model, "log_acao"))
aplica_horario_fixo = cast(
    Callable[[Mapping[str, object] | None], bool],
    getattr(jornada, "aplica_horario_fixo"),
)
eh_mensalista = cast(
    Callable[[Mapping[str, object] | None], bool], getattr(jornada, "eh_mensalista")
)
get_vales = cast(GetValesProtocol, getattr(vales_model, "get_vales"))
get_assinatura = cast(
    Callable[[int, int, int], Record], getattr(assinatura_model, "get_assinatura")
)
get_resumo_mes = cast(
    Callable[[int, int], list[Record]], getattr(dashboard_service, "get_resumo_mes")
)
rows_to_list = cast(
    Callable[[Sequence[Mapping[str, object]]], list[Record]],
    getattr(utils, "rows_to_list"),
)
validar_cpf = cast(Callable[[str], bool], getattr(utils, "validar_cpf"))
validar_cnpj = cast(Callable[[str], bool], getattr(utils, "validar_cnpj"))
build_ponto_days = cast(
    Callable[[int, int, int], list[PontoDay]],
    getattr(ponto_service, "build_ponto_days"),
)

logger = logging.getLogger(__name__)


MESES_NOME = [
    "",
    "Janeiro",
    "Fevereiro",
    "Março",
    "Abril",
    "Maio",
    "Junho",
    "Julho",
    "Agosto",
    "Setembro",
    "Outubro",
    "Novembro",
    "Dezembro",
]


def _to_int(value: object, default: int = 0) -> int:
    if value in (None, ""):
        return default
    if isinstance(value, (str, bytes, bytearray, int, float)):
        return int(value)
    raise TypeError(f"Valor inteiro invalido: {type(value).__name__}")


def _to_float(value: object, default: float = 0.0) -> float:
    if value in (None, ""):
        return default
    if isinstance(value, (str, bytes, bytearray, int, float)):
        return float(value)
    raise TypeError(f"Valor numerico invalido: {type(value).__name__}")


def _record(value: object) -> Record:
    if isinstance(value, dict):
        return cast(Record, value)
    if isinstance(value, sqlite3.Row):
        return {str(key): value[key] for key in value.keys()}
    return {}


def _record_list(value: object) -> list[Record]:
    if not isinstance(value, list):
        return []
    values = cast(list[object], value)
    return [_record(item) for item in values]


def _decorated_days(value: object) -> list[DecoratedDay]:
    if not isinstance(value, list):
        return []
    return cast(list[DecoratedDay], value)


def _json_object() -> Record:
    return _record(cast(object, request.get_json(silent=True)))


def _session_value(key: str, default: object = None) -> object:
    return cast(object, session.get(key, default))


def _session_str(key: str, default: str = "") -> str:
    return str(_session_value(key, default) or default)


def _optional_str(payload: Mapping[str, object], key: str) -> str | None:
    value = payload.get(key)
    return str(value) if key in payload and value is not None else None


def _optional_int(payload: Mapping[str, object], key: str) -> int | None:
    value = payload.get(key)
    return _to_int(value) if key in payload and value not in (None, "") else None


def _optional_bool(payload: Mapping[str, object], key: str) -> bool | None:
    return bool(payload.get(key)) if key in payload else None


def _portal_apk_preference_status(
    apk: Mapping[str, object] | None,
    installed_version: object = "",
    installed_version_code: object = 0,
) -> Record:
    try:
        installed_code = _to_int(installed_version_code)
    except (TypeError, ValueError):
        installed_code = 0
    published_code = _to_int((apk or {}).get("version_code") or 0)
    identified = installed_code > 0
    current = identified and published_code > 0 and installed_code >= published_code
    return {
        "identified": identified,
        "current": current,
        "update_available": identified and published_code > installed_code,
        "installed_version": str(installed_version or "").strip(),
        "installed_version_code": installed_code,
        "published_version": str((apk or {}).get("version") or "").strip(),
        "published_version_code": published_code,
    }


def _fmt_minutes_app(total: object) -> str:
    total_minutes = _to_int(total)
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def _fmt_brl_app(value: object) -> str:
    formatted = f"{_to_float(value):,.2f}"
    return "R$ " + formatted.replace(",", "_").replace(".", ",").replace("_", ".")


def _fmt_pct_app(value: object) -> str:
    """Formata percentual com sinal e vírgula decimal (ex.: +12,5%)."""
    try:
        pct = _to_float(value)
    except (TypeError, ValueError):
        pct = 0.0
    if abs(pct) < 0.05:
        return "0%"
    sinal = "+" if pct > 0 else ""
    return f"{sinal}{pct:.1f}%".replace(".", ",")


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
        return None, redirect(url_for("funcionario_app_login"))
    if requested_fid and _to_int(requested_fid) != fid:
        return None, redirect_to_portal(fid)
    return fid, None


def _build_funcionario_app_context(
    fid: int, mes: int | None = None, ano: int | None = None
) -> Record | None:
    hoje = date.today()
    mes = mes or hoje.month
    ano = ano or hoje.year
    func = get_funcionario(fid)
    if not func:
        return None
    days = build_ponto_days(fid, mes, ano)
    tipo_pagamento = str(func.get("tipo_pagamento") or "hora")
    horario_fixo_aplicavel = aplica_horario_fixo(func)
    dias_app = [
        _decorate_app_day(
            day,
            hoje,
            tipo_pagamento=tipo_pagamento,
            horario_fixo_aplicavel=horario_fixo_aplicavel,
        )
        for day in days
    ]
    totais = _ponto_totais_app(days)
    resumo_funcionario: Record = next(
        (
            item
            for item in get_resumo_mes(mes, ano)
            if _to_int(item.get("id")) == fid
        ),
        cast(Record, {}),
    )
    valor_final_mes = _to_float(resumo_funcionario.get("valor_final"))
    valor_bruto_mes = _to_float(resumo_funcionario.get("valor_bruto"))
    total_ajustes_mes = _to_float(resumo_funcionario.get("total_ajustes"))
    mostrar_valor_mes_portal = not has_permission(PORTAL_OCULTAR_VALOR_MES_PERMISSION)
    salario_comparativo = _build_resumo_salario_comparativo(
        fid, mes, ano, valor_bruto_mes
    )
    vales_mes = get_vales(fid, mes, ano)
    total_vales = (
        sum(_to_float(v.get("valor")) for v in vales_mes)
        if vales_mes
        else 0.0
    )
    vales_historico: list[Record] = []
    historico_periodos = {
        (hist_ano, hist_mes)
        for hist_mes, hist_ano in _iter_months_reverse(mes, ano, 12)
    }
    # O calendario e de recebimento. O mes de desconto pode ser posterior ao
    # lancamento e, por isso, nao pode ser usado para decidir em qual dia o vale
    # aparece (ex.: recebido em julho para desconto em agosto).
    for raw_item in get_vales(fid):
        item = dict(raw_item)
        try:
            data_recebimento = datetime.strptime(
                str(item.get("data") or ""), "%Y-%m-%d"
            ).date()
        except ValueError:
            continue
        if (data_recebimento.year, data_recebimento.month) not in historico_periodos:
            continue
        try:
            mes_desconto = _to_int(
                item.get("mes_desconto"), data_recebimento.month
            )
            ano_desconto = _to_int(item.get("ano_desconto"), data_recebimento.year)
        except (TypeError, ValueError):
            mes_desconto = data_recebimento.month
            ano_desconto = data_recebimento.year
        if mes_desconto not in range(1, 13):
            mes_desconto = data_recebimento.month
        vales_historico.append(
            {
                **item,
                "mes_ref": data_recebimento.month,
                "ano_ref": data_recebimento.year,
                "mes_ref_nome": MESES_NOME[data_recebimento.month],
                "mes_desconto": mes_desconto,
                "ano_desconto": ano_desconto,
                "desconto_label": f"{MESES_NOME[mes_desconto]}/{ano_desconto}",
            }
        )
    vales_historico.sort(key=lambda item: str(item.get("data") or ""), reverse=True)
    hoje_item = next((item for item in dias_app if item["date_obj"] == hoje), None)
    # Pendencia no portal do funcionario:
    # - turno incompleto (so entrada ou so saida) em dia passado
    # - mensalista/CLT em dia util sem batida e sem justificativa
    # Nao entra: FALTA marcada, status != Trabalho, horista/PJ sem horas
    pendentes = [
        item
        for item in dias_app
        if item["date_obj"] < hoje
        and (item["is_pending"] or item["status_key"] == "sem-justificativa")
    ]
    dias_com_ponto = sum(1 for item in dias_app if item["marks"])

    # MVP portal: espelho do mes + status fechamento + avisos RH
    import modelos.avisos_rh_model as avisos_rh_model
    import modelos.contestacao_model as contestacao_model
    import modelos.financeiro_model as financeiro_model
    import nucleo.database as database
    from servicos.fechamento_guiado_service import periodo_esta_fechado

    listar_contestacoes = cast(
        Callable[..., list[Record]],
        getattr(contestacao_model, "listar_contestacoes"),
    )
    get_fechamento = cast(
        Callable[[int, int, int], Record | None],
        getattr(financeiro_model, "get_fechamento"),
    )
    listar_avisos = cast(
        Callable[..., list[Record]], getattr(avisos_rh_model, "listar_avisos")
    )
    get_conn_portal = cast(
        Callable[[], sqlite3.Connection], getattr(database, "get_conn")
    )

    assinatura = get_assinatura(fid, mes, ano)
    fechamento_individual = get_fechamento(fid, mes, ano) or {}
    aceite_liberado = bool(fechamento_individual.get("aceite_liberado_em"))
    espelho_disponivel = (
        not bool(_to_int(func.get("assinatura_digital_ativa")))
        or aceite_liberado
        or bool(assinatura.get("assinado"))
    )
    contestacoes = listar_contestacoes(funcionario_id=fid, mes=mes, ano=ano, limit=5)
    contestacao_aberta = next(
        (c for c in contestacoes if c.get("status") in ("aberta", "em_analise")),
        None,
    )
    # Aceite/ciencia so aparece se habilitado no cadastro do funcionario
    assinatura_obrigatoria = bool(_to_int(func.get("assinatura_digital_ativa")))
    mostrar_ciencia = assinatura_obrigatoria
    if not mostrar_ciencia:
        ciencia_status = "desabilitada"
        ciencia_label = "Ciência digital não habilitada"
        pode_assinar = False
    elif assinatura.get("assinado") and assinatura.get("valida"):
        ciencia_status = "assinado"
        ciencia_label = "Ciência registrada"
        pode_assinar = False
    elif not aceite_liberado:
        ciencia_status = "aguardando_liberacao"
        ciencia_label = "Aguardando liberação do RH"
        pode_assinar = False
    elif assinatura.get("assinado") and not assinatura.get("valida"):
        ciencia_status = "desatualizada"
        ciencia_label = "Espelho alterado — assinar novamente"
        pode_assinar = True
    else:
        ciencia_status = "pendente"
        ciencia_label = "Aguardando sua ciência"
        pode_assinar = True

    if contestacao_aberta:
        contestacao_label = f"Contestação {contestacao_aberta.get('status')}"
    elif contestacoes:
        ultima = contestacoes[0]
        contestacao_label = f"Última: {ultima.get('status')}"
    else:
        contestacao_label = "Nenhuma contestação"

    fechamento_status = "aberto"
    fechamento_label = "Mês aberto"
    try:
        with get_conn_portal() as _conn:
            row_f = _conn.execute(
                "SELECT status, fechado_em, fechado_por FROM fechamento_mensal_guiado WHERE mes=? AND ano=?",
                (mes, ano),
            ).fetchone()
        if row_f:
            fechamento_status = str(row_f["status"] or "aberto")
            labels_f = {
                "aberto": "Mês aberto",
                "em_conferencia": "Em conferência no RH",
                "fechado": "Mês fechado",
                "reaberto": "Reaberto para ajuste",
            }
            fechamento_label = labels_f.get(fechamento_status, fechamento_status)
    except Exception:
        pass

    if mostrar_ciencia and ciencia_status == "aguardando_liberacao":
        status_mes_resumo = "Aguardando RH liberar"
        status_mes_tone = "secondary"
    elif mostrar_ciencia and ciencia_status in ("pendente", "desatualizada"):
        status_mes_resumo = "Aguardando sua ciência"
        status_mes_tone = "warning"
    elif fechamento_status == "fechado":
        status_mes_resumo = "Mês fechado"
        status_mes_tone = "success"
    elif fechamento_status == "em_conferencia":
        status_mes_resumo = "Em conferência"
        status_mes_tone = "info"
    elif fechamento_status == "reaberto":
        status_mes_resumo = "Reaberto para ajuste"
        status_mes_tone = "warning"
    else:
        status_mes_resumo = "Mês aberto"
        status_mes_tone = "secondary"

    espelho_card: Record = {
        "mes": mes,
        "ano": ano,
        "mes_label": f"{MESES_NOME[mes]}/{ano}",
        # Espelho no portal (mesma WebView do APK) — camera liberada no Permissions-Policy
        "url_espelho": f"/app/funcionario/espelho?fid={int(fid)}&mes={int(mes)}&ano={int(ano)}",
        "url_espelho_aceitar": (
            f"/app/funcionario/espelho?fid={int(fid)}&mes={int(mes)}&ano={int(ano)}&aceitar=1"
        ),
        # Relatorio oficial (PDF/impressao) — ainda disponivel se precisar
        "url_espelho_relatorio": f"/relatorio/imprimir/{int(fid)}/{int(mes)}/{int(ano)}",
        "ciencia_status": ciencia_status,
        "ciencia_label": ciencia_label,
        "mostrar_ciencia": mostrar_ciencia,
        "assinatura_obrigatoria": assinatura_obrigatoria,
        "aceite_liberado": aceite_liberado,
        "aceite_liberado_em": fechamento_individual.get("aceite_liberado_em") or "",
        "aceite_liberado_por": fechamento_individual.get("aceite_liberado_por") or "",
        "espelho_disponivel": espelho_disponivel,
        "pode_assinar": pode_assinar,
        "assinado_em": str(assinatura.get("assinado_em") or "")[:19],
        "contestacao_aberta": bool(contestacao_aberta),
        "contestacao_label": contestacao_label,
        "contestacoes": contestacoes[:3],
        "pode_contestar": not bool(contestacao_aberta),
    }
    status_fechamento_card: Record = {
        "status": fechamento_status,
        "label": fechamento_label,
        "resumo": status_mes_resumo,
        "tone": status_mes_tone,
        "mes_bloqueado": periodo_esta_fechado(mes, ano),
        "ciencia_status": ciencia_status,
        "ciencia_label": ciencia_label,
        "mostrar_ciencia": mostrar_ciencia,
    }
    avisos_portal = listar_avisos(
        apenas_ativos=True,
        limit=8,
        funcionario_id=fid,
        para_portal=True,
    )

    # Feriados do mes de referencia.
    feriados_mes: list[Record] = []
    try:
        import modelos.feriados_model as feriados_model

        get_feriados = cast(
            Callable[[int], list[Record]], getattr(feriados_model, "get_feriados")
        )

        for raw_row in get_feriados(ano):
            row = dict(raw_row)
            raw = str(row.get("data") or "")[:10]
            if len(raw) < 7:
                continue
            try:
                d_f = date.fromisoformat(raw)
            except ValueError:
                continue
            if d_f.month != int(mes):
                continue
            feriados_mes.append(
                {
                    "data": raw,
                    "data_fmt": d_f.strftime("%d/%m"),
                    "dia_semana": ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"][
                        d_f.weekday()
                    ],
                    "descricao": str(row.get("descricao") or "Feriado"),
                }
            )
    except Exception:
        feriados_mes = []

    # Marca feriados no calendario mini (status visual)
    feriado_datas = {str(feriado.get("data") or "") for feriado in feriados_mes}
    for item in dias_app:
        if item.get("data") in feriado_datas and item.get("status_key") in (
            "sem-batida",
            "completo",
            "sem-justificativa",
        ):
            if not item.get("marks") or item.get("status_key") == "sem-batida":
                item["status_key"] = "feriado"
                item["status_dia"] = item.get("status_dia") or "Feriado"

    # O calendário pode justificar dias antes classificados como sem batida.
    # Marcações realmente incompletas continuam pendentes, inclusive em feriado.
    pendentes = [item for item in pendentes if item["is_pending"] or item["status_key"] != "feriado"]
    alerta_ponto = _build_alerta_ponto_pendente(pendentes)

    ciencia_vales = None
    try:
        import modelos.ciencia_vales_model as ciencia_vales_model

        get_ciencia_vales = cast(
            Callable[[int, int, int], Record],
            getattr(ciencia_vales_model, "get_ciencia_vales"),
        )

        ciencia_vales = get_ciencia_vales(fid, mes, ano)
    except Exception:
        ciencia_vales = None

    # Historico de contestacoes: ano atual + recentes; pagina dedicada lista tudo.
    contestacoes_historico = listar_contestacoes(
        funcionario_id=fid,
        ano=ano,
        limit=50,
    )
    contestacoes_todas_recentes = listar_contestacoes(
        funcionario_id=fid,
        limit=100,
    )

    # Atalhos do portal.
    atalhos_portal = [
        {
            "label": "Meu ponto",
            "url": url_for(
                "meu_ponto_mobile", fid=int(fid), mes=int(mes), ano=int(ano)
            ),
            "icon": "bi-calendar2-check",
        },
        {
            "label": "Bater ponto",
            "url": url_for("tablet_ponto"),
            "icon": "bi-fingerprint",
        },
        {
            "label": "Preferências",
            "url": url_for("funcionario_app_preferencias", fid=int(fid)),
            "icon": "bi-sliders",
        },
        {
            "label": "Contestações",
            "url": url_for("funcionario_app_contestacoes", fid=int(fid)),
            "icon": "bi-exclamation-diamond",
        },
        {
            "label": "Perfil",
            "url": url_for("funcionario_app_perfil", fid=int(fid)),
            "icon": "bi-person-badge",
        },
    ]

    # Banco de horas completo (CLT) so se ativo no cadastro.
    banco_horas_card = None
    if _to_int(func.get("banco_horas_ativo")) == 1:
        import servicos.banco_horas_service as banco_horas_service

        try:
            portal_banco_horas_card = cast(
                Callable[[int, int, int], Record],
                getattr(banco_horas_service, "portal_banco_horas_card"),
            )
            banco_horas_card = portal_banco_horas_card(fid, mes, ano)
            if banco_horas_card:
                banco_horas_card["mes_label"] = f"{MESES_NOME[mes]}/{ano}"
        except Exception:
            banco_horas_card = None

    detalhes_cards: dict[str, Record] = {
        "horas": {
            "titulo": "Horas trabalhadas",
            "resumo": totais["total"],
            "vazio": "Nenhuma hora registrada neste mês.",
            "itens": [
                {
                    "titulo": f"{item['dia_str']}/{mes:02d} · {item['dia_sem']}",
                    "valor": item["total"],
                    "detalhe": item["marks_text"] or item["status_dia"],
                }
                for item in dias_app
                if item["total_min"] > 0
            ],
        },
        "extras": {
            "titulo": "Horas extras",
            "resumo": totais["extras"],
            "vazio": "Nenhuma hora extra registrada neste mês.",
            "itens": [
                {
                    "titulo": f"{item['dia_str']}/{mes:02d} · {item['dia_sem']}",
                    "valor": _fmt_minutes_app(
                        item["extras_50_min"] + item["extras_100_min"]
                    ),
                    "detalhe": (f"50% {item['extras_50']} · 100% {item['extras_100']}"),
                }
                for item in dias_app
                if item["extras_50_min"] + item["extras_100_min"] > 0
            ],
        },
        "pendencias": {
            "titulo": "Pendências do ponto",
            "resumo": str(len(pendentes)),
            "vazio": "Nenhuma pendência neste mês.",
            "itens": [
                {
                    "titulo": f"{item['dia_str']}/{mes:02d} · {item['dia_sem']}",
                    "valor": "Revisar",
                    "detalhe": item["marks_text"] or "Sem batidas ou justificativa",
                }
                for item in pendentes
            ],
        },
        "vales": {
            "titulo": "Vales recebidos",
            "summary_label": "Histórico recente",
            "resumo": f"{len(vales_historico)} vale(s)",
            "vazio": "Nenhum vale encontrado nos últimos 12 meses.",
            "itens": [
                {
                    "titulo": (
                        f"{datetime.strptime(str(item['data']), '%Y-%m-%d').strftime('%d/%m/%Y')}"
                        f" · {item['mes_ref_nome']}/{item['ano_ref']}"
                    ),
                    "data_iso": str(item["data"]),
                    "data_label": datetime.strptime(
                        str(item["data"]), "%Y-%m-%d"
                    ).strftime("%d/%m/%Y"),
                    "mes_ref": item["mes_ref"],
                    "ano_ref": item["ano_ref"],
                    "mes_ref_nome": item["mes_ref_nome"],
                    "mes_desconto": item["mes_desconto"],
                    "ano_desconto": item["ano_desconto"],
                    "desconto_label": item["desconto_label"],
                    "valor": _fmt_brl_app(item["valor"]),
                    "valor_num": _to_float(item.get("valor")),
                    "detalhe": str(item.get("descricao") or "Vale sem descrição"),
                }
                for item in vales_historico
            ],
        },
        "valor": {
            "titulo": "Valor do mês",
            "summary_label": "Líquido estimado",
            "resumo": _fmt_brl_app(valor_final_mes),
            "vazio": "Nenhum valor calculado para este mês.",
            "itens": [
                {
                    "titulo": "Valor bruto",
                    "valor": _fmt_brl_app(valor_bruto_mes),
                    "detalhe": "Horas trabalhadas e extras calculadas",
                },
                {
                    "titulo": "Vales/descontos",
                    "valor": _fmt_brl_app(total_vales),
                    "detalhe": "Total de vales lançados no mês",
                },
                {
                    "titulo": "Ajustes",
                    "valor": _fmt_brl_app(total_ajustes_mes),
                    "detalhe": "Acréscimos ou descontos manuais",
                },
                {
                    "titulo": "Valor final",
                    "valor": _fmt_brl_app(valor_final_mes),
                    "detalhe": "Valor estimado após vales e ajustes",
                },
                {
                    "titulo": f"Mês passado ({salario_comparativo['mes_anterior_nome']})",
                    "valor": salario_comparativo["valor_anterior_formatado"],
                    "detalhe": salario_comparativo["frase"],
                },
                {
                    "titulo": "Diferença vs. mês passado",
                    "valor": (
                        f"{salario_comparativo['delta_sinal']}"
                        f"{salario_comparativo['delta_formatado']}"
                        f" ({salario_comparativo['percentual_formatado']})"
                    ),
                    "detalhe": salario_comparativo["texto_simples"],
                },
            ],
        },
    }

    if not mostrar_valor_mes_portal:
        detalhes_cards.pop("valor", None)

    portal_onboarding: Record = {
        "pendente": False,
        "status": "indisponivel",
        "atualizado_em": "",
    }
    onboarding_username = _session_str("username").strip()
    onboarding_fid = _session_value("funcionario_id")
    if onboarding_username and str(onboarding_fid or "") == str(fid):
        try:
            import modelos.portal_onboarding_model as portal_onboarding_model

            obter_estado_onboarding = cast(
                Callable[[str, int], Record],
                getattr(portal_onboarding_model, "obter_estado_onboarding"),
            )
            portal_onboarding = obter_estado_onboarding(onboarding_username, fid)
        except Exception:
            logger.exception(
                "Falha ao consultar onboarding do portal para funcionario %s", fid
            )

    import servicos.portal_solicitacoes_service as portal_solicitacoes_service

    build_portal_hub = cast(
        Callable[[int], Record],
        getattr(portal_solicitacoes_service, "build_portal_hub"),
    )
    portal_hub = build_portal_hub(fid)

    return {
        "func": dict(func),
        "mensalista": eh_mensalista(func),
        "horario_fixo_aplicavel": horario_fixo_aplicavel,
        "mes": mes,
        "ano": ano,
        "mes_nome": MESES_NOME[mes],
        "dias": dias_app,
        "dias_reverso": list(reversed(dias_app)),
        "semanas": _calendar_grid(dias_app, mes, ano),
        "totais": totais,
        "valor_final_mes": valor_final_mes,
        "valor_final_mes_formatado": _fmt_brl_app(valor_final_mes),
        "salario_comparativo": salario_comparativo,
        "mostrar_valor_mes_portal": mostrar_valor_mes_portal,
        "total_vales": total_vales,
        "total_vales_formatado": _fmt_brl_app(total_vales),
        "hoje": hoje,
        "hoje_item": hoje_item,
        "pendentes": pendentes,
        "alerta_ponto": alerta_ponto,
        "dias_com_ponto": dias_com_ponto,
        "detalhes_cards": detalhes_cards,
        "espelho_card": espelho_card,
        "status_fechamento_card": status_fechamento_card,
        "avisos_portal": avisos_portal,
        "banco_horas_card": banco_horas_card,
        "feriados_mes": feriados_mes,
        "ciencia_vales": ciencia_vales,
        "contestacoes_historico": contestacoes_historico,
        "contestacoes_todas_recentes": contestacoes_todas_recentes,
        "atalhos_portal": atalhos_portal,
        "portal_onboarding": portal_onboarding,
        "portal_hub": portal_hub,
        "pode_bater_ponto": has_current_permission(PORTAL_PONTO_PERMISSION),
        "url_meu_ponto": url_for(
            "meu_ponto_mobile", fid=int(fid), mes=int(mes), ano=int(ano)
        ),
        "url_contestacoes": url_for("funcionario_app_contestacoes", fid=int(fid)),
        "prev_url": _month_link(fid, mes, ano, -1),
        "next_url": _month_link(fid, mes, ano, 1),
        "home_prev_url": _funcionario_app_month_link(fid, mes, ano, -1),
        "home_next_url": _funcionario_app_month_link(fid, mes, ano, 1),
        "perfil_prev_url": _funcionario_app_perfil_month_link(fid, mes, ano, -1),
        "perfil_next_url": _funcionario_app_perfil_month_link(fid, mes, ano, 1),
        "mes_prev_url": _funcionario_app_mes_month_link(fid, mes, ano, -1),
        "mes_next_url": _funcionario_app_mes_month_link(fid, mes, ano, 1),
    }


def _json_safe(value: object) -> object:
    """Converte datas e estruturas do contexto do portal em JSON-serializavel."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        return {str(key): _json_safe(item) for key, item in mapping.items()}
    if isinstance(value, (list, tuple)):
        values = cast(list[object] | tuple[object, ...], value)
        return [_json_safe(item) for item in values]
    if isinstance(value, sqlite3.Row):
        return {str(key): _json_safe(value[key]) for key in value.keys()}
    return str(value)


def _serialize_portal_day(day: DecoratedDay | None) -> Record | None:
    if not day:
        return None
    data = _record(_json_safe(dict(day)))
    # Remover objetos pesados/redundantes se existirem
    data.pop("date_obj", None)
    return data


def _build_portal_api_payload(context: Record | None, *, view: str) -> Record | None:
    """Payload JSON compartilhado por /api/portal/home e /api/portal/mes."""
    if not context:
        return None
    func = _record(context.get("func"))
    # Nao vazar campos sensiveis demais no portal API (manter o essencial)
    func_pub: Record = {
        "id": func.get("id"),
        "nome": func.get("nome"),
        "cargo": func.get("cargo"),
        "departamento": func.get("departamento") or func.get("setor"),
        "status": func.get("status"),
        "tipo_pagamento": func.get("tipo_pagamento"),
        "relogio_id": func.get("relogio_id"),
        "assinatura_digital_ativa": _to_int(func.get("assinatura_digital_ativa")),
        "banco_horas_ativo": _to_int(func.get("banco_horas_ativo")),
        "carga_horaria": func.get("carga_horaria"),
        "carga_horaria_mensal": func.get("carga_horaria_mensal"),
        # valores de pagamento formatados no frontend a partir de cards; numeros se presentes
        "valor_hora": func.get("valor_hora"),
        "salario_mensal": func.get("salario_mensal"),
    }
    espelho_card = _record(context.get("espelho_card"))
    links: Record = {
        "home_prev": context.get("home_prev_url"),
        "home_next": context.get("home_next_url"),
        "mes_prev": context.get("mes_prev_url"),
        "mes_next": context.get("mes_next_url"),
        "ponto_prev": context.get("prev_url"),
        "ponto_next": context.get("next_url"),
        "perfil_prev": context.get("perfil_prev_url"),
        "perfil_next": context.get("perfil_next_url"),
        "espelho": espelho_card.get("url_espelho"),
        "espelho_aceitar": espelho_card.get("url_espelho_aceitar"),
        "espelho_relatorio": espelho_card.get("url_espelho_relatorio"),
        "bater_ponto": (
            url_for("funcionario_app_bater_ponto")
            if context.get("pode_bater_ponto")
            else None
        ),
    }
    payload: Record = {
        "ok": True,
        "view": view,
        "funcionario": _json_safe(func_pub),
        "periodo": {
            "mes": context.get("mes"),
            "ano": context.get("ano"),
            "mes_nome": context.get("mes_nome"),
        },
        "totais": _json_safe(context.get("totais") or {}),
        "total_vales": context.get("total_vales"),
        "total_vales_formatado": context.get("total_vales_formatado"),
        "hoje": _json_safe(context.get("hoje")),
        "hoje_item": _serialize_portal_day(
            cast(DecoratedDay | None, context.get("hoje_item"))
        ),
        "dias_com_ponto": context.get("dias_com_ponto"),
        "mensalista": bool(context.get("mensalista")),
        "horario_fixo_aplicavel": bool(context.get("horario_fixo_aplicavel")),
        "pontualidade_aplicavel": bool(context.get("horario_fixo_aplicavel")),
        "alerta_ponto": _json_safe(context.get("alerta_ponto") or {}),
        "permissoes": {
            "bater_ponto": bool(context.get("pode_bater_ponto")),
        },
        "detalhes_cards": _json_safe(context.get("detalhes_cards") or {}),
        "espelho_card": _json_safe(context.get("espelho_card") or {}),
        "status_fechamento_card": _json_safe(
            context.get("status_fechamento_card") or {}
        ),
        "avisos_portal": _json_safe(context.get("avisos_portal") or []),
        "banco_horas_card": _json_safe(context.get("banco_horas_card")),
        "pendentes": [
            _serialize_portal_day(day)
            for day in _decorated_days(context.get("pendentes"))
        ],
        "links": links,
    }
    if context.get("mostrar_valor_mes_portal"):
        payload.update(
            {
                "valor_final_mes": context.get("valor_final_mes"),
                "valor_final_mes_formatado": context.get("valor_final_mes_formatado"),
                "salario_comparativo": _json_safe(
                    context.get("salario_comparativo") or {}
                ),
            }
        )
    if view == "home":
        # Home: dias resumidos (calendario leve) + cards
        payload["dias"] = [
            {
                "data": d.get("data"),
                "dia": d.get("dia") or d.get("dia_str"),
                "dia_sem": d.get("dia_sem"),
                "total": d.get("total"),
                "total_min": d.get("total_min"),
                "status_key": d.get("status_key"),
                "status_dia": d.get("status_dia"),
                "marks_text": d.get("marks_text"),
                "is_pending": d.get("is_pending"),
                "is_weekend": d.get("is_weekend"),
                "horario_fixo_aplicavel": d.get("horario_fixo_aplicavel"),
            }
            for d in _decorated_days(context.get("dias"))
        ]
    elif view == "mes":
        # Mes: status/espelho/avisos + calendario mini + feriados + contestacoes
        dias_context = _decorated_days(context.get("dias"))
        pendentes_context = _decorated_days(context.get("pendentes"))
        payload["dias_resumo"] = {
            "total_dias": len(dias_context),
            "com_ponto": context.get("dias_com_ponto"),
            "pendencias": len(pendentes_context),
        }
        calendario_mini: list[Record] = []
        semanas = cast(list[list[Record]], context.get("semanas") or [])
        for week in semanas:
            for cell in week:
                cell_day = _record(cell.get("day"))
                cell_date = cell.get("date")
                date_text = cell_day.get("data")
                if not date_text:
                    date_text = (
                        cell_date.isoformat()
                        if isinstance(cell_date, date)
                        else str(cell_date or "")
                    )
                calendario_mini.append(
                    {
                        "data": date_text,
                        "dia": cell_date.day if isinstance(cell_date, date) else None,
                        "current_month": cell.get("current_month"),
                        "status_key": cell_day.get("status_key") or "sem-batida",
                        "total": cell_day.get("total"),
                        "is_today": cell_date == context.get("hoje"),
                    }
                )
        payload["calendario_mini"] = calendario_mini
        payload["feriados_mes"] = _json_safe(context.get("feriados_mes") or [])
        payload["contestacoes_historico"] = _json_safe(
            context.get("contestacoes_historico") or []
        )
        payload["atalhos"] = _json_safe(context.get("atalhos_portal") or [])
    return payload


def init_funcionarios_routes(app: Flask) -> None:
    analytics_service = cast(AnalyticsServiceProtocol, AnalyticsService())
    timeline_service = cast(TimelineServiceProtocol, FuncionarioTimelineService())
    typed_jobs_service = cast(JobsServiceProtocol, jobs_service)

    def _enqueue_employee_refresh(source: str) -> None:
        try:
            typed_jobs_service.enqueue_analytics_refresh(
                created_by=_session_str("username", "system"),
                source=source,
            )
        except Exception:
            logger.exception("Funcionario salvo, mas refresh analitico nao enfileirado")

    def _can_manage_funcionarios() -> bool:
        return has_permission("funcionarios.manage")

    def _is_employee_self_access() -> bool:
        return bool(
            _session_value("funcionario_id")
            and _session_value("role") != "admin"
        )

    campos_auditoria_funcionario = [
        "nome",
        "cpf",
        "cnpj_terceirizado",
        "pix",
        "cargo",
        "valor_hora",
        "data_admissao",
        "status",
        "tipo_pagamento",
        "salario_mensal",
        "carga_horaria",
        "carga_horaria_mensal",
        "departamento",
        "relogio_id",
        "assinatura_digital_ativa",
        "banco_horas_ativo",
    ]
    campos_sensiveis_funcionario = {
        "cpf",
        "cnpj_terceirizado",
        "pix",
        "salario_mensal",
        "valor_hora",
    }

    def _get_departamento(payload: Mapping[str, object]) -> str:
        departamento = str(
            payload.get("departamento") or payload.get("setor") or "Administrativo"
        ).strip()
        return departamento or "Administrativo"

    def _audit_value(value: object) -> object:
        if value is None:
            return ""
        if isinstance(value, float):
            return round(value, 2)
        return str(value).strip()

    def _campos_alterados_funcionario(
        antes: Mapping[str, object] | None, depois: Mapping[str, object]
    ) -> list[str]:
        alterados: list[str] = []
        antes = antes or {}
        for campo in campos_auditoria_funcionario:
            if _audit_value(antes.get(campo)) != _audit_value(depois.get(campo)):
                alterados.append(campo)
        return alterados

    def _build_profile_readonly_context(fid: int) -> Record | None:
        func = get_funcionario(fid)
        if not func:
            return None

        hoje = date.today()
        ano_atual = hoje.year
        mes_atual = hoje.month
        meses_nome_curto = [
            "",
            "Jan",
            "Fev",
            "Mar",
            "Abr",
            "Mai",
            "Jun",
            "Jul",
            "Ago",
            "Set",
            "Out",
            "Nov",
            "Dez",
        ]

        historico: list[Record] = []
        for item_mes in range(1, mes_atual + 1):
            resumo = get_resumo_mes(item_mes, ano_atual)
            for item in resumo:
                if _to_int(item.get("id")) == fid:
                    valor_bruto = _to_float(item.get("valor_bruto"))
                    historico.append(
                        {
                            "mes": item_mes,
                            "ano": ano_atual,
                            "mes_nome": meses_nome_curto[item_mes],
                            "horas": item.get("total_horas") or 0,
                            "extras_50": item.get("horas_extras_50") or 0,
                            "extras_100": item.get("horas_extras_100") or 0,
                            "faltas": item.get("horas_falta") or 0,
                            "valor_bruto": valor_bruto,
                            "valor_bruto_formatado": _fmt_brl_app(valor_bruto),
                        }
                    )
                    break

        vales_por_mes: list[Record] = []
        for item_mes in range(1, mes_atual + 1):
            vales_mes = get_vales(fid, item_mes, ano_atual)
            total_vales_mes = (
                sum(_to_float(v.get("valor")) for v in vales_mes)
                if vales_mes
                else 0.0
            )
            vales_por_mes.append(
                {
                    "mes": item_mes,
                    "mes_nome": meses_nome_curto[item_mes],
                    "ano": ano_atual,
                    "total": total_vales_mes,
                    "total_formatado": _fmt_brl_app(total_vales_mes),
                }
            )

        relatorios_aceitos: list[Record] = []
        for item_mes in range(1, mes_atual + 1):
            assinatura = get_assinatura(fid, item_mes, ano_atual)
            if not assinatura.get("assinado"):
                continue
            relatorios_aceitos.append(
                {
                    "mes": item_mes,
                    "ano": ano_atual,
                    "mes_nome": meses_nome_curto[item_mes],
                    "assinado_em": assinatura.get("assinado_em") or "",
                    "assinado_por": assinatura.get("assinado_por") or "",
                    "valida": bool(assinatura.get("valida")),
                    "status_label": (
                        "Aceite valido"
                        if assinatura.get("valida")
                        else "Aceite desatualizado"
                    ),
                    "url_relatorio": url_for(
                        "relatorio_imprimir", fid=fid, mes=item_mes, ano=ano_atual
                    ),
                    "url_aceites": url_for(
                        "aceites_eletronicos_page",
                        funcionario_id=fid,
                        mes=item_mes,
                        ano=ano_atual,
                    ),
                }
            )
        relatorios_aceitos.sort(
            key=lambda item: (_to_int(item["ano"]), _to_int(item["mes"])),
            reverse=True,
        )

        projecao_pagamento = analytics_service.obter_projecao_pagamento_proximo_mes(
            referencia_mes=mes_atual,
            referencia_ano=ano_atual,
            filters={"funcionario_id": fid},
        )
        funcionarios_projetados = _record_list(
            projecao_pagamento.get("funcionarios")
        )
        projecao_funcionario = (
            funcionarios_projetados[0] if funcionarios_projetados else None
        )

        # Comparativo do mês corrente (perfil) — mesmo helper da home
        resumo_atual: Record = next(
            (
                item
                for item in get_resumo_mes(mes_atual, ano_atual)
                if _to_int(item.get("id")) == fid
            ),
            cast(Record, {}),
        )
        salario_comparativo = _build_resumo_salario_comparativo(
            fid, mes_atual, ano_atual, _to_float(resumo_atual.get("valor_bruto"))
        )

        return {
            "func": dict(func),
            "historico": historico,
            "vales_por_mes": vales_por_mes,
            "relatorios_aceitos": relatorios_aceitos,
            "projecao_pagamento": projecao_funcionario,
            "salario_comparativo": salario_comparativo,
            "ano_atual": ano_atual,
        }

    @app.route("/funcionarios")
    @login_required
    def funcionarios() -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        return render_template("funcionarios.html", active="funcionarios")

    @app.route("/portal-funcionario")
    @login_required
    def portal_funcionario() -> ResponseReturnValue:
        if is_admin():
            return redirect(url_for("funcionario_app_facial_admin"))
        fid = get_session_funcionario_id()
        if not fid:
            return redirect(url_for("funcionario_app_login"))
        return redirect_to_portal(fid)

    @app.route("/app/funcionario/facial")
    @login_required
    def funcionario_app_facial_admin() -> ResponseReturnValue:
        if not is_admin() and not has_permission("tablet.manage"):
            return access_denied()
        return render_template(
            "funcionario_app_facial_admin.html",
            active="tablet_piloto",
        )

    @app.route("/app/funcionario/login", methods=["GET", "POST"])
    @_portal_login_limit
    def funcionario_app_login() -> ResponseReturnValue:
        portal_apk_version = str(session.get("portal_apk_version") or "").strip()
        try:
            portal_apk_version_code = int(session.get("portal_apk_version_code") or 0)
        except (TypeError, ValueError):
            portal_apk_version_code = 0
        if request.args.get("apk_client") == "portal":
            app_version = str(request.args.get("app_version") or "").strip()[:64]
            try:
                app_version_code = int(request.args.get("app_version_code") or 0)
            except (TypeError, ValueError):
                app_version_code = 0
            if app_version and app_version_code > 0:
                portal_apk_version = app_version
                portal_apk_version_code = app_version_code
                session["portal_apk_version"] = portal_apk_version
                session["portal_apk_version_code"] = portal_apk_version_code

        if request.method == "GET" and session.get("logged_in"):
            return redirect_after_login()

        error = None
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = (
                request.form.get("password", "") or request.form.get("senha", "")
            ).strip()
            if not username or not password:
                error = "Usuário e senha são obrigatórios."
            else:
                try:
                    user_data = verificar_login(
                        username,
                        password,
                        origin=request.remote_addr or "",
                    )
                    if user_data:
                        # R-02: a sessao persistida e criada e confirmada antes
                        # de o cookie ser considerado autenticado.
                        try:
                            from modelos.sessoes_model import create_session

                            sid = create_session(
                                username,
                                funcionario_id=user_data.get("funcionario_id"),
                                ip=request.remote_addr or "",
                                user_agent=request.headers.get("User-Agent", ""),
                                channel="web",
                            )
                        except Exception:
                            logger.exception(
                                "Falha ao registrar sessao ativa no login do Portal"
                            )
                            session.clear()
                            error = (
                                "Não foi possível registrar sua sessão. "
                                "Tente novamente em instantes."
                            )
                            return render_template(
                                "app_funcionario_login.html", error=error
                            )
                        session.clear()
                        if portal_apk_version and portal_apk_version_code > 0:
                            session["portal_apk_version"] = portal_apk_version
                            session["portal_apk_version_code"] = portal_apk_version_code
                        session.permanent = True
                        session["logged_in"] = True
                        session["username"] = username
                        role = user_data.get("role", "padrao")
                        session["role"] = role
                        session["funcionario_id"] = user_data.get("funcionario_id")
                        session["permissions"] = user_data.get("permissions", [])
                        session["last_activity"] = datetime.now().isoformat()
                        session["sid"] = sid
                        if is_admin():
                            return redirect(url_for("funcionario_app_facial_admin"))
                        func_id = user_data.get("funcionario_id")
                        if not func_id:
                            session.clear()
                            error = "Usuário sem funcionário associado. Contate o administrador."
                        else:
                            return redirect_to_portal(_to_int(func_id))
                    else:
                        error = "Usuário ou senha inválidos."
                except LoginBlockedError:
                    error = "UsuÃ¡rio ou senha invÃ¡lidos."
        return render_template("app_funcionario_login.html", error=error)

    @app.route("/app/funcionario/logout", methods=["POST"])
    def funcionario_app_logout() -> ResponseReturnValue:
        try:
            from modelos.sessoes_model import revoke_session

            revoke_session(session.get("sid") or "", reason="logout_portal")
        except Exception:
            pass
        session.clear()
        return redirect(url_for("funcionario_app_login"))

    @app.route("/app/funcionario/sw.js")
    def funcionario_app_service_worker() -> ResponseReturnValue:
        """
        Service Worker do portal com escopo raiz.

        Necessario no iOS: o SW em /static/ so controla /static/ e o Web Push
        da PWA (Adicionar a Tela de Inicio) fica instavel/inexistente. Servir
        em /app/funcionario/sw.js com Service-Worker-Allowed: / permite
        controlar o portal inteiro e receber push em segundo plano.
        """
        from flask import abort, current_app, send_from_directory

        static_folder = current_app.static_folder
        if static_folder is None:
            abort(404)
        response = send_from_directory(
            static_folder,
            "funcionario_app_sw.js",
            mimetype="application/javascript",
        )
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache, max-age=0, must-revalidate"
        return response

    def _portal_api_identity() -> tuple[
        int | None, str | None, ResponseReturnValue | None
    ]:
        """Resolve a identidade vinculada a conta do portal."""
        from nucleo.api_response import api_error
        if is_admin():
            return (
                None,
                None,
                api_error(
                    "acesso_negado",
                    "Administradores usam o painel, nao o portal do funcionario.",
                    status=403,
                ),
            )
        fid = get_session_funcionario_id()
        username = str(session.get("username") or "").strip()
        if not fid or not username:
            return (
                None,
                None,
                api_error(
                    "nao_autenticado",
                    "Sessao do portal invalida. Faca login novamente.",
                    status=401,
                ),
            )
        return int(fid), username, None

    def _portal_api_fid_and_period() -> tuple[
        int | None, int | None, int | None, ResponseReturnValue | None
    ]:
        """Resolve funcionario da sessao + mes/ano para APIs do portal."""
        from nucleo.api_response import api_error

        fid, _username, identity_error = _portal_api_identity()
        if identity_error:
            return None, None, None, identity_error
        if fid is None:
            return (
                None,
                None,
                None,
                api_error(
                    "sessao_invalida",
                    "Nao foi possivel determinar o funcionario do portal.",
                    status=401,
                ),
            )
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if (
            not mes
            or not ano
            or not 1 <= int(mes) <= 12
            or not 2000 <= int(ano) <= 2100
        ):
            return (
                None,
                None,
                None,
                api_error(
                    "periodo_invalido",
                    "Informe mes (1-12) e ano validos.",
                    status=400,
                ),
            )
        return int(fid), int(mes), int(ano), None

    @app.route("/api/portal/home", methods=["GET"])
    @login_required
    def api_portal_home() -> ResponseReturnValue:
        """
        Dados da Home do portal do funcionario (JSON).
        ---
        tags:
          - Portal
        parameters:
          - name: mes
            in: query
            type: integer
            required: false
          - name: ano
            in: query
            type: integer
            required: false
        responses:
          200:
            description: Payload da home
          401:
            description: Nao autenticado
          403:
            description: Acesso negado
        """
        from nucleo.api_response import api_error

        fid, mes, ano, err = _portal_api_fid_and_period()
        if err:
            return err
        if fid is None or mes is None or ano is None:
            return api_error(
                "periodo_invalido", "Funcionario ou periodo invalido.", status=400
            )
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return api_error(
                "nao_encontrado", "Funcionario nao encontrado.", status=404
            )
        return jsonify(_build_portal_api_payload(context, view="home"))

    @app.route("/api/portal/mes", methods=["GET"])
    @login_required
    def api_portal_mes() -> ResponseReturnValue:
        """
        Dados do menu Mes do portal (status, espelho, avisos) em JSON.
        ---
        tags:
          - Portal
        parameters:
          - name: mes
            in: query
            type: integer
          - name: ano
            in: query
            type: integer
        responses:
          200:
            description: Payload do menu Mes
        """
        from nucleo.api_response import api_error

        fid, mes, ano, err = _portal_api_fid_and_period()
        if err:
            return err
        if fid is None or mes is None or ano is None:
            return api_error(
                "periodo_invalido", "Funcionario ou periodo invalido.", status=400
            )
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return api_error(
                "nao_encontrado", "Funcionario nao encontrado.", status=404
            )
        return jsonify(_build_portal_api_payload(context, view="mes"))

    @app.route("/api/portal/espelho", methods=["GET"])
    @login_required
    def api_portal_espelho() -> ResponseReturnValue:
        """
        Espelho do mes (dias, totais, ciencia, vales) em JSON.
        ---
        tags:
          - Portal
        parameters:
          - name: mes
            in: query
            type: integer
          - name: ano
            in: query
            type: integer
        responses:
          200:
            description: Espelho completo do periodo
        """
        from nucleo.api_response import api_error
        import modelos.financeiro_model as financeiro_model
        import servicos.jornada_service as jornada_service

        get_ajustes = cast(
            Callable[[int, int, int], list[Record]],
            getattr(financeiro_model, "get_ajustes"),
        )
        get_fechamento = cast(
            Callable[[int, int, int], Record | None],
            getattr(financeiro_model, "get_fechamento"),
        )
        resumo_jornada_funcionario = cast(
            Callable[[int, int, int], Record],
            getattr(jornada_service, "resumo_jornada_funcionario"),
        )

        fid, mes, ano, err = _portal_api_fid_and_period()
        if err:
            return err
        if fid is None or mes is None or ano is None:
            return api_error(
                "periodo_invalido", "Funcionario ou periodo invalido.", status=400
            )
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return api_error(
                "nao_encontrado", "Funcionario nao encontrado.", status=404
            )

        vales = get_vales(fid, mes, ano)
        ajustes = get_ajustes(fid, mes, ano)
        fechamento = get_fechamento(fid, mes, ano) or {}
        assinatura = get_assinatura(fid, mes, ano)
        jornada = resumo_jornada_funcionario(fid, mes, ano)
        dias = _decorated_days(context.get("dias"))
        totais_context = _record(context.get("totais"))
        espelho_resumo: Record = {
            "total_horas": totais_context.get("total") or "00:00",
            "extras": totais_context.get("extras") or "00:00",
            "extras_50": totais_context.get("extras_50") or "00:00",
            "extras_100": totais_context.get("extras_100") or "00:00",
            "faltas": totais_context.get("faltas") or "00:00",
            "valor_final": context.get("valor_final_mes_formatado") or "R$ 0,00",
            "valor_final_num": context.get("valor_final_mes") or 0.0,
            "total_vales": context.get("total_vales_formatado") or "R$ 0,00",
            "total_vales_num": context.get("total_vales") or 0.0,
            "qtd_vales": len(vales),
            "qtd_ajustes": len(ajustes),
            "fechamento_status": fechamento.get("status") or "aberto",
            "jornada": _json_safe(jornada),
        }
        if not context.get("mostrar_valor_mes_portal"):
            espelho_resumo.pop("valor_final", None)
            espelho_resumo.pop("valor_final_num", None)
        dias_out: list[Record] = []
        for d in dias:
            dias_out.append(
                {
                    "data": d.get("data"),
                    "dia": d.get("dia") or d.get("dia_str"),
                    "dia_sem": d.get("dia_sem"),
                    "e1": d.get("e1"),
                    "s1": d.get("s1"),
                    "e2": d.get("e2"),
                    "s2": d.get("s2"),
                    "e3": d.get("e3"),
                    "s3": d.get("s3"),
                    "total": d.get("total"),
                    "total_min": d.get("total_min"),
                    "extras_50": d.get("extras_50"),
                    "extras_100": d.get("extras_100"),
                    "faltas": d.get("faltas"),
                    "status_dia": d.get("status_dia"),
                    "status_key": d.get("status_key"),
                    "marks_text": d.get("marks_text"),
                    "observacao": d.get("observacao") or "",
                    "is_weekend": d.get("is_weekend"),
                    "falta_t1": d.get("falta_t1"),
                    "falta_t2": d.get("falta_t2"),
                    "falta_t3": d.get("falta_t3"),
                }
            )
        return jsonify(
            {
                "ok": True,
                "view": "espelho",
                "funcionario": _record(
                    _build_portal_api_payload(context, view="mes")
                ).get("funcionario"),
                "periodo": {
                    "mes": mes,
                    "ano": ano,
                    "mes_nome": context.get("mes_nome"),
                },
                "resumo": espelho_resumo,
                "espelho_card": _json_safe(context.get("espelho_card") or {}),
                "status_fechamento_card": _json_safe(
                    context.get("status_fechamento_card") or {}
                ),
                "assinatura": _json_safe(
                    {
                        "assinado": bool(assinatura.get("assinado")),
                        "valida": bool(assinatura.get("valida")),
                        "assinado_em": str(assinatura.get("assinado_em") or "")[:19],
                        "assinado_por": assinatura.get("assinado_por") or "",
                        "autenticacao_metodo": assinatura.get("autenticacao_metodo")
                        or "",
                    }
                ),
                "dias": dias_out,
                "vales": _json_safe(vales),
                "ajustes": _json_safe(ajustes),
                "links": {
                    "espelho_html": _record(context.get("espelho_card")).get(
                        "url_espelho"
                    ),
                    "espelho_aceitar": _record(context.get("espelho_card")).get(
                        "url_espelho_aceitar"
                    ),
                    "relatorio": _record(context.get("espelho_card")).get(
                        "url_espelho_relatorio"
                    ),
                    "challenge": f"/api/relatorio/assinatura/{fid}/{mes}/{ano}/challenge",
                    "assinar": f"/api/relatorio/assinatura/{fid}/{mes}/{ano}",
                },
            }
        )

    @app.route("/api/portal/justificativas", methods=["GET", "POST"])
    @login_required
    def api_portal_justificativas() -> ResponseReturnValue:
        """
        Justificativa de ausencia com anexo — somente CLT mensalista.
        Reutiliza justificativas_ponto + fila de aprovacao do Analytics Gestao.
        """
        from nucleo.api_response import api_error, api_ok
        from pathlib import Path
        from werkzeug.utils import secure_filename
        import nucleo.field_crypto as field_crypto
        import re

        raw_fid = _session_value("funcionario_id")
        if not raw_fid:
            return api_error("apenas_funcionario", "Somente o funcionário.", status=403)
        fid = _to_int(raw_fid)
        func = get_funcionario(fid, force_all=True) or {}
        tipo = str(func.get("tipo_pagamento") or "hora").lower()
        if (
            tipo not in ("mensal", "mensalista", "clt")
            or str(func.get("cnpj_terceirizado") or "").strip()
        ):
            return api_error(
                "somente_clt",
                "Justificativas com anexo são só para CLT mensalista. PJ/Horista não usa este fluxo.",
                status=403,
            )

        svc = analytics_service
        hoje = date.today()

        if request.method == "GET":
            mes = request.args.get("mes", type=int) or hoje.month
            ano = request.args.get("ano", type=int) or hoje.year
            items = svc.listar_justificativas(mes, ano, {"funcionario_id": fid})
            return api_ok({"justificativas": _json_safe(items), "somente_clt": True})

        # POST multipart ou JSON
        if request.content_type and "multipart/form-data" in (
            request.content_type or ""
        ):
            payload = dict(request.form)
            arquivo = request.files.get("anexo")
        else:
            payload = _json_object()
            arquivo = None

        data_dia = str(payload.get("data") or "").strip()
        descricao = str(payload.get("descricao") or payload.get("motivo") or "").strip()
        tipo_j = str(payload.get("tipo") or "atestado").strip() or "atestado"
        if not data_dia or len(data_dia) < 8:
            return api_error(
                "data", "Informe a data da ausência (AAAA-MM-DD).", status=400
            )
        if len(descricao) < 5:
            return api_error(
                "descricao", "Descreva o motivo (mínimo 5 caracteres).", status=400
            )

        anexo_path = ""
        if arquivo and arquivo.filename:
            allowed_ext = {
                "pdf",
                "jpg",
                "jpeg",
                "png",
                "webp",
                "heic",
                "doc",
                "docx",
                "xls",
                "xlsx",
                "txt",
            }
            original = secure_filename(arquivo.filename)
            ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
            if ext not in allowed_ext:
                return api_error(
                    "anexo",
                    "Tipo de arquivo não permitido (PDF/imagem/DOC).",
                    status=400,
                )
            base_dir = Path(__file__).resolve().parents[1]
            # Mesma raiz usada no Analytics Gestao
            doc_root = documentacao_root(base_dir)
            decrypt_text = cast(
                Callable[[object], str], getattr(field_crypto, "decrypt_text")
            )
            try:
                nome = (
                    decrypt_text(func.get("nome"))
                    if func.get("nome")
                    else f"func_{fid}"
                )
            except Exception:
                nome = str(func.get("nome") or f"func_{fid}")
            slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", nome)[:40] or f"func_{fid}"
            pasta = doc_root / f"{slug}_{fid}"
            pasta.mkdir(parents=True, exist_ok=True)
            # R-05: nome unico com criacao exclusiva e validacao do formato
            # real do conteudo, e nao apenas da extensao informada.
            from nucleo.anexos_seguranca import (
                AnexoInvalido,
                nome_unico,
                permissao_restrita,
                validar_conteudo,
            )

            try:
                dest = nome_unico(pasta, ext, original)
            except AnexoInvalido as exc:
                return api_error("anexo", str(exc), status=400)
            arquivo.save(str(dest))
            try:
                validar_conteudo(dest, ext)
            except AnexoInvalido as exc:
                try:
                    dest.unlink()
                except OSError:
                    pass
                return api_error("anexo", str(exc), status=400)
            permissao_restrita(dest)
            try:
                anexo_path = str(dest.relative_to(base_dir))
            except ValueError:
                anexo_path = str(dest)

        result = svc.criar_justificativa(
            {
                "funcionario_id": fid,
                "data": data_dia,
                "tipo": tipo_j,
                "descricao": descricao,
                "status": "pendente",
                "anexo_path": anexo_path,
            },
            usuario=_session_str("username", "portal"),
        )
        # O servico pode responder com o registro criado ou com a lista do
        # periodo; ambos os formatos sao aceitos aqui.
        if isinstance(result, dict) and result.get("erro"):
            return api_error("justificativa", str(result["erro"]), status=400)
        import nucleo.database as database
        import servicos.portal_solicitacoes_service as portal_solicitacoes_service

        get_conn_receipt = cast(
            Callable[[], sqlite3.Connection], getattr(database, "get_conn")
        )
        create_receipt = cast(
            Callable[..., Record],
            getattr(portal_solicitacoes_service, "create_receipt"),
        )

        with get_conn_receipt() as receipt_conn:
            created = receipt_conn.execute(
                """
                SELECT id FROM justificativas_ponto
                WHERE funcionario_id=? AND data=? AND criado_por=?
                ORDER BY id DESC LIMIT 1
                """,
                (fid, data_dia, _session_str("username", "portal")),
            ).fetchone()
            receipt = (
                create_receipt(
                    receipt_conn,
                    tipo="justificativa",
                    referencia_id=_to_int(created["id"]),
                    funcionario_id=fid,
                )
                if created
                else {}
            )
            receipt_conn.commit()
        return api_ok(
            {
                "justificativas": _json_safe(result),
                "message": "Justificativa enviada ao RH. Aguarde aprovação.",
                "protocolo": receipt.get("protocolo", ""),
                "comprovante_token": receipt.get("token", ""),
            }
        )

    @app.route("/api/portal/vales/ciencia", methods=["GET", "POST"])
    @login_required
    def api_portal_vales_ciencia() -> ResponseReturnValue:
        """Consulta e registra a ciência individual de cada vale."""
        from nucleo.api_response import api_error, api_ok
        from modelos.ciencia_vales_model import (
            get_ciencia_vales,
            registrar_ciencia_vale,
        )

        raw_fid = _session_value("funcionario_id")
        if not raw_fid:
            return api_error("apenas_funcionario", "Somente o funcionário.", status=403)
        fid = _to_int(raw_fid)
        hoje = date.today()
        if request.method == "GET":
            mes = request.args.get("mes", type=int) or hoje.month
            ano = request.args.get("ano", type=int) or hoje.year
            return api_ok({"ciencia": get_ciencia_vales(fid, mes, ano)})
        payload = _json_object()
        mes = _to_int(payload.get("mes"), hoje.month)
        ano = _to_int(payload.get("ano"), hoje.year)
        vale_id = _to_int(payload.get("vale_id"))
        if vale_id <= 0:
            return api_error("vale_id", "Informe o vale que está sendo aceito.", status=400)
        if not payload.get("aceito") in (True, 1, "1", "true", "True", "sim", "on"):
            return api_error("termo", "Confirme a ciência deste vale.", status=400)
        try:
            item = registrar_ciencia_vale(
                fid,
                vale_id,
                mes,
                ano,
                assinado_por=session.get("username") or "",
                termo_versao=str(payload.get("termo_versao") or "vale-2.0"),
                observacao=str(payload.get("observacao") or "Ciência individual no portal"),
            )
        except ValueError as exc:
            return api_error("validacao", str(exc), status=400)
        return api_ok({"ciencia": item, "message": "Ciência deste vale registrada."})

    @app.route("/api/portal/banco-horas", methods=["GET"])
    @login_required
    def api_portal_banco_horas() -> ResponseReturnValue:
        """
        Banco de horas do colaborador (saldo acumulado, validade CLT, extrato).
        So retorna dados se banco_horas_ativo no cadastro.
        ---
        tags:
          - Portal
        parameters:
          - name: mes
            in: query
            type: integer
          - name: ano
            in: query
            type: integer
        responses:
          200:
            description: Extrato e saldo do banco de horas
        """
        from nucleo.api_response import api_error, api_ok
        from servicos.banco_horas_service import calcular_banco_horas

        fid, mes, ano, err = _portal_api_fid_and_period()
        if err:
            return err
        if fid is None or mes is None or ano is None:
            return api_error(
                "sessao_invalida",
                "Nao foi possivel determinar funcionario e periodo.",
                status=401,
            )
        data = calcular_banco_horas(fid, mes, ano)
        if not data.get("ativo"):
            return api_ok(
                {
                    "ativo": False,
                    "message": "Banco de horas não está ativo para este funcionário.",
                    "politica": data.get("politica"),
                }
            )
        return api_ok({"banco_horas": _json_safe(data)})

    @app.route("/api/portal/perfil", methods=["GET"])
    @login_required
    def api_portal_perfil() -> ResponseReturnValue:
        """
        Perfil somente leitura do funcionario logado (historico, vales, projecao).
        ---
        tags:
          - Portal
        responses:
          200:
            description: Perfil e historico anual
        """
        from nucleo.api_response import api_error

        fid, mes, ano, err = _portal_api_fid_and_period()
        if err:
            return err
        if fid is None:
            return api_error(
                "sessao_invalida", "Funcionario do portal invalido.", status=401
            )
        profile = _build_profile_readonly_context(fid)
        if not profile:
            return api_error(
                "nao_encontrado", "Funcionario nao encontrado.", status=404
            )
        func = _record(profile.get("func"))
        func_pub: Record = {
            "id": func.get("id"),
            "nome": func.get("nome"),
            "cargo": func.get("cargo"),
            "departamento": func.get("departamento") or func.get("setor"),
            "status": func.get("status"),
            "tipo_pagamento": func.get("tipo_pagamento"),
            "data_admissao": func.get("data_admissao"),
            "relogio_id": func.get("relogio_id"),
            "cpf": func.get("cpf"),  # ja mascarado/criptografado conforme model
            "cnpj_terceirizado": func.get("cnpj_terceirizado"),
            "pix": func.get("pix"),
            "valor_hora": func.get("valor_hora"),
            "salario_mensal": func.get("salario_mensal"),
            "carga_horaria": func.get("carga_horaria"),
            "carga_horaria_mensal": func.get("carga_horaria_mensal"),
            "assinatura_digital_ativa": _to_int(
                func.get("assinatura_digital_ativa")
            ),
            "banco_horas_ativo": _to_int(func.get("banco_horas_ativo")),
        }
        return jsonify(
            {
                "ok": True,
                "view": "perfil",
                "ano_atual": profile.get("ano_atual"),
                "periodo_ref": {"mes": mes, "ano": ano},
                "funcionario": _json_safe(func_pub),
                "historico": _json_safe(profile.get("historico") or []),
                "vales_por_mes": _json_safe(profile.get("vales_por_mes") or []),
                "projecao_pagamento": _json_safe(profile.get("projecao_pagamento")),
            }
        )

    @app.route("/api/portal/onboarding", methods=["GET", "POST"])
    @login_required
    def api_portal_onboarding() -> ResponseReturnValue:
        """Consulta ou registra a decisao do guia de primeira entrada."""
        from nucleo.api_response import api_error, api_ok
        from modelos.portal_onboarding_model import (
            obter_estado_onboarding,
            registrar_decisao_onboarding,
        )

        fid, username, identity_error = _portal_api_identity()
        if identity_error:
            return identity_error
        if fid is None or username is None:
            return api_error(
                "sessao_invalida",
                "Nao foi possivel determinar a identidade do portal.",
                status=401,
            )

        if request.method == "GET":
            return api_ok({"onboarding": obter_estado_onboarding(username, fid)})

        payload = _json_object()
        action = str(payload.get("acao") or "").strip().lower()
        status_por_acao = {"concluir": "concluido", "pular": "pulado"}
        status = status_por_acao.get(action)
        if not status:
            return api_error(
                "acao_invalida",
                "Use a acao concluir ou pular.",
                status=400,
            )
        try:
            row = registrar_decisao_onboarding(username, fid, status)
        except ValueError as exc:
            return api_error("dados_invalidos", str(exc), status=400)

        log_acao(
            username,
            "PORTAL_ONBOARDING_" + status.upper(),
            "portal_onboarding",
            registro_id=row.get("id"),
            detalhes={
                "funcionario_id": int(fid),
                "status": status,
            },
        )
        return api_ok({"onboarding": obter_estado_onboarding(username, fid)})

    @app.route("/api/portal/push/vapid-public", methods=["GET"])
    @login_required
    def api_portal_push_vapid_public() -> ResponseReturnValue:
        from servicos.push_notification_service import get_vapid_public_key

        return jsonify({"ok": True, "publicKey": get_vapid_public_key()})

    @app.route("/api/portal/push/subscribe", methods=["POST"])
    @login_required
    def api_portal_push_subscribe() -> ResponseReturnValue:
        from servicos.push_notification_service import save_subscription

        payload = _json_object()
        endpoint = str(payload.get("endpoint") or "")
        keys = _record(payload.get("keys"))
        raw_funcionario_id = _session_value("funcionario_id")
        try:
            sub_id = save_subscription(
                username=_session_str("username"),
                funcionario_id=(
                    _to_int(raw_funcionario_id) if raw_funcionario_id else None
                ),
                endpoint=endpoint,
                p256dh=str(keys.get("p256dh") or ""),
                auth=str(keys.get("auth") or ""),
                user_agent=request.headers.get("User-Agent", ""),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"ok": True, "id": sub_id})

    @app.route("/api/portal/push/unsubscribe", methods=["POST"])
    @login_required
    def api_portal_push_unsubscribe() -> ResponseReturnValue:
        from servicos.push_notification_service import remove_subscription

        payload = _json_object()
        ok = remove_subscription(
            str(payload.get("endpoint") or ""),
            username=_session_str("username"),
        )
        return jsonify({"ok": ok})

    @app.route("/api/portal/notificacoes", methods=["GET"])
    @login_required
    def api_portal_notificacoes() -> ResponseReturnValue:
        from servicos.push_notification_service import listar_notificacoes_portal

        fid = _session_value("funcionario_id")
        items = listar_notificacoes_portal(
            funcionario_id=_to_int(fid) if fid else None,
            username=_session_str("username"),
            apenas_nao_lidas=request.args.get("nao_lidas") in ("1", "true", "yes"),
        )
        return jsonify({"ok": True, "notificacoes": items})

    @app.route("/api/portal/notificacoes/<int:nid>/lida", methods=["POST"])
    @login_required
    def api_portal_notificacao_lida(nid: int) -> ResponseReturnValue:
        from servicos.push_notification_service import marcar_notificacao_lida

        fid = session.get("funcionario_id")
        ok = marcar_notificacao_lida(
            nid,
            funcionario_id=int(fid) if fid else None,
            username=session.get("username") or "",
        )
        return jsonify({"ok": ok})

    @app.route("/api/portal/espelho/contestar", methods=["POST"])
    @login_required
    def api_portal_espelho_contestar() -> ResponseReturnValue:
        from modelos.contestacao_model import criar_contestacao

        payload = _json_object()
        raw_fid = _session_value("funcionario_id")
        if not raw_fid:
            return (
                jsonify({"error": "Somente funcionarios podem contestar o espelho."}),
                403,
            )
        try:
            mes = _to_int(payload.get("mes"))
            ano = _to_int(payload.get("ano"))
            item = criar_contestacao(
                _to_int(raw_fid),
                mes,
                ano,
                str(payload.get("motivo") or ""),
                criado_por=_session_str("username"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"ok": True, "contestacao": item})

    @app.route("/api/portal/espelho/contestacoes", methods=["GET"])
    @login_required
    def api_portal_espelho_contestacoes() -> ResponseReturnValue:
        from modelos.contestacao_model import listar_contestacoes

        raw_fid = _session_value("funcionario_id")
        if not raw_fid:
            return access_denied()
        items = listar_contestacoes(
            funcionario_id=_to_int(raw_fid),
            mes=request.args.get("mes", type=int),
            ano=request.args.get("ano", type=int),
        )
        return jsonify({"ok": True, "contestacoes": items})

    @app.route("/api/portal/avisos", methods=["GET"])
    @login_required
    def api_portal_avisos() -> ResponseReturnValue:
        from modelos.avisos_rh_model import listar_avisos

        fid = session.get("funcionario_id")
        return jsonify(
            {
                "ok": True,
                "avisos": listar_avisos(
                    apenas_ativos=True,
                    limit=30,
                    funcionario_id=int(fid) if fid else None,
                    para_portal=True,
                ),
            }
        )

    def _can_manage_avisos_portal() -> bool:
        return (
            is_admin()
            or has_permission("config.manage")
            or has_permission("funcionarios.manage")
        )

    def _notificar_aviso_portal(item: Record) -> None:
        try:
            import servicos.push_notification_service as push_notification_service

            notify_funcionario = cast(
                Callable[..., Record],
                getattr(push_notification_service, "notify_funcionario"),
            )
            titulo = str(item.get("titulo") or "Aviso do RH")
            corpo = str(item.get("corpo") or "")
            url = "/app/funcionario/mes"
            meta: Record = {
                "aviso_id": _to_int(item.get("id")),
                "destinatario": item.get("destinatario") or "todos",
            }
            if item.get("destinatario") == "funcionario" and item.get("funcionario_id"):
                result = notify_funcionario(
                    _to_int(item["funcionario_id"]),
                    tipo="aviso_rh",
                    titulo=titulo,
                    corpo=corpo,
                    url=url,
                    meta=meta,
                )
                logger.info(
                    "Push aviso individual fid=%s notif=%s push_sent=%s subs=%s",
                    item.get("funcionario_id"),
                    result.get("notif_id"),
                    result.get("push_sent"),
                    result.get("subscriptions"),
                )
                return
            for func in get_funcionarios(apenas_ativos=True, force_all=True):
                try:
                    notify_funcionario(
                        _to_int(func["id"]),
                        tipo="aviso_rh",
                        titulo=titulo,
                        corpo=corpo,
                        url=url,
                        meta=meta,
                    )
                except Exception:
                    pass
        except Exception:
            logger.exception("Falha ao notificar aviso do portal")

    @app.route("/avisos-portal")
    @login_required
    def avisos_portal_page() -> ResponseReturnValue:
        if is_portal_employee():
            return redirect_to_portal()
        if not _can_manage_avisos_portal():
            return access_denied()
        return render_template("avisos_portal.html", active="avisos_portal")

    @app.route("/api/avisos-portal", methods=["GET", "POST"])
    @login_required
    def api_avisos_portal_admin() -> ResponseReturnValue:
        from modelos.avisos_rh_model import listar_avisos, criar_aviso

        if is_portal_employee():
            return access_denied()
        if not _can_manage_avisos_portal():
            return access_denied()
        if request.method == "GET":
            return jsonify(
                {"ok": True, "avisos": listar_avisos(apenas_ativos=False, limit=100)}
            )
        payload = _json_object()
        try:
            item = criar_aviso(
                str(payload.get("titulo") or ""),
                str(payload.get("corpo") or ""),
                criado_por=_session_str("username"),
                ativo=bool(payload.get("ativo", True)),
                data_inicio=str(payload.get("data_inicio") or ""),
                data_fim=str(payload.get("data_fim") or ""),
                funcionario_id=(
                    _to_int(payload.get("funcionario_id"))
                    if payload.get("funcionario_id")
                    else None
                ),
                destinatario=str(payload.get("destinatario") or "todos"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        log_acao(
            _session_str("username", "system"),
            "AVISO_PORTAL_CRIADO",
            "avisos_portal",
            registro_id=item.get("id"),
            detalhes={
                "titulo": item.get("titulo"),
                "destinatario": item.get("destinatario"),
                "funcionario_id": item.get("funcionario_id"),
            },
        )
        _notificar_aviso_portal(item)
        try:
            from servicos.system_events_service import emit_event

            emit_event(
                "aviso_rh",
                titulo=item.get("titulo") or "Aviso do RH",
                payload={
                    "aviso_id": item.get("id"),
                    "destinatario": item.get("destinatario"),
                    "funcionario_id": item.get("funcionario_id"),
                },
                usuario=session.get("username") or "",
                funcionario_id=item.get("funcionario_id"),
                origem="admin",
            )
        except Exception:
            pass
        return jsonify({"ok": True, "aviso": item})

    @app.route("/api/avisos-portal/<int:aid>", methods=["PUT", "DELETE"])
    @login_required
    def api_avisos_portal_item(aid: int) -> ResponseReturnValue:
        from modelos.avisos_rh_model import atualizar_aviso, excluir_aviso

        if is_portal_employee():
            return access_denied()
        if not _can_manage_avisos_portal():
            return access_denied()
        if request.method == "DELETE":
            # excluir_aviso ja limpa a caixa (meta + titulo + orfaos)
            ok = excluir_aviso(aid)
            if ok:
                log_acao(
                    _session_str("username", "system"),
                    "AVISO_PORTAL_EXCLUIDO",
                    "avisos_portal",
                    registro_id=aid,
                )
            return jsonify({"ok": ok})
        payload = _json_object()
        try:
            item = atualizar_aviso(
                aid,
                titulo=_optional_str(payload, "titulo"),
                corpo=_optional_str(payload, "corpo"),
                ativo=_optional_bool(payload, "ativo"),
                data_inicio=_optional_str(payload, "data_inicio"),
                data_fim=_optional_str(payload, "data_fim"),
                funcionario_id=_optional_int(payload, "funcionario_id"),
                destinatario=_optional_str(payload, "destinatario"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        # Se desativou o aviso, remove da caixa de notificacoes do portal
        if "ativo" in payload and not payload.get("ativo"):
            try:
                from servicos.push_notification_service import (
                    excluir_notificacoes_por_aviso,
                    excluir_notificacoes_aviso_por_titulo,
                    purgar_notificacoes_aviso_orfaos,
                )

                excluir_notificacoes_por_aviso(aid)
                excluir_notificacoes_aviso_por_titulo(
                    item.get("titulo") or "",
                    funcionario_id=None,
                    corpo=item.get("corpo") or "",
                )
                purgar_notificacoes_aviso_orfaos()
            except Exception:
                logger.exception(
                    "Falha ao limpar notificacoes ao desativar aviso %s", aid
                )
        log_acao(
            _session_str("username", "system"),
            "AVISO_PORTAL_ATUALIZADO",
            "avisos_portal",
            registro_id=aid,
            detalhes={
                "titulo": item.get("titulo"),
                "ativo": item.get("ativo"),
                "destinatario": item.get("destinatario"),
            },
        )
        return jsonify({"ok": True, "aviso": item})

    @app.route("/app/funcionario")
    @login_required
    def funcionario_app_home() -> ResponseReturnValue:
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("funcionario_app_login"))
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return "Período inválido", 400
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return "Funcionário não encontrado", 404
        return render_template(
            "funcionario_app_home.html",
            active="portal_funcionario",
            app_active="home",
            **context,
        )

    @app.route("/app/funcionario/mes")
    @login_required
    def funcionario_app_mes() -> ResponseReturnValue:
        """Tela do MVP: status do mes, espelho/ciencia, contestacao e avisos."""
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("funcionario_app_login"))
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return "Período inválido", 400
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return "Funcionário não encontrado", 404
        return render_template(
            "funcionario_app_mes.html",
            active="portal_funcionario",
            app_active="mes",
            **context,
        )

    @app.route("/app/funcionario/preferencias")
    @login_required
    def funcionario_app_preferencias() -> ResponseReturnValue:
        """Tema, push e sessoes ativas no portal do funcionario."""
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("funcionario_app_login"))
        hoje = date.today()
        context = _build_funcionario_app_context(fid, hoje.month, hoje.year)
        if not context:
            return "Funcionário não encontrado", 404
        import servicos.android_apk_service as android_apk_service

        android_apk_info = cast(
            Callable[[str], Record],
            getattr(android_apk_service, "android_apk_info"),
        )
        android_apk_portal = android_apk_info("portal")
        installed_version = _session_str("portal_apk_version")
        try:
            installed_version_code = _to_int(
                _session_value("portal_apk_version_code")
            )
        except (TypeError, ValueError):
            installed_version_code = 0
        portal_apk_status = _portal_apk_preference_status(
            android_apk_portal,
            installed_version,
            installed_version_code,
        )
        return render_template(
            "funcionario_app_preferencias.html",
            active="portal_funcionario",
            app_active="preferencias",
            android_apk_portal=android_apk_portal,
            portal_apk_status=portal_apk_status,
            **context,
        )

    @app.route("/app/funcionario/apk/android/download")
    @login_required
    def funcionario_app_apk_android_download() -> ResponseReturnValue:
        from flask import send_file
        import servicos.android_apk_service as android_apk_service

        android_apk_info = cast(
            Callable[[str], Record],
            getattr(android_apk_service, "android_apk_info"),
        )
        apk = android_apk_info("portal")
        if not apk["available"]:
            return "APK Android não encontrado", 404
        response = send_file(
            str(apk["path"]),
            as_attachment=True,
            download_name=str(apk["filename"]),
            mimetype="application/vnd.android.package-archive",
            conditional=True,
        )
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
        response.headers["X-APK-Version"] = str(apk["version"])
        response.headers["X-APK-Version-Code"] = str(apk["version_code"])
        response.headers["X-APK-SHA256"] = str(apk["sha256"])
        return response

    @app.route("/app/funcionario/contestacoes")
    @login_required
    def funcionario_app_contestacoes() -> ResponseReturnValue:
        """Historico completo de contestacoes do colaborador."""
        from modelos.contestacao_model import get_contestacao, listar_contestacoes

        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("funcionario_app_login"))
        hoje = date.today()
        context = _build_funcionario_app_context(fid, hoje.month, hoje.year)
        if not context:
            return "Funcionário não encontrado", 404

        ano_filtro = request.args.get("ano", type=int)
        status_filtro = (request.args.get("status") or "").strip() or None
        detalhe_id = request.args.get("id", type=int)

        items = listar_contestacoes(
            funcionario_id=int(fid),
            ano=ano_filtro,
            status=status_filtro,
            limit=200,
        )
        detalhe = get_contestacao(detalhe_id) if detalhe_id else None
        if detalhe and int(detalhe.get("funcionario_id") or 0) != int(fid):
            detalhe = None

        anos_disp = sorted(
            {int(i.get("ano") or 0) for i in items if i.get("ano")},
            reverse=True,
        )
        if hoje.year not in anos_disp:
            anos_disp.insert(0, hoje.year)

        return render_template(
            "funcionario_app_contestacoes.html",
            active="portal_funcionario",
            app_active="mes",
            contestacoes_lista=items,
            contestacao_detalhe=detalhe,
            filtro_ano=ano_filtro,
            filtro_status=status_filtro or "",
            anos_disponiveis=anos_disp,
            **context,
        )

    @app.route("/api/portal/contestacoes", methods=["GET"])
    @login_required
    def api_portal_contestacoes_historico() -> ResponseReturnValue:
        """Historico de contestacoes do funcionario logado."""
        from nucleo.api_response import api_error, api_ok
        from modelos.contestacao_model import get_contestacao, listar_contestacoes

        raw_fid = _session_value("funcionario_id")
        if not raw_fid:
            return api_error(
                "apenas_funcionario",
                "Somente o funcionário acessa o histórico.",
                status=403,
            )
        ano = request.args.get("ano", type=int)
        status = (request.args.get("status") or "").strip() or None
        cid = request.args.get("id", type=int)
        if cid:
            item = get_contestacao(cid)
            if not item or _to_int(item.get("funcionario_id")) != _to_int(raw_fid):
                return api_error(
                    "nao_encontrado", "Contestação não encontrada.", status=404
                )
            return api_ok({"contestacao": _json_safe(item)})
        items = listar_contestacoes(
            funcionario_id=_to_int(raw_fid),
            ano=ano,
            status=status,
            limit=min(request.args.get("limit", default=100, type=int) or 100, 200),
        )
        return api_ok({"contestacoes": _json_safe(items), "total": len(items)})

    @app.route("/app/funcionario/espelho")
    @login_required
    def funcionario_app_espelho() -> ResponseReturnValue:
        """Espelho dentro do portal/APK (mesma WebView = camera liberada)."""
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("funcionario_app_login"))
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return "Período inválido", 400
        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return "Funcionário não encontrado", 404

        import modelos.financeiro_model as financeiro_model
        import servicos.jornada_service as jornada_service

        get_ajustes = cast(
            Callable[[int, int, int], list[Record]],
            getattr(financeiro_model, "get_ajustes"),
        )
        get_fechamento = cast(
            Callable[[int, int, int], Record | None],
            getattr(financeiro_model, "get_fechamento"),
        )
        resumo_jornada_funcionario = cast(
            Callable[[int, int, int], Record],
            getattr(jornada_service, "resumo_jornada_funcionario"),
        )

        days = _decorated_days(context.get("dias"))
        vales = get_vales(fid, mes, ano)
        ajustes = get_ajustes(fid, mes, ano)
        fechamento = get_fechamento(fid, mes, ano)
        assinatura = get_assinatura(fid, mes, ano)
        jornada = resumo_jornada_funcionario(fid, mes, ano)
        totais_context = _record(context.get("totais"))
        espelho_resumo: Record = {
            "total_horas": totais_context.get("total") or "00:00",
            "extras": totais_context.get("extras") or "00:00",
            "valor_final": context.get("valor_final_mes_formatado") or "R$ 0,00",
            "total_vales": context.get("total_vales_formatado") or "R$ 0,00",
            "qtd_vales": len(vales),
            "qtd_ajustes": len(ajustes),
            "fechamento_status": (fechamento or {}).get("status") or "aberto",
            "jornada": jornada or {},
        }
        from servicos.termo_ciencia_service import get_termo_ciencia

        return render_template(
            "funcionario_app_espelho.html",
            active="portal_funcionario",
            app_active="mes",
            days=days,
            vales=vales,
            ajustes=ajustes,
            assinatura=assinatura,
            espelho_resumo=espelho_resumo,
            termo_ciencia=get_termo_ciencia(),
            auto_aceitar=request.args.get("aceitar") in ("1", "true", "yes"),
            **context,
        )

    @app.route("/app/funcionario/perfil")
    @login_required
    def funcionario_app_perfil() -> ResponseReturnValue:
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("funcionario_app_login"))
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return "Período inválido", 400
        context = _build_funcionario_app_context(fid, mes, ano)
        profile_context = _build_profile_readonly_context(fid)
        if not context:
            return "Funcionário não encontrado", 404
        if not profile_context:
            return "Funcionário não encontrado", 404
        context.update(profile_context)
        import servicos.portal_solicitacoes_service as portal_solicitacoes_service
        import time as _time

        build_portal_hub = cast(
            Callable[[int], Record],
            getattr(portal_solicitacoes_service, "build_portal_hub"),
        )
        get_employee_contact_data = cast(
            Callable[[int], Record],
            getattr(portal_solicitacoes_service, "get_employee_contact_data"),
        )
        context["portal_hub"] = build_portal_hub(fid)
        context["privacy_unlocked"] = (
            _to_float(_session_value("portal_private_until")) > _time.time()
        )
        context["dados_cadastrais"] = (
            get_employee_contact_data(fid) if context["privacy_unlocked"] else None
        )
        return render_template(
            "funcionario_app_perfil.html",
            active="portal_funcionario",
            app_active="perfil",
            **context,
        )

    @app.route("/comprovante/<token>")
    def portal_comprovante_publico(token: str) -> ResponseReturnValue:
        """Comprovante mínimo: confirma existência sem revelar dados pessoais."""
        import servicos.portal_solicitacoes_service as portal_solicitacoes_service

        verify_receipt = cast(
            Callable[[str], Record | None],
            getattr(portal_solicitacoes_service, "verify_receipt"),
        )
        receipt = verify_receipt(token)
        return render_template(
            "portal_comprovante.html",
            comprovante=receipt,
            token=token if receipt else "",
        ), (200 if receipt else 404)

    @app.route("/app/funcionario/ponto")
    @app.route("/meu-ponto")
    @login_required
    def meu_ponto_mobile() -> ResponseReturnValue:
        requested_fid = request.args.get("fid", type=int)
        fid, denied = _resolve_funcionario_app_fid(requested_fid)
        if denied:
            return denied
        if not fid:
            return redirect(url_for("funcionario_app_login"))

        hoje = date.today()
        mes = request.args.get("mes", hoje.month, type=int)
        ano = request.args.get("ano", hoje.year, type=int)
        if mes < 1 or mes > 12 or ano < 2000 or ano > 2100:
            return redirect(
                url_for("meu_ponto_mobile", fid=fid, mes=hoje.month, ano=hoje.year)
            )

        context = _build_funcionario_app_context(fid, mes, ano)
        if not context:
            return "Funcionário não encontrado", 404
        return render_template(
            "app_funcionario_ponto.html",
            active="portal_funcionario",
            app_active="ponto",
            **context,
        )

    @app.route("/app/funcionario/bater-ponto")
    @login_required
    def funcionario_app_bater_ponto() -> ResponseReturnValue:
        if not is_portal_employee() or not has_current_permission(PORTAL_PONTO_PERMISSION):
            return access_denied(
                "Bater ponto pelo portal não está habilitado para este usuário",
                detail="Solicite ao RH/Admin a permissão Bater ponto pelo portal.",
                error_code="portal_ponto_nao_habilitado",
            )
        return redirect(url_for("tablet_ponto", origem="portal"))

    @app.route("/perfil/<int:fid>")
    @login_required
    def perfil_funcionario(fid: int) -> ResponseReturnValue:
        """Página de perfil do funcionário"""
        # Verificar permissão
        if not _can_manage_funcionarios() and session.get("funcionario_id") != fid:
            return access_denied()

        profile_context = _build_profile_readonly_context(fid)
        if not profile_context:
            return "Funcionário não encontrado", 404

        return render_template(
            "perfil.html",
            active=(
                "portal_funcionario" if request.args.get("portal") else "funcionarios"
            ),
            portal_mode=bool(request.args.get("portal")),
            **profile_context,
        )

    @app.route("/api/funcionarios_list")
    @app.route("/api/funcionarios", methods=["GET"])
    @login_required
    def api_funcionarios_get() -> ResponseReturnValue:
        if not (_can_manage_funcionarios() or has_permission("permissions.manage")):
            fid = session.get("funcionario_id")
            if not fid or not _is_employee_self_access():
                return jsonify([])
            func = get_funcionario(fid)
            return jsonify([dict(func)]) if func else jsonify([])
        # Padrao: so ativos (selects de vale/aviso/etc).
        # Para tela de cadastro com toggle de inativos: ?todos=1 ou ?apenas_ativos=0
        raw = (request.args.get("apenas_ativos") or "1").strip().lower()
        todos = (request.args.get("todos") or "").strip().lower() in (
            "1",
            "true",
            "yes",
        )
        apenas_ativos = (not todos) and raw not in ("0", "false", "no", "todos")
        return jsonify(
            rows_to_list(get_funcionarios(apenas_ativos=apenas_ativos, force_all=True))
        )

    @app.route("/api/banco-horas/politica", methods=["GET", "PUT"])
    @app.route("/api/v1/configuracao/time-bank-policy", methods=["GET", "PUT"])
    @login_required
    def api_banco_horas_politica() -> ResponseReturnValue:
        """Politica de banco de horas da empresa (prazos CLT art. 59)."""
        from nucleo.api_response import api_error, api_ok
        from servicos.banco_horas_service import (
            get_politica_banco_horas,
            save_politica_banco_horas,
        )

        if not (
            _can_manage_funcionarios() or has_permission("config.manage") or is_admin()
        ):
            return access_denied()
        if request.method == "GET":
            return api_ok({"politica": get_politica_banco_horas()})
        data = _json_object()
        try:
            pol = save_politica_banco_horas(
                tipo_acordo=str(data.get("tipo_acordo") or "individual"),
                validade_meses=_optional_int(data, "validade_meses"),
                observacao=str(data.get("observacao") or ""),
                atualizado_por=_session_str("username"),
            )
        except ValueError as exc:
            return api_error("validacao", str(exc), status=400)
        return api_ok(
            {"politica": pol, "message": "Política de banco de horas atualizada."}
        )

    @app.route("/api/funcionarios/<int:fid>/banco-horas", methods=["GET"])
    @login_required
    def api_funcionario_banco_horas(fid: int) -> ResponseReturnValue:
        from nucleo.api_response import api_error, api_ok
        from servicos.banco_horas_service import calcular_banco_horas

        if not _can_manage_funcionarios():
            sess_fid = session.get("funcionario_id")
            if not sess_fid or int(sess_fid) != int(fid):
                return access_denied()
        hoje = date.today()
        mes = request.args.get("mes", default=hoje.month, type=int)
        ano = request.args.get("ano", default=hoje.year, type=int)
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100:
            return api_error("periodo_invalido", "Período inválido.", status=400)
        data = calcular_banco_horas(fid, mes, ano, force_all=True)
        return api_ok({"banco_horas": _json_safe(data)})

    @app.route("/api/funcionarios/<int:fid>/banco-horas/ajustes", methods=["POST"])
    @login_required
    def api_funcionario_banco_horas_ajuste(fid: int) -> ResponseReturnValue:
        """Ajuste manual do RH (compensacao, pagamento, correcao)."""
        from nucleo.api_response import api_error, api_ok
        from servicos.banco_horas_service import add_ajuste

        if not _can_manage_funcionarios():
            return access_denied()
        payload = _json_object()
        try:
            item = add_ajuste(
                fid,
                mes=_to_int(payload.get("mes")),
                ano=_to_int(payload.get("ano")),
                minutos=_to_int(payload.get("minutos")),
                tipo=str(payload.get("tipo") or "ajuste_rh"),
                descricao=str(payload.get("descricao") or ""),
                criado_por=_session_str("username"),
            )
        except (TypeError, ValueError) as exc:
            return api_error("validacao", str(exc), status=400)
        except PermissionError as exc:
            return api_error("escopo_negado", str(exc), status=403)
        return api_ok({"ajuste": item, "message": "Ajuste lançado no banco de horas."})

    @app.route("/api/funcionarios/<int:fid>/timeline", methods=["GET"])
    @login_required
    def api_funcionario_timeline(fid: int) -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        hoje = date.today()
        mes = request.args.get("mes", type=int)
        ano = request.args.get("ano", type=int)
        limite = request.args.get("limite", 120, type=int)
        limite_meses = request.args.get("limite_meses", 1, type=int)
        if (mes is None) != (ano is None):
            return (
                jsonify(
                    {"error": "Informe mês e ano juntos ou deixe ambos em branco."}
                ),
                400,
            )
        if mes is not None and ano is not None and (
            mes < 1 or mes > 12 or ano < 2000 or ano > 2100
        ):
            return jsonify({"error": "Período inválido."}), 400
        limite_meses = max(1, min(limite_meses or 1, 24))
        dados = timeline_service.obter_timeline_funcionario(
            fid,
            mes=mes,
            ano=ano or hoje.year,
            limite=limite,
            limite_meses=limite_meses,
        )
        if dados is None:
            return jsonify({"error": "Funcionário não encontrado"}), 404
        return jsonify(dados)

    @app.route("/api/funcionarios", methods=["POST"])
    @login_required
    def api_funcionarios_post() -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        d = _record(cast(object, request.json))
        if d.get("login_username") and d.get("login_password"):
            requested_login_role = d.get("login_role") or "padrao"
            if not can_change_privileged_role(None, requested_login_role):
                return deny_privilege_change(
                    "employee_create_login",
                    requested_role=requested_login_role,
                )
        cpf = str(d.get("cpf") or "")
        cnpj_terceirizado = str(d.get("cnpj_terceirizado") or "")
        if cpf and not validar_cpf(cpf):
            return jsonify({"error": "CPF inválido."}), 400
        if cnpj_terceirizado and not validar_cnpj(cnpj_terceirizado):
            return jsonify({"error": "CNPJ inválido."}), 400
        departamento = _get_departamento(d)
        fid = add_funcionario(
            str(d.get("nome") or ""),
            cpf,
            cnpj_terceirizado,
            str(d.get("pix") or ""),
            str(d.get("cargo") or ""),
            _to_float(d.get("valor_hora")),
            str(d.get("data_admissao") or ""),
            str(d.get("status") or "Ativo"),
            str(d.get("tipo_pagamento") or "hora"),
            _to_float(d.get("salario_mensal")),
            _to_float(d.get("carga_horaria"), 8.75),
            _to_float(d.get("carga_horaria_mensal"), 220.0),
            departamento,
            str(d.get("relogio_id") or "") or None,
            _to_int(d.get("assinatura_digital_ativa")),
            _to_int(d.get("banco_horas_ativo")),
        )
        log_acao(
            _session_str("username", "desconhecido"),
            "INSERT",
            "funcionarios",
            registro_id=fid,
            detalhes={
                "funcionario_id": fid,
                "campos": campos_auditoria_funcionario,
                "campos_sensiveis": sorted(campos_sensiveis_funcionario),
            },
        )
        aviso = None
        if d.get("login_username") and d.get("login_password"):
            try:
                add_usuario(
                    str(d["login_username"]),
                    str(d["login_password"]),
                    str(d.get("login_role") or "padrao"),
                    fid,
                    actor=_session_str("username", "system"),
                    must_change_password=False,
                )
            except PasswordPolicyError as e:
                aviso = f"Funcionário salvo, mas login não pôde ser criado: {e}"
            except Exception as e:
                logger.error(
                    "Erro ao criar login do funcionário %d: %s\n%s",
                    fid,
                    str(e),
                    traceback.format_exc(),
                )
                aviso = "Funcionário salvo, mas login não pôde ser criado."
        foto_info = None
        foto_error = None
        try:
            if d.get("foto_remover"):
                excluir_foto_funcionario(fid)
            elif d.get("foto_data_url"):
                foto_info = salvar_foto_funcionario(
                    fid, str(d.get("foto_data_url") or "")
                )
                from servicos.tablet_piloto_service import (
                    sincronizar_biometria_com_foto_funcionario,
                )

                sincronizar_biometria_com_foto_funcionario(
                    fid, d.get("foto_data_url")
                )
        except ValueError as exc:
            foto_error = str(exc)
        except Exception as exc:
            logger.error("Erro ao salvar foto do funcionario %s: %s", fid, exc)
            foto_error = "Nao foi possivel salvar a foto do funcionario."
        _enqueue_employee_refresh("employee_create")
        payload: Record = {"ok": True, "id": fid}
        if aviso:
            payload["aviso"] = aviso
        if foto_info:
            payload["foto"] = foto_info
        if foto_error:
            payload["foto_error"] = foto_error
            if not aviso:
                payload["aviso"] = (
                    f"Funcionário salvo, mas a foto não foi atualizada: {foto_error}"
                )
        return jsonify(payload)

    @app.route("/api/funcionarios", methods=["PUT"])
    @login_required
    def api_funcionarios_put() -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        d = _record(cast(object, request.json))
        if d.get("edit_login_id") and d.get("edit_login_username"):
            login_id = _to_int(d["edit_login_id"])
            current_login = get_usuario_by_id(login_id)
            requested_login_role = d.get("edit_login_role") or "padrao"
            if current_login and not can_change_privileged_role(
                current_login.get("role"), requested_login_role
            ):
                return deny_privilege_change(
                    "employee_update_login",
                    target_user_id=login_id,
                    current_role=current_login.get("role"),
                    requested_role=requested_login_role,
                )
        elif d.get("login_username") and d.get("login_password"):
            requested_login_role = d.get("login_role") or "padrao"
            if not can_change_privileged_role(None, requested_login_role):
                return deny_privilege_change(
                    "employee_create_login",
                    requested_role=requested_login_role,
                )
        cpf = str(d.get("cpf") or "")
        if cpf and not validar_cpf(cpf):
            return jsonify({"error": "CPF inválido."}), 400
        fid = _to_int(d["id"])
        departamento = _get_departamento(d)
        antes = get_funcionario(fid)
        nome = str(d.get("nome") or "")
        cnpj_terceirizado = str(d.get("cnpj_terceirizado") or "")
        pix = str(d.get("pix") or "")
        cargo = str(d.get("cargo") or "")
        valor_hora = _to_float(d.get("valor_hora"))
        data_admissao = str(d.get("data_admissao") or "")
        status_funcionario = str(d.get("status") or "Ativo")
        tipo_pagamento = str(d.get("tipo_pagamento") or "hora")
        salario_mensal = _to_float(d.get("salario_mensal"))
        carga_horaria = _to_float(d.get("carga_horaria"), 8.75)
        carga_horaria_mensal = _to_float(d.get("carga_horaria_mensal"), 220.0)
        relogio_id = str(d.get("relogio_id") or "") or None
        assinatura_digital_ativa = _to_int(d.get("assinatura_digital_ativa"))
        banco_horas_ativo = _to_int(d.get("banco_horas_ativo"))
        depois_auditoria: Record = {
            "nome": nome,
            "cpf": cpf,
            "cnpj_terceirizado": cnpj_terceirizado,
            "pix": pix,
            "cargo": cargo,
            "valor_hora": valor_hora,
            "data_admissao": data_admissao,
            "status": status_funcionario,
            "tipo_pagamento": tipo_pagamento,
            "salario_mensal": salario_mensal,
            "carga_horaria": carga_horaria,
            "carga_horaria_mensal": carga_horaria_mensal,
            "departamento": departamento,
            "relogio_id": relogio_id,
            "assinatura_digital_ativa": assinatura_digital_ativa,
            "banco_horas_ativo": banco_horas_ativo,
        }
        update_funcionario(
            fid,
            nome,
            cpf,
            cnpj_terceirizado,
            pix,
            cargo,
            valor_hora,
            data_admissao,
            status_funcionario,
            tipo_pagamento,
            salario_mensal,
            carga_horaria,
            carga_horaria_mensal,
            departamento,
            relogio_id,
            assinatura_digital_ativa,
            banco_horas_ativo,
        )
        alterados = _campos_alterados_funcionario(antes, depois_auditoria)
        if alterados:
            log_acao(
                session.get("username", "desconhecido"),
                "UPDATE",
                "funcionarios",
                registro_id=fid,
                detalhes={
                    "funcionario_id": fid,
                    "campos_alterados": alterados,
                    "campos_sensiveis": sorted(
                        c for c in alterados if c in campos_sensiveis_funcionario
                    ),
                },
            )
        # Login embutido no PUT (criacao/atualizacao)
        aviso = None
        if d.get("edit_login_id") and d.get("edit_login_username"):
            try:
                update_usuario(
                    _to_int(d["edit_login_id"]),
                    d.get("edit_login_username"),
                    d.get("edit_login_password") or None,
                    d.get("edit_login_role", "padrao"),
                    fid,
                    actor=session.get("username", "system"),
                )
            except PasswordPolicyError as e:
                aviso = f"Funcionário salvo, mas login não pôde ser atualizado: {e}"
            except Exception as e:
                logger.error("Erro ao atualizar login do funcionario %s: %s", fid, e)
                aviso = "Funcionário salvo, mas login não pôde ser atualizado."
        elif d.get("login_username") and d.get("login_password"):
            try:
                add_usuario(
                    d["login_username"],
                    d["login_password"],
                    d.get("login_role", "padrao"),
                    fid,
                    actor=session.get("username", "system"),
                    must_change_password=False,
                )
            except PasswordPolicyError as e:
                aviso = f"Funcionário salvo, mas login não pôde ser criado: {e}"
            except Exception as e:
                logger.error("Erro ao criar login do funcionario %s: %s", fid, e)
                aviso = "Funcionário salvo, mas login não pôde ser criado."

        foto_info = None
        foto_error = None
        try:
            if d.get("foto_remover"):
                excluir_foto_funcionario(fid)
            elif d.get("foto_data_url"):
                foto_info = salvar_foto_funcionario(
                    fid, str(d.get("foto_data_url") or "")
                )
                from servicos.tablet_piloto_service import (
                    sincronizar_biometria_com_foto_funcionario,
                )

                sincronizar_biometria_com_foto_funcionario(
                    fid, d.get("foto_data_url")
                )
        except ValueError as exc:
            foto_error = str(exc)
        except Exception as exc:
            logger.error("Erro ao salvar foto do funcionario %s: %s", fid, exc)
            foto_error = "Nao foi possivel salvar a foto do funcionario."

        _enqueue_employee_refresh("employee_update")
        payload: Record = {"ok": True, "id": fid}
        if aviso:
            payload["aviso"] = aviso
        if foto_info:
            payload["foto"] = foto_info
        if foto_error:
            payload["foto_error"] = foto_error
            if not aviso:
                payload["aviso"] = (
                    f"Funcionário salvo, mas a foto não foi atualizada: {foto_error}"
                )
        return jsonify(payload)

    @app.route("/api/funcionarios", methods=["DELETE"])
    @login_required
    def api_funcionarios_delete() -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        fid = _to_int(_record(cast(object, request.json)).get("id"))
        delete_funcionario(fid)
        log_acao(
            session.get("username", "desconhecido"),
            "DELETE",
            "funcionarios",
            registro_id=fid,
            detalhes={"funcionario_id": fid, "campos": ["status"]},
        )
        _enqueue_employee_refresh("employee_delete")
        return jsonify({"ok": True})

    @app.route("/api/funcionarios/<int:fid>/foto", methods=["GET"])
    @login_required
    def api_funcionario_foto(fid: int) -> ResponseReturnValue:
        if not _can_manage_funcionarios() and session.get("funcionario_id") != fid:
            return access_denied()
        foto = ler_foto_funcionario(fid)
        if not foto:
            return jsonify({"error": "Foto não encontrada."}), 404
        foto_data = foto.get("data")
        if not isinstance(foto_data, bytes):
            return jsonify({"error": "Conteúdo da foto inválido."}), 500
        return Response(
            foto_data,
            mimetype=str(foto.get("mimetype") or "application/octet-stream"),
            headers={
                "Content-Disposition": (
                    f"inline; filename={str(foto.get('download_name') or 'foto')}"
                )
            },
        )

    @app.route("/api/funcionarios/<int:fid>/foto", methods=["POST", "DELETE"])
    @login_required
    def api_funcionario_foto_admin(fid: int) -> ResponseReturnValue:
        if not _can_manage_funcionarios():
            return access_denied()
        try:
            if request.method == "DELETE":
                if not excluir_foto_funcionario(fid):
                    return jsonify({"error": "Funcionário não encontrado."}), 404
                return jsonify({"ok": True})
            body = _json_object()
            foto = salvar_foto_funcionario(
                fid, str(body.get("foto_data_url") or "")
            )
            from servicos.tablet_piloto_service import (
                sincronizar_biometria_com_foto_funcionario,
            )

            sincronizar_biometria_com_foto_funcionario(
                fid, body.get("foto_data_url")
            )
            return jsonify({"ok": True, "foto": foto})
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/funcionario_login/<int:fid>")
    @login_required
    def api_funcionario_login(fid: int) -> ResponseReturnValue:
        if not (_can_manage_funcionarios() or has_permission("permissions.manage")):
            return access_denied()
        return jsonify(get_usuario_by_func(fid) or {})

    # As referencias explicitas documentam os handlers registrados pelos
    # decorators Flask e permitem que a analise strict reconheca o uso.
    _route_handlers = (
        funcionarios,
        portal_funcionario,
        funcionario_app_login,
        funcionario_app_logout,
        funcionario_app_service_worker,
        api_portal_home,
        api_portal_mes,
        api_portal_espelho,
        api_portal_justificativas,
        api_portal_vales_ciencia,
        api_portal_banco_horas,
        api_portal_perfil,
        api_portal_onboarding,
        api_portal_push_vapid_public,
        api_portal_push_subscribe,
        api_portal_push_unsubscribe,
        api_portal_notificacoes,
        api_portal_notificacao_lida,
        api_portal_espelho_contestar,
        api_portal_espelho_contestacoes,
        api_portal_avisos,
        avisos_portal_page,
        api_avisos_portal_admin,
        api_avisos_portal_item,
        funcionario_app_home,
        funcionario_app_mes,
        funcionario_app_preferencias,
        funcionario_app_apk_android_download,
        funcionario_app_contestacoes,
        api_portal_contestacoes_historico,
        funcionario_app_espelho,
        funcionario_app_perfil,
        portal_comprovante_publico,
        meu_ponto_mobile,
        funcionario_app_bater_ponto,
        perfil_funcionario,
        api_funcionarios_get,
        api_banco_horas_politica,
        api_funcionario_banco_horas,
        api_funcionario_banco_horas_ajuste,
        api_funcionario_timeline,
        api_funcionarios_post,
        api_funcionarios_put,
        api_funcionarios_delete,
        api_funcionario_foto,
        api_funcionario_foto_admin,
        api_funcionario_login,
    )
