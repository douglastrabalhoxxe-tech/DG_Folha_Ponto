"""Testes pequenos para os módulos analíticos restantes do lote 6."""

import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return d, db


def test_regras_fallback_sem_linha_seed():
    d, db = _db()
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute("DELETE FROM analytics_regras_trabalhistas")
        conn.commit()
    from servicos.analytics_regras_service import AnalyticsRegrasService

    regras = AnalyticsRegrasService().obter_regras_trabalhistas()
    assert regras["limite_diario_horas"] == 10
    assert regras["cenario_semanal_horas"] == 40


def test_common_normalizar_data_base_datetime_e_mes_fora():
    from datetime import datetime as dt

    from servicos.analytics_common import mes_em_aberto, normalizar_data_base

    assert normalizar_data_base(dt(2026, 3, 15, 12, 0)) == date(2026, 3, 15)
    assert mes_em_aberto(1, 2026, date(2026, 2, 5)) is False
    assert mes_em_aberto(3, 2026, date(2026, 3, 31)) is False
    assert mes_em_aberto(3, 2026, date(2026, 3, 1)) is True


def test_comercial_valor_unitario_todos_ramos():
    from servicos.analytics_comercial import (
        fator_complexidade_precificacao,
        implantacao_precificacao,
        plano_recomendado_precificacao,
        suporte_precificacao,
        valor_unitario_precificacao,
    )

    import pytest

    assert valor_unitario_precificacao(5) == 22.0
    assert valor_unitario_precificacao(20) == 18.0
    assert valor_unitario_precificacao(50) == 14.0
    assert valor_unitario_precificacao(200) == 10.0
    fator = fator_complexidade_precificacao(
        funcionarios=35, usuarios=6, setores=5, documentos=10, alertas=11
    )
    assert fator == pytest.approx(1.1 + 0.05 + 0.05 + 0.15 + 0.08)
    assert fator_complexidade_precificacao(10, 5, 4, 0, 10) == 1.0
    assert suporte_precificacao(10, 5, 2)["nivel"] == "Essencial"
    assert suporte_precificacao(30, 6, 3)["nivel"] == "Acompanhado"
    assert suporte_precificacao(60, 10, 5)["nivel"] == "Consultivo"
    assert implantacao_precificacao(5, 1, 1)["valor"] == 900.0
    assert implantacao_precificacao(200, 10, 8)["valor"] > 900.0
    assert plano_recomendado_precificacao(5, 100.0)["plano"] == "Entrada"
    assert plano_recomendado_precificacao(20, 100.0)["plano"] == "Crescimento"
    assert plano_recomendado_precificacao(50, 100.0)["plano"] == "Profissional"
    assert plano_recomendado_precificacao(200, 1500.0)["plano"] == "Custom"
    assert plano_recomendado_precificacao(200, 1500.0)["valor_referencia"] == 1500.0


def test_workflow_garantir_schema_erro():
    d, db = _db()
    from nucleo.database import get_db

    get_db().execute("DROP TABLE analytics_metas")
    import pytest

    from servicos.analytics_workflow_service import AnalyticsWorkflowService

    with pytest.raises(RuntimeError):
        AnalyticsWorkflowService.listar_metas("2026-01-01", "geral", "")
    with pytest.raises(RuntimeError):
        AnalyticsWorkflowService.salvar_meta(
            {"indicador": "horas_extras", "meta": 10}
        )


def test_workflow_obter_meta_inexistente():
    d, db = _db()
    from servicos.analytics_workflow_service import AnalyticsWorkflowService

    assert AnalyticsWorkflowService.obter_meta(
        "indicador_que_nao_existe", "2026-01-15", "geral", ""
    ) is None


def test_workflow_normalizar_decisao_erros():
    import pytest

    from servicos.analytics_workflow_service import AnalyticsWorkflowService

    with pytest.raises(ValueError, match="Status"):
        AnalyticsWorkflowService.normalizar_decisao({"status": "qualquer"})
    with pytest.raises(ValueError, match="Prioridade"):
        AnalyticsWorkflowService.normalizar_decisao({"prioridade": "urgente"})
    with pytest.raises(ValueError, match="revisão"):
        AnalyticsWorkflowService.normalizar_decisao({"resultado_revisao": "x"})
    with pytest.raises(ValueError, match="SLA"):
        AnalyticsWorkflowService.normalizar_decisao({"sla_horas": "abc"})
    with pytest.raises(ValueError, match="SLA"):
        AnalyticsWorkflowService.normalizar_decisao({"impacto_financeiro": "x"})


def test_workflow_normalizar_decisao_resultado_revisao():
    from servicos.analytics_workflow_service import AnalyticsWorkflowService

    r = AnalyticsWorkflowService.normalizar_decisao(
        {"resultado_revisao": "confirmada"}
    )
    assert r["status"] == "tratado"
    assert r["revisado_por"] == "system"
    assert r["revisado_em"]

    r = AnalyticsWorkflowService.normalizar_decisao(
        {"resultado_revisao": "falso_positivo"}
    )
    assert r["status"] == "tratado"

    r = AnalyticsWorkflowService.normalizar_decisao(
        {"resultado_revisao": "inconclusiva"}
    )
    assert r["status"] == "em_analise"

    # mesmo resultado vigente com revisado_em preenchido não regrava revisado_em
    atual = {
        "resultado_revisao": "confirmada",
        "revisado_em": "2026-01-01T00:00:00+00:00",
        "revisado_por": "velho",
    }
    r = AnalyticsWorkflowService.normalizar_decisao(
        {"resultado_revisao": "confirmada"}, atual, usuario="ana"
    )
    assert r["revisado_em"] == "2026-01-01T00:00:00+00:00"
    assert r["revisado_por"] == "ana"

    # resultado diferente regrava revisado_em
    atual = {
        "resultado_revisao": "inconclusiva",
        "revisado_em": "2026-01-01T00:00:00+00:00",
        "revisado_por": "velho",
    }
    r = AnalyticsWorkflowService.normalizar_decisao(
        {"resultado_revisao": "confirmada"}, atual, usuario=""
    )
    assert r["revisado_em"] != "2026-01-01T00:00:00+00:00"
    assert r["revisado_por"] == "system"

    # sem resultado válido esvazia revisão
    r = AnalyticsWorkflowService.normalizar_decisao({"status": "visto"})
    assert r["revisado_em"] == ""
    assert r["revisado_por"] == ""

    # tratado sem data grava concluido_em
    r = AnalyticsWorkflowService.normalizar_decisao({"status": "tratado"})
    assert r["concluido_em"]
    r = AnalyticsWorkflowService.normalizar_decisao({"status": "visto"})
    assert r["concluido_em"] == ""


def test_anomalias_helpers():
    import sqlite3

    from servicos.analytics_anomalias import (
        _coordenada,
        _minutos,
        _row_na_data,
    )

    assert _minutos("ab:cd") is None
    assert _minutos("25:70") is None
    assert _minutos("08:30") == 510
    assert _coordenada({"latitude": "abc", "longitude": "10"}) is None
    assert _coordenada({"latitude": "95", "longitude": "10"}) is None
    assert _coordenada({"latitude": "", "longitude": "10"}) is None

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT 1 AS funcionario_id, '2026-01-05' AS data").fetchone()
    item = _row_na_data(row, {"data_hora": "2026-01-05T08:30:00"})
    assert item["data"] == "2026-01-05"
    conn.close()


def test_anomalias_avancadas_repetidos_e_jornadas():
    from servicos.analytics_anomalias import detectar_anomalias_avancadas

    rows = [
        {
            "funcionario_id": 1,
            "nome": "Ana",
            "departamento": "Operacao",
            "data": "2026-13-99",
            "entrada1": "08:00",
            "saida1": "08:00",
            "entrada2": "",
            "saida2": "",
            "entrada3": "",
            "saida3": "",
            "horas_extras": 1.0,
        }
    ]
    anomalias = detectar_anomalias_avancadas(rows)
    tipos = {item["tipo"] for item in anomalias}
    assert "Marcações repetidas no mesmo minuto" in tipos

    # row com data inválida não quebra o loop de sequência
    rows_invalida = [
        {
            "funcionario_id": 2,
            "nome": "Beto",
            "departamento": "Operacao",
            "data": "2026-13-99",
            "entrada1": "08:00",
            "saida1": "17:00",
            "horas_extras": 0,
        }
    ]
    anomalias = detectar_anomalias_avancadas(rows_invalida)
    assert isinstance(anomalias, list)

    # jornada com saída antes da entrada e ajustes insuficientes
    rows_jornada = [
        {
            "funcionario_id": 3,
            "nome": "Cris",
            "departamento": "Operacao",
            "data": "2026-01-05",
            "entrada1": "17:00",
            "saida1": "08:00",
            "entrada2": "19:00",
            "saida2": "20:00",
            "entrada3": "20:30",
            "saida3": "21:00",
            "horas_extras": 0,
        }
    ]
    anomalias = detectar_anomalias_avancadas(rows_jornada)
    tipos = {item["tipo"] for item in anomalias}
    assert "Intervalo de jornada impossível" in tipos or "Sobreposição de jornadas" in tipos


def test_anomalias_gps_fixo_e_movel():
    from servicos.analytics_anomalias import detectar_anomalias_avancadas

    por_func = {
        1: [
            {
                "funcionario_id": 1,
                "nome": "Ana",
                "departamento": "Operacao",
                "data": "2026-01-05",
                "entrada1": "08:00",
                "saida1": "17:00",
                "horas_extras": 0,
            }
        ]
    }
    localizacoes_fixa = [
        {
            "funcionario_id": 1,
            "data_hora": "2026-01-05T08:00:00",
            "latitude": "-23.1",
            "longitude": "-46.0",
            "precisao_metros": "50",
            "gps_latitude_fixa": "-23.0",
            "gps_longitude_fixa": "-46.0",
            "dispositivo_id": "dev-1",
            "dispositivo_nome": "Kiosque",
        },
        {
            "funcionario_id": 1,
            "data_hora": "2026-01-05T08:01:00",
            "latitude": "-23.2",
            "longitude": "-46.0",
            "precisao_metros": "50",
            "gps_latitude_fixa": "-23.0",
            "gps_longitude_fixa": "-46.0",
            "dispositivo_id": "dev-1",
            "dispositivo_nome": "Kiosque",
        },
    ]
    anomalias = detectar_anomalias_avancadas(
        por_func[1], origens=[], localizacoes=localizacoes_fixa, ajustes=[]
    )
    tipos = [item["tipo"] for item in anomalias]
    assert tipos.count("Localização distante do dispositivo fixo") == 1

    # precisão inválida/ausente e coordenada inválida são descartadas
    localizacoes_limpas = [
        {
            "funcionario_id": 1,
            "data_hora": "2026-01-05T09:00:00",
            "latitude": "abc",
            "longitude": "10",
            "precisao_metros": "50",
        },
        {
            "funcionario_id": 1,
            "data_hora": "2026-01-05T09:05:00",
            "latitude": "-23.1",
            "longitude": "-46.0",
            "precisao_metros": "abc",
        },
        {
            "funcionario_id": 1,
            "data_hora": "2026-01-05T09:10:00",
            "latitude": "-23.1",
            "longitude": "-46.0",
            "precisao_metros": "300",
        },
        {
            "funcionario_id": 1,
            "data_hora": "2026-01-05T09:15:00",
            "latitude": "-23.0",
            "longitude": "-46.0",
            "precisao_metros": "50",
            "gps_latitude_fixa": "-23.0",
            "gps_longitude_fixa": "-46.0",
        },
    ]
    anomalias = detectar_anomalias_avancadas(
        por_func[1], origens=[], localizacoes=localizacoes_limpas, ajustes=[]
    )
    assert all(
        item["tipo"] != "Localização distante do dispositivo fixo"
        for item in anomalias
    )

    # grupo móvel com menos de quatro pontos não gera sinal
    localizacoes_moveis = [
        {
            "funcionario_id": 1,
            "data_hora": f"2026-01-0{d}T08:00:00",
            "latitude": str(-23.0 - d * 0.001),
            "longitude": "-46.0",
            "precisao_metros": "50",
            "obra_local": "Obra A",
        }
        for d in (1, 2, 3)
    ]
    anomalias = detectar_anomalias_avancadas(
        por_func[1], origens=[], localizacoes=localizacoes_moveis, ajustes=[]
    )
    assert all(
        item["tipo"] != "Localização móvel fora do padrão recente"
        for item in anomalias
    )


def test_anomalias_ajustes_e_origens():
    from servicos.analytics_anomalias import detectar_anomalias_avancadas

    por_func = [
        {
            "funcionario_id": 1,
            "nome": "Ana",
            "departamento": "Operacao",
            "data": "2026-01-05",
            "entrada1": "08:00",
            "saida1": "17:00",
            "horas_extras": 0,
        }
    ]
    # menos de cinco ajustes: nenhuma anomalia de ajustes
    ajustes = [
        {
            "funcionario_id": 1,
            "data": "2026-01-05",
            "usuario": "admin",
            "motivo": "ajuste",
        }
        for _ in range(4)
    ]
    anomalias = detectar_anomalias_avancadas(
        por_func, origens=[{"funcionario_id": 1}], localizacoes=[], ajustes=ajustes
    )
    assert not any(item["tipo"] == "Ajustes manuais frequentes" for item in anomalias)

    # cinco ou mais: dispara anomalia
    ajustes = ajustes * 2
    anomalias = detectar_anomalias_avancadas(
        por_func, origens=[{"funcionario_id": 1}], localizacoes=[], ajustes=ajustes
    )
    assert any(item["tipo"] == "Ajustes manuais frequentes" for item in anomalias)


def test_anomalias_servico_jornada_improvavel():
    class _StubService:
        def _listar_registros_ponto_periodo(self, mes, ano, filters):
            return [
                {
                    "funcionario_id": 1,
                    "nome": "Ana",
                    "departamento": "Operacao",
                    "data": "2026-01-05",
                    "total_horas": 20.0,
                    "entrada1": "08:00",
                    "saida1": "13:00",
                    "entrada2": "13:30",
                    "saida2": "18:00",
                    "entrada3": "18:30",
                    "saida3": "22:00",
                    "horas_extras": 5.0,
                    "status_dia": "Trabalho",
                }
            ]

        def obter_auditoria_visual(self, *args, **kwargs):
            return []

        def listar_decisoes_alertas(self, mes, ano):
            return []

        def _severidade_por_pontos(self, pontos):
            return "critical" if pontos >= 75 else "warning"

        def _alerta_key(self, alerta, periodo):
            return "chave"

    from flask import Flask

    from servicos.analytics_anomalias_service import obter_analise_anomalias

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        resultado = obter_analise_anomalias(_StubService(), 1, 2026, None)
    tipos = [item["tipo"] for item in resultado["anomalias"]]
    assert "Jornada improvável" in tipos
