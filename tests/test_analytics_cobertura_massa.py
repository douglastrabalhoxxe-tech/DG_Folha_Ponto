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
    from nucleo.database import set_db_path_for_testing, init_db
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    return fid


def _svc():
    from servicos.analytics_service import AnalyticsService

    return AnalyticsService()


def test_centrais_e_paineis():
    _setup()
    svc = _svc()
    metodos = [
        ("obter_central_documentos_pendentes", (1, 2026)),
        ("obter_central_impacto_jornada", (1, 2026)),
        ("obter_painel_lucratividade_contratos", (1, 2026)),
        ("obter_analise_anomalias", (1, 2026)),
        ("obter_ranking_eficiencia_setores", (1, 2026)),
        ("obter_calendario_risco", (1, 2026)),
        ("obter_comparador_mensal_automatico", (1, 2026)),
        ("obter_central_alertas_inteligentes", (1, 2026)),
        ("obter_onboarding_guiado", (1, 2026)),
        ("obter_comparador_cenarios_estrategicos", (1, 2026)),
        ("obter_assistente_implantacao", (1, 2026)),
        ("obter_centro_evidencias", (1, 2026)),
        ("obter_mapa_dependencias_operacionais", (1, 2026)),
        ("obter_painel_qualidade_dados", (1, 2026)),
        ("obter_relatorio_valor_sistema", (1, 2026)),
        ("obter_linha_tempo_executiva_mensal", (1, 2026)),
        ("obter_comparacao_previsoes_cenarios", (1, 2026)),
        ("obter_central_estrategica", (1, 2026)),
        ("obter_dashboard_dono", (1, 2026)),
        ("obter_suite_gestao_avancada", (1, 2026)),
        ("obter_resumo_comercial_sistema", (1, 2026)),
        ("obter_relatorio_executivo_comercial", (1, 2026)),
        ("obter_painel_precificacao_comercial", (1, 2026)),
    ]
    falhas = []
    with _app_ctx().app_context():
        for nome, args in metodos:
            fn = getattr(svc, nome, None)
            if fn is None:
                continue
            try:
                fn(*args)
            except Exception as e:
                falhas.append(f"{nome}: {type(e).__name__}: {e}")
    assert not falhas, "\n".join(falhas)


def test_metodos_lista_e_upsert():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        assert svc.listar_clientes_receita() is not None
        assert svc.listar_contratos_receita() is not None
        assert svc.listar_decisoes_alertas(1, 2026) is not None
        assert svc.listar_metas_analytics() is not None
        assert svc.obter_biblioteca_observacoes_padronizadas() is not None


def test_salvar_decisao_alerta():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        r = svc.salvar_decisao_alerta(
            {
                "alert_key": "k1",
                "periodo": "2026-01",
                "comentario": "ok",
                "tratado_manualmente": True,
            }
        )
    assert r is not None


def test_salvar_meta_analytics():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        r = svc.salvar_meta_analytics({"indicador": "absenteismo", "meta": "10"})
    assert r is not None


def test_clientes_receita_crud():
    _setup()
    svc = _svc()
    with _app_ctx().app_context():
        c = svc.salvar_cliente_receita({"nome": "Cliente X", "codigo": "CX1"})
        assert c is not None
        cid = c.get("id")
        assert svc.obter_cliente_receita(cid) is not None
        assert svc.listar_clientes_receita() is not None
        svc.desativar_cliente_receita(cid)
