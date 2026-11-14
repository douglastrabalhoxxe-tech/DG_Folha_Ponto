"""Testes diretos dos helpers dos módulos analíticos pequenos do lote 6."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def test_regras_as_float():
    from servicos.analytics_regras_service import _as_float

    assert _as_float("2.5") == 2.5
    assert _as_float("abc", default=1.5) == 1.5
    assert _as_float(7) == 7.0


def test_normalizar_data_base_datetime():
    from datetime import date, datetime

    from servicos.analytics_common import normalizar_data_base

    assert normalizar_data_base(datetime(2026, 11, 13, 10, 30)) == date(2026, 11, 13)
    assert normalizar_data_base(date(2026, 11, 13)) == date(2026, 11, 13)
    assert normalizar_data_base(None) is not None


def test_projecao_to_float():
    from servicos.analytics_projecao_pagamento import _to_float

    assert _to_float(None) == 0.0
    assert _to_float("") == 0.0
    assert _to_float("2") == 2.0


def test_regras_obter_regras_fallback(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})

    from servicos.analytics_regras_service import AnalyticsRegrasService

    with app.app_context():
        r = AnalyticsRegrasService().obter_regras_trabalhistas()
        assert isinstance(r, dict)
