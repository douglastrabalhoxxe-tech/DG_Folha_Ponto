"""Tipos, adaptadores e formatação usados pelas rotas de funcionários."""

from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import Any, ParamSpec, Protocol, TypedDict, TypeVar, cast

from flask import Response, request, session
from flask.typing import ResponseReturnValue

import modelos.assinatura_model as assinatura_model
import modelos.auditoria_model as auditoria_model
import modelos.funcionarios_model as funcionarios_model
import modelos.usuarios_model as usuarios_model
import modelos.vales_model as vales_model
import nucleo.auth as auth
import nucleo.jornada as jornada
import nucleo.utils as utils
import servicos.dashboard_service as dashboard_service
from rotas.auth_rotas import get_limiter
from servicos import ponto_service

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


login_required = cast(LoginRequiredProtocol, auth.login_required)
is_admin = cast(Callable[[], bool], auth.is_admin)
has_permission = cast(Callable[[str], bool], auth.has_permission)
has_current_permission = cast(Callable[[str], bool], auth.has_current_permission)
is_portal_employee = cast(Callable[[], bool], auth.is_portal_employee)
access_denied = cast(AccessDeniedProtocol, auth.access_denied)
can_change_privileged_role = cast(
    Callable[[object | None, object | None], bool],
    auth.can_change_privileged_role,
)
deny_privilege_change = cast(
    Callable[..., ResponseReturnValue],
    auth.deny_privilege_change,
)
get_session_funcionario_id = cast(
    Callable[[], int | None], auth.get_session_funcionario_id
)
redirect_to_portal = cast(
    RedirectToPortalProtocol, auth.redirect_to_portal
)
redirect_after_login = cast(
    Callable[[], Response], auth.redirect_after_login
)
get_funcionario = cast(
    GetFuncionarioProtocol, funcionarios_model.get_funcionario
)
get_funcionarios = cast(
    GetFuncionariosProtocol, funcionarios_model.get_funcionarios
)
delete_funcionario = cast(
    Callable[..., None], funcionarios_model.delete_funcionario
)
excluir_foto_funcionario = cast(
    Callable[[int], bool], funcionarios_model.excluir_foto_funcionario
)
ler_foto_funcionario = cast(
    Callable[[int], dict[str, bytes | str] | None],
    funcionarios_model.ler_foto_funcionario,
)
salvar_foto_funcionario = cast(
    Callable[[int, str], dict[str, int | str]],
    funcionarios_model.salvar_foto_funcionario,
)
update_funcionario = cast(
    UpdateFuncionarioProtocol, funcionarios_model.update_funcionario
)
add_usuario = cast(Callable[..., int], usuarios_model.add_usuario)
update_usuario = cast(Callable[..., None], usuarios_model.update_usuario)
get_usuario_by_func = cast(
    Callable[[int], Record | None], usuarios_model.get_usuario_by_func
)
get_usuario_by_id = cast(
    Callable[[int], Record | None], usuarios_model.get_usuario_by_id
)
log_acao = cast(LogAcaoProtocol, auditoria_model.log_acao)
aplica_horario_fixo = cast(
    Callable[[Mapping[str, object] | None], bool],
    jornada.aplica_horario_fixo,
)
eh_mensalista = cast(
    Callable[[Mapping[str, object] | None], bool], jornada.eh_mensalista
)
get_vales = cast(GetValesProtocol, vales_model.get_vales)
get_assinatura = cast(
    Callable[[int, int, int], Record], assinatura_model.get_assinatura
)
get_resumo_mes = cast(
    Callable[[int, int], list[Record]], dashboard_service.get_resumo_mes
)
rows_to_list = cast(
    Callable[[Sequence[Mapping[str, object]]], list[Record]],
    utils.rows_to_list,
)
validar_cpf = cast(Callable[[str], bool], utils.validar_cpf)
validar_cnpj = cast(Callable[[str], bool], utils.validar_cnpj)
build_ponto_days = cast(
    Callable[[int, int, int], list[PontoDay]],
    ponto_service.build_ponto_days,
)
logger = logging.getLogger("rotas.funcionarios_rotas")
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
        return {str(key): value[key] for key in dict(value)}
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


def _can_manage_funcionarios() -> bool:
    return has_permission("funcionarios.manage")
