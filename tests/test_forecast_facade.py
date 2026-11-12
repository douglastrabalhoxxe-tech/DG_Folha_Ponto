"""Importação e persistência reais da fachada de premissas de forecast."""

import pytest


def test_forecast_facade_importavel():
    from servicos.analytics_forecast_service import AnalyticsForecastService

    assert callable(AnalyticsForecastService.listar_premissas)
    assert callable(AnalyticsForecastService.salvar_premissas)


def test_forecast_facade_persiste_premissas_em_base_sintetica(tmp_path):
    from app import create_app
    from nucleo.database import get_db, init_db, set_db_path_for_testing
    from servicos.analytics_forecast_service import AnalyticsForecastService

    set_db_path_for_testing(str(tmp_path / "forecast.db"))
    init_db()
    app = create_app({"TESTING": True})
    facade = AnalyticsForecastService()
    with app.app_context():
        initial = facade.listar_premissas()
        assert [item["chave"] for item in initial] == ["conservador", "provavel", "agressivo"]
        result = facade.salvar_premissas(
            {"cenarios": [{"chave": "provavel", "fator": 1.2, "descricao": "Premissa sintetica"}]},
            usuario="auditor.sintetico",
        )
        updated = next(item for item in result if item["chave"] == "provavel")
        assert updated["fator_custo"] == 1.2
        assert updated["fator_absenteismo"] == 1.2
        assert updated["fator_custo_ampliado"] == 1.2
        assert updated["atualizado_por"] == "auditor.sintetico"
        stored = get_db().execute("SELECT descricao FROM analytics_scenario_assumptions WHERE chave='provavel'").fetchone()
        assert stored[0] == "Premissa sintetica"
        with pytest.raises(ValueError, match="entre 0.5 e 2.0"):
            facade.salvar_premissas([{"chave": "provavel", "fator": 2.01}])
        assert next(item for item in facade.listar_premissas() if item["chave"] == "provavel")["fator"] == 1.2
