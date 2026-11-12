"""Cenario com dados ricos para acionar os ramos de risco do Analytics."""

import os
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _ambiente():
    from flask import Flask
    from nucleo.database import set_db_path_for_testing, init_db, get_conn, set_current_session
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    set_current_session("admin", "admin", None)

    f1 = add_funcionario(
        "Risco Um", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="hora", departamento="Operacoes", carga_horaria=8,
    )
    f2 = add_funcionario(
        "Risco Dois", "22233344455", "", "", "Tecnico", 30, "2026-01-01", "Ativo",
        tipo_pagamento="hora", departamento="Administrativo", carga_horaria=8,
    )
    # Jornada longa, atrasos e horas extras
    upsert_registro(f1, "2026-01-05", "06:00", "19:00", "", "", "", "", "Trabalho")
    upsert_registro(f1, "2026-01-06", "09:30", "20:00", "", "", "", "", "Trabalho")
    upsert_registro(f1, "2026-01-07", "08:00", "12:00", "", "", "", "", "Trabalho")
    # Falta
    upsert_registro(f1, "2026-01-08", "", "", "", "", "", "", "Falta")
    upsert_registro(f2, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")

    # Escala formal
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO escalas_funcionarios (
                funcionario_id, nome, tipo, hora_entrada, hora_saida,
                intervalo_min, carga_diaria_horas, carga_semanal_horas,
                dias_semana, ativo, observacao, criado_em, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            (f1, "Escala Risco", "personalizada", "08:00", "17:00", 60, 8, 44,
             "0,1,2,3,4", 1, "sintetica"),
        )
        # Banco de horas com saldo positivo
        conn.execute(
            """
            INSERT INTO banco_horas_ajustes (
                funcionario_id, mes, ano, minutos, tipo, descricao, criado_em, criado_por
            ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
            """,
            (f1, 1, 2026, 120, "ajuste_rh", "saldo positivo sintetico", "teste"),
        )
        conn.execute(
            """
            INSERT INTO banco_horas_ajustes (
                funcionario_id, mes, ano, minutos, tipo, descricao, criado_em, criado_por
            ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
            """,
            (f2, 1, 2026, -90, "ajuste_rh", "saldo negativo sintetico", "teste"),
        )
        conn.commit()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app, f1, f2


def test_riscos_e_mapas_com_dados_ricos():
    app, f1, f2 = _ambiente()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        assert svc.obter_risco_trabalhista_financeiro(1, 2026) is not None
        assert svc.obter_mapa_conformidade_diario(1, 2026) is not None
        assert svc.obter_mapa_intervalos(1, 2026) is not None
        assert svc.obter_banco_horas_analytics(1, 2026) is not None
        assert svc.obter_score_funcionarios(1, 2026) is not None
        assert svc.obter_tendencias_preditivas(1, 2026) is not None
        assert svc.obter_matriz_clt_pj_horista(1, 2026) is not None
        assert svc.obter_analise_setores(1, 2026) is not None
        assert svc.obter_auditoria_visual(1, 2026) is not None
        assert svc.obter_alertas_inteligentes(1, 2026) is not None


def test_escalas_formais_crud():
    app, f1, f2 = _ambiente()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        r = svc.salvar_escala_formal(
            {
                "id": None,
                "funcionario_id": f1,
                "nome": "Escala Nova",
                "hora_entrada": "09:00",
                "hora_saida": "18:00",
                "intervalo_min": 60,
                "carga_diaria_horas": 8,
                "carga_semanal_horas": 44,
                "dias_semana": "0,1,2,3,4",
                "ativo": 1,
            }
        )
        assert r is not None
        assert isinstance(svc.listar_escalas_formais(), list)


def test_projecoes_e_previsoes():
    app, f1, f2 = _ambiente()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        assert svc.prever_absenteismo_e_custos(1, 2026) is not None
        assert svc.prever_absenteismo_e_custos_sazonal(1, 2026) is not None
        assert svc.obter_projecao_pagamento_proximo_mes(f1) is not None
        assert svc.obter_simulador_cenarios(1, 2026) is not None
        assert svc.obter_comparador_cenarios_estrategicos(1, 2026) is not None
        assert svc.obter_comparador_mensal_automatico(1, 2026) is not None


def test_relatorios_exportaveis():
    app, f1, f2 = _ambiente()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        assert svc.exportar_inteligencia_csv(1, 2026) is not None
        assert svc.exportar_central_estrategica_excel_html(1, 2026) is not None
        assert svc.obter_linha_tempo_executiva_mensal(1, 2026) is not None
        assert svc.obter_relatorio_executivo_comercial(1, 2026) is not None
        assert svc.obter_painel_precificacao_comercial(1, 2026) is not None
        assert svc.obter_resumo_comercial_sistema(1, 2026) is not None
