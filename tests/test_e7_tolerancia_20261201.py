"""E7 — P-01: informa a tolerância sem alterar o cálculo oficial."""

from __future__ import annotations

import pytest

from nucleo.swagger_specs import PONTO_SPECS
from servicos import ponto_service as ponto


@pytest.mark.parametrize(
    "valor,marcacoes,esperado",
    [
        (3, 2, (0, 3)),
        (0, 4, (0, 0)),
        (5, 1, (0, 5)),
        (6, 1, (6, 0)),
        (9, 4, (9, 0)),
    ],
)
def test_aplicar_tolerancia_informa_o_abatimento(valor, marcacoes, esperado):
    """Sem horario esperado compativel, so 5 min no dia (CLT art. 58 par. 1)."""
    horarios = ["08:00", "12:00", "13:00", "16:00"][:marcacoes]
    assert ponto.aplicar_tolerancia(valor, horarios, 480) == esperado


def test_calculo_preserva_totais_e_expoe_o_abatimento(monkeypatch):
    monkeypatch.setattr(ponto, "is_feriado", lambda _day: False)
    extra = ponto.calcular_mensalista_dia(
        {"carga_horaria": 8}, "2026-01-05", "08:00", "16:05", "", "", "", ""
    )
    assert extra["extras_50_min"] == 0
    assert extra["faltas_min"] == 0
    assert extra["tolerancia_aplicada_min"] == {"extras": 5, "faltas": 0}

    acima = ponto.calcular_mensalista_dia(
        {"carga_horaria": 8}, "2026-01-05", "08:00", "16:11", "", "", "", ""
    )
    assert acima["extras_50_min"] == 11
    assert acima["tolerancia_aplicada_min"] == {"extras": 0, "faltas": 0}

    falta = ponto.calcular_mensalista_dia(
        {"carga_horaria": 8}, "2026-01-05", "08:00", "15:57", "", "", "", ""
    )
    assert falta["faltas_min"] == 0
    assert falta["tolerancia_aplicada_min"] == {"extras": 0, "faltas": 3}


def test_build_days_propaga_tolerancia_e_zera_nos_demais_dias(monkeypatch):
    registros = {"2026-01-05": {"entrada1": "08:00", "saida1": "16:05"}}
    monkeypatch.setattr(ponto, "get_registros_mes", lambda *_a, **_kw: registros)
    monkeypatch.setattr(
        ponto,
        "get_funcionario",
        lambda *_a, **_kw: {"tipo_pagamento": "mensal", "carga_horaria": 8},
    )
    monkeypatch.setattr(ponto, "listar_origens_periodo", lambda *_a: {})
    monkeypatch.setattr(ponto, "is_feriado", lambda _day: False)

    days = ponto.build_ponto_days(1, 1, 2026)
    assert days[4]["extras_50_min"] == 0
    assert days[4]["tolerancia_aplicada_min"] == {"extras": 5, "faltas": 0}
    assert all(
        day["tolerancia_aplicada_min"] == {"extras": 0, "faltas": 0}
        for index, day in enumerate(days)
        if index != 4
    )


def test_pdf_real_inclui_o_abatimento_na_observacao(monkeypatch):
    import reportlab.rl_config as rl_config

    monkeypatch.setattr(rl_config, "pageCompression", 0)
    days = [{
        "dia": 5,
        "dia_sem": "Seg",
        "status_dia": "Trabalho",
        "observacao": "Conferência sintética",
        "tolerancia_aplicada_min": {"extras": 8, "faltas": 3},
    }]
    result = ponto.exportar_ponto_pdf({"nome": "Pessoa Sintética"}, days, {}, 1, 2026)
    assert result.startswith(b"%PDF-")
    content = result.decode("latin-1")
    assert "extras 8 min" in content
    assert "faltas 3 min" in content
    assert "Toler" in content
    assert ponto._tolerancia_observacao({}) == ""


def test_swagger_documenta_o_campo_aditivo():
    day_schema = PONTO_SPECS["api_ponto_get"]["responses"]["200"]["schema"][
        "properties"
    ]["days"]["items"]
    tolerancia = day_schema["properties"]["tolerancia_aplicada_min"]
    assert tolerancia["type"] == "object"
    assert tolerancia["properties"]["extras"]["type"] == "integer"
    assert tolerancia["properties"]["faltas"]["type"] == "integer"
