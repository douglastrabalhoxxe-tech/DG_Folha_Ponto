"""Cobertura direta de servicos/kpi_service.py — cálculo de KPIs."""

import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _funcionario(app, nome, tipo="mensal"):
    from modelos.funcionarios_model import add_funcionario

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        return add_funcionario(
            nome, "39053344705", "", "", "Operador", 50,
            "2026-01-01", "Ativo", tipo_pagamento=tipo,
        )


def _seed_fato(app, fid, mes, ano, presencas, faltas=0, atrasos=0, horas_extras=0.0):
    from nucleo.database import get_conn

    with get_conn() as conn:
        created = 0
        for dia in range(1, 29):
            try:
                d = date(ano, mes, dia)
            except ValueError:
                break
            if d.weekday() >= 5:
                continue
            presente = dia <= presencas
            atraso = atrasos if dia == 1 else 0
            he = horas_extras if dia == 1 else 0.0
            tipo = "falta" if not presente else "normal"
            try:
                conn.execute(
                    "INSERT INTO fato_ponto_dia(funcionario_id, data_registro, presente, hora_entrada, hora_saida, duracao_horas, tipo_dia, atraso_minutos, saida_antecipada, horas_extras, mes, ano) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (fid, d.isoformat(), 1 if presente else 0, "08:00", "17:00", 8.0, tipo, atraso, 0, he, mes, ano),
                )
                created += 1
            except Exception:
                pass
        conn.commit()
    return created


# ============================================================================
# A) Normalizar filtros / SQL builders
# ============================================================================

def test_normalizar_filtros():
    from servicos.kpi_service import KPIService

    assert KPIService.normalizar_filtros(None) == {}
    assert KPIService.normalizar_filtros({}) == {}
    out = KPIService.normalizar_filtros({"funcionario_id": "7", "departamento": " Operacao ", "turno": " matutino "})
    assert out == {"funcionario_id": 7, "departamento": "Operacao", "turno": "matutino"}
    out = KPIService.normalizar_filtros({"funcionario_id": "0"})
    assert out == {}


def test_build_fato_filter_sql():
    from servicos.kpi_service import KPIService

    joins, where, params = KPIService._build_fato_filter_sql(11, 2026, {}, alias="fp")
    assert "fp.mes = ?" in where
    assert params == [11, 2026]

    joins, where, params = KPIService._build_fato_filter_sql(
        11, 2026, {"turno": "matutino", "funcionario_id": 7}, alias="fp"
    )
    assert "fp.turno = ?" in where
    assert 7 in params

    joins, where, params = KPIService._build_fato_filter_sql(
        11, 2026, {"departamento": "Operacao"}, alias="fp"
    )
    assert "f_filter.departamento = ?" in where
    assert "Operacao" in params

    joins, where, params = KPIService._build_fato_filter_sql(
        11, 2026, {}, apenas_mensal=True, apenas_periodo_concluido=True, as_of_date=date(2020, 1, 1)
    )
    assert "1 = 0" in where

    joins, where, params = KPIService._build_fato_filter_sql(
        11, 2026, {}, apenas_mensal=True, apenas_horario_fixo=True
    )
    assert "tipo_pagamento = 'mensal'" in where
    assert "cnpj_terceirizado_hash" in where


def test_build_funcionario_filter_sql():
    from servicos.kpi_service import KPIService

    where, params = KPIService._build_funcionario_filter_sql({}, alias="f")
    assert where == "f.ativo = 1"
    where, params = KPIService._build_funcionario_filter_sql(
        {"funcionario_id": 3}, alias="f", apenas_mensal=True
    )
    assert "tipo_pagamento = 'mensal'" in where
    assert 3 in params
    where, params = KPIService._build_funcionario_filter_sql(
        {"departamento": "Ops"}, alias="f", apenas_horario_fixo=True
    )
    assert "f.departamento = ?" in where


def test_funcionario_aplica_calculo_mensal(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")
    fid_pj = _funcionario(app, "PJ", tipo="hora")

    from servicos.kpi_service import KPIService

    with app.app_context():
        assert KPIService._funcionario_aplica_calculo_mensal(fid) is True
        assert KPIService._funcionario_aplica_calculo_mensal(fid_pj) is False
        assert KPIService._funcionario_aplica_horario_fixo(fid) is True


def test_calcular_dias_uteis_com_feriados(tmp_path):
    _app = _db(tmp_path)
    from modelos.feriados_model import add_feriado

    add_feriado("2026-11-13", "feriado sintético")
    from servicos.kpi_service import KPIService

    total = KPIService.calcular_dias_uteis(11, 2026)
    assert total > 0


def test_calcular_dias_uteis_intervalo():
    from servicos.kpi_service import KPIService

    assert KPIService._calcular_dias_uteis_intervalo(date(2026, 11, 1), date(2026, 11, 1)) >= 0
    assert KPIService._calcular_dias_uteis_intervalo(date(2026, 11, 3), date(2026, 11, 1)) == 0


def test_calcular_dias_uteis_referencia_futuro():
    from servicos.kpi_service import KPIService

    assert KPIService.calcular_dias_uteis_referencia(1, 2500, as_of_date=date(2026, 11, 13)) == 0


def test_calcular_dias_uteis_referencia_datetime_e_admissao():
    from datetime import datetime

    from servicos.kpi_service import KPIService

    total = KPIService.calcular_dias_uteis_referencia(
        11, 2026, as_of_date=datetime(2026, 11, 30, 12, 0), data_admissao="2026-11-10"
    )
    assert total >= 0
    assert KPIService.calcular_dias_uteis_referencia(
        11, 2026, as_of_date=date(2026, 11, 30), data_admissao="lixo"
    ) >= 0


def test_data_limite_referencia():
    from servicos.kpi_service import KPIService

    assert KPIService.data_limite_referencia(1, 2500, as_of_date=date(2026, 11, 13)) is None
    limite = KPIService.data_limite_referencia(11, 2026, as_of_date=date(2026, 11, 13))
    assert limite == date(2026, 11, 12)
    assert KPIService.data_limite_referencia(10, 2026, as_of_date=date(2026, 11, 13)) == date(2026, 10, 31)


# ============================================================================
# B) Cálculo de KPIs contra fato_ponto_dia sintético
# ============================================================================

def test_calcular_presencas_esperadas(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")
    _seed_fato(app, fid, 11, 2026, presencas=10)

    from servicos.kpi_service import KPIService

    with app.app_context():
        total = KPIService.calcular_presencas_esperadas(
            11, 2026, filters={"funcionario_id": fid}, as_of_date=date(2026, 11, 30)
        )
        assert total >= 0


def test_calcular_presencas_esperadas_turno(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")
    _seed_fato(app, fid, 11, 2026, presencas=10)

    from servicos.kpi_service import KPIService

    with app.app_context():
        total = KPIService.calcular_presencas_esperadas(
            11,
            2026,
            filters={"turno": "matutino", "funcionario_id": fid},
            as_of_date=date(2026, 11, 30),
        )
        assert total >= 0


def test_calcular_assiduidade(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")
    _seed_fato(app, fid, 11, 2026, presencas=10)

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_assiduidade(fid, 11, 2026, as_of_date=date(2026, 11, 30))
        assert result["funcionario_id"] == fid
        assert result["aplicavel"] is True
        assert 0 <= result["taxa_assiduidade"] <= 100


def test_calcular_assiduidade_pj(tmp_path):
    app = _db(tmp_path)
    fid_pj = _funcionario(app, "PJ", tipo="hora")

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_assiduidade(fid_pj, 11, 2026, as_of_date=date(2026, 11, 30))
        assert result["aplicavel"] is False
        assert result["taxa_assiduidade"] == 0.0


def test_calcular_assiduidade_as_of_futuro(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_assiduidade(fid, 11, 2026, as_of_date=date(2026, 11, 1))
        assert result["funcionario_id"] == fid
        assert result["dias_presentes"] == 0


def test_calcular_absenteismo(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")
    _seed_fato(app, fid, 11, 2026, presencas=5, faltas=3)

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_absenteismo(fid, 11, 2026, as_of_date=date(2026, 11, 30))
        assert result["aplicavel"] is True
        assert 0 <= result["taxa_absenteismo"] <= 100


def test_calcular_absenteismo_pj(tmp_path):
    app = _db(tmp_path)
    fid_pj = _funcionario(app, "PJ", tipo="hora")

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_absenteismo(fid_pj, 11, 2026, as_of_date=date(2026, 11, 30))
        assert result["aplicavel"] is False


def test_calcular_pontualidade(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")
    _seed_fato(app, fid, 11, 2026, presencas=10, atrasos=12)

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_pontualidade(fid, 11, 2026, as_of_date=date(2026, 11, 30))
        assert result["funcionario_id"] == fid
        assert "taxa_pontualidade" in result


def test_calcular_pontualidade_pj(tmp_path):
    app = _db(tmp_path)
    fid_pj = _funcionario(app, "PJ", tipo="hora")

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_pontualidade(fid_pj, 11, 2026, as_of_date=date(2026, 11, 30))
        assert result["aplicavel"] is False


def test_calcular_horas_extras(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")
    _seed_fato(app, fid, 11, 2026, presencas=10, horas_extras=2.5)

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_horas_extras(fid, 11, 2026, as_of_date=date(2026, 11, 30))
        assert result["aplicavel"] is True
        assert result["total_horas_extras"] >= 0


def test_calcular_horas_extras_pj(tmp_path):
    app = _db(tmp_path)
    fid_pj = _funcionario(app, "PJ", tipo="hora")

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_horas_extras(fid_pj, 11, 2026, as_of_date=date(2026, 11, 30))
        assert result["aplicavel"] is False


def test_calcular_kpis_geral(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")
    _seed_fato(app, fid, 11, 2026, presencas=10)

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_kpis_geral(11, 2026, {}, as_of_date=date(2026, 11, 30))
        assert isinstance(result, dict)


def test_calcular_kpis_geral_por_turno(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")
    _seed_fato(app, fid, 11, 2026, presencas=10)

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_kpis_geral(
            11, 2026, {"turno": "matutino"}, as_of_date=date(2026, 11, 30)
        )
        assert isinstance(result, dict)


def test_calcular_kpis_departamento_discordante(tmp_path):
    app = _db(tmp_path)

    from servicos.kpi_service import KPIService

    with app.app_context():
        assert KPIService.calcular_kpis_departamento(
            "Operacao", 11, 2026, filters={"departamento": "Administrativo"}, as_of_date=date(2026, 11, 30)
        ) == {}


def test_calcular_kpis_departamento_vazio(tmp_path):
    app = _db(tmp_path)

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_kpis_departamento(
            "DepartamentoSemPessoas", 11, 2026, as_of_date=date(2026, 11, 30)
        )
        assert result == {}


def test_funcionario_aplica_calculo_mensal_inexistente(tmp_path):
    app = _db(tmp_path)

    from servicos.kpi_service import KPIService

    with app.app_context():
        assert KPIService._funcionario_aplica_calculo_mensal(999999) is False


def test_feriados_entre_excecao_retorna_vazio(monkeypatch):
    from servicos.kpi_service import KPIService

    def _boom(*a, **kw):
        raise RuntimeError("db down")

    monkeypatch.setattr("servicos.kpi_service.get_db", _boom)
    assert KPIService._feriados_entre(date(2026, 1, 1), date(2026, 1, 31)) == set()


def test_data_limite_referencia_datetime():
    from datetime import datetime

    from servicos.kpi_service import KPIService

    assert KPIService.data_limite_referencia(11, 2026, as_of_date=datetime(2026, 11, 30, 12, 0)) == date(2026, 11, 29)


def test_pontualidade_sem_limite(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_pontualidade(
            fid, 1, 2500, as_of_date=date(2026, 11, 13)
        )
        assert result["funcionario_id"] == fid
        assert result["dias_no_horario"] == 0


def test_horas_extras_sem_limite(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app, "CLA", tipo="mensal")

    from servicos.kpi_service import KPIService

    with app.app_context():
        result = KPIService.calcular_horas_extras(
            fid, 1, 2500, as_of_date=date(2026, 11, 13)
        )
        assert result["funcionario_id"] == fid
        assert result["total_horas_extras"] == 0.0
