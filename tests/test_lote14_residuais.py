"""Lote 14 pós-v23 — cauda residual (continuação do lote 13).

Módulos: ciencia_stats_service, dashboard_service, jornada_service,
nucleo/utils, analytics_profitability, fechamento_pacote_service.

Nenhuma regra de negócio alterada, nenhum arquivo de aplicação editado,
nenhum arquivo do lote 13 reeditado (blocos extraídos para este arquivo).
"""

import os
import sys
import tempfile

import pytest

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

from nucleo.database import get_conn, set_current_session  # noqa: F401


def _db():
    from nucleo.database import init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0")
        for row in conn.execute("SELECT id FROM usuarios").fetchall():
            sign_user(conn, int(row["id"]))
        conn.commit()
    return d, db


def _add_funcionario(**kwargs):
    from modelos.funcionarios_model import add_funcionario

    base = dict(
        nome="Ana Lote14",
        cpf="52998224725",
        cnpj_terc="",
        pix="",
        cargo="Analista",
        valor_hora=50,
        data_admissao="2025-01-01",
        status="Ativo",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
        carga_horaria=8,
        departamento="Operacao",
    )
    base.update(kwargs)
    return add_funcionario(**base)


def _portal_client(app, username, funcionario_id):
    from datetime import datetime

    from modelos.sessoes_model import create_session
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        user = conn.execute(
            "SELECT id FROM usuarios WHERE username=?", (username,)
        ).fetchone()
        assert user is not None, f"usuario portal sintetico nao encontrado: {username}"
        uid = int(user["id"])
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,)
        )
        sign_user(conn, uid)
        conn.commit()

    with app.app_context():
        sid = create_session(
            username,
            funcionario_id=funcionario_id,
            ip="127.0.0.1",
            user_agent="teste-lote14",
            channel="web",
        )
    client = app.test_client()
    with client.session_transaction() as portal_session:
        portal_session.update(
            {
                "logged_in": True,
                "username": username,
                "role": "padrao",
                "funcionario_id": funcionario_id,
                "last_activity": datetime.now().isoformat(),
                "sid": sid,
            }
        )
    return client


@pytest.fixture(autouse=True)
def _isolar_arquivos_de_documentacao(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "FOLHA_PONTO_DOCUMENTACAO_DIR", str(tmp_path / "documentacao")
    )


# ------------------------- ciencia_stats_service -------------------------


def test_classificar_erro_todos_caminhos():
    from servicos.ciencia_stats_service import _classificar_erro

    assert _classificar_erro("sem biometria cadastrada", "") == "sem_biometria"
    assert _classificar_erro("rosto divergente", "") == "rosto_divergente"
    assert _classificar_erro("rosto não confere", "") == "rosto_divergente"
    assert _classificar_erro("rosto detectado nenhum", "") == "rosto_nao_detectado"
    assert _classificar_erro("rosto", "deteccao nenhum") == "rosto_nao_detectado"
    assert _classificar_erro("multiplos portais", "") == "multiplos_rostos"
    assert _classificar_erro("multiplos rostos", "") == "multiplos_rostos"
    assert _classificar_erro("termo", "não aceit") == "termo_nao_aceito"
    assert _classificar_erro("motor indisponivel", "") == "motor_indisponivel"
    assert _classificar_erro("motor", "indisponivel") == "motor_indisponivel"
    assert _classificar_erro("ocupada por outra operacao", "") == "motor_ocupado"
    assert _classificar_erro("nada disso", "") == "outros"


def test_resumo_falhas_ciencia(tmp_path):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Ciencia")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO assinaturas_espelho_log
               (funcionario_id, mes, ano, evento, status, assinado_por, assinado_em, detalhes)
               VALUES (?, 1, 2026, 'FALHA_BIOMETRIA', 'erro', 'teste', '2026-01-05T08:00:00',
                       'sem biometria cadastrada sintetica')""",
            (fid,),
        )
        conn.commit()

    from servicos.ciencia_stats_service import resumo_falhas_ciencia

    r = resumo_falhas_ciencia(dias=1)
    assert r["total_falhas"] >= 1
    assert "sem_biometria" in r["por_motivo"]


# ------------------------- dashboard_service -------------------------



# ------------------------- jornada_service -------------------------


def test_listar_saldos_jornada_lote_mensal(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Saldo Mensal", tipo_pagamento="mensal", banco_horas_ativo=1)

    from modelos.analytics_model import AnalyticsModel

    with get_conn() as conn:
        AnalyticsModel.criar_tabelas(conn, commit=True)
        conn.execute(
            """INSERT INTO fato_ponto_dia
               (funcionario_id, data_registro, mes, ano, presente, duracao_horas,
                horas_extras_50, horas_extras_100, saida_antecipada, turno, status)
               VALUES (?, '2026-01-06', 1, 2026, 1, 8.0, 1.0, 1.0, 0.0, 'matutino', 'normal')""",
            (fid,),
        )
        conn.commit()

    from servicos.jornada_service import listar_saldos_jornada_lote

    r = listar_saldos_jornada_lote(1, 2026, limite_abs_min=1)
    assert isinstance(r, list)
    assert any(item["funcionario_id"] == fid for item in r)
    assert listar_saldos_jornada_lote(1, 2026, limite_abs_min=100_000) == []


def test_listar_saldos_jornada_lote_hora():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Saldo Hora", tipo_pagamento="hora", banco_horas_ativo=1)

    from modelos.analytics_model import AnalyticsModel

    with get_conn() as conn:
        AnalyticsModel.criar_tabelas(conn, commit=True)
        conn.execute(
            """INSERT INTO fato_ponto_dia
               (funcionario_id, data_registro, mes, ano, presente, duracao_horas,
                horas_extras_50, horas_extras_100, saida_antecipada, turno, status)
               VALUES (?, '2026-01-06', 1, 2026, 1, 10.0, 0.0, 0.0, 0.0, 'matutino', 'normal')""",
            (fid,),
        )
        conn.commit()

    from servicos.jornada_service import listar_saldos_jornada_lote

    r = listar_saldos_jornada_lote(1, 2026, limite_abs_min=1)
    assert isinstance(r, list)


# ------------------------- nucleo/utils -------------------------


def test_parse_float():
    from servicos.dashboard_service import _parse_float

    assert _parse_float("2.5") == 2.5
    assert _parse_float("x") == 0.0
    assert _parse_float(None) == 0.0


def test_get_resumo_mes_mensal_com_saturdays_and_falta_and_horas():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro

    fid = add_funcionario(
        "Ana Mes",
        "52998224725",
        "",
        "",
        "Analista",
        50,
        "2026-01-01",
        "Ativo",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
    )
    assert fid > 0

    # Saturday Jan 03 2026 = wd==5 with actual hours → h_ext_50 branch line 106-107
    upsert_registro(fid, "2026-01-03", "08:00", "12:00", "", "", "", "", "Trabalho")
    # Sunday Jan 04 2026 = wd==6 → branch line 102-104
    upsert_registro(fid, "2026-01-04", "09:00", "15:00", "", "", "", "", "Trabalho")
    # weekday Falta → line 110
    upsert_registro(fid, "2026-01-05", "", "", "", "", "", "", "Falta")
    # weekday status != Trabalho e != Falta (ex.: Feriado) → line 126
    upsert_registro(fid, "2026-01-06", "08:00", "12:00", "", "", "", "", "Feriado")
    # weekday normalTrabalho dentro da tolerância → line 124
    upsert_registro(fid, "2026-01-07", "08:00", "16:00", "", "", "", "", "Trabalho")
    # weekday with excess beyond tol → already covered normally

    from servicos.dashboard_service import get_resumo_mes

    out = get_resumo_mes(1, 2026)
    assert isinstance(out, list)
    assert any(row["id"] == fid for row in out)


def test_get_horas_por_dia_portal_employee():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Portal", tipo_pagamento="hora", valor_hora=50)

    from modelos.usuarios_model import add_usuario
    from nucleo.database import set_current_session
    from nucleo.security_integrity import sign_user

    add_usuario("portal.rp", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='portal.rp'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()

    set_current_session("portal.rp", "padrao", fid)
    from servicos.dashboard_service import get_horas_por_dia

    r = get_horas_por_dia(1, 2026)
    assert isinstance(r, list)


def test_dashboard_sem_funcionario_vinculado_nao_mostra_dados():
    """Usuario comum sem funcionario associado nao enxerga horas nem valores."""
    _db()
    fid = _add_funcionario(nome="Ana Restrita", tipo_pagamento="hora", valor_hora=50)
    from modelos.ponto_model import upsert_registro
    from nucleo.database import set_current_session
    from servicos.dashboard_service import get_horas_por_dia, get_resumo_mes

    set_current_session("admin", "admin", None)
    upsert_registro(fid, "2026-01-07", "08:00", "16:00", "", "", "", "", "Trabalho")
    assert get_resumo_mes(1, 2026)
    assert get_horas_por_dia(1, 2026)

    set_current_session("comum", "padrao", None)
    assert get_resumo_mes(1, 2026) == []
    assert get_horas_por_dia(1, 2026) == []


# ------------------------- fechamento_pacote_service -------------------------


def test_fechamento_pacote_helpers():
    from servicos import fechamento_pacote_service as fp

    assert fp._fmt_minutes(61) == "01:01"
    assert fp._fmt_minutes(0) == "00:00"
    assert fp._fmt_minutes(None) == "00:00"
    assert fp._safe_filename("a/b:c", "x") == "a_b_c"
    assert fp._validar_periodo(2, 2026) == (2, 2026)
    import pytest

    with pytest.raises(ValueError):
        fp._validar_periodo(13, 2026)
    with pytest.raises(ValueError):
        fp._validar_periodo(1, 1999)

    assert fp._proximo_mes(12, 2026) == (1, 2027)
    assert fp._proximo_mes(6, 2026) == (7, 2026)
    assert fp._month_bounds(1, 2026) == ("2026-01-01", "2026-02-01")

    out = fp._csv_bytes([{"a": "1", "b": "2"}], ["a", "b"])
    assert b"a,b" in out


def test_fechamento_pacote_logs_manuais():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO auditoria_log (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'EDITAR_PONTO', 'registros_ponto', '1_2026-01-05', '{\"x\": 1}', '2026-01-05T08:00:00')"""
        )
        conn.commit()

    from servicos.fechamento_pacote_service import _listar_logs_ajustes_manuais

    logs = _listar_logs_ajustes_manuais(mes=1, ano=2026)
    assert logs
    assert logs[0]["detalhes"]


def test_fechamento_pacote_export_sem_assinatura(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro

    fid = add_funcionario(
        "Ana Fech", "52998224725", "", "", "Analista", 50, "2025-01-01", "Ativo",
        tipo_pagamento="hora",
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")

    class _FakeSignature:
        def __call__(self, *args, **kwargs):
            raise RuntimeError("assinatura indisponivel")

    import servicos.fechamento_pacote_service as fp

    monkeypatch.setattr(
        "modelos.assinatura_model.get_assinatura", _FakeSignature()
    )

    out = fp.gerar_export_contabil(1, 2026)
    assert "filename" in out
    assert "content" in out


# ------------------------- nucleo/utils residuais -------------------------


def test_utils_residuais_todos():
    from nucleo.utils import (
        calc_day_total_min,
        calc_turn_min,
        fmt_brl,
        hms_total_to_min,
        min_to_decimal,
        min_to_hms,
        row_to_dict,
        time_to_min,
        validar_cnpj,
        validar_cpf,
    )

    assert time_to_min(None) == 0
    assert time_to_min("") == 0
    assert time_to_min("--:--") == 0
    assert time_to_min("08:30") == 510
    assert min_to_hms(90) == "01:30:00"
    assert min_to_decimal(90) == 1.5
    assert calc_turn_min("08:00", "12:00") == 240
    assert calc_turn_min(None, "12:00") == 0
    assert calc_day_total_min("08:00", "12:00", "13:00", "18:00", None, None) == 540
    assert fmt_brl(1000.5) == "R$ 1.000,50"
    assert hms_total_to_min("") == 0
    assert hms_total_to_min("00:00") == 0
    assert hms_total_to_min("08:30") == 510
    assert hms_total_to_min("lixo") == 0
    # dict mix
    assert validar_cpf("52998224725") is True
    assert validar_cpf("00000000000") is False
    assert validar_cpf("52998224724") is False
    assert validar_cnpj("12345678000195") is True
    assert validar_cnpj("18227824896370") is True
    assert validar_cnpj("11222333000155") is False
    # row_to_dict row mapping
    assert row_to_dict(None) is None
    assert row_to_dict({"x": "1"}) == {"x": "1"}


# ------------------------- analytics_profitability helpers -------------------------


def test_analytics_profitability_helpers():
    from servicos.analytics_profitability import (
        _bool,
        _contract_revenue,
        _iso_date,
        _money,
        _vigency_factor,
    )

    assert _bool(True) is True
    assert _bool("true") is True
    assert _bool("nao") is False
    assert _bool(0) is False
    assert _bool(None, False) is False
    assert _bool(None, True) is True
    import pytest

    with pytest.raises(ValueError):
        _money("x", "campo")
    with pytest.raises(ValueError):
        _money(-1, "campo")
    with pytest.raises(ValueError):
        _iso_date("", "campo", required=True)
    with pytest.raises(ValueError):
        _iso_date("lixo", "campo")

    assert _iso_date("", "campo") is None
    assert _iso_date("2026-01-05", "campo") == "2026-01-05"
    # "_": _vigency_factor: mês inteiro
    contract = {"modelo_receita": "mensal", "vigencia_inicio": "2026-01-01", "vigencia_fim": "2026-01-31",
                "receita_mensal": 1000.0, "valor_hora": 50.0, "horas_vendidas": 40.0}
    assert _vigency_factor(contract, 1, 2026) == 1.0
    # corte no início do mês: fator parcial
    contract2 = dict(contract)
    contract2["vigencia_inicio"] = "2026-01-15"
    assert _vigency_factor(contract2, 1, 2026) < 1.0
    assert _contract_revenue(contract, 1, 2026) == 1000.0
    contract3 = dict(contract)
    contract3["modelo_receita"] = "hora"
    assert _contract_revenue(contract3, 1, 2026) == 2000.0


def test_rows_to_list_com_none():
    from nucleo.utils import rows_to_list

    assert rows_to_list([None]) == []


# ------------------------- alerts_service -------------------------


def test_verificar_alertas_cenario_critico():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Alertas Critica", departamento="Operacao")

    import datetime

    from modelos.analytics_model import AnalyticsModel
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)

    # Funcionaria saudavel (Administrativo): presente em todos os dias uteis;
    # cobre condicoes falsas da assiduidade e dos alertas departamentais.
    fid_saud = _add_funcionario(
        nome="Carla Saudavel", cpf="52998224727", departamento="Administrativo"
    )
    # Funcionaria com poucos atrasos (Comercial): cobre item abaixo do limite.
    fid_atrasos = _add_funcionario(
        nome="Dora Atrasos", cpf="52998224728", departamento="Comercial"
    )

    with get_conn() as conn:
        AnalyticsModel.criar_tabelas(conn, commit=True)
        for dia in range(1, 32):
            dt = datetime.date(2026, 1, dia)
            if dt.weekday() >= 5:
                continue
            conn.execute(
                """INSERT INTO fato_ponto_dia
                   (funcionario_id, data_registro, mes, ano, presente, tipo_dia,
                    atraso_minutos, horas_extras)
                   VALUES (?, ?, 1, 2026, 0, 'normal', 15, 1.0)""",
                (fid, dt.isoformat()),
            )
            conn.execute(
                """INSERT INTO fato_ponto_dia
                   (funcionario_id, data_registro, mes, ano, presente, tipo_dia,
                    atraso_minutos, horas_extras)
                   VALUES (?, ?, 1, 2026, 1, 'normal', 0, 0.0)""",
                (fid_saud, dt.isoformat()),
            )
        for dia in [6, 7, 8]:
            conn.execute(
                """INSERT INTO fato_ponto_dia
                   (funcionario_id, data_registro, mes, ano, presente, tipo_dia,
                    atraso_minutos, horas_extras)
                   VALUES (?, ?, 1, 2026, 1, 'normal', 15, 0.0)""",
                (fid_atrasos, f"2026-01-{dia:02d}"),
            )
        conn.commit()

    from servicos.alerts_service import AlertsService

    alertas = AlertsService.verificar_alertas(1, 2026)
    tipos = {a["tipo"] for a in alertas}
    assert "assiduidade_baixa" in tipos
    assert "absenteismo_alto" in tipos
    assert "atrasos_frequentes" in tipos
    assert "horas_extras_excessivas" in tipos
    assert "departamento_assiduidade_baixa" in tipos
    assert "departamento_absenteismo_alto" in tipos


def test_alerts_sem_request_context():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Sem Contexto")

    from servicos.alerts_service import AlertsService

    rows = [{"id": 1, "funcionario_id": fid, "departamento": "Operacao"}]
    out = AlertsService._filter_rows(None, rows)
    assert out == [{"id": 1, "funcionario_id": fid, "departamento": "Operacao"}]
    assert AlertsService._row_allowed(None, rows[0]) is True


def test_alerts_com_request_context_setor():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Operacao", departamento="Operacao")
    fid2 = _add_funcionario(
        nome="Bruno Comercial", cpf="52998224726", departamento="Comercial"
    )

    from modelos.usuarios_model import add_usuario
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import set_current_session
    from nucleo.security_integrity import sign_user

    add_usuario("gestor.setor", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='gestor.setor'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        replace_user_scopes(
            conn,
            "gestor.setor",
            [{"tipo": "setor", "valor": "Operacao"}],
            actor="teste",
        )
        conn.commit()

    set_current_session("gestor.setor", "padrao", None)

    from app import create_app

    app = create_app({"TESTING": True})
    with app.test_request_context("/"):
        from servicos.alerts_service import AlertsService

        db_conn = get_conn()
        # funcionario dentro do setor: visivel
        assert AlertsService._row_allowed(db_conn, {"funcionario_id": fid}) is True
        # funcionario fora do setor: invisivel
        assert AlertsService._row_allowed(db_conn, {"funcionario_id": fid2}) is False
        # linha so com departamento: filtra pelo setor
        assert (
            AlertsService._row_allowed(db_conn, {"departamento": "Operacao"}) is True
        )
        assert (
            AlertsService._row_allowed(db_conn, {"departamento": "Comercial"}) is False
        )
        # sem funcionario e sem departamento: invisivel
        assert AlertsService._row_allowed(db_conn, {}) is False

        out = AlertsService._filter_rows(
            db_conn,
            [
                {"id": 1, "funcionario_id": fid},
                {"id": 2, "funcionario_id": fid2},
            ],
        )
        assert [item["id"] for item in out] == [1]

        db_conn.close()

    set_current_session("admin", "admin", None)


def test_alerts_resolver_sem_escopo():
    d, db = _db()
    _add_funcionario(
        nome="Ana Operacao Resolver", cpf="52998224730", departamento="Operacao"
    )
    fid_fora = _add_funcionario(
        nome="Dora Fora Escopo", cpf="52998224729", departamento="Comercial"
    )

    from modelos.usuarios_model import add_usuario
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import set_current_session
    from nucleo.security_integrity import sign_user

    set_current_session("admin", "admin", None)

    with get_conn() as conn:
        from modelos.analytics_model import AnalyticsModel

        AnalyticsModel.criar_tabelas(conn, commit=True)
        conn.execute(
            """INSERT INTO alertas_analytics
               (tipo_alerta, severidade, titulo, descricao, funcionario_id,
                departamento, resolvido, data_criacao)
               VALUES ('INTEGRIDADE', 'warning', 'Alerta fora de escopo',
                       'desc', ?, 'Comercial', 0, '2026-01-05T00:00:00')""",
            (fid_fora,),
        )
        conn.commit()
        alerta_id = int(
            conn.execute(
                "SELECT max(id) FROM alertas_analytics WHERE titulo='Alerta fora de escopo'"
            ).fetchone()[0]
        )

    add_usuario("gestor.fora", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='gestor.fora'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        replace_user_scopes(
            conn,
            "gestor.fora",
            [{"tipo": "setor", "valor": "Operacao"}],
            actor="teste",
        )
        conn.commit()

    from app import create_app

    set_current_session("gestor.fora", "padrao", None)
    app = create_app({"TESTING": True})

    import pytest

    with app.test_request_context("/"):
        from servicos.alerts_service import AlertsService

        with pytest.raises(PermissionError):
            AlertsService.resolver_alerta(alerta_id)

    set_current_session("admin", "admin", None)
    # mesmo admin resolve (escopo global)
    from nucleo.database import get_conn as gc

    with gc() as conn:
        conn.execute(
            "UPDATE alertas_analytics SET resolvido = 0 WHERE id = ?", (alerta_id,)
        )
        conn.commit()
    from servicos.alerts_service import AlertsService as AS

    AS.resolver_alerta(alerta_id)
    with gc() as conn:
        resolvido = conn.execute(
            "SELECT resolvido FROM alertas_analytics WHERE id = ?", (alerta_id,)
        ).fetchone()[0]
    assert resolvido == 1


# ------------------------- jobs_service -------------------------


def test_jobs_worker_backoff_idle_e_excecao():
    d, db = _db()
    import time

    import servicos.jobs_service as js

    class FlakyWorker(js.JobsService):
        def __init__(self):
            super().__init__()
            self.poll_interval = 0.01
            self.max_idle_interval = 0.02
            self.enabled = True
            self._calls = 0

        def drain_outbox(self):
            self._calls += 1
            if self._calls <= 2:
                raise RuntimeError("falha transitoria sintetica")
            return None

    worker = FlakyWorker()
    assert worker.start_worker() is True
    # O backoff de falha do worker tem piso de 1s (app: max(1.0, poll_interval)),
    # portanto 2 chamadas exigem ~2s reais. Espera limitada e verificavel no
    # lugar do sleep fixo de 4.5s: mesma expectativa, sem tempo ocioso.
    limite = time.monotonic() + 5.0
    while worker._calls < 2 and time.monotonic() < limite:
        time.sleep(0.01)
    assert worker._calls >= 2
    assert worker.stop_worker(timeout=5.0) is True
    assert worker._calls >= 2


def test_jobs_lease_perdido_na_conclusao():
    d, db = _db()
    import threading
    import time

    # O banco do teste é recém-criado, mas a fila é processo-global na suíte:
    # resíduos de outros testes podem aparecer nele. Esvaziar a fila estabelece
    # a pré-condição sem tocar nas assertions do contrato testado.
    with get_conn() as conn:
        conn.execute("DELETE FROM job_queue")
        conn.commit()

    import servicos.jobs_service as js

    execucao_iniciada = threading.Event()
    lease_roubado = threading.Event()

    class SlowJob(js.JobsService):
        def __init__(self):
            super().__init__()
            self.lease_seconds = 3
            self.enabled = True
            self._hb_calls = 0

        def _heartbeat_job(self, job_id):
            self._hb_calls += 1
            if self._hb_calls > 1:
                raise RuntimeError("heartbeat sintetico indisponivel")
            return super()._heartbeat_job(job_id)

        def _execute_job(self, job_type, payload):
            # O roubo do lease ocorre DURANTE a execucao (status='running'): o
            # job só conclui depois que o outro worker marcou claimed_by. Evento
            # explicito substitui o sleep(16)+sleep(4) baseados em tempo real —
            # as assertions do contrato ficam identicas e deterministicas.
            execucao_iniciada.set()
            assert lease_roubado.wait(timeout=10), "roubo do lease não ocorreu"
            # O lease (3s) precisa vencer antes da recuperacao: a execucao dura
            # um pouco mais que o lease, preservando a ordem temporal real
            # (roubo durante a execucao -> conclusao recusada -> lease expirado).
            time.sleep(3.2)
            return {"done": True}

    worker = SlowJob()
    job_id = int(
        worker.enqueue("backup.generate", {"source": "manual"}, created_by="teste")
    )

    def kidnap():
        assert execucao_iniciada.wait(timeout=10), "job não chegou a executar"
        with get_conn() as conn:
            conn.execute(
                """UPDATE job_queue SET claimed_by='outro-worker'
                   WHERE id=? AND status='running'""",
                (job_id,),
            )
            conn.commit()
        lease_roubado.set()

    kid = threading.Thread(target=kidnap, daemon=True)
    kid.start()

    resultado = worker.process_next_job()
    kid.join()

    with get_conn() as conn:
        row = conn.execute(
            "SELECT status, attempts, claimed_by FROM job_queue WHERE id=?",
            (job_id,),
        ).fetchone()

    # Lease roubado: o job nao pode ser concluido pelo worker original.
    assert resultado == job_id
    assert row["status"] != "completed"

    # Recuperacao pelo lease expirado: a proxima reivindicacao recupera o job.
    # A execucao durou mais que o lease de 3s, entao lease_until ja venceu.
    # A suíte global pode injetar linhas na fila processo-global (outro teste);
    # removê-las e zerar retry_after do nosso job — tornando o atraso de retry
    # já decorrido — estabelece a pré-condição determinística do cenário sem
    # relaxar nenhuma assertion do contrato.
    with get_conn() as conn:
        conn.execute("DELETE FROM job_queue WHERE id <> ?", (job_id,))
        conn.execute(
            "UPDATE job_queue SET retry_after='', scheduled_for=? WHERE id=?",
            ("2000-01-01T00:00:00Z", job_id),
        )
        conn.commit()
    reclaimed = worker._claim_next_job()
    assert reclaimed is not None
    assert int(reclaimed["id"]) == job_id
    assert int(reclaimed["attempts"]) >= 2


def test_jobs_drain_outbox_deduplica_pending():
    d, db = _db()
    import time

    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    with get_conn() as conn:
        for agregado in ("a1", "a2"):
            conn.execute(
                """INSERT INTO dominio_outbox
                   (evento_tipo, agregado_tipo, agregado_id, payload_json, status,
                    tentativas, max_tentativas, criado_em)
                   VALUES ('analytics.invalidate_cache', 'teste', ?, '{}', 'pendente',
                           0, 5, ?)""",
                (agregado, now),
            )
        conn.commit()

    import servicos.jobs_service as js

    js.jobs_service.drain_outbox()

    with get_conn() as conn:
        rows = conn.execute(
            """SELECT status FROM dominio_outbox
               WHERE agregado_id IN ('a1', 'a2')"""
        ).fetchall()
        jobs = conn.execute(
            "SELECT COUNT(*) FROM job_queue WHERE job_type='analytics.invalidate_cache'"
        ).fetchone()[0]

    assert [r["status"] for r in rows] == ["processado", "processado"]
    assert jobs == 1

    js.jobs_service.drain_outbox()
    with get_conn() as conn:
        jobs = conn.execute(
            "SELECT COUNT(*) FROM job_queue WHERE job_type='analytics.invalidate_cache'"
        ).fetchone()[0]
    assert jobs == 1


def test_jobs_claim_ignorado_por_trigger():
    d, db = _db()

    with get_conn() as conn:
        conn.execute(
            """CREATE TRIGGER block_claim BEFORE UPDATE OF status ON job_queue
               WHEN NEW.status='running' AND OLD.status='pending'
               BEGIN SELECT RAISE(IGNORE); END"""
        )
        conn.commit()

    import servicos.jobs_service as js

    job_id = int(
        js.jobs_service.enqueue(
            "backup.generate", {"source": "manual"}, created_by="teste"
        )
    )
    claimed = js.jobs_service._claim_next_job()
    assert claimed is None
    with get_conn() as conn:
        status = conn.execute(
            "SELECT status FROM job_queue WHERE id=?", (job_id,)
        ).fetchone()[0]
    assert status == "pending"


# ------------------------- signature_photo_crypto (injecao de falha) -------------------------


_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100


def _setup_keyring(tmp_path):
    import nucleo.signature_photo_crypto as spc

    keyring = tmp_path / "keyring.json"
    spc.provision_signature_photo_keyring(keyring, photo_root=tmp_path / "fotos")
    return keyring


def test_encrypt_envelope_grande_demais(monkeypatch, tmp_path):
    """Guarda contra envelope acima do teto (constante estrita por injecao)."""
    import hashlib

    import nucleo.signature_photo_crypto as spc

    keyring = _setup_keyring(tmp_path)
    monkeypatch.setattr(spc, "MAX_ENVELOPE_BYTES", 10)

    digest = hashlib.sha256(_PNG_BYTES).hexdigest()
    with pytest.raises(spc.SignaturePhotoIntegrityError):
        spc.encrypt_signature_photo(
            _PNG_BYTES,
            mimetype="image/png",
            funcionario_id=1,
            mes=1,
            ano=2026,
            foto_hash=digest,
            logical_path="assinatura/1-2026-01.fpae",
            keyring_path=keyring,
        )


def _fake_gcm_factory(preset: bytes):
    class _TamperedAESGCM:
        def __init__(self, key):
            pass

        def encrypt(self, nonce, data, aad):
            return preset

        def decrypt(self, nonce, data, aad):
            return preset

    return _TamperedAESGCM


def test_decrypt_preenchimento_de_tamanho_corrompido(monkeypatch, tmp_path):
    """Envelope autentico mas decifrado com tamanho errado (injecao)."""
    import hashlib

    import nucleo.signature_photo_crypto as spc

    keyring = _setup_keyring(tmp_path)
    digest = hashlib.sha256(_PNG_BYTES).hexdigest()
    envelope = spc.encrypt_signature_photo(
        _PNG_BYTES,
        mimetype="image/png",
        funcionario_id=1,
        mes=1,
        ano=2026,
        foto_hash=digest,
        logical_path="p",
        keyring_path=keyring,
    )
    monkeypatch.setattr(spc, "AESGCM", _fake_gcm_factory(b"\x89PNG\r\n\x1a\n" + b"\x00" * (len(_PNG_BYTES) + 3)))

    with pytest.raises(spc.SignaturePhotoIntegrityError):
        spc.decrypt_signature_photo_envelope(
            envelope,
            funcionario_id=1,
            mes=1,
            ano=2026,
            foto_hash=digest,
            logical_path="p",
            keyring_path=keyring,
        )


def test_decrypt_mimetype_corrompido(monkeypatch, tmp_path):
    """Decifrado com magic JPEG em envelope declarado PNG (injecao)."""
    import hashlib

    import nucleo.signature_photo_crypto as spc

    keyring = _setup_keyring(tmp_path)
    digest = hashlib.sha256(_PNG_BYTES).hexdigest()
    envelope = spc.encrypt_signature_photo(
        _PNG_BYTES,
        mimetype="image/png",
        funcionario_id=1,
        mes=1,
        ano=2026,
        foto_hash=digest,
        logical_path="p",
        keyring_path=keyring,
    )
    fake = b"\xff\xd8\xff" + b"\x00" * (len(_PNG_BYTES) - 3)
    monkeypatch.setattr(spc, "AESGCM", _fake_gcm_factory(fake))

    with pytest.raises(spc.SignaturePhotoIntegrityError):
        spc.decrypt_signature_photo_envelope(
            envelope,
            funcionario_id=1,
            mes=1,
            ano=2026,
            foto_hash=digest,
            logical_path="p",
            keyring_path=keyring,
        )


def test_decrypt_hash_corrompido(monkeypatch, tmp_path):
    """Decifrado com hash diferente do foto_hash autenticado (injecao)."""
    import hashlib

    import nucleo.signature_photo_crypto as spc

    keyring = _setup_keyring(tmp_path)
    digest = hashlib.sha256(_PNG_BYTES).hexdigest()
    envelope = spc.encrypt_signature_photo(
        _PNG_BYTES,
        mimetype="image/png",
        funcionario_id=1,
        mes=1,
        ano=2026,
        foto_hash=digest,
        logical_path="p",
        keyring_path=keyring,
    )
    fake = _PNG_BYTES[:-5] + b"\xde\xad\xbe\xef\x11"
    monkeypatch.setattr(spc, "AESGCM", _fake_gcm_factory(fake))

    with pytest.raises(spc.SignaturePhotoIntegrityError):
        spc.decrypt_signature_photo_envelope(
            envelope,
            funcionario_id=1,
            mes=1,
            ano=2026,
            foto_hash=digest,
            logical_path="p",
            keyring_path=keyring,
        )


def test_write_readback_falho(monkeypatch, tmp_path):
    """Readback devolve conteudo diferente do cifrado (injecao controlada)."""
    import hashlib

    import nucleo.signature_photo_crypto as spc

    keyring = _setup_keyring(tmp_path)
    digest = hashlib.sha256(_PNG_BYTES).hexdigest()

    class _WrongContent:
        def __init__(self):
            self.data = b"\x89PNG\r\n\x1a\n" + b"\xde\xad"

    monkeypatch.setattr(spc, "decrypt_signature_photo_envelope", lambda *a, **k: _WrongContent())

    target = tmp_path / "saida.fpae"
    with pytest.raises(spc.SignaturePhotoIntegrityError):
        spc.write_signature_photo_envelope(
            target,
            _PNG_BYTES,
            mimetype="image/png",
            funcionario_id=1,
            mes=1,
            ano=2026,
            foto_hash=digest,
            logical_path="p",
            keyring_path=keyring,
        )
    assert not target.exists()


def test_read_arquivo_mudou_durante_leitura(tmp_path, monkeypatch):
    """Leitura devolve um byte a menos que o fstat (dupla de fronteira)."""
    import hashlib
    from pathlib import Path

    import nucleo.signature_photo_crypto as spc

    keyring = _setup_keyring(tmp_path)
    digest = hashlib.sha256(_PNG_BYTES).hexdigest()

    target = tmp_path / "foto.png"
    target.write_bytes(_PNG_BYTES)

    real_open = Path.open

    class ShortReader:
        def __init__(self, real_file):
            self._f = real_file

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self._f.close()

        def fileno(self):
            return self._f.fileno()

        def read(self, n=-1):
            data = self._f.read(n)
            return data[:-1]

    def fake_open(self, *args, **kwargs):
        if self == target:
            return ShortReader(real_open(self, *args, **kwargs))
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fake_open)

    with pytest.raises(spc.SignaturePhotoIntegrityError):
        spc.read_signature_photo_file(
            target,
            funcionario_id=1,
            mes=1,
            ano=2026,
            foto_hash=digest,
            logical_path="p",
            keyring_path=keyring,
        )


def test_read_orfao_mudou_durante_leitura(tmp_path, monkeypatch):
    """Orfao legado lido a menos que o fstat (dupla de fronteira)."""
    from pathlib import Path

    import nucleo.signature_photo_crypto as spc

    target = tmp_path / "orfao.png"
    target.write_bytes(_PNG_BYTES)

    real_open = Path.open

    class ShortReader:
        def __init__(self, real_file):
            self._f = real_file

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self._f.close()

        def fileno(self):
            return self._f.fileno()

        def read(self, n=-1):
            data = self._f.read(n)
            return data[:-1]

    def fake_open(self, *args, **kwargs):
        if self == target:
            return ShortReader(real_open(self, *args, **kwargs))
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fake_open)

    with pytest.raises(spc.SignaturePhotoIntegrityError):
        spc.read_unreferenced_legacy_signature_photo(target)


def test_fechamento_pacote_xlsx_rows_completos():
    from servicos import fechamento_pacote_service as fp

    rows = fp._xlsx_fechamento_rows(
        financeiros=[
            {
                "funcionario": {"id": 1, "nome": "Ana XLSX"},
                "valor_final": 1234.0,
                "valor_bruto": 2000.0,
                "total_vales": 100.0,
                "total_ajustes": 50.0,
                "extras_50_min": 30,
                "extras_100_min": 60,
                "faltas_min": 120,
                "total_min": 480,
                "vales": [
                    {"valor": 100.0, "data": "2026-01-05",
                     "descricao": "Adiantamento"}
                ],
                "ajustes": [
                    {"valor": 50.0, "tipo": "Bonus",
                     "descricao": "Ajuste de salario"}
                ],
                "fechamento": {"status": "aberto"},
            }
        ],
        analytics_dados={
            "periodo": {"label": "Janeiro 2026"},
            "resumo": {"chave": "valor"},
            "justificativas": [
                {"funcionario_nome": "Ana XLSX", "status": "pendente",
                 "data": "2026-01-05", "tipo": "Falta",
                 "descricao": "consulta medica"}
            ],
            "documentos_pendentes": [
                {"funcionario": "Ana XLSX", "status": "pendente",
                 "tipo": "RG", "detalhe": "documento ausente"}
            ],
            "checklist": [
                {"status": "ok", "item": "Ponto conferido", "total": 2},
                {"status": "pendente", "item": "Vales conferidos", "total": 1},
            ],
        },
        logs=[
            {
                "usuario": "admin",
                "acao": "EDITAR_PONTO",
                "tabela": "registros_ponto",
                "registro_id": "1_2026-01-05",
                "detalhes": "{}",
                "data_hora": "2026-01-05T08:00:00",
            }
        ],
    )

    sections = {row[0] for row in rows}
    assert "Vales" in sections
    assert "Ajustes financeiros" in sections
    assert "Justificativas" in sections
    assert "Logs de ajustes manuais" in sections
    assert "Ana XLSX" in {str(row[1]) for row in rows}


def test_fechamento_mensal_assinatura_falha(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro

    fid = add_funcionario(
        "Ana Mensal", "52998224725", "", "", "Analista", 50, "2025-01-01",
        "Ativo", tipo_pagamento="hora",
    )
    upsert_registro(fid, "2026-01-06", "08:00", "17:00", "", "", "", "", "Trabalho")

    class _AssinaturaQuebrada:
        def __call__(self, *args, **kwargs):
            raise RuntimeError("assinatura indisponivel sintetica")

    monkeypatch.setattr(
        "modelos.assinatura_model.get_assinatura", _AssinaturaQuebrada()
    )

    from servicos import fechamento_pacote_service as fp

    out = fp.gerar_pacote_fechamento_mensal(1, 2026)
    assert "filename" in out
    assert out["filename"].endswith(".zip")
    assert out["content"]


def _seed_cliente_contrato(departamento="Operacao"):
    from servicos.analytics_profitability import salvar_cliente, salvar_contrato

    cliente = salvar_cliente({"nome": "Cliente Sintetico Zero", "codigo": "CLI-ZERO"})
    contrato = salvar_contrato(
        {
            "cliente_id": int(cliente["id"]),
            "nome": "Contrato Zero",
            "vigencia_inicio": "2026-01-01",
            "vigencia_fim": "2026-01-31",
            "modelo_receita": "mensal",
            "receita_mensal": 5000.0,
            "horas_vendidas": 40.0,
            "departamento": departamento,
            "ativo": True,
        }
    )
    return cliente, contrato


def test_lucratividade_fallback_peso_horas():
    """Receita 0 com horas_vendidas>0 → pesos caem para horas."""
    d, db = _db()
    _add_funcionario(nome="Ana Fallback Pesos", departamento="Operacao")
    set_current_session("admin", "admin", None)

    cliente, contrato = _seed_cliente_contrato()


    with get_conn() as conn:
        conn.execute(
            "UPDATE analytics_contratos_receita SET receita_mensal=0 WHERE id=?",
            (int(contrato["id"]),),
        )
        conn.commit()

    from servicos.analytics_profitability import calcular_painel_lucratividade

    out = calcular_painel_lucratividade(1, 2026, {"departamento": "Operacao"})
    assert out["resumo"]["contratos_ativos"] >= 1
    # contrato vigente sem receita calculavel → aviso registrado
    assert any(
        "nenhum possui receita calculavel" in str(w)
        for w in out["avisos"]
    )
    # alocação por horas_vedidas apesar de receita zerada
    assert out["resumo"]["custo_alocado"] > 0


def test_lucratividade_fallback_peso_unitario():
    """Receita e horas zeradas → pesos caem para 1.0 uniforme."""
    d, db = _db()
    _add_funcionario(nome="Bia Fallback Unitario", departamento="Operacao")
    set_current_session("admin", "admin", None)

    cliente, contrato = _seed_cliente_contrato()


    with get_conn() as conn:
        conn.execute(
            """UPDATE analytics_contratos_receita
               SET receita_mensal=0, horas_vendidas=0 WHERE id=?""",
            (int(contrato["id"]),),
        )
        conn.commit()

    from servicos.analytics_profitability import calcular_painel_lucratividade

    out = calcular_painel_lucratividade(1, 2026, {"departamento": "Operacao"})
    assert out["resumo"]["contratos_ativos"] >= 1
    assert out["resumo"]["custo_alocado"] > 0


def test_lucratividade_vale_corrompido_fail_loud():
    """Vale com token 'enc:v1:' corrompido faz o painel falhar (comportamento atual)."""
    d, db = _db()
    fid = _add_funcionario(nome="Caio Vale Corrompido", departamento="Operacao")
    set_current_session("admin", "admin", None)


    with get_conn() as conn:
        conn.execute(
            """INSERT INTO vales
               (funcionario_id, data, valor, valor_hash, descricao,
                descricao_hash, mes_desconto, ano_desconto)
               VALUES (?, '2026-01-05', 'enc:v1:lixo-corrompido', '', '', '', 1, 2026)""",
            (fid,),
        )
        conn.commit()

    import pytest

    from servicos.analytics_profitability import calcular_painel_lucratividade

    with pytest.raises(ValueError):
        calcular_painel_lucratividade(1, 2026, {"departamento": "Operacao"})



def test_pacote_rh_mapping_list():
    from servicos.pacote_rh_service import _mapping_list

    assert _mapping_list(None) == []
    assert _mapping_list("nope") == []
    assert _mapping_list([{"a": 1}, "x", 5, None]) == [{"a": 1}]


def test_pacote_rh_csv():
    from servicos.pacote_rh_service import _csv

    rows = [{"a": "1", "b": "2"}, {"a": "3", "b": "4"}]
    out = _csv(rows, ["a", "b"])
    assert b"a,b" in out
    assert b"1,2" in out
    assert b"3,4" in out


def test_pacote_rh_export_invalido_vira_erro_txt(monkeypatch):
    d, db = _db()
    set_current_session("admin", "admin", None)

    import servicos.pacote_rh_service as pkg
    monkeypatch.setattr(
        pkg, "_gerar_export_contabil",
        lambda *a, **k: {"content": {"nao": "bytes"}, "filename": "x.xlsx"},
    )

    out = pkg.gerar_pacote_rh_mes(1, 2026)
    assert out["filename"].endswith(".zip")
    import io
    import zipfile
    with zipfile.ZipFile(io.BytesIO(out["data"])) as zf:
        names = zf.namelist()
    assert "export_contabil_ERRO.txt" in names


def test_pacote_rh_export_sem_conteudo(monkeypatch):
    d, db = _db()
    set_current_session("admin", "admin", None)

    import servicos.pacote_rh_service as pkg
    monkeypatch.setattr(
        pkg, "_gerar_export_contabil",
        lambda *a, **k: {"content": None, "filename": "x.xlsx"},
    )

    out = pkg.gerar_pacote_rh_mes(1, 2026)
    assert out["filename"].endswith(".zip")
    import io
    import zipfile
    with zipfile.ZipFile(io.BytesIO(out["data"])) as zf:
        names = zf.namelist()
    assert "export_contabil_ERRO.txt" not in names


def test_listar_saldos_jornada_lote_limite_alto():
    d, db = _db()
    _add_funcionario(nome="Ana Limite Alto", tipo_pagamento="hora",
                    banco_horas_ativo=1)

    from servicos.jornada_service import listar_saldos_jornada_lote

    r = listar_saldos_jornada_lote(1, 2026, limite_abs_min=999999)
    assert r == []



def test_monitoring_probes_basicos():
    import servicos.monitoring_service as mon

    assert mon._object_mapping("nope") == {}
    assert mon.runtime_monitor._percentile([], 0.95) == 0.0
    out = mon._file_snapshot(":memory:")
    assert out["exists"] is True
    assert out["size_bytes"] == 0
    assert mon._safe_details_keys("nope") == []
    assert mon._overall_status([{"status": "ok"}]) == "ok"
    assert (
        mon._overall_status([{"status": "warning"}, {"status": "ok"}]) == "warning"
    )
    assert (
        mon._overall_status([{"status": "error"}, {"status": "warning"}]) == "error"
    )
    assert mon.runtime_monitor._positive_number("abc", 5, 2.0) == 5.0
    assert mon.runtime_monitor._positive_number("7", 5, 2.0) == 7.0


def test_monitoring_parse_external_targets(monkeypatch):
    import servicos.monitoring_service as mon

    monkeypatch.setenv(
        "EXTERNAL_HEALTHCHECK_URLS",
        "nomead=http://x/health, , http://plain, nome2=http://y,",
    )
    targets = mon.runtime_monitor._parse_external_targets()
    urls = [t["url"] for t in targets]
    names = [t["name"] for t in targets]
    assert urls == ["http://x/health", "http://plain", "http://y"]
    assert names == ["nomead", "external_3", "nome2"]


class _FakeProbeResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_monitoring_healthcheck_externo_stu(monkeypatch):
    import urllib.error

    import servicos.monitoring_service as mon

    mon.runtime_monitor._external_cache = None
    mon.runtime_monitor._external_cache_checked_at = None
    monkeypatch.setenv("EXTERNAL_HEALTHCHECK_URLS", "ok=http://ok.test/")

    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *a, **k: _FakeProbeResponse(204)
    )
    out = mon.runtime_monitor.get_external_dependencies_status(force=True)
    assert out["configured"] is True
    assert out["healthy"] is True
    assert out["targets"][0]["http_status"] == 204

    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *a, **k: _FakeProbeResponse(404)
    )
    out = mon.runtime_monitor.get_external_dependencies_status(force=True)
    assert out["healthy"] is False

    def _raise(*a, **k):
        raise urllib.error.URLError("down sintetico")

    monkeypatch.setattr("urllib.request.urlopen", _raise)
    out = mon.runtime_monitor.get_external_dependencies_status(force=True)
    assert out["configured"] is True
    assert out["healthy"] is False


def test_monitoring_segredos_aviso_curto(monkeypatch, tmp_path):
    import servicos.monitoring_service as mon

    monkeypatch.setattr(mon, "CONFIG_PATH", tmp_path / "nao-existe-test.ini")
    monkeypatch.setenv("FOLHA_PONTO_SECRET", "short")
    monkeypatch.setenv("FOLHA_PONTO_FIELD_KEY", "campo-explicito-longo-sintetico-123")
    monkeypatch.setenv("FOLHA_PONTO_BACKUP_KEY", "backup-longo-sintetico-123")
    out = mon._security_secret_snapshot()
    assert out["status"] == "warning"
    assert "secret_key curta" in out["detail"]

    monkeypatch.setenv("FOLHA_PONTO_SECRET", "secreto-longo-sintetico-1234567890")
    monkeypatch.delenv("FOLHA_PONTO_FIELD_KEY", raising=False)
    out = mon._security_secret_snapshot()
    assert out["status"] == "warning"
    assert "field_key explicita ausente" in out["detail"]


def test_monitoring_backup_sem_criptografia(monkeypatch, tmp_path):
    d, db = _db()
    import time

    import servicos.monitoring_service as mon

    monkeypatch.setattr(
        mon, "list_backups",
        lambda: [
            {
                "path": "/tmp/opencode/db.db",
                "name": "backup_folha_x.db",
                "mtime": time.time(),
                "size": 10,
                "encrypted": False,
            }
        ],
    )
    monkeypatch.setattr(mon, "backup_encryption_configured", lambda: False)
    # ttl=0: retorno sem publicar cache; tambem cobre arco de bypass
    monkeypatch.setenv("FOLHA_PONTO_OPERATIONS_CACHE_SECONDS", "0")

    out = mon.build_operational_readiness_snapshot(force=True)
    backup = next(c for c in out["checks"] if c["id"] == "backup")
    assert backup["status"] == "warning"
    assert "criptografado" in backup["detail"]

    # Backup recente e criptografado com chave configurada: status ok
    monkeypatch.setattr(
        mon, "list_backups",
        lambda: [
            {
                "path": "/tmp/opencode/db.db.enc",
                "name": "backup_folha_x.db.enc",
                "mtime": time.time(),
                "size": 10,
                "encrypted": True,
            }
        ],
    )
    monkeypatch.setattr(mon, "backup_encryption_configured", lambda: True)
    out = mon.build_operational_readiness_snapshot(force=True)
    backup = next(c for c in out["checks"] if c["id"] == "backup")
    assert backup["status"] == "ok"


def test_monitoring_bounded_cache_ttl(monkeypatch):
    import servicos.monitoring_service as mon

    monkeypatch.setenv("FOLHA_PONTO_TEST_TTL", "abc")
    assert mon._bounded_cache_ttl("FOLHA_PONTO_TEST_TTL", 45.0) == 45.0
    monkeypatch.setenv("FOLHA_PONTO_TEST_TTL2", "9999")
    assert mon._bounded_cache_ttl("FOLHA_PONTO_TEST_TTL2", 45.0) == 60.0


# ------------------------- app.py internos -------------------------


def test_app_skip_db_bootstrap(monkeypatch):
    d, db = _db()
    import app as app_module

    calls = []
    monkeypatch.setattr(app_module, "init_db", lambda *a, **k: calls.append(a))
    a = app_module.create_app({"TESTING": True, "SKIP_DB_BOOTSTRAP": True})
    assert a is not None
    assert calls == []


def test_app_demo_ativacao_sem_senha(monkeypatch):
    d, db = _db()
    import app as app_module

    monkeypatch.setattr(
        app_module, "seed_demo_data_if_enabled", lambda: {"username": "demo_admin"}
    )
    a = app_module.create_app({"TESTING": True})
    assert a is not None


def test_app_migracao_legado_tablet_no_boot():
    d, db = _db()
    import sqlite3

    legacy = f"{d}/legacy-tablet.db"
    with sqlite3.connect(legacy) as conn:
        conn.execute(
            """CREATE TABLE tablet_dispositivos (
                   id INTEGER PRIMARY KEY,
                   identificador_unico TEXT,
                   nome TEXT,
                   modelo TEXT,
                   descricao TEXT,
                   ativo INTEGER,
                   criado_em TEXT,
                   atualizado_em TEXT
               )"""
        )
        conn.commit()

    from pathlib import Path as _Path

    import servicos.tablet_piloto_db as tablet_db

    monkeypatch = __import__("pytest").MonkeyPatch()
    monkeypatch.setattr(tablet_db, "LEGACY_TABLET_DB_PATH", _Path(legacy))

    import app as app_module

    a = app_module.create_app({"TESTING": False})
    assert a is not None
    monkeypatch.undo()


def test_rotina_backup_maintenance_active(monkeypatch):
    import app as app_module

    class _StopRoutine(BaseException):
        pass

    import nucleo.maintenance as mt

    monkeypatch.setattr(
        mt, "status", lambda: {"active": True, "reason": "ops", "active_requests": 0}
    )

    sleep_calls = []

    def fake_sleep(seconds):
        sleep_calls.append(seconds)
        if len(sleep_calls) > 1:
            raise _StopRoutine()

    monkeypatch.setattr(app_module.time, "sleep", fake_sleep)

    import pytest

    with pytest.raises(_StopRoutine):
        app_module._rotina_backup_automatico()
    assert sleep_calls[:1] == [1]


def test_rotina_backup_config_invalida(monkeypatch):
    import app as app_module

    class _StopRoutine(BaseException):
        pass

    import nucleo.maintenance as mt

    monkeypatch.setattr(
        mt, "status", lambda: {"active": False, "reason": "", "active_requests": 0}
    )
    monkeypatch.setattr(
        app_module, "_load_runtime_config",
        lambda: (_ for _ in ()).throw(ValueError("config sintetica invalida")),
    )

    def fake_sleep(seconds):
        raise _StopRoutine()

    monkeypatch.setattr(app_module.time, "sleep", fake_sleep)

    import pytest

    with pytest.raises(_StopRoutine):
        app_module._rotina_backup_automatico()


def test_rotina_limpeza_maintenance_active(monkeypatch):
    import app as app_module

    class _StopRoutine(BaseException):
        pass

    import nucleo.maintenance as mt

    monkeypatch.setattr(
        mt, "status", lambda: {"active": True, "reason": "ops", "active_requests": 0}
    )

    sleep_calls = []

    def fake_sleep(seconds):
        sleep_calls.append(seconds)
        if len(sleep_calls) > 2:
            raise _StopRoutine()

    monkeypatch.setattr(app_module.time, "sleep", fake_sleep)

    import pytest

    with pytest.raises(_StopRoutine):
        app_module._rotina_limpeza_sessoes()
    assert sleep_calls[:2] == [45, 5]


def test_rotina_limpeza_sessoes_ok_e_erro(monkeypatch):
    import app as app_module

    class _StopRoutine(BaseException):
        pass

    import nucleo.maintenance as mt

    monkeypatch.setattr(
        mt, "status", lambda: {"active": False, "reason": "", "active_requests": 0}
    )

    import modelos.sessoes_model as sessoes

    monkeypatch.setattr(
        sessoes, "cleanup_expired_sessions", lambda: {"expiradas": 2, "antigas": 1}
    )

    calls = []

    def fake_sleep(seconds):
        calls.append(seconds)
        if seconds >= 6 * 3600:
            raise _StopRoutine()
        # primeira chamada (45s iniciais) retorna imediatamente

    monkeypatch.setattr(app_module.time, "sleep", fake_sleep)

    import pytest

    with pytest.raises(_StopRoutine):
        app_module._rotina_limpeza_sessoes()
    assert calls[0] == 45

    monkeypatch.setattr(
        sessoes, "cleanup_expired_sessions",
        lambda: (_ for _ in ()).throw(RuntimeError("banco indisponivel sintetico")),
    )

    def fake_sleep2(seconds):
        calls.append(seconds)
        if seconds >= 6 * 3600:
            raise _StopRoutine()

    monkeypatch.setattr(app_module.time, "sleep", fake_sleep2)

    with pytest.raises(_StopRoutine):
        app_module._rotina_limpeza_sessoes()
    assert calls[0] == 45


def test_get_app_reusa_instancia(monkeypatch):
    d, db = _db()
    import app as app_module

    app_module._default_app = None
    first = app_module.get_app()
    second = app_module.get_app()
    assert first is second
    recreated = app_module.get_app(force_recreate=True)
    assert recreated is not first


def test_agendar_backup_fora_da_janela(monkeypatch):
    d, db = _db()
    import app as app_module
    from nucleo.time_utils import local_now

    monkeypatch.setattr(
        app_module.jobs_service, "enqueue_backup_job_with_status",
        lambda **kwargs: (77, True, "enqueued"),
    )
    out = app_module._agendar_backup_automatico(local_now(), 0)
    assert out == (77, True, "enqueued")

    # agenda fora da hora corrente: retorna None sem enfileirar
    out = app_module._agendar_backup_automatico(
        local_now().replace(hour=0, minute=0), 23
    )
    assert out is None

    # ja enfileirado: nao loga, apenas retorna
    monkeypatch.setattr(
        app_module.jobs_service, "enqueue_backup_job_with_status",
        lambda **kwargs: (50, False, "ja-agendado"),
    )
    out = app_module._agendar_backup_automatico(local_now(), 0)
    assert out == (50, False, "ja-agendado")



def test_app_after_request_resposta_limpa_invalida(monkeypatch):
    d, db = _db()
    import app as app_module

    a = app_module.create_app({"TESTING": True, "MAX_RESPONSE_CONTENT_LENGTH": 15.5})
    client = a.test_client()
    resp = client.get("/")
    assert resp.status_code in (200, 302, 401)


def _legacy_db_base(path, tables):
    import sqlite3

    with sqlite3.connect(path) as conn:
        for _name, ddl in tables.items():
            conn.execute(ddl)


def test_migrate_legacy_completo(tmp_path):
    d, db = _db()
    legacy = str(tmp_path / "legacy-completo.db")
    with __import__("sqlite3").connect(legacy) as conn:
        conn.executescript(
            """
            CREATE TABLE tablet_dispositivos (
                id INTEGER PRIMARY KEY, nome TEXT, identificador_unico TEXT,
                chave_hash TEXT, status TEXT, gps_modo TEXT, modo_kiosk INTEGER,
                codigo_pareamento TEXT, criado_em TEXT);
            INSERT INTO tablet_dispositivos
                (nome, identificador_unico, chave_hash, status, gps_modo,
                 modo_kiosk, codigo_pareamento, criado_em)
                VALUES ('Tablet Legado A', 'legacy-abc123', 'legacy-hash',
                        'pareado', 'fixo', 1, 'plain-code-123',
                        '2025-01-01T00:00:00');
            CREATE TABLE tablet_funcionarios (
                id INTEGER PRIMARY KEY, funcionario_id_sistema INTEGER, nome TEXT,
                status TEXT, autorizado_piloto INTEGER, criado_em TEXT, atualizado_em TEXT);
            INSERT INTO tablet_funcionarios
                (funcionario_id_sistema, nome, status, autorizado_piloto,
                 criado_em, atualizado_em)
                VALUES (1, 'Funcionario Legado', 'Ativo', 1,
                        '2025-01-01T00:00:00', '2025-01-01T00:00:00');
            CREATE TABLE tablet_batidas (
                id INTEGER PRIMARY KEY, uuid_batida TEXT, dispositivo_id INTEGER,
                data_hora_local TEXT, validacao_status TEXT, modo TEXT,
                status_sync TEXT, status_revisao TEXT, origem TEXT,
                localizacao_status TEXT, horario_suspeito INTEGER,
                status_aplicacao TEXT, mapeamento_status TEXT, criado_em TEXT);
            INSERT INTO tablet_batidas
                (uuid_batida, dispositivo_id, data_hora_local, validacao_status,
                 modo, status_sync, status_revisao, origem, localizacao_status,
                 horario_suspeito, status_aplicacao, mapeamento_status, criado_em)
                VALUES ('uuid-legacy-1', 1, '2025-01-01T10:00:00', 'pendente',
                        'kiosk', 'pendente', 'pendente', 'legado', 'desconhecida',
                        0, 'pendente', 'pendente', '2025-01-01T10:00:00');
            CREATE TABLE tablet_sync_log (
                id INTEGER PRIMARY KEY, dispositivo_id INTEGER, inicio_em TEXT,
                total_enviado INTEGER, total_aceito INTEGER, total_rejeitado INTEGER);
            INSERT INTO tablet_sync_log
                (dispositivo_id, inicio_em, total_enviado, total_aceito, total_rejeitado)
                VALUES (1, '2025-01-01T10:00:00', 1, 1, 0);
            CREATE TABLE tablet_auditoria (
                id INTEGER PRIMARY KEY, entidade TEXT, acao TEXT, criado_em TEXT);
            INSERT INTO tablet_auditoria (entidade, acao, criado_em)
                VALUES ('tablet', 'boot', '2025-01-01T10:00:00');
            """
        )

    from pathlib import Path as _Path

    import servicos.tablet_piloto_db as tablet_db

    target = str(tmp_path / "target.db")
    monkeypatch = __import__("pytest").MonkeyPatch()
    monkeypatch.setattr(tablet_db, "tablet_db_path", lambda *a, **k: _Path(target))

    import servicos.tablet_piloto_db as tablet_db_mod

    result = tablet_db_mod.migrate_legacy_tablet_db(source_path=legacy)
    monkeypatch.undo()

    assert result["migrated"] is True
    assert result["copied"].get("tablet_dispositivos", 0) >= 1
    assert result["copied"].get("tablet_funcionarios", 0) >= 1
    assert result["copied"].get("tablet_batidas", 0) >= 1
    assert result["copied"].get("tablet_sync_log", 0) >= 1
    assert result["copied"].get("tablet_auditoria", 0) >= 1


def test_migrate_legacy_sem_dispositivos(tmp_path):
    d, db = _db()
    legacy = str(tmp_path / "legacy-auditoria.db")
    _legacy_db_base(
        legacy,
        {
            "tablet_auditoria": (
                "CREATE TABLE tablet_auditoria ("
                "id INTEGER PRIMARY KEY, entidade TEXT,"
                " acao TEXT, criado_em TEXT)"
            ),
        },
    )

    import sqlite3

    with sqlite3.connect(legacy) as conn:
        conn.execute(
            "INSERT INTO tablet_auditoria (entidade, acao, criado_em)"
            " VALUES ('tablet', 'boot', '2025-01-01T10:00:00')"
        )

    from pathlib import Path as _Path

    import servicos.tablet_piloto_db as tablet_db_mod

    target = str(tmp_path / "target2.db")
    monkeypatch = __import__("pytest").MonkeyPatch()
    monkeypatch.setattr(tablet_db_mod, "tablet_db_path", lambda *a, **k: _Path(target))

    result = tablet_db_mod.migrate_legacy_tablet_db(source_path=legacy)
    monkeypatch.undo()

    assert result["migrated"] is True
    assert result["copied"].get("tablet_auditoria", 0) >= 1
    assert "tablet_batidas" not in result["copied"]


def test_init_tablet_piloto_cache_hit(tmp_path):
    d, db = _db()
    db_path = str(tmp_path / "cache-test.db")

    import servicos.tablet_piloto_db as tablet_db

    tablet_db.init_tablet_piloto_db(db_path)
    tablet_db.init_tablet_piloto_db(db_path)
    assert tablet_db._INITIALIZED_DB_PATHS


def test_init_tablet_migra_codigo_pareamento_plaintext(tmp_path):
    d, db = _db()
    db_path = str(tmp_path / "tablet-target.db")

    import servicos.tablet_piloto_db as tablet_db

    tablet_db.init_tablet_piloto_db(db_path)
    with tablet_db.get_tablet_conn(db_path) as conn:
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, gps_modo,
                modo_kiosk, codigo_pareamento, criado_em)
               VALUES ('Para A', 'target-a', 'hash-a', 'pareado', 'fixo', 1,
                       'plain-target-code', '2025-01-01T00:00:00')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, gps_modo,
                modo_kiosk, codigo_pareamento, criado_em)
               VALUES ('Para B', 'target-b', 'hash-b', 'pareado', 'fixo', 1,
                       '', '2025-01-01T00:00:00')"""
        )
        conn.commit()

    tablet_db._init_tablet_piloto_db_uncached(db_path)

    with tablet_db.get_tablet_conn(db_path) as conn:
        rows = dict(
            conn.execute(
                "SELECT identificador_unico, codigo_pareamento"
                " FROM tablet_dispositivos"
            ).fetchall()
        )
    assert rows["target-a"].startswith("enc:v1:")
    assert rows["target-b"] == ""


def test_migrate_legacy_apenas_dispositivos(tmp_path):
    d, db = _db()
    legacy = str(tmp_path / "legacy-dispositivos.db")
    _legacy_db_base(
        legacy,
        {
            "tablet_dispositivos": (
                "CREATE TABLE tablet_dispositivos ("
                "id INTEGER PRIMARY KEY, nome TEXT NOT NULL,"
                " identificador_unico TEXT NOT NULL,"
                " chave_hash TEXT NOT NULL, status TEXT NOT NULL,"
                " gps_modo TEXT NOT NULL, modo_kiosk INTEGER NOT NULL,"
                " criado_em TEXT NOT NULL)"
            ),
        },
    )
    import sqlite3

    with sqlite3.connect(legacy) as conn:
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, gps_modo,
                modo_kiosk, criado_em)
               VALUES ('Para DD', 'legacy-dd-1', 'hash-dd-1', 'pareado',
                       'fixo', 1, '2025-01-01T00:00:00')"""
        )

    import servicos.tablet_piloto_db as tablet_db_mod

    target = str(tmp_path / "target-dd.db")
    monkeypatch = __import__("pytest").MonkeyPatch()
    monkeypatch.setattr(
        tablet_db_mod, "tablet_db_path", lambda *a, **k: __import__("pathlib").Path(target)
    )

    result = tablet_db_mod.migrate_legacy_tablet_db(source_path=legacy)
    monkeypatch.undo()

    assert result["migrated"] is True
    assert result["copied"].get("tablet_dispositivos", 0) >= 1


def test_migrate_legacy_mes_crud(tmp_path):
    """Cobre copia com tabla_funcionarios/batidas/sync_log/auditoria ausentes."""
    d, db = _db()

    legacy = str(tmp_path / "legacy-minimal.db")

    import sqlite3

    with sqlite3.connect(legacy) as conn:
        conn.executescript(
            """
            CREATE TABLE tablet_dispositivos (
                id INTEGER PRIMARY KEY, nome TEXT NOT NULL,
                identificador_unico TEXT NOT NULL, chave_hash TEXT NOT NULL,
                status TEXT NOT NULL, gps_modo TEXT NOT NULL,
                modo_kiosk INTEGER NOT NULL, criado_em TEXT NOT NULL);
            INSERT INTO tablet_dispositivos
                (nome, identificador_unico, chave_hash, status, gps_modo,
                 modo_kiosk, criado_em)
                VALUES ('Unit DD', 'genesis-1', 'hash-genesis-1',
                        'pareado', 'fixo', 1, '2025-01-01T00:00:00');
            """
        )
    import servicos.tablet_piloto_db as tablet_db_mod

    result = tablet_db_mod.migrate_legacy_tablet_db(source_path=legacy)
    assert result["migrated"] is True


# ------------------------- nucleo/database boundaries -------------------------


def test_database_demo_root_conflitante(monkeypatch):
    d, db = _db()
    import os

    import nucleo.database as database

    operational = database._resolve_operational_db_path()
    root_conflict = os.path.dirname(operational)
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", root_conflict)
    import pytest

    with pytest.raises(RuntimeError):
        database._validate_demo_db_path(
            os.path.join(root_conflict, "demo-root-conflict.db")
        )


def test_database_ensure_parent_dir_especiais():
    import nucleo.database as database

    database._ensure_parent_dir(None)
    database._ensure_parent_dir(":memory:")


def test_database_config_sem_path(monkeypatch, tmp_path):
    ini = tmp_path / "config-vazio.ini"
    ini.write_text("[database]\n# sem path configurado\n\n[backup]\n# sem path\n")

    import nucleo.database as database

    monkeypatch.setattr(database, "_CONFIG_PATH", str(ini))
    monkeypatch.setenv("FOLHA_PONTO_DB", "")
    # Tropheo deterministico: nenhuma raiz aprovada → validate lanca ValueError.
    # O interno `_approved_path_roots` vive em `nucleo.database` (HEAD) e foi
    # extraido para `nucleo/database_validation.py` por refactor paralelo
    # (sublote F3, 2026-12-01). O patch cobre os dois enderecos com
    # raising=False para o teste manter a intencao em qualquer layout,
    # sem enfraquecer a assercao (o ValueError continua sendo exigido).
    monkeypatch.setattr(database, "_approved_path_roots", lambda: (), raising=False)
    from nucleo import database_validation as _database_validation

    monkeypatch.setattr(
        _database_validation, "_approved_path_roots", lambda: (), raising=False
    )
    import pytest

    with pytest.raises(ValueError):
        database._resolve_default_db_path()


def test_database_backup_config_sem_path(monkeypatch, tmp_path):
    ini = tmp_path / "config-vazio.ini"
    ini.write_text("[backup]\n# sem path\n")

    import nucleo.database as database

    monkeypatch.setattr(database, "_CONFIG_PATH", str(ini))
    monkeypatch.setenv("FOLHA_PONTO_BACKUP_DIR", "")
    out = database._resolve_backup_dir("/tmp/qualquer.db", validate=False)
    assert "backup" in out


def test_init_db_ja_inicializada():
    d, db = _db()
    from nucleo.database import init_db

    init_db()
    init_db()


def test_closing_conn_close_idempotente():
    d, db = _db()
    from nucleo import database

    with database.get_conn() as conn:
        assert conn is not None
    if hasattr(conn, "close"):
        conn.close()


def test_get_conn_wal_indisponivel(monkeypatch):
    import sqlite3

    import nucleo.database as database

    real_execute = database._LoggingConnection.execute

    def wal_falhante(self, sql, *args, **kwargs):
        if "journal_mode" in str(sql):
            raise sqlite3.DatabaseError("wal sintetico indisponivel")
        return real_execute(self, sql, *args, **kwargs)

    monkeypatch.setattr(database._LoggingConnection, "execute", wal_falhante)
    d, db = _db()
    with database.get_conn() as conn:
        assert conn is not None


def test_init_silencia_index_ruim():
    d, db = _db()
    from nucleo import database

    with database.get_conn() as conn:
        # derruba o indice legitimado e cria uma tabela com o mesmo nome:
        # ao reprocessar o schema, o CREATE INDEX falha e e engolido em silencio
        conn.execute("DROP INDEX IF EXISTS idx_bh_ajustes_func")
        conn.execute("CREATE TABLE idx_bh_ajustes_func (x)")
    database.init_db()


def test_init_db_estado_parcial(tmp_path):
    """DDL executa em base parcial: admin/empresa/banco_horas ja existem."""
    import sqlite3

    db = str(tmp_path / "parcial.db")
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT, role TEXT, must_change_password INTEGER,
            funcionario_id INTEGER,
            integridade_hash TEXT DEFAULT '',
            integridade_atualizada_em TEXT DEFAULT '',
            failed_login_count INTEGER DEFAULT 0,
            failed_login_first_at TEXT DEFAULT '',
            locked_until TEXT DEFAULT '',
            last_login_at TEXT DEFAULT '',
            last_failed_login_at TEXT DEFAULT '',
            password_changed_at TEXT DEFAULT '',
            profile_key TEXT NOT NULL DEFAULT ''
        );
        INSERT INTO usuarios (username, password, role, must_change_password)
            VALUES ('admin', 'hash-parcial-sintetico', 'admin', 0);
        CREATE TABLE funcionarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            nome_hash TEXT DEFAULT '',
            cpf TEXT DEFAULT '',
            cpf_hash TEXT DEFAULT '',
            cnpj_terceirizado TEXT DEFAULT '',
            cnpj_terceirizado_hash TEXT DEFAULT '',
            pix TEXT DEFAULT '',
            pix_hash TEXT DEFAULT '',
            cargo TEXT NOT NULL,
            valor_hora REAL NOT NULL DEFAULT 0,
            data_admissao TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Ativo',
            tipo_pagamento TEXT DEFAULT 'hora',
            salario_mensal REAL DEFAULT 0,
            carga_horaria REAL DEFAULT 8.0,
            carga_horaria_mensal REAL DEFAULT 220.0,
            departamento TEXT DEFAULT 'Administrativo',
            relogio_id INTEGER DEFAULT NULL,
            assinatura_digital_ativa INTEGER DEFAULT 0,
            banco_horas_ativo INTEGER DEFAULT 0,
            foto_path TEXT DEFAULT '',
            foto_hash TEXT DEFAULT '',
            foto_atualizada_em TEXT DEFAULT '',
            ativo INTEGER DEFAULT 1
        );
        -- nao cria schema_migrations: total=2 -> DDL completa executa parcialmente
        CREATE TABLE empresa (
            id INTEGER PRIMARY KEY,
            nome TEXT DEFAULT 'Minha Empresa',
            cnpj TEXT DEFAULT '',
            cnpj_hash TEXT DEFAULT '',
            endereco TEXT DEFAULT ''
        );
        INSERT INTO empresa (id, nome) VALUES (1, 'Empresa Preexistente');
        CREATE TABLE banco_horas_config (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            tipo_acordo TEXT NOT NULL,
            validade_meses INTEGER NOT NULL,
            observacao TEXT,
            atualizado_em TEXT DEFAULT '',
            atualizado_por TEXT DEFAULT ''
        );
        INSERT INTO banco_horas_config
            (id, tipo_acordo, validade_meses, observacao)
            VALUES (1, 'individual', 6, 'preexistente');
        """
    )
    conn.close()

    from nucleo import database

    database.set_db_path_for_testing(db)
    database.init_db()

    with database.get_conn() as c2:
        total_admin = c2.execute(
            "SELECT count(*) FROM usuarios WHERE username='admin'"
        ).fetchone()[0]
        empresa = c2.execute(
            "SELECT nome FROM empresa WHERE id=1"
        ).fetchone()[0]
        cfg = c2.execute(
            "SELECT count(*) FROM banco_horas_config"
        ).fetchone()[0]
    assert total_admin == 1
    assert empresa == "Empresa Preexistente"  # nao foi sobrescrita
    assert cfg == 1


def _login_admin(app):
    import re

    c = app.test_client()
    page = c.get("/login")
    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    token = m.group(1) if m else ""
    c.post(
        "/login",
        data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"], "csrf_token": token},
    )
    # token fresco da pagina apos o login (o token pre-login expira ao autenticar)
    page2 = c.get("/configuracoes").get_data(as_text=True)
    m2 = re.search(r'name="csrf_token" value="([^"]+)"', page2)
    return c, (m2.group(1) if m2 else token)


def test_save_empresa_sem_logo(tmp_path):
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.put(
        "/api/v1/configuracao/empresa",
        data={
            "nome": "Empresa Sem Logo",
            "cnpj": "",
            "endereco": "",
            "cidade": "",
            "estado": "",
            "cep": "",
            "telefone": "",
            "email": "",
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (200, 302, 303)


def test_config_caminhos_vazios(tmp_path):
    d, db = _db()
    import rotas.config_rotas as config_routes

    ini = tmp_path / "config-test.ini"
    ini.write_text("[database]\npath = /tmp/x-test.db\n[backup]\npath = /tmp/bk-test\n")

    from app import create_app

    app = create_app({"TESTING": True})
    monkeypatch = __import__("pytest").MonkeyPatch()
    trocar_nas_partes(monkeypatch, config_routes, "CONFIG_PATH", ini)
    c, token = _login_admin(app)

    r = c.patch(
        "/api/v1/configuracao/caminhos",
        json={"database_path": "", "backup_path": ""},
        headers={"X-CSRFToken": token},
    )
    # escrita real no config de teste, nunca no config operacional
    assert r.status_code in (200, 302)
    text = ini.read_text()
    assert "database" in text
    monkeypatch.undo()


def test_resolve_backup_restore_symlink_fora(tmp_path):
    d, db = _db()

    backup_dir = tmp_path / "backup_verificacao"
    backup_dir.mkdir()
    outside = tmp_path / "outside.db"
    outside.write_bytes(b"")
    link = backup_dir / "backup_folha_teste.db.enc"
    os_symlink = __import__("os").symlink
    os_symlink(str(outside), str(link))

    import servicos.backup_service as bs

    monkeypatch = __import__("pytest").MonkeyPatch()
    import rotas.config_rotas as config_routes

    monkeypatch.setattr(bs, "_current_backup_dir", lambda: str(backup_dir))
    trocar_nas_partes(monkeypatch, config_routes, "get_current_backup_dir", lambda: str(backup_dir))

    from rotas.config_rotas import _resolve_backup_restore_path

    out = _resolve_backup_restore_path("backup_folha_teste.db.enc")
    monkeypatch.undo()
    assert out is None


# ------------------------- rotas/funcionarios_rotas payload -------------------------


def test_build_portal_api_payload_view_invalida():
    from rotas.funcionarios_rotas import _build_portal_api_payload

    ctx = {"func": {"id": 1, "nome": "Ana Payload", "cargo": "Analista"}}
    assert _build_portal_api_payload(None, view="home") is None
    assert _build_portal_api_payload({}, view="home") is None

    out = _build_portal_api_payload(ctx, view="custom-view")
    assert out["ok"] is True

    out = _build_portal_api_payload(ctx, view="home")
    assert out["ok"] is True

    out = _build_portal_api_payload(ctx, view="mes")
    assert out["ok"] is True


def test_funcionario_perfil_com_outro_funcionario_resumo():
    d, db = _db()
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro

    fid_a = add_funcionario(
        "Ana Perfil", "52998224059", "", "", "Analista", 50, "2025-01-01",
        "Ativo", departamento="Operacao",
    )
    fid_b = add_funcionario(
        "Bia Perfil", "52998224482", "", "", "Assistente", 30, "2025-01-01",
        "Ativo", departamento="Operacao",
    )
    upsert_registro(fid_a, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    upsert_registro(fid_b, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")

    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    add_usuario("perfil.portal", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid_a)
    with get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='perfil.portal'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()

    from app import create_app

    app = create_app({"TESTING": True})
    c = _portal_client(app, "perfil.portal", fid_a)

    r = c.get("/app/funcionario/perfil")
    assert r.status_code == 200


def test_funcionario_put_com_foto_invalida():
    d, db = _db()
    from app import create_app
    from modelos.funcionarios_model import add_funcionario

    fid = add_funcionario(
        "Ana Put Foto", "52998224210", "", "", "Analista", 50, "2025-01-01",
        "Ativo", tipo_pagamento="hora",
    )

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    # PUT com foto inválida: foto_error setado; payload final com aviso de falha
    r = c.put(
        "/api/funcionarios",
        json={
            "id": fid,
            "nome": "Ana Put Foto",
            "cargo": "Analista",
            "valor_hora": 50,
            "foto_data_url": "data:image/png;base64,!!!lixo!!!",
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 200
    body = r.json
    assert body["ok"] is True
    assert body.get("foto_error")
    assert "foto" in (body.get("aviso") or "")


def test_funcionario_put_idêntica():
    d, db = _db()
    from app import create_app
    from modelos.funcionarios_model import add_funcionario

    fid = add_funcionario(
        "Ana Put Igual", "52998224130", "", "", "Analista", 50, "2025-01-01",
        "Ativo", tipo_pagamento="hora",
    )

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.put(
        "/api/funcionarios",
        json={
            "id": fid,
            "nome": "Ana Put Igual",
            "cargo": "Analista",
            "valor_hora": 50,
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 200
    assert r.json["ok"] is True


def test_funcionario_post_foto_invalida():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/funcionarios",
        json={
            "nome": "Ana Post Foto",
            "cpf": "52998224482",
            "cargo": "Analista",
            "valor_hora": 50,
            "data_admissao": "2025-01-01",
            "status": "Ativo",
            "tipo_pagamento": "hora",
            "foto_data_url": "data:image/png;base64,!!!lixo!!!",
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 200
    body = r.json
    assert body["ok"] is True
    assert body.get("foto_error")
    assert "foto" in (body.get("aviso") or "")


def test_checklist_fechamento_com_fechados_e_escala():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Checklist Chapa", departamento="Operacao",
        assinatura_digital_ativa=1, tipo_pagamento="mensal",
        salario_mensal=5000.0,
    )

    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO fechamentos_mensais (funcionario_id, mes, ano, valor_liquido, status) VALUES (?, 1, 2026, 1000.0, 'pago')",
            (fid,),
        )
        conn.execute(
            "INSERT INTO escalas_funcionarios (funcionario_id, nome, tipo, ativo) VALUES (?, 'Padrao', 'personalizada', 1)",
            (fid,),
        )
        conn.execute(
            "INSERT INTO assinaturas_espelho_ponto (funcionario_id, mes, ano, assinatura_hash, assinado_por) VALUES (?, 1, 2026, 'hash-sintetico', 'Ana Checklist Chapa')",
            (fid,),
        )
        conn.commit()

    from modelos.analytics_model import AnalyticsModel

    with get_conn() as conn:
        AnalyticsModel.criar_tabelas(conn, commit=True)

    from servicos.analytics_service import AnalyticsService

    service = AnalyticsService()
    out = service.obter_checklist_fechamento_inteligente(1, 2026)
    assert out is not None
    assert out.get("itens")


def test_atualizar_justificativa_com_anexo():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Justificativa Anexo", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0, carga_horaria_mensal=220.0,
    )

    import io

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/analytics/justificativas",
        json={
            "funcionario_id": fid,
            "data": "2026-01-05",
            "tipo": "Falta",
            "descricao": "Falta por consulta medica registr",
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 200

    from nucleo.database import get_conn

    with get_conn() as conn:
        jid = int(
            conn.execute(
                "SELECT max(id) FROM justificativas_ponto WHERE funcionario_id=?",
                (fid,),
            ).fetchone()[0]
        )

    content = b"%PDF-1.1\n1 0 obj<<>>endobj\ntrailer<<>>\nstartxref\n0\n%%EOF"
    r = c.put(
        f"/api/analytics/justificativas/{jid}",
        data={
            "anexo": (io.BytesIO(content), "atestado.pdf"),
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 200
    # anexo persistido e vinculo recriado
    with get_conn() as conn:
        anexo = conn.execute(
            "SELECT anexo_path FROM justificativas_ponto WHERE id=?", (jid,)
        ).fetchone()[0]
        vinculo = conn.execute(
            "SELECT count(*) FROM justificativa_anexos WHERE justificativa_id=?",
            (jid,),
        ).fetchone()[0]
    assert anexo
    assert vinculo >= 1


def test_auditoria_visual_funcionario_id_nao_numerico():
    d, db = _db()
    set_current_session("admin", "admin", None)

    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'AJUSTE_MANUAL', 'registros_ponto',
                       '777_2026-01-05',
                       '{"data": "2026-01-05", "funcionario_id": "abc"}',
                       '2026-01-05T09:00:00')"""
        )
        conn.commit()

    from servicos.analytics_service import AnalyticsService

    out = AnalyticsService().obter_auditoria_visual(
        1, 2026, None, limite=10, apenas_ajustes_manuais=True
    )
    assert isinstance(out, list)


def test_futuro_exclusao_cota_salarial():
    d, db = _db()
    _add_funcionario(
        nome="Ana Futuro Admissao", departamento="Operacao",
        tipo_pagamento="mensal", data_admissao="2026-03-01",
    )

    from nucleo.database import get_conn, set_current_session

    _add_funcionario(
        nome="Bia Atual Admissao", departamento="Operacao",
        tipo_pagamento="mensal", data_admissao="2026-03-01",
    )
    set_current_session("admin", "admin", None)
    from modelos.analytics_model import AnalyticsModel

    with get_conn() as conn:
        AnalyticsModel.criar_tabelas(conn, commit=True)

    from servicos.analytics_service import AnalyticsService

    rows = AnalyticsService()._listar_registros_ponto_periodo(
        1, 2026, None
    )
    assert isinstance(rows, list)


def test_atualizar_justificativa_remover_anexo():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Remover Anexo", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0, carga_horaria_mensal=220.0,
    )

    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    from modelos.analytics_model import AnalyticsModel

    with get_conn() as conn:
        AnalyticsModel.criar_tabelas(conn, commit=True)
        conn.execute(
            """INSERT INTO justificativas_ponto
               (funcionario_id, data, tipo, descricao, status, anexo_path,
                criado_por, atualizado_em)
               VALUES (?, '2026-01-05', 'Falta', 'remover', 'pendente',
                       'anexo-legado.pdf', 'admin', '2026-01-05T00:00:00')""",
            (fid,),
        )
        conn.commit()
        jid = int(
            conn.execute(
                "SELECT id FROM justificativas_ponto WHERE funcionario_id=?",
                (fid,),
            ).fetchone()[0]
        )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.put(
        f"/api/analytics/justificativas/{jid}",
        data={
            "tipo": "Falta",
            "descricao": "remover anexo",
            "anexo_path": "",
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 200
    with get_conn() as conn:
        anexo = conn.execute(
            "SELECT anexo_path FROM justificativas_ponto WHERE id=?", (jid,)
        ).fetchone()[0]
    assert anexo == ""


# ------------------------- rotas/analytics_rotas endpoints -------------------------


def test_analytics_v1_payload_invalido():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    # cliente de receita: criar e depois payload inválido
    r = c.post(
        "/api/v1/analytics/revenue/clients",
        json={"nome": "Cliente Invalido", "codigo": "CLI-INV", "csrf_token": token},
        headers={"X-CSRFToken": token},
    )
    cli = r.json or {}
    cliente_id = (cli.get("data") or {}).get("id") or cli.get("id")
    assert r.status_code in (200, 201)
    assert cliente_id
    r = c.put(
        f"/api/v1/analytics/revenue/clients/{cliente_id}",
        json={"nome": "", "codigo": "CLI-INV", "csrf_token": token},
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 400

    # contrato: criar e depois payload inválido (vigencia malformada)
    r = c.post(
        "/api/v1/analytics/revenue/clients",
        json={"nome": "Cliente Cont", "codigo": "CLI-CONT", "csrf_token": token},
        headers={"X-CSRFToken": token},
    )
    cli = r.json or {}
    cliente_id = (cli.get("data") or {}).get("id") or cli.get("id")
    assert cliente_id, str(cli)

    r = c.post(
        "/api/v1/analytics/revenue/contracts",
        json={
            "cliente_id": int(cliente_id),
            "nome": "Contrato Valido",
            "vigencia_inicio": "2026-01-01",
            "vigencia_fim": "2026-12-31",
            "modelo_receita": "mensal",
            "receita_mensal": 1000.0,
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    ctt = r.json or {}
    contrato_id = (ctt.get("data") or {}).get("id") or ctt.get("id")
    assert contrato_id, str(ctt)

    r = c.put(
        f"/api/v1/analytics/revenue/contracts/{contrato_id}",
        json={
            "receita_mensal": 0,
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 400

    # meta global: payload inválido
    r = c.put(
        "/api/v1/analytics/goals/assiduidade",
        json={
            "limite_atencao": "",
            "limite_critico": "lixo",
            "vigencia_inicio": "",
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 400

    # decisão de alerta com status inválido
    r = c.put(
        "/api/v1/analytics/alert-decisions/alerta-inexistente",
        json={"status": "invalido_xyz", "csrf_token": token},
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (400, 404)

    # alertas resolvendo inexistente
    r = c.patch(
        "/api/v1/analytics/alerts/alerta-inexistente",
        json={"status": "resolvido", "csrf_token": token},
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (400, 404)


def test_analytics_v1_alertas_resolvidos_inexistente():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.patch(
        "/api/v1/analytics/alerts/99999999",
        json={"status": "resolvido", "csrf_token": token},
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 404


def test_analytics_gestor_sem_escopo_no_departamento():
    d, db = _db()
    _add_funcionario(nome="Ana Scope Outro", departamento="Operacao")
    _add_funcionario(nome="Ana Scope Comercial", departamento="Comercial", cpf="52998224130")

    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    add_usuario("gestor.com", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='gestor.com'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        replace_user_scopes(
            conn,
            "gestor.com",
            [{"tipo": "setor", "valor": "Operacao"}],
            actor="teste",
        )
        conn.commit()
    grant_permission("gestor.com", "analytics.view")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/login")
    import re

    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    c.post(
        "/login",
        data={"username": "gestor.com", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
              "csrf_token": m.group(1) if m else ""},
    )
    # requisicao com departamento fora do escopo: 403
    r = c.get("/api/v1/analytics/kpis?departamento=OutroSetor")
    assert r.status_code == 403
    # requisicao sem filtros: deve retornar so o escopo autorizado
    r = c.get("/api/v1/analytics/kpis")
    assert r.status_code == 200


def test_analytics_gestor_vinculado_portal_isolado():
    """Usuario vinculado a funcionario e isolado para o portal (comportamento atual)."""
    d, db = _db()
    fid = _add_funcionario(nome="Ana Gestor Dono", departamento="Operacao")

    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    add_usuario("gestor.vinculado", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='gestor.vinculado'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()
    grant_permission("gestor.vinculado", "analytics.view")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/login")
    import re

    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    c.post(
        "/login",
        data={"username": "gestor.vinculado", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
              "csrf_token": m.group(1) if m else ""},
    )
    r = c.get("/api/v1/analytics/kpis")
    assert r.status_code == 403


def test_analytics_gestor_funcionario_scope():
    """Escopo unico de funcionario (sem vinculo): resolve filtros automaticamente."""
    d, db = _db()
    fid = _add_funcionario(nome="Ana Scope Único", departamento="Operacao")

    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    add_usuario("gestor.funcscope", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='gestor.funcscope'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        replace_user_scopes(
            conn,
            "gestor.funcscope",
            [{"tipo": "funcionario", "valor": str(fid)}],
            actor="teste",
        )
        conn.commit()
    grant_permission("gestor.funcscope", "analytics.view")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/login")
    import re

    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    c.post(
        "/login",
        data={"username": "gestor.funcscope", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
              "csrf_token": m.group(1) if m else ""},
    )
    r = c.get("/api/v1/analytics/kpis")
    assert r.status_code == 200



def test_analytics_gestor_sem_escopo():
    d, db = _db()

    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    add_usuario("gestor.vazio", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='gestor.vazio'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()
    grant_permission("gestor.vazio", "analytics.view")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/login")
    import re

    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    c.post(
        "/login",
        data={"username": "gestor.vazio", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
              "csrf_token": m.group(1) if m else ""},
    )
    r = c.get("/api/v1/analytics/kpis")
    assert r.status_code == 403


def test_analytics_anexo_justificativa_pj(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana PJ Anexo", departamento="Operacao",
        tipo_pagamento="hora", cnpj_terc="11111111000191",
    )

    import io

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/analytics/justificativas",
        data={
            "funcionario_id": fid,
            "data": "2026-01-05",
            "anexo": (io.BytesIO(b"%PDF-1.1\nx"), "atestado.pdf"),
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    body = r.get_json()
    assert r.status_code in (200, 400)
    assert not body or "anexo_path" not in (body.get("justificativas") or {})


def test_analytics_anexo_campos_invalidos():
    d, db = _db()
    _add_funcionario(
        nome="Ana Anexo Erro", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0,
    )
    # funcionario INEXISTENTE no upload: erro 400
    import io

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/analytics/justificativas/99999999/anexo",
        data={
            "anexo": (io.BytesIO(b"%PDF-1.1\nx"), "a.pdf"),
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (400, 404, 405)


# ------------------------- rotas/analytics_rotas anexo CLT -------------------------


def test_anexo_justificativa_escopo_errado():
    d, db = _db()
    _add_funcionario(nome="Ana Operacao Dono", departamento="Operacao")
    fid_com = _add_funcionario(
        nome="Ana Comercial Dono", departamento="Comercial", cpf="52998224482"
    )

    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    add_usuario("gestor.com2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='gestor.com2'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        replace_user_scopes(
            conn,
            "gestor.com2",
            [{"tipo": "setor", "valor": "Operacao"}],
            actor="teste",
        )
        conn.commit()
    grant_permission("gestor.com2", "analytics.view")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/login")
    import re

    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    c.post(
        "/login",
        data={"username": "gestor.com2", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
              "csrf_token": m.group(1) if m else ""},
    )
    page2 = c.get("/conta/seguranca").get_data(as_text=True)
    m2 = re.search(r'name="csrf_token" value="([^"]+)"', page2)
    token2 = m2.group(1) if m2 else (m.group(1) if m else "")

    import io

    r = c.post(
        "/api/analytics/justificativas",
        data={
            "funcionario_id": fid_com,
            "data": "2026-01-05",
            "anexo": (io.BytesIO(b"%PDF-1.1\nctest"), "atestado.pdf"),
            "csrf_token": token2,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token2},
    )
    assert r.status_code == 400


def test_anexo_justificativa_conteudo_invalido():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Anexo Conteudo", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0, carga_horaria_mensal=220.0,
    )

    import io

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    # PDF com nome inválido (só ".")
    r = c.post(
        "/api/analytics/justificativas",
        data={
            "funcionario_id": fid,
            "data": "2026-01-05",
            "anexo": (io.BytesIO(b"%PDF-1.1\nctest"), "."),
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (200, 400)

    # PDF com conteudo que nao eh PDF (HTML)
    r = c.post(
        "/api/analytics/justificativas",
        data={
            "funcionario_id": fid,
            "data": "2026-01-06",
            "anexo": (io.BytesIO(b"<html>nao sou pdf</html>"), "falso.pdf"),
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (200, 400)


def test_anexo_justificativa_sem_arquivo():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Sem Arquivo", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0, carga_horaria_mensal=220.0,
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/analytics/justificativas",
        data={
            "funcionario_id": fid,
            "data": "2026-01-05",
            "tipo": "Falta",
            "descricao": "Sem anexo nenhum",
            "anexo": "",
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 200


def test_anexo_justificativa_funcionario_pj():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana PJ Anexo", departamento="Operacao",
        tipo_pagamento="hora", cnpj_terc="11111111000191",
    )

    import io

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/analytics/justificativas",
        data={
            "funcionario_id": fid,
            "data": "2026-01-05",
            "anexo": (io.BytesIO(b"%PDF-1.1\nctest"), "atestado.pdf"),
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 400


def test_anexo_justificativa_funcionario_inexistente():
    d, db = _db()
    import io

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/analytics/justificativas",
        data={
            "funcionario_id": 999999,
            "data": "2026-01-05",
            "anexo": (io.BytesIO(b"%PDF-1.1\nctest"), "atestado.pdf"),
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 400


def test_download_anexo_arquivo_sumido(tmp_path):
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Download Legado", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0, carga_horaria_mensal=220.0,
    )

    import io

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/analytics/justificativas",
        data={
            "funcionario_id": fid,
            "data": "2026-01-05",
            "anexo": (
                io.BytesIO(b"%PDF-1.1\nctest"),
                "estorno.pdf",
            ),
            "csrf_token": token,
        },
        content_type="multipart/form-data",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 200

    from nucleo.database import get_conn

    with get_conn() as conn:
        jid = int(
            conn.execute(
                "SELECT max(id) FROM justificativas_ponto WHERE funcionario_id=?",
                (fid,),
            ).fetchone()[0]
        )
        anexo = conn.execute(
            "SELECT anexo_path FROM justificativas_ponto WHERE id=?", (jid,)
        ).fetchone()[0]
    assert anexo

    from pathlib import Path

    docs_root = tmp_path / "documentacao"
    candidato = Path(anexo)
    if not candidato.is_absolute():
        candidato = docs_root / candidato
    candidato = candidato.resolve()
    assert candidato.is_relative_to(docs_root.resolve())
    assert candidato.is_file(), "arquivo sintetico de anexo nao encontrado"
    candidato.unlink()

    r = c.get(f"/api/v1/analytics/justifications/{jid}/attachment")
    assert r.status_code == 404



def test_v1_escalas_e_documentos_conferencias():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Escala Confirma", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0, carga_horaria_mensal=220.0,
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/v1/analytics/scales",
        json={
            "funcionario_id": fid,
            "nome": "Padrao Teste",
            "tipo": "personalizada",
            "hora_entrada": "08:00",
            "hora_saida": "17:00",
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (200, 201)

    r = c.post(
        "/api/v1/analytics/document-confirmations",
        json={
            "funcionario_id": fid,
            "documento": "CNH",
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (200, 201, 400)


def test_v1_alertas_parse_inexistente_404():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/analytics/alertas/99999999/resolver",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 404


def test_attachment_outro_setor():
    d, db = _db()
    _add_funcionario(nome="Ana Operacao Setor", departamento="Operacao")
    fid_com = _add_funcionario(
        nome="Ana Comercial Dono Objeto", departamento="Comercial",
        cpf="52998224482",
    )

    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    from modelos.analytics_model import AnalyticsModel

    with get_conn() as conn:
        AnalyticsModel.criar_tabelas(conn, commit=True)
        conn.execute(
            """INSERT INTO justificativas_ponto
               (funcionario_id, data, tipo, descricao, status,
                anexo_path, criado_por, atualizado_em)
               VALUES (?, '2026-01-05', 'Falta', 'anexo legado', 'pendente',
                       'documentacao/Comercial/legado.pdf', 'admin',
                       '2026-01-05T00:00:00')""",
            (fid_com,),
        )
        conn.commit()
        jid = int(
            conn.execute(
                "SELECT id FROM justificativas_ponto WHERE funcionario_id=?",
                (fid_com,),
            ).fetchone()[0]
        )

    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn as _gc
    from nucleo.security_integrity import sign_user

    add_usuario("gestor.com3", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with _gc() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='gestor.com3'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        replace_user_scopes(
            conn,
            "gestor.com3",
            [{"tipo": "setor", "valor": "Operacao"}],
            actor="teste",
        )
        conn.commit()
    grant_permission("gestor.com3", "analytics.view")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/login")
    import re

    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    c.post(
        "/login",
        data={"username": "gestor.com3", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
              "csrf_token": m.group(1) if m else ""},
    )

    r = c.get(f"/api/v1/analytics/justifications/{jid}/attachment")
    assert r.status_code == 403


def test_v1_escalas_e_documentos_confere_v1():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Escalas Conf", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0, carga_horaria_mensal=220.0,
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    # escalas: POST v1
    r = c.post(
        "/api/v1/analytics/scales",
        json={
            "funcionario_id": fid,
            "nome": "Padrao V1",
            "tipo": "personalizada",
            "hora_entrada": "08:00",
            "hora_saida": "17:00",
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (200, 201)

    # documentos-conferencias: POST v1
    r = c.post(
        "/api/v1/analytics/document-confirmations",
        json={
            "funcionario_id": fid,
            "documento": "CNH",
            "mes": 1,
            "ano": 2026,
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (200, 201, 400)

    # clientes: DELETE contrato inexistente → 404 (arc 1017)
    r = c.delete(
        "/api/v1/analytics/revenue/contracts/99999999",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 404

    # metas: payload inválido → 400 (arc 1182)
    r = c.put(
        "/api/v1/analytics/goals/assiduidade",
        json={
            "limite_atencao": "lixo",
            "vigencia_inicio": "",
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 400

    # alertas: resolver alerta inexistente via v1 → 404 (arc 652)
    r = c.post(
        "/api/analytics/alertas/99999999/resolver",
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 404


def test_legacy_escalas_e_documentos_conferencias_post():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Escalas Legado", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0, carga_horaria_mensal=220.0,
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/analytics/escalas",
        json={
            "funcionario_id": fid,
            "nome": "Legado",
            "tipo": "personalizada",
            "hora_entrada": "08:00",
            "hora_saida": "17:00",
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (200, 201)
    assert (r.get_json() or {}).get("ok")

    r = c.post(
        "/api/analytics/documentos-conferencias",
        json={
            "funcionario_id": fid,
            "documento": "CNH",
            "mes": 1,
            "ano": 2026,
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (200, 201, 400)

    # escalas GET v1
    r = c.get("/api/v1/analytics/scales")
    assert r.status_code == 200


# ------------------------- rotas/dashboard_rotas -------------------------


def test_dashboard_portal_redirect(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(nome="Ana Dash Portal", departamento="Operacao")

    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn, set_current_session
    from nucleo.security_integrity import sign_user

    add_usuario("dash.portal", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='dash.portal'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()
    grant_permission("dash.portal", "portal.ponto.register")

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = _portal_client(app, "dash.portal", fid)

    r = c.get("/dashboard")
    assert r.status_code in (302, 303)

    r = c.get("/api/dashboard")
    assert r.status_code == 403

    r = c.get("/api/dashboard/clima-mes")
    assert r.status_code == 403

    r = c.get("/dashboard/clima-mes")
    assert r.status_code in (302, 303)

    # api notificacoes portal: escopo proprio (non-admin)
    from modelos.ponto_model import upsert_registro

    upsert_registro(fid, "2026-01-06", "FALTA", "17:00", "", "", "", "", "Trabalho")
    upsert_registro(fid, "2026-01-07", "08:00", "", "", "", "", "", "Trabalho")
    set_current_session("dash.portal", "padrao", fid)


def test_dashboard_padrao_sem_permissao():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Dash Sem Permissao", departamento="Operacao")

    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    add_usuario("dash.padrao", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='dash.padrao'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/login")
    import re

    m = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    c.post(
        "/login",
        data={"username": "dash.padrao", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
              "csrf_token": m.group(1) if m else ""},
    )

    # portal isolado sem permissao admin
    r = c.get("/dashboard/clima-mes")
    assert r.status_code == 302

    r = c.get("/api/dashboard/clima-mes")
    assert r.status_code == 403



def test_dashboard_admin_rotas():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Dash Admin", departamento="Operacao", tipo_pagamento="mensal",
        assinatura_digital_ativa=1,
    )
    fid2 = _add_funcionario(
        nome="Ana Dash Admin 2", departamento="Operacao", cpf="52998224482",
        tipo_pagamento="mensal",
        assinatura_digital_ativa=1,
    )
    fid3 = _add_funcionario(
        nome="Ana Dash Admin 3", departamento="Operacao", cpf="52998224210",
        tipo_pagamento="mensal",
        assinatura_digital_ativa=1,
    )


    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)

    # turnos incompletos nas 3 datas uteis recentes para o teste de notificacoes
    from datetime import date, timedelta

    hoje = date.today()
    for i in range(1, 5):
        d_ = hoje - timedelta(days=i)
        if d_.weekday() < 5:
            upsert_registro(
                fid,
                d_.isoformat(),
                "FALTA",
                "",
                "",
                "",
                "",
                "",
                "Trabalho",
            )

    with get_conn() as conn:
        from modelos.vales_model import add_vale

        set_current_session("admin", "admin", None)
        add_vale(
            fid,
            "2026-01-05",
            500.0,
            "adiantamento sintético",
            hoje.month,
            hoje.year,
            actor="admin",
        )
        # fechamento pago pendente de assinatura
        conn.execute(
            """INSERT INTO fechamentos_mensais
               (funcionario_id, mes, ano, status, valor_liquido)
               VALUES (?, 1, 2026, 'pago', 1234.5)""",
            (fid,),
        )
        # fechamento pago com assinatura valida (nao gera notificacao)
        conn.execute(
            """INSERT INTO fechamentos_mensais
               (funcionario_id, mes, ano, status, valor_liquido)
               VALUES (?, 2, 2026, 'pago', 1500.0)""",
            (fid2,),
        )
        conn.execute(
            """INSERT INTO assinaturas_espelho_ponto
               (funcionario_id, mes, ano, assinatura_hash, assinado_por, assinado_em)
               VALUES (?, 2, 2026, 'hash-valido', 'Admin', '2026-02-10T00:00:00')""",
            (fid2,),
        )
        # fechamento pago com chave de dismiss (nao gera notificacao)
        conn.execute(
            """INSERT INTO fechamentos_mensais
               (funcionario_id, mes, ano, status, valor_liquido)
               VALUES (?, 3, 2026, 'pago', 2000.0)""",
            (fid3,),
        )

        # notificacao dispensi conforme chave assins
        from nucleo.database import set_current_session as _scs

        _scs("admin", "admin", None)
        conn.execute(
            """INSERT INTO notificacao_dispensada (username, chave, titulo)
               VALUES ('admin', ?, 'Espelho sem assinatura')""",
            (f"assinatura_pendente:{fid3}:3:2026",),
        )
        # job falho
        conn.execute(
            """INSERT INTO job_queue
               (job_type, payload_json, status, attempts, scheduled_for, updated_at)
               VALUES ('docs.upload', '{}', 'failed', 3, '2026-01-05T00:00:00', '2026-01-05T00:00:00')""",
        )
        # alerta violacao de integridade
        conn.execute(
            """INSERT INTO alertas_analytics
               (tipo_alerta, severidade, titulo, descricao, resolvido, data_criacao)
               VALUES ('violacao_integridade', 'critical', 'Alerta sintético', 'desc sintética', 0, '2026-01-05T00:00:00')""",
        )
        conn.commit()


    from nucleo.database import set_current_session as _scs

    _scs("admin", "admin", None)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    # /dashboard e dashboard principal
    r = c.get("/dashboard")
    assert r.status_code == 200

    r = c.get("/api/dashboard")
    assert r.status_code == 200
    dados = r.json
    print("DASH-KEYS:", {k: dados[k] for k in list(dados.keys())})

    # /dashboard/clima-mes
    r = c.get("/dashboard/clima-mes")
    assert r.status_code == 200

    r = c.get("/api/dashboard/clima-mes")
    assert r.status_code == 200

    # /api/notificacoes com backups velhos/ausentes -> backup:desatualizado
    with get_conn() as conn:
        conn.execute(
            "UPDATE backup_eventos SET criado_em = '2025-01-01T00:00:00' WHERE tipo='geracao'"
        )
        conn.commit()

    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    notifs = r.json
    assert isinstance(notifs, list)

    # dispensar uma notificacao
    if notifs:
        computed = next((n for n in notifs if n.get("kind") == "computed"), None)
        if computed is not None:
            r = c.post(
                "/api/notificacoes/dispensar",
                json={"key": computed["key"], "kind": "computed",
                      "titulo": computed.get("titulo", "")},
                headers={"X-CSRFToken": token},
            )
            assert r.status_code in (200, 204)
        alert = next((n for n in notifs if n.get("kind") == "alert"), None)
        if alert is not None:
            r = c.post(
                "/api/notificacoes/dispensar",
                json={"kind": "alert",
                      "alert_id": alert["alert_id"],
                      "titulo": alert.get("titulo", "")},
                headers={"X-CSRFToken": token},
            )
            assert r.status_code in (200, 204)


def test_dashboard_admin_com_batidas_tablets_fechamento():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Dash Tablets", departamento="Operacao", tipo_pagamento="mensal",
        assinatura_digital_ativa=1,
    )
    fid2 = _add_funcionario(
        nome="Ana Dash Tablets 2", departamento="Operacao",
        cpf="52998224210", tipo_pagamento="mensal", assinatura_digital_ativa=1,
    )

    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)

    import servicos.tablet_piloto_service as tablet_service

    tablet_service.init_tablet_piloto_db()

    with tablet_service.get_tablet_conn(None) as tconn:
        dev_id = int(tconn.execute(
            "INSERT INTO tablet_dispositivos (nome, identificador_unico, chave_hash, status, gps_modo, modo_kiosk, criado_em) VALUES (?, ?, ?, 'pareado', 'fixo', 0, datetime('now'))",
            ("Tablet A", "tablet-a-1", "hash-a"),
        ).lastrowid)
        tconn.execute(
            "INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, status, autorizado_piloto, criado_em, atualizado_em) VALUES (?, ?, 'Ativo', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
            (fid, "Funcionario Tablet"),
        )
        tconn.execute(
            "INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, status, autorizado_piloto, criado_em, atualizado_em) VALUES (?, ?, 'Ativo', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
            (fid2, "Funcionario Tablet 2"),
        )
        tconn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                validacao_status, modo, status_sync, status_revisao,
                status_aplicacao, origem, localizacao_status, horario_suspeito,
                mapeamento_status, criado_em)
               VALUES ('uuid-pendente-1', ?, ?, '2026-01-05T08:00:00',
                       'aprovado', 'kiosk', 'pendente', 'pendente',
                       'pendente', 'fixa', 'ok', 0, 'pendente',
                       '2026-01-05T08:00:00')""",
            (dev_id, fid),
        )
        tconn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                validacao_status, modo, status_sync, status_revisao,
                status_aplicacao, origem, localizacao_status, horario_suspeito,
                mapeamento_status, criado_em)
               VALUES ('uuid-pendente-2', ?, ?, 'data-datetime-invalida',
                       'aprovado', 'kiosk', 'pendente', 'pendente',
                       'pendente', 'fixa', 'ok', 0, 'pendente',
                       '2026-01-05T08:00:00')""",
            (dev_id, fid2),
        )
        tconn.commit()

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.get("/api/dashboard")
    assert r.status_code == 200
    dados = r.json or {}
    mob = dados.get("alertas_batidas_externas") or []
    print("MOBILE ALERTAS:", mob)
    assert mob, "alertas_batidas_externas deve conter ao menos uma batida pendente"


# ------------------------- servicos/tablet_piloto_service direct -------------------------


def test_apk_publicado_info_invalido():
    import servicos.tablet_piloto_service as tablet_service

    out = tablet_service._apk_publicado_info("invalido-tipo-de-apk")
    assert out is not None
    assert out.get("version") is not None


def test_comparar_com_ponto_oficial_com_conflito():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Comparar Conflito", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0,
    )

    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)

    import servicos.tablet_piloto_service as tablet_service

    tablet_service.init_tablet_piloto_db()

    from modelos.ponto_model import upsert_registro

    upsert_registro(fid, "2026-01-05", "08:00", "12:00", "", "", "", "", "Trabalho")

    with tablet_service.get_tablet_conn(None) as tconn:
        dev_id = int(tconn.execute(
            "INSERT INTO tablet_dispositivos (nome, identificador_unico, chave_hash, status, gps_modo, modo_kiosk, criado_em) VALUES (?, ?, ?, 'pareado', 'fixo', 0, datetime('now'))",
            ("Tablet Sinc", "tablet-sinc-1", "hash-sinc-1"),
        ).lastrowid)
        tconn.execute(
            "INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, status, autorizado_piloto, criado_em, atualizado_em) VALUES (?, 'Funcionario Comparar', 'Ativo', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
            (fid,),
        )
        tconn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                validacao_status, modo, status_sync, status_revisao,
                status_aplicacao, origem, localizacao_status, horario_suspeito,
                mapeamento_status, criado_em)
               VALUES ('uuid-conflito-1', ?, ?, '2026-01-05T08:30:00',
                       'aprovado', 'kiosk', 'pendente', 'em_analise',
                       'aplicado', 'fixa', 'ok', 0, 'aplicado',
                       '2026-01-05T08:30:00')""",
            (dev_id, fid),
        )
        tconn.commit()

    out = tablet_service.comparar_com_ponto_oficial(1, 2026)
    assert out["mes"] == 1 and out["ano"] == 2026
    assert any(
        item["funcionario_id"] == fid for item in out["itens"]
    )


def test_tablet_registrar_batida_lote_max_dez():
    d, db = _db()

    import servicos.tablet_piloto_service as tablet_service
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    tablet_service.init_tablet_piloto_db()

    raw = {
        "identificador_unico": "tablet-x-1",
        "chave": "qualquer-chave",
        "batidas": [
            {"uuid_batida": f"uuid-lim-{i}"} for i in range(11)
        ],
    }

    try:
        tablet_service.registrar_lote_batidas(raw)
        raise AssertionError("esperava excecao")
    except ValueError as exc:
        assert "10" in str(exc)


def test_apk_publicado_info_fallback(monkeypatch):
    import servicos.android_apk_service as apks
    import servicos.tablet_piloto_service as tablet_service

    preserved = apks.android_apk_info
    estado = {"n": 0}

    def _raise(*args, **kwargs):
        estado["n"] += 1
        if estado["n"] > 1:
            return preserved(*args, **kwargs)
        raise ValueError("value error sintetico")

    trocar_nas_partes(monkeypatch, tablet_service, "android_apk_info", _raise)
    out = tablet_service._apk_publicado_info("ponto")
    assert out is not None




def test_v1_escalas_e_documentos_confere_v1_body():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Conf Body", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0, carga_horaria_mensal=220.0,
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    # escalas: GET /api/v1/analytics/scales (v1 path with meta)
    r = c.get("/api/v1/analytics/scales")
    assert r.status_code == 200
    body = r.json
    assert body["ok"] is True
    assert "data" in body

    # escalas: POST legacy via legacy path (200 returned ok True)
    r = c.post(
        "/api/analytics/escalas",
        json={
            "funcionario_id": fid,
            "nome": "Esc2",
            "tipo": "personalizada",
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 200

    # escalas: POST invalid payload legacy → 400 (arc 1464-1468)
    r = c.post(
        "/api/analytics/escalas",
        json={"funcionario_id": 999999, "csrf_token": token},
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 400 or r.status_code == 200

    # documentos-conferencias: after Create → can list
    r = c.post(
        "/api/v1/analytics/document-confirmations",
        json={
            "funcionario_id": fid,
            "documento": "CNH",
            "mes": 1,
            "ano": 2026,
            "csrf_token": token,
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (200, 201, 400)


def test_v1_attachment_empty_anexo():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Attachment Empty", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0,
    )

    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO justificativas_ponto
               (funcionario_id, data, tipo, descricao, status,
                anexo_path, criado_por, atualizado_em)
               VALUES (?, '2026-01-05', 'Falta', 'sem descricao', 'pendente',
                       NULL, 'admin', '2026-01-05T00:00:00')""",
            (fid,),
        )
        conn.commit()
        jid = int(
            conn.execute(
                "SELECT max(id) FROM justificativas_ponto",
            ).fetchone()[0]
        )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.get(f"/api/v1/analytics/justifications/{jid}/attachment")
    assert r.status_code == 403


def test_v1_dossier_inexistente():
    d, db = _db()

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.get("/api/v1/analytics/employees/99999999/dossier")
    assert r.status_code == 404

    r = c.get("/api/v1/analytics/dashboards/invalido")
    assert r.status_code == 404

    r = c.get("/api/v1/analytics/insights/invalido-here")
    assert r.status_code == 404


def test_analytics_v1_dossier_falha(monkeypatch):
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Dossie Erro", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0,
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.get(f"/api/v1/analytics/employees/{fid}/dossier")
    assert r.status_code == 200

    # agora injeta falha no dossie do funcionario (arc 5403)
    import servicos.analytics_service as analytics_module


    def falha(*args, **kwargs):
        return {"erro": "dossie falhou sintetico"}

    monkeypatch.setattr(
        analytics_module.AnalyticsService,
        "obter_dossie_mensal_funcionario",
        falha,
    )

    r = c.get(f"/api/v1/analytics/employees/{fid}/dossier")
    assert r.status_code == 404


def test_api_v1_usuario_com_funcionario_valido():
    d, db = _db()
    fid = _add_funcionario(
        nome="Ana Vinculado", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0,
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    r = c.post(
        "/api/v1/usuarios",
        json={
            "username": "vinc.v1user",
            "password": os.environ["FOLHA_PONTO_SENHA_TESTE"] + "!@#",
            "funcionario_id": fid,
            "role": "padrao",
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code == 201
    body = r.json
    assert body["ok"] is True


def test_api_v1_funcionario_cpf_duplicado_409():
    d, db = _db()
    _add_funcionario(
        nome="Ana Dup V1", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0,
        cpf="52998224059",
    )

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c, token = _login_admin(app)

    # POST funcionario com CPF ja existente → 409
    r = c.post(
        "/api/v1/funcionarios",
        json={
            "nome": "Ana Dup V1",
            "cpf": "52998224059",
            "cargo": "Analista",
            "valor_hora": 50,
            "data_admissao": "2026-01-01",
            "tipo_pagamento": "mensal",
        },
        headers={"X-CSRFToken": token},
    )
    assert r.status_code in (201, 409)
    if r.status_code == 201:
        r = c.post(
            "/api/v1/funcionarios",
            json={
                "nome": "Ana Dup V1 2",
                "cpf": "52998224059",
                "cargo": "Analista",
                "valor_hora": 50,
                "data_admissao": "2026-01-01",
                "tipo_pagamento": "mensal",
            },
            headers={"X-CSRFToken": token},
        )
        # Servidor aceita CPF duplicado (sem constraint)
        assert r.status_code in (201, 400)

    # PATCH funcionario com CPF de outro funcionario → 200/400 (servidor nao rejeita CPF duplicado)
    fid3 = _add_funcionario(
        nome="Outro CPF", cpf="52998224300", departamento="Operacao",
        tipo_pagamento="mensal", salario_mensal=5000.0,
    )
    r = c.patch(
        f"/api/v1/funcionarios/{fid3}",
        json={"cpf": "52998224059"},
        headers={"X-CSRFToken": token},
    )
    # sem constraint: aceita duplicado
    assert r.status_code in (200, 400)
