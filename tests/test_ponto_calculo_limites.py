"""Contratos do cálculo existente: tolerância, turnos, abono e apresentação."""

import sqlite3
from contextlib import closing

import pytest

from servicos import ponto_service as ponto


@pytest.mark.parametrize(
    "day,status,times,total,extra50,extra100,falta",
    [
        ("2026-01-05", "Trabalho", ("08:00", "16:50", "", "", "", ""), 530, 50, 0, 0),
        ("2026-01-05", "Trabalho", ("08:00", "16:10", "", "", "", ""), 490, 10, 0, 0),
        ("2026-01-05", "Trabalho", ("08:00", "16:05", "", "", "", ""), 485, 0, 0, 0),
        ("2026-01-05", "Trabalho", ("08:00", "15:50", "", "", "", ""), 470, 0, 0, 10),
        ("2026-01-05", "Trabalho", ("08:00", "15:55", "", "", "", ""), 475, 0, 0, 0),
        ("2026-01-05", "Trabalho", ("08:00", "15:49", "", "", "", ""), 469, 0, 0, 11),
        ("2026-01-05", "Trabalho", ("08:00", "16:11", "", "", "", ""), 491, 11, 0, 0),
        ("2026-01-05", "Trabalho", ("FALTA", "FALTA", "13:00", "16:00", "", ""), 180, 0, 0, 300),
        ("2026-01-05", "Trabalho", ("08:00", "13:00", "FALTA", "", "", ""), 300, 0, 0, 180),
        ("2026-01-05", "Trabalho", ("08:00", "12:00", "FALTA", "FALTA", "", ""), 240, 0, 0, 240),
        ("2026-01-05", "Trabalho", ("08:00", "11:59", "FALTA", "FALTA", "", ""), 239, 0, 0, 241),
        ("2026-01-05", "Trabalho", ("FALTA", "FALTA", "FALTA", "FALTA", "", ""), 0, 0, 0, 480),
        ("2026-01-05", "Trabalho", ("08:00", "12:00", "13:00", "17:00", "FALTA", ""), 480, 0, 0, 0),
        ("2026-01-05", "Trabalho", ("08:00", "17:00", "FALTA", "", "", ""), 540, 60, 0, 0),
        ("2026-01-10", "Trabalho", ("08:00", "12:00", "FALTA", "", "", ""), 240, 240, 0, 0),
        ("2026-01-05", "Atestado", ("", "", "", "", "", ""), 480, 0, 0, 0),
        ("2026-01-05", "Folga", ("", "", "", "", "", ""), 0, 0, 0, 0),
        ("2026-01-05", "Falta", ("08:00", "16:00", "", "", "", ""), 0, 0, 0, 480),
        ("2026-01-10", "Trabalho", ("08:00", "12:00", "", "", "", ""), 240, 240, 0, 0),
        ("2026-01-11", "Trabalho", ("08:00", "12:00", "", "", "", ""), 240, 0, 240, 0),
        ("2026-01-05", "Feriado municipal", ("08:00", "12:00", "", "", "", ""), 240, 0, 240, 0),
        ("2026-01-05", "Trabalho", ("", "", "", "", "", ""), 0, 0, 0, 0),
    ],
)
def test_calculo_existente_nos_limites(monkeypatch, day, status, times, total, extra50, extra100, falta):
    # Calendário é uma dependência externa; cálculo e normalização são reais.
    monkeypatch.setattr(ponto, "is_feriado", lambda _day: False)
    result = ponto.calcular_mensalista_dia({"carga_horaria": 8, "tipo_pagamento": "mensal"}, day, *times, status)
    assert (result["total"], result["extras_50_min"], result["extras_100_min"], result["faltas_min"]) == (
        total, extra50, extra100, falta,
    )
    if "FALTA" in times:
        assert all(result[key] != "FALTA" for key in ("e1", "s1", "e2", "s2", "e3", "s3"))


HORARIO_8H = {"entrada1": "08:00", "saida1": "12:00", "entrada2": "13:00", "saida2": "17:00"}


@pytest.mark.parametrize(
    "times,extra50,falta",
    [
        (("08:00", "13:00", "FALTA", "FALTA", "", ""), 60, 240),  # decisao do usuario: nao se abatem
        (("FALTA", "FALTA", "13:00", "18:00", "", ""), 60, 240),
        (("08:00", "12:00", "FALTA", "FALTA", "", ""), 0, 240),
        (("08:00", "11:30", "FALTA", "FALTA", "", ""), 0, 270),
        (("08:00", "11:57", "FALTA", "FALTA", "", ""), 0, 240),  # 3 min tolerados no turno trabalhado
        (("FALTA", "FALTA", "FALTA", "FALTA", "", ""), 0, 480),
        (("08:00", "12:00", "13:00", "17:00", "FALTA", ""), 0, 0),
        (("09:00", "12:00", "13:00", "18:00", "", ""), 0, 0),  # atraso compensado segue pelo total do dia
        (("08:00", "13:00", "", "", "", ""), 0, 180),  # sem a marcacao FALTA, idem
    ],
)
def test_falta_de_turno_e_extra_contam_em_separado(monkeypatch, times, extra50, falta):
    from servicos import ponto_import_service

    monkeypatch.setattr(ponto, "is_feriado", lambda _day: False)
    monkeypatch.setattr(ponto_import_service, "expected_schedule_config", lambda: HORARIO_8H)
    clt = {"carga_horaria": 8, "tipo_pagamento": "mensal"}
    dia = ponto.calcular_mensalista_dia(clt, "2026-01-05", *times, "Trabalho")
    assert (dia["extras_50_min"], dia["faltas_min"]) == (extra50, falta)


@pytest.mark.parametrize("regra", [0, 1])
@pytest.mark.parametrize(
    "times,extra50,falta",
    [
        (("08:00", "12:00", "FALTA", "FALTA", "", ""), 0, 0),
        (("08:00", "11:59", "FALTA", "FALTA", "", ""), 0, 241),
        (("08:00", "13:00", "FALTA", "FALTA", "", ""), 60, 0),
        (("FALTA", "FALTA", "FALTA", "FALTA", "", ""), 0, 0),
    ],
)
def test_mes_ja_fechado_conserva_o_turno_com_falta_de_entao(monkeypatch, regra, times, extra50, falta):
    monkeypatch.setattr(ponto, "is_feriado", lambda _day: False)
    monkeypatch.setattr(ponto, "_regra_do_mes", lambda _mes, _ano: regra)
    clt = {"carga_horaria": 8, "tipo_pagamento": "mensal"}
    dia = ponto.calcular_mensalista_dia(clt, "2026-01-05", *times, "Trabalho")
    assert (dia["extras_50_min"], dia["faltas_min"]) == (extra50, falta)


@pytest.mark.parametrize(
    "times,extra50,falta",
    [
        (("08:00", "12:00", "FALTA", "FALTA", "", ""), 0, 0),
        (("08:00", "11:30", "FALTA", "FALTA", "", ""), 0, 30),
        (("08:00", "13:00", "FALTA", "FALTA", "", ""), 60, 0),
        (("FALTA", "FALTA", "FALTA", "FALTA", "", ""), 0, 0),
        (("08:00", "12:00", "", "", "", ""), 0, 240),
    ],
)
def test_pj_mensal_nao_tem_desconto_do_turno_com_falta(monkeypatch, times, extra50, falta):
    monkeypatch.setattr(ponto, "is_feriado", lambda _day: False)
    pj = {"carga_horaria": 8, "tipo_pagamento": "mensal", "cnpj_terceirizado": "11.444.777/0001-61"}
    dia = ponto.calcular_mensalista_dia(pj, "2026-01-05", *times, "Trabalho")
    assert (dia["extras_50_min"], dia["faltas_min"]) == (extra50, falta)


def test_conversao_sqlite_row_preserva_conteudo():
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT 8 AS carga_horaria, 'mensal' AS tipo_pagamento").fetchone()
        assert ponto._row_to_dict(row) == {"carga_horaria": 8, "tipo_pagamento": "mensal"}
    assert ponto._row_to_dict(None) is None
    data = {"carga_horaria": 6}
    assert ponto._row_to_dict(data) is data


def test_apresentacao_dias_preserva_horarios_legados_e_abonos(monkeypatch):
    registros = {
        "2026-02-02": {"status_dia": "Atestado"},
        "2026-02-03": {"entrada1": "08:00:30", "saida1": "12:00:59", "entrada2": "13:00", "saida2": "17:00"},
        "2026-02-04": {"saida1": "FALTA", "entrada2": "--", "observacao": "Conferir marcação legada"},
        "2026-02-05": {"status_dia": "Falta"},
    }
    monkeypatch.setattr(ponto, "get_registros_mes", lambda *_a, **_kw: registros)
    monkeypatch.setattr(ponto, "get_funcionario", lambda *_a, **_kw: {"tipo_pagamento": "mensal", "carga_horaria": 8})
    monkeypatch.setattr(ponto, "listar_origens_periodo", lambda *_a: {})
    monkeypatch.setattr(ponto, "is_feriado", lambda _day: False)
    days = ponto.build_ponto_days(1, 2, 2026)
    assert len(days) == 28
    assert days[1]["total_min"] == 480
    assert days[1]["faltas_min"] == 0
    assert days[2]["e1"] == "08:00:30"
    assert days[2]["e2"] == "13:00:00"
    assert days[3]["s1"] == "FALTA"
    assert days[3]["e2"] == "--"
    assert days[4]["status_dia"] == "Falta"
    assert days[4]["total"] == "00:00"
    assert days[4]["faltas_min"] == 480
    assert days[5]["tem_registro"] is False


def test_pdf_tem_conteudo_real_sem_alterar_dias():
    days = [{"dia": 1, "dia_sem": "Qui", "e1": "FALTA", "observacao": "Texto <sintetico>", "status_dia": "Falta"}]
    # ReportLab real, incluindo horário legado sem dois-pontos.
    result = ponto.exportar_ponto_pdf({"nome": "Pessoa Sintetica"}, days, {}, 1, 2026)
    assert result.startswith(b"%PDF-")
    assert b"%%EOF" in result
    assert days[0]["observacao"] == "Texto <sintetico>"
