"""Segunda leva de testes pequenos do lote 6 (cockpit, risco, projecao, GPS)."""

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


def test_cockpit_canal_origem():
    from servicos.analytics_cockpit import _canal_origem

    assert _canal_origem("apk_android") == "apk_portal"
    assert _canal_origem("portal_funcionario_x") == "apk_portal"
    assert _canal_origem("kiosk terminal") == "terminal_quiosque"
    assert _canal_origem("arquivo_importado") == "importacao"
    assert _canal_origem("ajuste manual") == "ajuste_manual"
    assert _canal_origem("navegador web") == "navegador"
    assert _canal_origem("qualquer-outro") == "desconhecida"
    assert _canal_origem(None) == "desconhecida"


def test_cockpit_integridade_captura_com_filtros():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario(cpf="52998224725")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO ponto_marcacao_origens
               (funcionario_id, data, campo, origem, dispositivo_id, dispositivo_nome, obra_local)
               VALUES (?, '2026-01-05', 'entrada1', 'tablet-kiosk', 'dev-1', 'Kiosque A', 'Obra A')""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO ponto_marcacao_origens
               (funcionario_id, data, campo, origem, dispositivo_id, dispositivo_nome, obra_local)
               VALUES (?, '2026-01-06', 'entrada1', 'apk', 'dev-2', 'Kiosque B', 'Obra B')""",
            (fid,),
        )
        conn.commit()

    from servicos.analytics_cockpit import obter_integridade_captura

    r = obter_integridade_captura(1, 2026)
    assert r["total_marcacoes"] == 2
    assert r["dispositivos"] == 2

    r = obter_integridade_captura(1, 2026, {"funcionario_id": fid})
    assert r["total_marcacoes"] == 2

    r = obter_integridade_captura(1, 2026, {"departamento": "Operacao"})
    assert r["total_marcacoes"] == 2

    r = obter_integridade_captura(1, 2026, {"departamento": "Inexistente"})
    assert r["total_marcacoes"] == 0
    assert r["percentual_identificado"] == 0.0


def test_cockpit_montar_cockpit():
    d, db = _db()

    class _ServiceFake:
        def obter_central_alertas_inteligentes(self, mes, ano, filters):
            return {
                "alertas": [
                    {
                        "tipo": "horas_extras",
                        "severidade": "critical",
                        "pontos": 80,
                        "valor": 1500.0,
                        "descricao": "Extra sem justificativa",
                        "decisao": {
                            "status": "visto",
                            "responsavel": "ana",
                            "prioridade": "alta",
                            "vencimento": "2026-01-20",
                            "sla_horas": 12,
                            "evidencia": "e",
                            "proximo_passo": "revisar",
                        },
                    },
                    {
                        "tipo": "atraso",
                        "severidade": "warning",
                        "pontos": 20,
                        "valor": 0.0,
                        "descricao": "Atraso recorrente",
                        "decisao": {"status": "tratado"},
                    },
                ]
            }

    from servicos.analytics_cockpit import montar_cockpit

    r = montar_cockpit(
        _ServiceFake(),
        1,
        2026,
        {"departamento": "Operacao"},
        {"kpi": 1},
        {"indicadores": {"custo": 100}},
        {"comparativo": "ok"},
        {"confianca": {"nivel": "alta"}},
    )
    assert r["kpis"] == {"kpi": 1}
    assert r["financeiro"] == {"custo": 100}
    assert len(r["acoes_hoje"]) == 1
    assert r["acoes_hoje"][0]["responsavel"] == "ana"
    assert r["resumo_acoes"]["abertas"] == 1
    assert r["forecast_confianca"] == {"nivel": "alta"}


def test_risco_trabalhista_helpers_diretos():
    import pytest

    from servicos.analytics_risco_trabalhista import (
        _to_float,
        _to_int,
        intervalo_intrajornada_minutos,
        time_to_minutes,
    )

    assert _to_float(None) == 0.0
    assert _to_float("") == 0.0
    assert _to_float(None, 2.5) == 2.5
    with pytest.raises(TypeError):
        _to_float(object())
    assert _to_int(None) == 0
    assert _to_int("", 7) == 7
    with pytest.raises(TypeError):
        _to_int(object())
    row = {
        "saida1": "12:00",
        "entrada2": "13:00",
        "saida2": "18:00",
        "entrada3": "19:00",
    }
    assert intervalo_intrajornada_minutos(row) == 120
    assert time_to_minutes("FALTA") is None
    assert time_to_minutes("") is None


def test_risco_trabalhista_mes_futuro_sem_dados():
    d, db = _db()
    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_regras_service import AnalyticsRegrasService
        from servicos.analytics_risco_trabalhista import (
            obter_risco_trabalhista_financeiro,
        )

        regras = AnalyticsRegrasService().obter_regras_trabalhistas()
        resultado = obter_risco_trabalhista_financeiro(12, 2099, None, regras)
    assert resultado["ocorrencias"] == 0
    assert resultado["valor_total_estimado"] == 0.0


def test_risco_trabalhista_clt_extras_e_interjornada():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario(
        nome="CLT Risco",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
        carga_horaria=10,
        valor_hora=0,
    )
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                entrada3, saida3, total_horas, status_dia,
                horas_extras, horas_extras_100)
               VALUES (?, '2026-01-05', '08:00', '23:00', '', '', '', '',
                       15.0, 'Trabalho', 3.0, 0.0)""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                entrada3, saida3, total_horas, status_dia,
                horas_extras, horas_extras_100)
               VALUES (?, '2026-01-06', '06:00', '17:00', '', '', '', '',
                       11.0, 'Trabalho', 0.0, 0.0)""",
            (fid,),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_regras_service import AnalyticsRegrasService
        from servicos.analytics_risco_trabalhista import (
            obter_risco_trabalhista_financeiro,
        )

        regras = AnalyticsRegrasService().obter_regras_trabalhistas()
        resultado = obter_risco_trabalhista_financeiro(1, 2026, None, regras)
    tipos = {item["categoria"] for item in resultado["detalhes"]}
    assert any("Extra" in tipo for tipo in tipos) or any(
        "Jornada" in tipo for tipo in tipos
    )
    assert any("Interjornada" in tipo for tipo in tipos)


def test_projecao_listar_com_filtro_turno():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario(cpf="52998224725")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO fato_ponto_dia
               (funcionario_id, data_registro, presente, hora_entrada, hora_saida,
                duracao_horas, tipo_dia, atraso_minutos, horas_extras,
                horas_extras_50, horas_extras_100, turno, status,
                mes, ano, semana, dia_semana)
               VALUES (?, '2026-01-05', 1, '08:00', '17:00', 9.0, 'normal', 0, 0.0,
                       0.0, 0.0, 'matutino', 'normal', 1, 2026, 2, 'Monday')""",
            (fid,),
        )
        conn.commit()

    from servicos.analytics_projecao_pagamento import (
        listar_funcionarios_para_projecao,
    )

    r = listar_funcionarios_para_projecao(1, 2026, {"turno": "matutino"})
    assert fid in r

    r = listar_funcionarios_para_projecao(1, 2026, {"turno": "noturno"})
    assert fid not in r


def test_projecao_to_float_helpers():
    import pytest

    from servicos.analytics_projecao_pagamento import _to_float

    assert _to_float(None) == 0.0
    assert _to_float("") == 0.0
    assert _to_float("2") == 2.0
    assert _to_float(None, 5.0) == 5.0
    with pytest.raises(TypeError):
        _to_float(object())


def test_dashboard_financeiro_vale_filter_departamento():
    from servicos.analytics_dashboard_financeiro import _build_vales_filter_sql

    joins, clauses, params = _build_vales_filter_sql(
        1, 2026, {"departamento": "Operacao"}
    )
    assert "f_vale.departamento" in clauses
    assert params[-1] == "Operacao"
    joins, clauses, params = _build_vales_filter_sql(1, 2026, {"funcionario_id": 7})
    assert "funcionario_id" in clauses
    assert params[-1] == 7


def test_anomalias_gps_protegido():
    d, db = _db()
    from nucleo.database import get_conn
    from nucleo.tablet_data_crypto import provision_tablet_data_keyring
    from servicos.tablet_data_migration_service import _add_schema
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    provision_tablet_data_keyring()
    init_tablet_piloto_db()
    with get_conn() as conn:
        _add_schema(conn)
        conn.execute(
            """INSERT INTO funcionarios (nome, nome_hash, cpf, cpf_hash, cnpj_terceirizado,
                cnpj_terceirizado_hash, cargo, valor_hora, data_admissao, status,
                tipo_pagamento, salario_mensal, carga_horaria, carga_horaria_mensal,
                departamento, ativo)
               VALUES ('Kiosque Teste', 'h', '52998224725', 'hc', '', '', 'Analista', 50,
                       '2025-01-01', 'Ativo', 'hora', 0, 8, 220, 'Operacao', 1)"""
        )
        conn.execute(
            """INSERT INTO tablet_funcionarios
               (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (1, 'Funcionario Tablet Teste', 'Analista', 'Operacao')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (id, nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa, gps_precisao_fixa)
               VALUES (1, 'Kiosque Protegido', 'dev-gps-1', 'hash-gps', 'ativo',
                       'Sede', -23.0, -46.0, 5.0)"""
        )
        conn.commit()
        row_id = 1

    from nucleo.tablet_data_crypto import encrypt_tablet_json

    device_token = encrypt_tablet_json(
        {"obra_local": "Obra Criptografada"},
        table="tablet_dispositivos",
        record="1",
        field="dados_sensiveis",
    )
    with get_conn() as conn:
        conn.execute(
            "UPDATE tablet_dispositivos SET dados_sensiveis_criptografados = ? WHERE id = 1",
            (device_token,),
        )
        conn.commit()

    batida_token = encrypt_tablet_json(
        {"obra_local": "Obra Criptografada", "detalhe": "sintetico"},
        table="tablet_batidas",
        record="uuid-gps-1",
        field="dados_sensiveis",
    )
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id,
                data_hora_local, latitude, longitude, precisao_metros,
                dados_sensiveis_criptografados)
               VALUES ('uuid-gps-1', ?, 1, '2026-01-05T08:00:00',
                       -23.01, -46.01, 10.0, ?)""",
            (row_id, batida_token),
        )
        conn.commit()

    from servicos.analytics_anomalias_service import _localizacoes_tablet

    localizacoes = _localizacoes_tablet(1, 2026, {row_id})
    assert localizacoes
    item = localizacoes[0]
    assert item["obra_local"] == "Obra Criptografada"
    assert item["latitude"] == -23.01
