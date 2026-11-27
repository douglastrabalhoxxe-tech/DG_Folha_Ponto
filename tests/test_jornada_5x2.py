"""EC 141/2026 (escala 5x2): limites/divisores por data e regime individual.

Dados sinteticos, SQLite real, sem recalculo de lancamentos anteriores e sem
alteracao de regra de registro de ponto.
"""

from datetime import date, datetime

import pytest

from modelos.funcionarios_model import add_funcionario
from nucleo import jornada_legal
from nucleo.database import get_conn, init_db, set_db_path_for_testing
from servicos import jornada_5x2_service as svc


@pytest.fixture
def db_5x2(tmp_path):
    set_db_path_for_testing(str(tmp_path / "jornada.db"))
    init_db()
    fid = add_funcionario(
        "Sintetico 5x2", "11144477735", "", "", "Operacao", 10, "2026-01-01", "Ativo"
    )
    return fid


@pytest.mark.parametrize(
    "dia,esperado",
    [
        ("2026-11-26", 44.0),
        ("2026-12-15", 44.0),
        ("2026-12-16", 42.0),
        ("2027-12-15", 42.0),
        ("2027-12-16", 40.0),
    ],
)
def test_limite_semanal_por_data(dia, esperado):
    assert jornada_legal.limite_semanal_horas(dia) == esperado
    assert jornada_legal.limite_semanal_horas(date.fromisoformat(dia)) == esperado
    assert jornada_legal.limite_semanal_horas(datetime.fromisoformat(dia + "T10:00:00")) == esperado


@pytest.mark.parametrize(
    "dia,esperado",
    [
        ("2026-12-15", 220),
        ("2026-12-16", 210),
        ("2027-12-16", 200),
    ],
)
def test_divisor_por_data(dia, esperado):
    assert jornada_legal.divisor_salario_hora(dia) == esperado


def test_divisor_efetivo_prevalece_o_mais_favoravel():
    # Menor divisor => maior valor-hora. 200 vence 210; 210 vence 220.
    assert jornada_legal.divisor_efetivo("2026-12-16", 200) == 200
    assert jornada_legal.divisor_efetivo("2026-12-16", 220) == 210
    assert jornada_legal.divisor_efetivo("2026-11-26", 190) == 190
    assert jornada_legal.divisor_efetivo("2026-11-26", None) == 220
    assert jornada_legal.divisor_efetivo("2026-11-26", "invalido") == 220
    assert jornada_legal.divisor_efetivo("2026-11-26", 0) == 220
    assert jornada_legal.divisor_efetivo("2026-11-26", -5) == 220


def test_repousos_e_banco_por_data():
    assert jornada_legal.exige_dois_reposos("2026-12-15") is False
    assert jornada_legal.exige_dois_reposos("2026-12-16") is True
    assert jornada_legal.periodo_saldo_banco_horas("2026-12-15") == "anterior"
    assert jornada_legal.periodo_saldo_banco_horas("2026-12-16") == "vigente"


def test_regimes_e_limites_diarios():
    assert jornada_legal.regime_valido("normal") is True
    assert jornada_legal.regime_valido("turno_ininterrupto") is True
    assert jornada_legal.regime_valido("12x36") is True
    assert jornada_legal.regime_valido("alta_renda") is True
    assert jornada_legal.regime_valido("inexistente") is False
    assert jornada_legal.regime_valido("") is False
    assert jornada_legal.limite_diario_horas("normal") == 8.0
    assert jornada_legal.limite_diario_horas("turno_ininterrupto") == 6.0
    assert jornada_legal.limite_semanal_regime("2026-12-16", "turno_ininterrupto") == 30.0
    assert jornada_legal.limite_semanal_regime("2026-12-16", "normal") == 42.0


def test_alta_renda_e_frequencia_dominical():
    assert jornada_legal.alta_renda_isenta_controle_jornada(True, 30000, 10000) is True
    assert jornada_legal.alta_renda_isenta_controle_jornada(False, 30000, 10000) is False
    assert jornada_legal.alta_renda_isenta_controle_jornada(True, 1000, 10000) is False
    assert jornada_legal.alta_renda_isenta_controle_jornada(True, "x", 10000) is False
    assert jornada_legal.alta_renda_isenta_controle_jornada(True, 30000, 0) is False
    assert jornada_legal.preserva_repousos(True) is True
    assert jornada_legal.frequencia_minima_domingo("comercio") == 3
    assert jornada_legal.frequencia_minima_domingo("demais") == 4
    assert jornada_legal.frequencia_minima_domingo("comercio", feminino=True) == 2


def test_horista_pode_incorporar_repousos():
    assert jornada_legal.valor_hora_com_repousos(100) == 100
    assert jornada_legal.valor_hora_com_repousos(100, horista=True) == pytest.approx(116.667)
    assert jornada_legal.valor_hora_com_repousos("x") == 0


def test_migracao_criou_tabela_de_regime(db_5x2):
    with get_conn() as conn:
        colunas = {row[1] for row in conn.execute("PRAGMA table_info(jornada_regime_funcionario)")}
    assert {"funcionario_id", "regime", "escolaridade_superior", "renda_mensal"} <= colunas


def test_regime_padrao_nao_grava_e_respeita_data_passada(db_5x2):
    fid = db_5x2
    assert svc.obter_regime(fid)["regime"] == "normal"
    assert svc.obter_regime(fid)["padrao"] is True
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM jornada_regime_funcionario").fetchone()[0] == 0
    regras = svc.regras_para_funcionario(fid, "2026-11-26", teto_inss=10000)
    assert regras["limite_semanal_horas"] == 44.0
    assert regras["divisor_salario_hora"] == 220
    assert regras["exige_dois_reposos"] is False


def test_regime_salvo_altera_apenas_o_futuro(db_5x2):
    fid = db_5x2
    salvo = svc.salvar_regime(
        fid,
        {
            "regime": "turno_ininterrupto",
            "escolaridade_superior": True,
            "renda_mensal": 30000,
            "atividade": "comercio",
        },
        "sintetico-admin",
    )
    assert salvo["regime"] == "turno_ininterrupto"
    assert salvo["escolaridade_superior"] is True
    assert salvo["padrao"] is False
    assert salvo["atualizado_por"] == "sintetico-admin"

    futuro = svc.regras_para_funcionario(fid, "2026-12-16", teto_inss=10000)
    assert futuro["limite_semanal_regime"] == 30.0
    assert futuro["limite_diario_regime"] == 6.0
    assert futuro["isento_controle_jornada"] is True
    assert futuro["preserva_repousos"] is True
    assert futuro["frequencia_minima_domingo"] == 3

    passado = svc.regras_para_funcionario(fid, "2026-11-26", teto_inss=10000)
    assert passado["limite_semanal_horas"] == 44.0
    assert passado["divisor_efetivo"] == 220


@pytest.mark.parametrize("payload", [{"regime": "invalido"}, {"renda_mensal": -1}])
def test_regime_invalido_nao_altera_estado(db_5x2, payload):
    fid = db_5x2
    antes = svc.obter_regime(fid)
    with pytest.raises(ValueError):
        svc.salvar_regime(fid, payload, "sintetico-admin")
    assert svc.obter_regime(fid) == antes
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM jornada_regime_funcionario").fetchone()[0] == 0


def test_resumo_vigencia_aceita_string_data_e_none():
    r = svc.resumo_vigencia("2026-12-16")
    assert r["limite_semanal_horas"] == 42.0
    assert r["divisor_salario_hora"] == 210
    assert r["data_referencia"] == "2026-12-16"
    assert svc.resumo_vigencia()["data_referencia"] == date.today().isoformat()
