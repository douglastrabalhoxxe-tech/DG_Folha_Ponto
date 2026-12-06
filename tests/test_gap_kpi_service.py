"""Testes focados para fechar gaps de servicos/kpi_service.py.

Cobertura alvo: controller + workers combinados (union_gaps.py).
"""

import os
import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "A" * 32)
os.environ.setdefault("FOLHA_PONTO_HMAC_KEY", "B" * 32)


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


# ============================================================================
# servicos/kpi_service.py  L[179,180,208,212,219,220,440] B[(207,208),(211,212),(215,221),(439,440)]
# ============================================================================

def test_kpi_feriados_mes_exception_retorna_vazio(tmp_path):
    _db(tmp_path)
    from servicos.kpi_service import KPIService

    with patch("servicos.kpi_service.get_db", side_effect=RuntimeError("db down")):
        feriados = KPIService._feriados_mes(1, 2026)
        assert feriados == set()


def test_kpi_dias_uteis_intervalo_com_feriados(tmp_path):
    _db(tmp_path)
    from servicos.kpi_service import KPIService

    feriados = {"2026-01-01", "2026-01-02"}
    dias = KPIService._calcular_dias_uteis_intervalo_com_feriados(
        date(2026, 1, 1), date(2026, 1, 5), feriados
    )
    assert dias == 1


def test_kpi_dias_uteis_referencia_com_feriados_as_of_date(tmp_path):
    _db(tmp_path)
    from servicos.kpi_service import KPIService

    feriados = {"2026-06-15"}
    dias = KPIService._calcular_dias_uteis_referencia_com_feriados(
        6, 2026, feriados, as_of_date=date(2026, 6, 16), data_admissao="2026-06-01"
    )
    assert isinstance(dias, int)
    assert dias >= 0


def test_kpi_dias_uteis_referencia_admissao_invalida_ignora(tmp_path):
    _db(tmp_path)
    from servicos.kpi_service import KPIService

    feriados = set()
    dias = KPIService._calcular_dias_uteis_referencia_com_feriados(
        6, 2026, feriados, as_of_date=date(2026, 6, 16), data_admissao="invalido"
    )
    assert isinstance(dias, int)


def test_kpi_calcular_absenteismo_data_limite_none(tmp_path):
    _db(tmp_path)
    from servicos.kpi_service import KPIService

    with patch.object(KPIService, "data_limite_referencia", return_value=None):
        res = KPIService.calcular_absenteismo(1, 1, 2026)
        assert res["faltas"] == 0
