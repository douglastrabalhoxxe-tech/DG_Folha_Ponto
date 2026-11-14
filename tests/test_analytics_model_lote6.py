"""Cobertura das lacunas do lote 6 no AnalyticsModel e peças pendentes."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return d, db


def _add_funcionario(**kwargs):
    from modelos.funcionarios_model import add_funcionario

    base = dict(
        nome="Analytics Teste",
        cpf="39053344705",
        cnpj_terc="",
        pix="",
        cargo="Operador",
        valor_hora=50,
        data_admissao="2025-01-01",
        status="Ativo",
        tipo_pagamento="hora",
        departamento="Operacao",
        carga_horaria=8,
    )
    base.update(kwargs)
    return add_funcionario(**base)


def test_ensure_column_nova_e_existente():
    d, db = _db()
    from modelos.analytics_model import AnalyticsModel
    from nucleo.database import get_conn

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS teste_ensure_column (id INTEGER PRIMARY KEY)")
    AnalyticsModel._ensure_column(cur, "teste_ensure_column", "coluna_nova", "TEXT DEFAULT ''")
    AnalyticsModel._ensure_column(cur, "teste_ensure_column", "coluna_nova", "TEXT DEFAULT ''")
    cols = [row[1] for row in cur.execute("PRAGMA table_info(teste_ensure_column)")]
    assert "coluna_nova" in cols
    conn.commit()
    conn.close()


def test_status_to_ativo_ramos():
    from modelos.analytics_model import AnalyticsModel

    assert AnalyticsModel._status_to_ativo("Desligado") == 0
    assert AnalyticsModel._status_to_ativo("inativo") == 0
    assert AnalyticsModel._status_to_ativo("Inactive") == 0
    assert AnalyticsModel._status_to_ativo("Ativo") == 1
    assert AnalyticsModel._status_to_ativo(None) == 1


def test_infer_turno_e_tipo_dia():
    from modelos.analytics_model import AnalyticsModel

    assert AnalyticsModel._infer_turno(None) == "nao_informado"
    assert AnalyticsModel._infer_turno("07:30") == "matutino"
    assert AnalyticsModel._infer_turno("14:00") == "vespertino"
    assert AnalyticsModel._infer_turno("20:00") == "noturno"
    assert AnalyticsModel._infer_tipo_dia("folga", "2026-01-05", set()) == "folga"
    assert AnalyticsModel._infer_tipo_dia("atestado", "2026-01-05", set()) == "abono"
    assert AnalyticsModel._infer_tipo_dia("licença", "2026-01-05", set()) == "abono"
    assert AnalyticsModel._infer_tipo_dia("abono", "2026-01-05", set()) == "abono"
    assert AnalyticsModel._infer_tipo_dia("ferias", "2026-01-05", set()) == "folga"
    assert AnalyticsModel._infer_tipo_dia("férias", "2026-01-05", set()) == "folga"
    assert AnalyticsModel._infer_tipo_dia("normal", "2026-01-05", {"2026-01-05"}) == "feriado"
    assert AnalyticsModel._infer_tipo_dia("normal", "2026-01-05", set()) == "normal"


def test_infer_presence_e_atraso():
    from modelos.analytics_model import AnalyticsModel

    row = {"status_dia": "", "total_horas": 0}
    assert AnalyticsModel._infer_presence(row, None, None) == 0
    row = {"status_dia": "Trabalho", "total_horas": 8}
    assert AnalyticsModel._infer_presence(row, None, None) == 1
    assert AnalyticsModel._infer_atraso_minutos(None) == 0
    assert AnalyticsModel._infer_atraso_minutos("09:30", "lixo", 0) == 90


def test_period_bounds_invalido():
    import pytest

    from modelos.analytics_model import AnalyticsModel

    with pytest.raises(ValueError):
        AnalyticsModel._period_bounds(13, 2026)
    assert AnalyticsModel._period_bounds(1, 2026) == (1, 2026, "2026-01-01", "2026-02-01")
    assert AnalyticsModel._period_bounds(12, 2026) == (12, 2026, "2026-12-01", "2027-01-01")


def test_criar_tabelas_commit_padrao():
    d, db = _db()
    from modelos.analytics_model import AnalyticsModel

    AnalyticsModel.criar_tabelas()


def test_insert_fato_ponto_rows_vazio():
    d, db = _db()
    from modelos.analytics_model import AnalyticsModel
    from nucleo.database import get_db

    cur = get_db().cursor()
    assert AnalyticsModel._insert_fato_ponto_rows(cur, []) is None
    assert AnalyticsModel._insert_fato_vale_rows(cur, []) is None


def test_sincronizar_funcionario_periodo_rollback_valido():
    d, db = _db()
    import pytest

    from modelos.analytics_model import AnalyticsModel

    class _FakeCursor:
        def execute(self, *args, **kwargs):
            class _Result:
                def fetchall(self):
                    return []

            return _Result()

    # sincronização de período válido funciona normalmente (sem rollback)
    fid = _add_funcionario()
    resultado = AnalyticsModel.sincronizar_funcionario_periodo(fid, 1, 2026)
    assert resultado["modo"] == "incremental"

    # falha dentro da transação → rollback → exceção propagada
    original = AnalyticsModel._insert_fato_ponto_rows

    def _boom(*args, **kwargs):
        raise RuntimeError("falha simulada")

    AnalyticsModel._insert_fato_ponto_rows = staticmethod(_boom)
    try:
        with pytest.raises(RuntimeError, match="falha simulada"):
            AnalyticsModel.sincronizar_funcionario_periodo(fid, 2, 2026)
    finally:
        AnalyticsModel._insert_fato_ponto_rows = original


def test_registrar_ponto_fato_mensalista_cltl():
    d, db = _db()
    from modelos.analytics_model import AnalyticsModel
    from nucleo.database import get_db

    fid = _add_funcionario(
        nome="Mensalista Sintetico",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
        carga_horaria=8,
    )
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO escalas_funcionarios
               (funcionario_id, nome, hora_entrada, hora_saida, intervalo_min,
                carga_diaria_horas, dias_semana, ativo, atualizado_em)
               VALUES (?, 'Padrao', '08:00', '18:00', 60, 8, '0,1,2,3,4,5,6', 1, '2026-01-01T00:00:00')""",
            (fid,),
        )
        conn.commit()
    AnalyticsModel.registrar_ponto_fato(fid, "2026-01-05", "08:30", "18:00", turno="matutino")
    row = get_db().execute(
        "SELECT atraso_minutos, horas_extras_50, tipo_dia, status FROM fato_ponto_dia WHERE funcionario_id=?",
        (fid,),
    ).fetchone()
    assert row["atraso_minutos"] > 0
    assert row["tipo_dia"] == "normal"


def test_registrar_ponto_fato_horista_sem_escala():
    d, db = _db()
    from modelos.analytics_model import AnalyticsModel
    from nucleo.database import get_db

    fid = _add_funcionario(tipo_pagamento="hora")
    AnalyticsModel.registrar_ponto_fato(fid, "2026-01-05", "08:00", "17:00", turno="matutino")
    row = get_db().execute(
        "SELECT tipo_dia, status FROM fato_ponto_dia WHERE funcionario_id=?", (fid,)
    ).fetchone()
    assert row["tipo_dia"] == "sem_escala"
    assert row["status"] == "registrado"


def test_registrar_falta_mensalista_e_horista():
    d, db = _db()
    from modelos.analytics_model import AnalyticsModel
    from nucleo.database import get_db

    fid_mensal = _add_funcionario(
        nome="Mensalista Falta", tipo_pagamento="mensal", salario_mensal=4000.0,
        cpf="52998224725",
    )
    fid_hora = _add_funcionario(nome="Horista Falta", tipo_pagamento="hora", cpf="11144477735")
    AnalyticsModel.registrar_falta(fid_mensal, "2026-01-05")
    AnalyticsModel.registrar_falta(fid_hora, "2026-01-05")
    mensal = get_db().execute(
        "SELECT tipo_dia, status FROM fato_ponto_dia WHERE funcionario_id=?", (fid_mensal,)
    ).fetchone()
    hora = get_db().execute(
        "SELECT tipo_dia, status FROM fato_ponto_dia WHERE funcionario_id=?", (fid_hora,)
    ).fetchone()
    assert (mensal["tipo_dia"], mensal["status"]) == ("normal", "falta")
    assert (hora["tipo_dia"], hora["status"]) == ("sem_escala", "sem_registro")


def test_obter_sumarios_e_pontos():
    d, db = _db()
    from modelos.analytics_model import AnalyticsModel

    assert AnalyticsModel.obter_resumo_funcionario(999999, 1, 2026) is None
    assert AnalyticsModel.obter_resumo_departamento("NADA", 1, 2026) is None
    assert AnalyticsModel.obter_pontos_mes(999999, 1, 2026) == []


def test_marcar_alerta_resolvido():
    d, db = _db()
    from modelos.analytics_model import AnalyticsModel
    from nucleo.database import get_conn

    fid = _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO alertas_analytics (tipo_alerta, funcionario_id, severidade, titulo, mes, ano, resolvido, chave_alerta) VALUES ('teste', ?, 'warning', 'titulo sintetico', 1, 2026, 0, 'chave-teste-1')",
            (fid,),
        )
        alerta_id = conn.execute(
            "SELECT id FROM alertas_analytics WHERE chave_alerta='chave-teste-1'"
        ).fetchone()[0]
        conn.commit()
    AnalyticsModel.marcar_alerta_resolvido(alerta_id)
    with get_conn() as conn:
        resolvido = conn.execute(
            "SELECT resolvido FROM alertas_analytics WHERE id=?", (alerta_id,)
        ).fetchone()[0]
    assert resolvido == 1


def test_reconciliar_alertas_automaticos():
    d, db = _db()
    from modelos.analytics_model import AnalyticsModel

    assert AnalyticsModel.reconciliar_alertas_automaticos(1, 2026, [], []) == 0
    from nucleo.database import get_conn

    fid = _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO alertas_analytics (tipo_alerta, funcionario_id, severidade, titulo, resolvido, chave_alerta) VALUES ('tipo-auto', ?, 'warning', 'titulo sintetico', 0, NULL)",
            (fid,),
        )
        conn.commit()
    alterados = AnalyticsModel.reconciliar_alertas_automaticos(1, 2026, ["tipo-auto"], ["k1"])
    assert alterados >= 1
