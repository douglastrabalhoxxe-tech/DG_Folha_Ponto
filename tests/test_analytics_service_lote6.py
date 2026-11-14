"""Cenário multi-mês para acionar ramos de tendência no AnalyticsService."""

import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _ambiente():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import (
        get_conn,
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    set_current_session("admin", "admin", None)

    fid = add_funcionario(
        "Teste Mensal", "39053344705", "", "", "Operador", 50,
        "2025-01-01", "Ativo", tipo_pagamento="hora",
        departamento="Operacao", carga_horaria=44,
    )
    with get_conn() as conn:
        # três meses de fato_ponto_dia para alimentar a consolidação e tendência
        mes_iter = [(11, 2025), (12, 2025), (1, 2026)]
        for mes, ano in mes_iter:
            for dia in range(1, 29):
                try:
                    d = date(ano, mes, dia)
                except ValueError:
                    continue
                if d.weekday() >= 5:
                    continue
                presente = 0 if (mes == 12 and dia == 6) or (mes == 11 and dia == 10) else 1
                he = 1.5 if dia == 1 else 0.0
                tipo = "falta" if not presente else "normal"
                conn.execute(
                    "INSERT OR IGNORE INTO fato_ponto_dia(funcionario_id, data_registro, presente, hora_entrada, hora_saida, duracao_horas, tipo_dia, atraso_minutos, saida_antecipada, horas_extras, mes, ano) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (fid, d.isoformat(), presente, "08:00", "17:00" if presente else "", 9.0 if presente else 0.0, tipo, 0, 0, he, mes, ano),
                )
        # uma ausência e horas extras extras
        conn.execute(
            "UPDATE fato_ponto_dia SET duracao_horas=12.0, horas_extras=3.5 WHERE funcionario_id=? AND data_registro='2026-01-02'",
            (fid,),
        )
        # saldo negativo no banco de horas
        conn.execute(
            "INSERT INTO banco_horas_ajustes(funcionario_id, mes, ano, minutos, tipo, descricao, criado_por, criado_em) "
            "VALUES (?, 1, 2026, -150, 'ajuste_rh', 'saldo negativo sintetico', 'teste', '2026-01-12T00:00:00')",
            (fid,),
        )
        conn.commit()

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    return app, fid, fid


def test_prever_absenteismo_multisource():
    app, fid, fid2 = _ambiente()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        r = svc.prever_absenteismo_e_custos(1, 2026, meses_historico=6)
        assert isinstance(r, dict)
        r = svc.prever_absenteismo_e_custos_sazonal(1, 2026)
        assert isinstance(r, dict)


def test_banco_horas_com_saldo_negativo():
    app, fid, fid2 = _ambiente()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        r = svc.obter_banco_horas_analytics(1, 2026)
        assert isinstance(r, dict)


def test_obter_auditoria_visual():
    app, fid, fid2 = _ambiente()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        r = svc.obter_auditoria_visual(1, 2026)
        assert isinstance(r, list) or r is not None
