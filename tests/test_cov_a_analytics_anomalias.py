"""Cobertura de regras explicáveis de anomalia com dados sintéticos."""

import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _row(day, entrada1="08:00", saida1="12:00", entrada2="13:00", saida2="18:00", extras=2, fid=1, dept="Operacao"):
    return {
        "funcionario_id": fid,
        "funcionario": "Ana Anomalias",
        "nome": "Ana Anomalias",
        "departamento": dept,
        "data": day,
        "entrada1": entrada1,
        "saida1": saida1,
        "entrada2": entrada2,
        "saida2": saida2,
        "horas_extras": extras,
    }


def test_helpers_e_deteccao_densa():
    import servicos.analytics_anomalias as aa

    assert aa._minutos("25:00") is None
    assert aa._minutos("13:99") is None
    assert aa._minutos("08:00") == 480
    assert aa._coordenada({"latitude": "91", "longitude": "0"}) is None
    assert aa._coordenada_fixa({"gps_latitude_fixa": "-23.0", "gps_longitude_fixa": "x"}) is None
    assert aa._distancia_km((0.0, 0.0), (0.0, 0.0)) == 0.0

    inicio = date(2026, 1, 5)
    rows = [_row((inicio + timedelta(days=i)).isoformat(), extras=3 if i < 6 else 0) for i in range(7)]

    # Inviável por ordem e sobreposição repetida.
    rows.append(_row("2026-01-12", "09:00", "08:00", "07:00", "06:00"))

    # Grande desvio após histórico suficiente.
    rows.append(_row("2026-01-13", "17:30", "20:00", "", ""))

    origens = [
        {"funcionario_id": 1, "dispositivo_id": "dev-compartilhado"}
        for _ in range(4)
    ]
    origens.extend({"funcionario_id": fid, "dispositivo_id": "dev-compartilhado"} for fid in range(2, 10))

    localizacoes = []
    # Pontos móveis do mesmo local: três juntos e um distante > 5 km.
    for i, lon in enumerate((-46.60, -46.601, -46.599, -46.45), start=1):
        localizacoes.append({
            "funcionario_id": 1,
            "data_hora": f"2026-01-14T0{i}:00:00",
            "latitude": -23.55,
            "longitude": lon,
            "precisao_metros": 10,
            "obra_local": "Obra Centro",
            "dispositivo_id": "dev-compartilhado",
        })
    # Dois pontos de referência fixa permitem a regra de proximidade com deslocamento.
    localizacoes.append({
        "funcionario_id": 1,
        "data_hora": "2026-01-14T10:00:00",
        "latitude": -23.55,
        "longitude": -45.70,
        "precisao_metros": 10,
        "obra_local": "Obra Centro",
        "dispositivo_id": "dev-compartilhado",
        "dispositivo_nome": "Kiosque",
        "gps_latitude_fixa": -23.55,
        "gps_longitude_fixa": -46.60,
    })

    ajustes = [
        {"funcionario_id": 1, "data": row["data"], "usuario": f"rh{i % 2 + 1}"}
        for i, row in enumerate(rows[:5])
    ]

    resultado = aa.detectar_anomalias_avancadas(rows, origens, localizacoes, ajustes)
    tipos = {item["tipo"] for item in resultado}

    for esperado in (
        "Horários excessivamente arredondados",
        "Horas extras concentradas",
        "Sequência excessiva de dias trabalhados",
        "Intervalo de jornada impossível",
        "Uso atípico do mesmo dispositivo",
        "Localização móvel fora do padrão recente",
        "Ajustes manuais frequentes",
    ):
        assert esperado in tipos


def test_helpers_invalidos_e_ramos_dispersos():
    import servicos.analytics_anomalias as aa

    assert aa._valor({"a": 1}, "b", "p") == "p"
    assert aa._item({"departamento": None}, "tipo", "detalhe", "9", "e", "r")["departamento"] == "Sem setor"
    assert aa._minutos("08:8") is None
    assert aa._minutos("8:80") is None
    assert aa._coordenada({"latitude": "nan", "longitude": "0"}) is None
    assert aa._coordenada_fixa({"gps_latitude_fixa": "nan", "gps_longitude_fixa": "0"}) is None
    assert aa._row_na_data({"data": "2026-01-01"}, {"data_hora": "2026-01-02T08:00:00"})["data"] == "2026-01-02"

    rows = [_row("2026-01-01", "08:13", "12:07", "13:11", "17:29")]
    result = aa.detectar_anomalias_avancadas(rows)
    assert result == []
