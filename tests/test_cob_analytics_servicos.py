"""Cobertura dos servicos de analytics ainda nao cobertos (relatorios, auditoria)."""

import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _ctx():
    from flask import Flask
    from nucleo.database import set_db_path_for_testing, init_db
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import set_current_session

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    set_current_session("admin", "admin", None)
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app, fid


def test_auditoria_visual_e_alertas():
    app, fid = _ctx()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        assert svc.obter_auditoria_visual(1, 2026) is not None
        assert svc.obter_alertas_inteligentes(1, 2026) is not None
        assert svc.obter_mapa_conformidade_diario(1, 2026) is not None
        assert svc.obter_score_funcionarios(1, 2026) is not None
        assert svc.prever_absenteismo_e_custos_sazonal(1, 2026) is not None
        assert svc.obter_simulador_cenarios(1, 2026) is not None


def test_documentos_de_conferencia():
    app, fid = _ctx()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        r = svc.salvar_documento_conferencia(
            {
                "funcionario_id": fid,
                "tipo": "espelho",
                "mes": 1,
                "ano": 2026,
                "escopo": "mensal",
                "status": "conferido",
                "detalhe": "Conferencia sintetica",
            }
        )
        assert r is not None
        assert svc._documentos_conferidos(1, 2026) is not None


def test_exportacoes_analytics():
    app, fid = _ctx()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        r = svc.exportar_inteligencia_csv(1, 2026)
        assert r is not None


def test_relatorio_valor_sistema_e_qualidade():
    app, fid = _ctx()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        assert svc.obter_relatorio_valor_sistema(1, 2026) is not None
        assert svc.obter_painel_qualidade_dados(1, 2026) is not None
        assert svc.obter_centro_evidencias(1, 2026) is not None
        assert svc.obter_mapa_dependencias_operacionais(1, 2026) is not None
        assert svc.obter_assistente_implantacao(1, 2026) is not None
        assert svc.obter_biblioteca_observacoes_padronizadas() is not None
