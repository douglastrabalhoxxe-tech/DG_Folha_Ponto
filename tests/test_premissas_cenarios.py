"""Persistência real das premissas de cenário da previsão."""

import pytest


def test_premissas_persistem_e_recusam_fator_fora_da_faixa(tmp_path):
    from app import create_app
    from nucleo.database import get_db, init_db, set_db_path_for_testing
    from servicos.analytics_service import listar_premissas_cenarios, salvar_premissas_cenarios

    set_db_path_for_testing(str(tmp_path / "forecast.db"))
    init_db()
    app = create_app({"TESTING": True})
    with app.app_context():
        initial = listar_premissas_cenarios()
        assert [item["chave"] for item in initial] == ["conservador", "provavel", "agressivo"]
        result = salvar_premissas_cenarios(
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
            salvar_premissas_cenarios([{"chave": "provavel", "fator": 2.01}])
        assert next(item for item in listar_premissas_cenarios() if item["chave"] == "provavel")["fator"] == 1.2
