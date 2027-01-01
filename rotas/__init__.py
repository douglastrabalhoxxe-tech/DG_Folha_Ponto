from flask import Flask

from .analytics_rotas import init_analytics_routes
from .api_v1_cadastros_rotas import init_api_v1_cadastros_routes
from .api_v1_dispositivos_rotas import init_api_v1_dispositivos_routes
from .api_v1_ponto_rotas import init_api_v1_ponto_routes
from .api_v1_portal_rotas import init_api_v1_portal_routes
from .api_v1_relatorios_rotas import init_api_v1_relatorios_routes
from .api_v1_ui_rotas import init_api_v1_ui_routes
from .auditoria_rotas import init_auditoria_routes, init_security_alerts_routes
from .auth_rotas import init_auth_routes
from .branding_rotas import init_branding_routes
from .config_rotas import init_config_routes
from .dashboard_rotas import init_dashboard_routes
from .empresas_rotas import init_empresas_routes
from .folha import init_folha_routes
from .funcionarios_rotas import init_funcionarios_routes
from .logs_rotas import init_logs_routes
from .ponto_rotas import init_ponto_routes
from .portal_ponto_rotas import init_portal_ponto_routes
from .privacidade_rotas import init_privacidade_routes
from .relatorios_rotas import init_relatorios_routes
from .rh_rotas import init_rh_routes
from .system_rotas import init_system_routes
from .tablet_rotas import init_tablet_routes
from .trabalho_rotas import init_trabalho_routes
from .vales_rotas import init_vales_routes


def init_app_routes(app: Flask) -> None:
    init_auth_routes(app)
    init_tablet_routes(app)
    init_dashboard_routes(app)
    init_funcionarios_routes(app)
    init_ponto_routes(app)
    init_vales_routes(app)
    init_relatorios_routes(app)
    init_config_routes(app)
    init_branding_routes(app)
    init_empresas_routes(app)
    init_auditoria_routes(app)
    init_security_alerts_routes(app)
    init_logs_routes(app)
    init_analytics_routes(app)
    init_system_routes(app)
    init_trabalho_routes(app)
    init_rh_routes(app)
    init_folha_routes(app)
    init_privacidade_routes(app)
    from nucleo.application_handlers import freeze_application_handlers

    freeze_application_handlers(app)
    init_api_v1_cadastros_routes(app)
    init_api_v1_ponto_routes(app)
    init_api_v1_relatorios_routes(app)
    init_api_v1_portal_routes(app)
    init_portal_ponto_routes(app)
    init_api_v1_dispositivos_routes(app)
    init_api_v1_ui_routes(app)
