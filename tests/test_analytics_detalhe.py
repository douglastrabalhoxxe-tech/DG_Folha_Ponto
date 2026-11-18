import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app_ctx():
    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _setup():
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    cpf = "11111111111"
    fid = add_funcionario("Ana", cpf, "", "", "Analista", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    upsert_registro(fid, "2026-01-06", "08:00", "12:00", "", "", "", "", "Trabalho")
    return fid


def _svc():
    from servicos.analytics_service import AnalyticsService

    return AnalyticsService()


def test_dashboards():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        assert isinstance(svc.obter_dashboard_principal(1, 2026), dict)
        assert isinstance(svc.obter_dashboard_rh(1, 2026), dict)
        assert isinstance(svc.obter_dashboard_financeiro(1, 2026), dict)
        assert isinstance(svc.obter_dashboard_operacional(1, 2026), dict)


def test_comparar_periodos_e_consolidado():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        assert svc.comparar_periodos(1, 2026, 12, 2025) is not None
        assert svc.obter_consolidado_mensal(1, 2026) is not None


def test_previsoes():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        assert isinstance(svc.prever_absenteismo_e_custos(1, 2026), dict)
        assert isinstance(svc.prever_absenteismo_e_custos_sazonal(1, 2026), dict)


def test_mapa_conformidade_e_vinculo():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        assert isinstance(svc.obter_mapa_conformidade_diario(1, 2026), dict)
        assert svc.obter_risco_vinculo_pj(1, 2026) is not None
        assert isinstance(svc.obter_mapa_intervalos(1, 2026), dict)


def test_banco_horas_e_risco():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        assert isinstance(svc.obter_banco_horas_analytics(1, 2026), dict)
        assert isinstance(svc.obter_risco_trabalhista_financeiro(1, 2026), dict)


def test_simulador_e_checklist():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        assert isinstance(svc.obter_simulador_cenarios(1, 2026), dict)
        assert isinstance(svc.obter_checklist_fechamento_inteligente(1, 2026), dict)


def test_analise_setores_tendencias_matriz():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        assert isinstance(svc.obter_analise_setores(1, 2026), dict)
        assert isinstance(svc.obter_tendencias_preditivas(1, 2026), dict)
        assert isinstance(svc.obter_matriz_clt_pj_horista(1, 2026), dict)


def test_regras_trabalhistas():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        assert isinstance(svc.obter_regras_trabalhistas(), dict)
        svc.salvar_regras_trabalhistas({"limite_diario_horas": 8})


def test_justificativas_crud():
    from nucleo.database import set_current_session

    _setup()
    svc = _svc()
    set_current_session("admin", "admin", None)
    with _app_ctx().app_context():
        r = svc.criar_justificativa(
            {"funcionario_id": 1, "data": "2026-01-07", "descricao": "atestado", "tipo": "atestado"}
        )
        assert isinstance(r, dict)
        assert isinstance(svc.listar_justificativas(1, 2026, {}), list)


def test_escalas_formais():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        assert isinstance(svc.listar_escalas_formais(), list)


def test_frescor_analytics():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        r = svc.obter_frescor_analytics()
    assert r is not None
