"""Restantes do lote 6: cobrir ou documentar as últimas linhas do analytics."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    set_current_session("admin", "admin", None)
    return d, db


def _add_funcionario(**kwargs):
    from modelos.funcionarios_model import add_funcionario

    base = dict(
        nome="Analytics Restante",
        cpf="52998224725",
        cnpj_terc="",
        pix="",
        cargo="Operador",
        valor_hora=50,
        data_admissao="2025-01-01",
        status="Ativo",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
        carga_horaria=10,
        departamento="Operacao",
    )
    base.update(kwargs)
    return add_funcionario(**base)


def _insert_fato(conn, fid, data_iso, presente, duracao, extras, status="normal", atraso=0):
    from datetime import datetime

    d = datetime.strptime(data_iso, "%Y-%m-%d")
    conn.execute(
        """INSERT OR REPLACE INTO fato_ponto_dia
           (funcionario_id, data_registro, presente, hora_entrada, hora_saida,
            duracao_horas, tipo_dia, atraso_minutos, saida_antecipada,
            horas_extras, horas_extras_50, horas_extras_100,
            turno, status, mes, ano, semana, dia_semana)
           VALUES (?, ?, ?, '08:00', '18:00', ?, ?, ?, 0, ?, ?, 0.0,
                   'matutino', ?, ?, ?, ?, ?)""",
        (
            fid, data_iso, presente, duracao,
            "normal", atraso, extras, extras, status,
            d.month, d.year, d.isocalendar()[1], d.strftime("%A"),
        ),
    )


def test_consolidado_else_data_limite_none():
    d, db = _db()
    from datetime import datetime as dt

    import servicos.kpi_service as kpi_module

    original = kpi_module.KPIService._hoje
    kpi_module.KPIService._hoje = staticmethod(lambda: dt(2026, 1, 1).date())
    try:
        from flask import Flask

        app = Flask(__name__)
        app.config["SECRET_KEY"] = "segredo-de-teste"
        with app.app_context():
            from servicos.analytics_service import AnalyticsService

            svc = AnalyticsService()
            assert svc.obter_consolidado_mensal(1, 2026, 6, None) == []
    finally:
        kpi_module.KPIService._hoje = original


def test_salvar_premissas_forecast_invalida_cache():
    d, db = _db()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        payload = {
            "cenarios": [
                {"chave": "provavel", "fator": 1.1},
                {"chave": "agressivo", "fator": 1.2},
            ]
        }
        r = svc.salvar_premissas_forecast(payload, usuario="teste")
        assert isinstance(r, list)


def test_add_risco_bucket_direto():
    from servicos.analytics_service import AnalyticsService

    buckets: dict[str, dict[str, object]] = {}
    AnalyticsService._add_risco_bucket(buckets, "c1", 100.0, 2)
    assert buckets["c1"]["valor_estimado"] == 100.0
    assert buckets["c1"]["ocorrencias"] == 2


def test_mapa_intervalos_rows():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario()

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2, entrada3, saida3,
                total_horas, status_dia, horas_extras, horas_extras_100)
               VALUES (?, '2026-01-05', '08:00', '23:00', '', '', '', '',
                       15.0, 'Trabalho', 0.0, 0.0)""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2, entrada3, saida3,
                total_horas, status_dia, horas_extras, horas_extras_100)
               VALUES (?, '2026-01-06', '06:00', '17:00', '', '', '', '',
                       11.0, 'Trabalho', 0.0, 0.0)""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2, entrada3, saida3,
                total_horas, status_dia, horas_extras, horas_extras_100)
               VALUES (?, '2026-01-07', '08:00', '', '', '', '', '',
                       0.0, 'Trabalho', 0.0, 0.0)""",
            (fid,),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.obter_mapa_intervalos(1, 2026)
        tipos = {item["tipo"] for item in r["ocorrencias"]}
        assert "Interjornada" in tipos
        assert "Marcação incompleta" in tipos

        # mês futuro → todas as rows descartadas, incluindo a entrada isolada
        r = svc.obter_mapa_intervalos(12, 2099)
        assert r["ocorrencias"] == []


def test_ranking_eficiencia_e_calendario_com_risco():
    d, db = _db()
    fid = _add_funcionario()
    from nucleo.database import get_conn

    with get_conn() as conn:
        for dia, horas, extras in ((5, 11.5, 6.0), (6, 11.5, 6.0), (7, 11.5, 4.0), (8, 11.5, 4.0)):
            _insert_fato(conn, fid, f"2026-01-{dia:02d}", 1, horas, extras)
            conn.execute(
                """INSERT INTO registros_ponto
                   (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                    total_horas, status_dia, horas_extras)
                   VALUES (?, ?, '08:00', '23:00', '', '', ?, 'Trabalho', ?)""",
                (fid, f"2026-01-{dia:02d}", horas, extras),
            )
        # dia isolado com registro incompleto → peso 1 ou 2 → status "atencao"
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                total_horas, status_dia, horas_extras)
               VALUES (?, '2026-01-13', '08:00', '', '', '', 0.0, 'Trabalho', 0.0)""",
            (fid,),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.obter_ranking_eficiencia_setores(1, 2026)
        assert r["setores"]
        r = svc.obter_calendario_risco(1, 2026)
        assert any(item["status"] == "atencao" for item in r["dias"])


def test_exports_com_dados_densos():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario(banco_horas_ativo=1, assinatura_digital_ativa=1)
    fid_pj = _add_funcionario(
        nome="PJ Integrante",
        tipo_pagamento="hora",
        cpf="11144477735",
        cnpj_terc="11222333000181",
        cargo="Prestador",
        salario_mensal=0,
        valor_hora=80,
        departamento="Operacao",
    )
    with get_conn() as conn:
        for dia, horas, extras in ((5, 11.5, 6.0), (6, 11.5, 6.0), (7, 11.5, 4.0), (8, 11.5, 4.0)):
            _insert_fato(conn, fid, f"2026-01-{dia:02d}", 1, horas, extras)
            conn.execute(
                """INSERT INTO registros_ponto
                   (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                    total_horas, status_dia, horas_extras)
                   VALUES (?, ?, '08:00', '23:00', '', '', ?, 'Trabalho', ?)""",
                (fid, f"2026-01-{dia:02d}", horas, extras),
            )
            _insert_fato(conn, fid_pj, f"2026-01-{dia:02d}", 1, 10.0, 0.0)
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                total_horas, status_dia, horas_extras)
               VALUES (?, '2026-01-05', '08:00', '23:00', '', '',
                       15.0, 'Trabalho', 0.0)""",
            (fid_pj,),
        )
        conn.execute(
            """INSERT INTO banco_horas_ajustes
               (funcionario_id, mes, ano, minutos, tipo, descricao, criado_por, criado_em)
               VALUES (?, 1, 2026, -300, 'ajuste_rh', 'falta sintetica', 'teste', '2026-01-12T00:00:00')""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO justificativas_ponto
               (funcionario_id, data, tipo, descricao, status, anexo_path,
                criado_por, criado_em, atualizado_em)
               VALUES (?, '2026-01-05', 'falta', 'falta sintetica', 'pendente', '',
                       'teste', '2026-01-05T00:00:00', '2026-01-05T00:00:00')""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'AJUSTE_MANUAL', 'registros_ponto', ?, ?, datetime('now'))""",
            (
                f"{fid}_2026-01-05",
                f'{{"funcionario_id": {fid}, "data": "2026-01-05", "tipo_evento": "ajuste_manual", '
                f'"justificativa_alteracao": "m", "alteracoes": [{{"antes": 1}}]}}',
            ),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        csv_bytes = svc.exportar_inteligencia_csv(1, 2026)
        assert "Simulador 40h" in csv_bytes
        assert "PJ Monitorado" in csv_bytes or "Risco Contratual PJ" in csv_bytes

        html = svc.exportar_inteligencia_excel_html(1, 2026)
        assert "Simulador 40h" in html
        assert "PJ Monitorado" in html or "Risco Contratual PJ" in html

        pacote_xlsx = svc.exportar_pacote_mensal_auditoria_xlsx(1, 2026)
        assert isinstance(pacote_xlsx, bytes) and len(pacote_xlsx) > 100

        xlsx_bytes = svc.exportar_inteligencia_operacional_xlsx(1, 2026)
        assert isinstance(xlsx_bytes, bytes) and len(xlsx_bytes) > 100


def test_vales_horista_sem_salario_mensal():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario(
        nome="Horista Vales",
        tipo_pagamento="hora",
        cnpj_terc="",
        salario_mensal=0,
        valor_hora=50,
    )
    from nucleo.field_crypto import encrypt_decimal

    valor_enc = encrypt_decimal(10.0)
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO fato_vales
               (funcionario_id, mes, ano, valor_concedido, valor_utilizado,
                saldo_restante, data_concessao, data_utilizacao, status)
               VALUES (?, 1, 2026, ?, ?, ?, '2026-01-05', '2026-01-05', 'utilizado')""",
            (fid, valor_enc, valor_enc, valor_enc),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc._listar_vales_por_funcionario(1, 2026, {})
        assert isinstance(r, dict)


def test_score_pos_admissao():
    d, db = _db()
    fid = _add_funcionario(data_admissao="2026-06-01")
    from nucleo.database import get_conn

    with get_conn() as conn:
        _insert_fato(conn, fid, "2025-12-05", 1, 10.0, 0.0)
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.obter_score_funcionarios(12, 2025)
        # funcionário admitido depois do período é ignorado
        assert all(item["funcionario_id"] != fid for item in r)


def test_alertas_ajustes_sem_funcionario():
    d, db = _db()
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'AJUSTE_MANUAL', 'registros_ponto', ?, ?, datetime('now'))""",
            (
                "prefixo_invalido_2026-01-05",
                '{"data": "2026-01-05", "tipo_evento": "ajuste_manual", '
                '"justificativa_alteracao": "m", "alteracoes": [{"antes": 1}]}',
            ),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.obter_alertas_inteligentes(1, 2026)
        assert isinstance(r, list)


def test_auditoria_enc_invalido_e_filtro_funcionario():
    d, db = _db()
    fid = _add_funcionario()
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'AJUSTE_MANUAL', 'registros_ponto', ?, 'enc:v1:token-invalido', datetime('now'))""",
            (f"{fid}_2026-01-05",),
        )
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'AJUSTE_MANUAL', 'registros_ponto', ?, ?, datetime('now'))""",
            (
                f"{fid}_2026-01-05",
                f'{{"funcionario_id": {fid}, "data": "2026-01-05"}}',
            ),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        # linha com token corrompido cai no ramo de exceção
        eventos = svc.obter_auditoria_visual(1, 2026)
        assert len(eventos) >= 1
        # filtro de funcionário diferente descarta todos
        eventos = svc.obter_auditoria_visual(1, 2026, {"funcionario_id": 999999})
        assert eventos == []


def test_mapa_future_day_continue_patched():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                total_horas, status_dia, horas_extras)
               VALUES (?, '2026-11-25', '08:00', '23:00', '', '',
                       15.0, 'Trabalho', 6.0)""",
            (fid,),
        )
        conn.commit()

    from datetime import datetime as dt

    import servicos.kpi_service as kpi_module

    original = kpi_module.KPIService._hoje
    kpi_module.KPIService._hoje = staticmethod(lambda: dt(2026, 11, 13).date())
    try:
        from flask import Flask

        app = Flask(__name__)
        app.config["SECRET_KEY"] = "segredo-de-teste"
        with app.app_context():
            from servicos.analytics_service import AnalyticsService

            svc = AnalyticsService()
            mapa = svc.obter_mapa_conformidade_diario(11, 2026)
            assert mapa["dias"] == []
            intervalos = svc.obter_mapa_intervalos(11, 2026)
            assert intervalos["ocorrencias"] == []
    finally:
        kpi_module.KPIService._hoje = original
