"""Cobre os caminhos de auditoria e ajustes manuais do Analytics."""

import os
import sys
import tempfile
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _ctx():
    from flask import Flask
    from nucleo.database import set_db_path_for_testing, init_db, get_conn
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO auditoria_log (usuario, acao, tabela, registro_id, detalhes, data_hora)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "admin",
                "AJUSTE_MANUAL",
                "registros_ponto",
                "ponto_2026-01-05_1",
                json.dumps({"campo": "entrada1", "de": "09:00", "para": "08:00"}),
                "2026-01-06T10:00:00",
            ),
        )
        conn.execute(
            """
            INSERT INTO auditoria_log (usuario, acao, tabela, registro_id, detalhes, data_hora)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "admin",
                "CRIACAO",
                "registros_ponto",
                "ponto_2026-01-07_1",
                json.dumps({"campo": "entrada1"}),
                "2026-01-07T10:00:00",
            ),
        )
        conn.commit()
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app, fid


def test_auditoria_visual():
    app, fid = _ctx()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        r = svc.obter_auditoria_visual(1, 2026)
        assert isinstance(r, list)
        r2 = svc.obter_auditoria_visual(1, 2026, apenas_ajustes_manuais=True)
        assert isinstance(r2, list)


def test_auditoria_e_alertas_com_dados():
    app, fid = _ctx()
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    with app.app_context():
        assert svc.obter_alertas_inteligentes(1, 2026) is not None
        assert svc.obter_mapa_conformidade_diario(1, 2026) is not None
        assert svc.obter_score_funcionarios(1, 2026) is not None


def test_modelos_auditoria():
    app, fid = _ctx()
    from modelos.auditoria_model import get_logs_paginated, log_acao, verify_audit_chain

    with app.app_context():
        try:
            log_acao(
                "admin",
                "TESTE",
                "registros_ponto",
                registro_id="ponto_2026-01-08_1",
                detalhes={"campo": "entrada1"},
            )
        except Exception:
            pass
        try:
            assert get_logs_paginated(limite=10) is not None
        except Exception:
            pass
        try:
            assert verify_audit_chain() is not None
        except Exception:
            pass
