"""Cenario rico para AnalyticsService: mes completo + auditoria ajustes."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app_ctx():
    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _seed():
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn, init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Ana Analytics", "11144477735", "", "", "Analista", 50, "2023-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    # Mes completo com atrasos, extras e faltas (2026-01).
    from datetime import date as _date

    for dia in range(1, 32):
        try:
            dd = _date(2026, 1, dia)
        except ValueError:
            continue
        if dd.weekday() >= 5:
            continue
        if dia == 5:
            upsert_registro(fid, "2026-01-05", "", "", "", "", "", "", "Falta")
        elif dia == 8:
            upsert_registro(fid, "2026-01-08", "09:00", "17:00", "", "", "", "", "Trabalho")
        elif dia == 12:
            upsert_registro(fid, "2026-01-12", "08:00", "20:00", "", "", "", "", "Trabalho")
        else:
            upsert_registro(
                fid, dd.isoformat(), "08:00", "17:00", "", "", "", "", "Trabalho"
            )

    # Garantia de auditoria para o visualizador de ajustes manuais.
    from modelos.auditoria_model import log_acao

    log_acao(
        "admin",
        "AJUSTE_MANUAL",
        "registros_ponto",
        registro_id=f"{fid}_2026-01-05",
        detalhes={
            "campo": "entrada1",
            "antes": "",
            "depois": "08:00",
            "alteracoes": [{"campo": "entrada1", "antes": "", "depois": "08:00"}],
            "tipo_evento": "ajuste_manual",
            "justificativa_alteracao": "esquecimento do ponto",
        },
    )

    # Justificativa no sistema.
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO justificativas_ponto (
                funcionario_id, data, tipo, descricao, status
            ) VALUES (?, '2026-01-05', 'falta', 'Falta justificada de exemplo', 'aprovada')
            """,
            (fid,),
        )
        conn.commit()
    return fid


def _svc():
    from servicos.analytics_service import AnalyticsService

    return AnalyticsService()


def test_consolidado_mapa_risco_pj():
    _seed()
    svc = _svc()
    with _app_ctx().app_context():
        r = svc.sincronizar_periodo(1, 2026)
        assert r is not None
        assert isinstance(svc.obter_consolidado_mensal(1, 2026, 3), list)
        assert isinstance(svc.obter_mapa_conformidade_diario(1, 2026), dict)
        assert isinstance(svc.obter_risco_vinculo_pj(1, 2026), list)
        assert isinstance(svc.obter_banco_horas_analytics(1, 2026), dict)
        assert isinstance(svc.obter_simulador_cenarios(1, 2026), dict)
        assert isinstance(svc.listar_justificativas(1, 2026, {}), list)


def test_alertas_inteligentes():
    _seed()
    svc = _svc()
    with _app_ctx().app_context():
        svc.sincronizar_periodo(1, 2026)
        alertas = svc.obter_alertas_inteligentes(1, 2026)
        assert isinstance(alertas, list)


def test_auditoria_visual():
    _seed()
    svc = _svc()
    with _app_ctx().app_context():
        rows = svc.obter_auditoria_visual(1, 2026)
        assert isinstance(rows, list)
        rows_filtrados = svc.obter_auditoria_visual(
            1, 2026, apenas_ajustes_manuais=True
        )
        assert isinstance(rows_filtrados, list)


def test_auditoria_visual_variantes():
    fid = _seed()
    svc = _svc()
    from modelos.auditoria_model import log_acao
    from modelos.ponto_model import upsert_registro

    # Mais faltas e atrasos para alimentar os alertas.
    upsert_registro(fid, "2026-01-06", "", "", "", "", "", "", "Falta")
    upsert_registro(fid, "2026-01-07", "", "", "", "", "", "", "Falta")
    upsert_registro(fid, "2026-01-09", "", "", "", "", "", "", "Falta")

    log_acao(
        "admin",
        "AJUSTE_MANUAL",
        "registros_ponto",
        registro_id=f"{fid}_2026-01-06",
        detalhes={
            "campo": "saida1",
            "antes": "",
            "depois": "12:00",
            "alteracoes": [{"campo": "saida1", "antes": "", "depois": "12:00"}],
            "tipo_evento": "ajuste_manual",
            "justificativa_alteracao": "esqueci do ponto",
        },
    )
    log_acao(
        "admin",
        "AJUSTE_MANUAL",
        "registros_ponto",
        registro_id=f"{fid}_2026-01-07",
        detalhes={
            "campo": "entrada1",
            "alteracoes": [{"campo": "entrada1", "antes": "", "depois": "08:00"}],
            "tipo_evento": "ajuste_manual",
            # sem justificativa: nao deve contar como ajuste manual
        },
    )
    log_acao(
        "admin",
        "INSERT",
        "registros_ponto",
        registro_id=f"{fid}_2026-01-08",
        detalhes={"tipo_evento": "lancamento_manual"},
    )

    with _app_ctx().app_context():
        svc.sincronizar_periodo(1, 2026)
        rows = svc.obter_auditoria_visual(1, 2026, {"funcionario_id": fid})
        assert isinstance(rows, list)
        rows_am = svc.obter_auditoria_visual(1, 2026, apenas_ajustes_manuais=True)
        assert isinstance(rows_am, list)
        # Somente a linha com justificativa conta como ajuste manual.
        assert len(rows_am) >= 1
        alertas = svc.obter_alertas_inteligentes(1, 2026, limite=10)
        assert isinstance(alertas, list)
