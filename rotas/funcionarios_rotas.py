"""Rotas de funcionários e do portal do funcionário.

Este arquivo é o ponto de entrada. O código fica em ``rotas/funcionarios/``,
um arquivo por assunto.
"""

from __future__ import annotations

from typing import cast

from flask import Flask

from modelos.usuarios_model import PORTAL_OCULTAR_VALOR_MES_PERMISSION  # noqa: F401 - reexportado para quem importa daqui
from rotas.funcionarios.cadastro import registrar_cadastro
from rotas.funcionarios.comum import (  # noqa: F401 - reexportado para quem importa daqui
    AnalyticsServiceProtocol,
    _decorated_days,
    _fmt_pct_app,
    _portal_apk_preference_status,
    _portal_login_limit,
    _record,
    _record_list,
    _to_float,
    _to_int,
)
from rotas.funcionarios.contexto_portal import (  # noqa: F401 - reexportado para quem importa daqui
    _build_funcionario_app_context,
    _build_portal_api_payload,
    _json_safe,
)
from rotas.funcionarios.dias import (  # noqa: F401 - reexportado para quem importa daqui
    _build_resumo_salario_comparativo,
    _decorate_app_day,
    _funcionario_app_mes_month_link,
    _funcionario_app_month_link,
    _funcionario_app_perfil_month_link,
    _month_link,
    _resolve_funcionario_app_fid,
    _short_time,
)
from rotas.funcionarios.perfil import criar_perfil_somente_leitura
from rotas.funcionarios.portal_api import registrar_portal_api
from rotas.funcionarios.portal_avisos import registrar_portal_avisos
from rotas.funcionarios.portal_paginas import registrar_portal_paginas
from rotas.funcionarios.turnos import registrar_turnos
from servicos.analytics_service import AnalyticsService


def init_funcionarios_routes(app: Flask) -> None:
    """Registrar as rotas de funcionários e do portal."""
    analytics_service = cast(AnalyticsServiceProtocol, AnalyticsService())
    _build_profile_readonly_context = criar_perfil_somente_leitura(analytics_service)
    registrar_portal_api(app, analytics_service, _build_profile_readonly_context)
    registrar_portal_avisos(app)
    registrar_portal_paginas(app, _build_profile_readonly_context)
    registrar_cadastro(app, _build_profile_readonly_context)
    registrar_turnos(app)
