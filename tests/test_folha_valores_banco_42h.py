"""Hora da CLT pelo divisor legal e banco de horas sem pagar a mesma hora duas vezes."""

from __future__ import annotations

from datetime import date

import pytest

from modelos.analytics_model import AnalyticsModel
from modelos.funcionarios_model import add_funcionario, get_funcionario
from modelos.ponto_model import upsert_registro
from nucleo import database
from nucleo.database import get_conn, set_current_session
from nucleo.jornada import divisor_da_hora
from servicos.analytics_dashboard_financeiro import _sql_custo_horas_extras
from servicos.analytics_profitability import _itens_custo
from servicos.analytics_projecao_pagamento import calcular_valor_bruto_mensalista
from servicos.analytics_service import AnalyticsService
from servicos.banco_horas_service import add_ajuste, calcular_banco_horas, save_politica_banco_horas
from servicos.dashboard_service import get_resumo_mes
from servicos.fechamento_guiado_service import finalizar_fechamento_guiado, reabrir_fechamento_guiado
from servicos.fechamento_pacote_service import _calcular_financeiro_funcionario
from servicos.jornada_service import resumo_jornada_funcionario
from servicos.ponto_service import esquecer_valores_da_requisicao

DEZ_HORAS = ("08:00", "12:00", "13:00", "19:00", "", "")  # carga de 8h: 2h extras
SEIS_HORAS = ("08:00", "12:00", "13:00", "15:00", "", "")  # 2h de falta


@pytest.fixture
def pessoa(tmp_path, app):
    anterior = database._active_db_path
    database.set_db_path_for_testing(str(tmp_path / "folha.db"))
    database.init_db()
    set_current_session("admin", "admin", None)

    def criar(cpf="111.444.777-35", cnpj="", salario=2200, **extra):
        return add_funcionario(
            "Pessoa Ficticia", cpf, cnpj, "", "Cargo", 10, "2026-01-05", "Ativo",
            tipo_pagamento=extra.pop("tipo", "mensal"), salario_mensal=salario, **extra,
        )

    with app.test_request_context():
        yield criar
    set_current_session(None, None, None)
    database._active_db_path = anterior


def _mes(fid, mes, ano):
    esquecer_valores_da_requisicao()
    func = dict(get_funcionario(fid, system_access=True))
    return _calcular_financeiro_funcionario(func, mes, ano, force_all=True)


def _ponto(fid, *dias, batidas=DEZ_HORAS):
    for dia in dias:
        upsert_registro(fid, dia, *batidas)


def _fechar(mes, ano):
    # Etapas criticas nao importam aqui; assinaturas e afins nao bloqueiam.
    finalizar_fechamento_guiado(mes, ano, "admin")


def _banco_ativo(fid, valor):
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET banco_horas_ativo=? WHERE id=?", (valor, fid))
        conn.commit()


def test_dezembro_usa_220_ate_o_dia_15_e_210_depois(pessoa):
    fid = pessoa()
    _ponto(fid, "2026-12-15", "2026-12-16")
    esperado = 2 * 1.5 * (2200 / 220 + 2200 / 210)
    assert _mes(fid, 12, 2026)["pagamento_ext_50"] == pytest.approx(esperado, abs=0.01)


@pytest.mark.parametrize(
    ("cadastro", "dia", "divisor"),
    [
        ({"carga_horaria_mensal": 220}, date(2026, 12, 15), 220),
        ({"carga_horaria_mensal": 220}, date(2026, 12, 16), 210),
        ({"carga_horaria_mensal": None}, date(2027, 1, 4), 210),
        ({"carga_horaria_mensal": 220}, date(2027, 12, 16), 200),
        ({"carga_horaria_mensal": 180}, date(2027, 1, 4), 180),  # menor e mais favoravel
        ({"carga_horaria_mensal": 220, "cnpj_terceirizado": "x"}, date(2027, 1, 4), 220),
    ],
)
def test_divisor_por_data_e_vinculo(cadastro, dia, divisor):
    assert divisor_da_hora({"tipo_pagamento": "mensal", **cadastro}, dia) == divisor


def test_pj_mensal_continua_com_a_carga_do_cadastro(pessoa):
    fid = pessoa(cnpj="11.444.777/0001-61")
    _ponto(fid, "2027-01-05")
    assert _mes(fid, 1, 2027)["pagamento_ext_50"] == 30


def test_banco_ativo_nao_paga_a_extra_nem_desconta_a_falta(pessoa):
    fid = pessoa(banco_horas_ativo=1)
    _ponto(fid, "2027-01-05", "2027-01-06")
    _ponto(fid, "2027-01-07", batidas=SEIS_HORAS)
    valores = _mes(fid, 1, 2027)
    assert valores["horas_no_banco"] is True
    assert valores["extras_50_min"] == 240 and valores["faltas_min"] == 120
    assert valores["valor_bruto"] == 2200
    assert get_resumo_mes(1, 2027)[0]["valor_bruto"] == 2200
    assert calcular_banco_horas(fid, 1, 2027, force_all=True)["saldo_acumulado_min"] == 120


def test_sem_banco_paga_a_extra_e_desconta_a_falta(pessoa):
    fid = pessoa(salario=2100)
    _ponto(fid, "2027-01-05")
    _ponto(fid, "2027-01-07", batidas=SEIS_HORAS)
    valores = _mes(fid, 1, 2027)
    assert (valores["pagamento_ext_50"], valores["desconto_faltas"]) == (30, 20)
    assert valores["valor_bruto"] == get_resumo_mes(1, 2027)[0]["valor_bruto"] == 2110


def _domingo_no_banco(ligado=True):
    save_politica_banco_horas(
        tipo_acordo="coletivo", validade_meses=6, atualizado_por="admin", domingo_no_banco=ligado
    )


def test_domingo_e_pago_em_dobro_mesmo_com_banco(pessoa):
    fid = pessoa(salario=2100, banco_horas_ativo=1)
    _ponto(fid, "2027-01-03", "2027-01-05")  # domingo de 10h e terca com 2h extras
    assert _mes(fid, 1, 2027)["valor_bruto"] == get_resumo_mes(1, 2027)[0]["valor_bruto"] == 2300
    assert calcular_banco_horas(fid, 1, 2027, force_all=True)["saldo_acumulado_min"] == 120
    assert resumo_jornada_funcionario(fid, 1, 2027, force_all=True)["saldo_min"] == 120
    func = {"tipo_pagamento": "mensal", "salario_mensal": 2100, "banco_horas_ativo": 1}
    assert calcular_valor_bruto_mensalista(func, 2, 10, 0, referencia=date(2027, 1, 28)) == 2300
    _domingo_no_banco()
    assert _mes(fid, 1, 2027)["valor_bruto"] == 2100
    assert resumo_jornada_funcionario(fid, 1, 2027, force_all=True)["saldo_min"] == 720
    assert calcular_valor_bruto_mensalista(func, 2, 10, 0, referencia=date(2027, 1, 28)) == 2100


def test_domingo_de_mes_fechado_segue_a_opcao_da_epoca(pessoa):
    fid = pessoa(salario=2100, banco_horas_ativo=1)
    _ponto(fid, "2027-01-03")
    _fechar(1, 2027)
    _domingo_no_banco()
    assert _mes(fid, 1, 2027)["valor_bruto"] == 2300


def test_opcao_do_domingo_exige_acordo_coletivo_e_e_mantida(pessoa):
    with pytest.raises(ValueError, match="acordo coletivo"):
        save_politica_banco_horas(tipo_acordo="individual", domingo_no_banco=True)
    _domingo_no_banco()
    assert save_politica_banco_horas(tipo_acordo="coletivo")["domingo_no_banco"] is True


@pytest.mark.parametrize(("domingo", "custo"), [(False, 200), (True, 0)])
def test_custo_do_painel_segue_o_divisor_e_o_banco(pessoa, domingo, custo):
    com, sem = pessoa(salario=2100, banco_horas_ativo=1), pessoa("390.533.447-05", salario=2100)
    for fid in (com, sem):
        # Os paineis leem as extras gravadas no dia, como as telas de ponto fazem.
        upsert_registro(fid, "2027-01-03", *DEZ_HORAS, "Trabalho", 0, 10)
        upsert_registro(fid, "2027-01-05", *DEZ_HORAS, "Trabalho", 2, 0)
        AnalyticsModel.sincronizar_funcionario_periodo(fid, 1, 2027)
    if domingo:
        _domingo_no_banco()
    for sql in (_sql_custo_horas_extras(), AnalyticsService._sql_custo_horas_extras()):
        with get_conn() as conn:
            linhas = conn.execute(
                f"SELECT f.id, SUM({sql}) FROM fato_ponto_dia fp "
                "JOIN funcionarios f ON f.id=fp.funcionario_id GROUP BY f.id"
            ).fetchall()
        assert {linha[0]: round(linha[1], 2) for linha in linhas} == {com: custo, sem: 230}
    itens = {item["funcionario_id"]: item["custo_total"] for item in _itens_custo(1, 2027)}
    assert itens == {com: 2100 + custo, sem: 2330}


def test_credito_vencido_sem_uso_e_pago_uma_vez_como_extra(pessoa):
    fid = pessoa(salario=2100, banco_horas_ativo=1)
    _domingo_no_banco()
    _ponto(fid, "2027-01-05", "2027-01-06")  # 4h a 50%
    _ponto(fid, "2027-01-03")  # domingo: 10h a 100%
    _ponto(fid, "2027-03-02", batidas=SEIS_HORAS)  # usa 2h, primeiro das de 50%
    assert _mes(fid, 6, 2027)["pagamento_banco_vencido"] == 0
    # Sobram 2h a 50% e 10h a 100%, com hora de R$ 10.
    julho = _mes(fid, 7, 2027)
    assert julho["pagamento_banco_vencido"] == 230 and julho["valor_bruto"] == 2330
    assert _mes(fid, 8, 2027)["pagamento_banco_vencido"] == 0
    extrato = calcular_banco_horas(fid, 8, 2027, force_all=True)["extrato"]
    assert any("Pago como extra na folha de 07/2027" in item["descricao"] for item in extrato)


def test_vencimento_antes_do_ultimo_dia_do_mes(pessoa):
    fid = pessoa(salario=2100, banco_horas_ativo=1)
    _ponto(fid, "2027-02-02")  # vence em 28/08
    assert _mes(fid, 8, 2027)["pagamento_banco_vencido"] == 30
    assert _mes(fid, 9, 2027)["pagamento_banco_vencido"] == 0


def test_extra_anterior_a_dezembro_ja_foi_paga_e_nao_volta(pessoa):
    fid = pessoa(banco_horas_ativo=1)
    _ponto(fid, "2026-11-03")
    assert _mes(fid, 11, 2026)["pagamento_ext_50"] == 30
    assert _mes(fid, 5, 2027)["pagamento_banco_vencido"] == 0
    # Vence em 30/05 e some do saldo em junho, sem novo pagamento.
    extrato = calcular_banco_horas(fid, 6, 2027, force_all=True)["extrato"]
    assert any("Já pago no mês em que foi feito" in item["descricao"] for item in extrato)


def test_mes_fechado_nao_muda_com_o_cadastro_nem_com_o_prazo(pessoa):
    com, sem = pessoa(salario=2100, banco_horas_ativo=1), pessoa("390.533.447-05", salario=2100)
    for fid in (com, sem):
        _ponto(fid, "2027-01-05")
    _fechar(1, 2027)
    _banco_ativo(com, 0)
    _banco_ativo(sem, 1)
    save_politica_banco_horas(tipo_acordo="coletivo", validade_meses=12, atualizado_por="admin")
    assert _mes(com, 1, 2027)["valor_bruto"] == 2100
    assert _mes(sem, 1, 2027)["valor_bruto"] == 2130
    # Quem saiu do banco ainda recebe o que venceu, no prazo gravado (6 meses).
    assert _mes(com, 7, 2027)["pagamento_banco_vencido"] == 30
    # Quem entrou depois nao guarda a hora que ja recebeu.
    assert _mes(sem, 1, 2028)["pagamento_banco_vencido"] == 0
    assert calcular_banco_horas(sem, 2, 2027, force_all=True)["saldo_acumulado_min"] == 0
    with pytest.raises(ValueError, match="fechado"):
        add_ajuste(com, mes=1, ano=2027, minutos=-60)
    reabrir_fechamento_guiado(1, 2027, "admin", "corrigir cadastro")
    assert _mes(com, 1, 2027)["valor_bruto"] == 2130


def test_mes_fechado_pela_regra_anterior_conserva_o_valor(pessoa):
    fid = pessoa(banco_horas_ativo=1)
    _ponto(fid, "2026-12-17")
    _fechar(12, 2026)
    with get_conn() as conn:
        conn.execute("UPDATE fechamento_mensal_guiado SET regra_calculo=2")
        conn.commit()
    assert _mes(fid, 12, 2026)["pagamento_ext_50"] == 30


def test_projecao_usa_a_mesma_regra():
    func = {"tipo_pagamento": "mensal", "salario_mensal": 2100, "carga_horaria_mensal": 220}
    dia = date(2027, 1, 28)
    assert calcular_valor_bruto_mensalista(func, 2, 0, 0, referencia=dia) == 2130
    assert calcular_valor_bruto_mensalista({**func, "banco_horas_ativo": 1}, 2, 0, 3, referencia=dia) == 2100
