"""Lote 13 pós-v21 — cauda residual.

Módulos: clima_mes_service, system_events_service, suporte_service,
telemetry_service, analytics_projecao_pagamento, analytics_regras_service,
analytics_anomalias_service (cobertura via test_compatibilidade),
api_v1_ui_rotas, api_response, api_contract, openapi_inventory,
openapi_schemas, application_handlers, time_utils, path_utils,
domain_outbox.

Nenhuma regra de negócio alterada, nenhum arquivo de aplicação editado.
"""

import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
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
        nome="Ana Lote13",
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


# ------------------------- clima_mes_service -------------------------


def test_clima_mes_todos_caminhos():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Clima", banco_horas_ativo=1)
    # crédito prestes a vencer: INSERT direto na última semana do mês
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO ajustes_financeiros
               (funcionario_id, mes, ano, tipo, valor, descricao, criado_por, criado_em)
               VALUES (?, 1, 2026, 'credito', 60.0, 'ajuste', 'teste', '2026-01-05T00:00:00')""",
            (fid,),
        )
        conn.commit()

    from servicos.banco_horas_service import add_ajuste

    add_ajuste(fid, mes=1, ano=2026, minutos=60, criado_por="teste", descricao="ajuste")

    from servicos.clima_mes_service import obter_clima_mes

    r = obter_clima_mes(1, 2026)
    assert r["ok"] is True
    assert r["funcionarios_ativos"] >= 1


def test_clima_mes_build_ponto_days_exception(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    _add_funcionario(nome="Ana Dias Erro")

    from servicos import ponto_service as ps

    def _boom(*a, **kwargs):
        raise RuntimeError("dias indisponiveis")

    monkeypatch.setattr(ps, "build_ponto_days", _boom)

    from servicos.clima_mes_service import obter_clima_mes

    r = obter_clima_mes(1, 2026)
    assert r["ok"] is True
    assert r["ponto"]["extras_50_min"] == 0


def test_clima_mes_calcular_bh_exception(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    _add_funcionario(nome="Ana BH Erro", banco_horas_ativo=1)

    def _boom(*a, **kwargs):
        raise RuntimeError("bh indisponivel")

    monkeypatch.setattr("servicos.clima_mes_service.calcular_banco_horas", _boom)

    from servicos.clima_mes_service import obter_clima_mes

    r = obter_clima_mes(1, 2026)
    assert r["ok"] is True


def test_clima_mes_bh_com_credito():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana BH Credito", banco_horas_ativo=1)
    from modelos.ponto_model import upsert_registro

    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    from servicos.banco_horas_service import add_ajuste

    add_ajuste(fid, mes=1, ano=2026, minutos=120, criado_por="teste", descricao="ajuste")

    from servicos.clima_mes_service import obter_clima_mes

    r = obter_clima_mes(1, 2026)
    assert r["ok"] is True
    assert "banco_horas" in r
    assert "a_vencer_30d_fmt" in r["banco_horas"]


# ------------------------- system_events_service -------------------------


def test_system_events_payload_circular():
    d, db = _db()
    payload: dict = {}
    payload["self"] = payload

    from servicos.system_events_service import emit_event, listar_eventos

    rid = emit_event("test", titulo="Teste", payload=payload)
    assert rid > 0

    events = listar_eventos(limit=10)
    assert any(e["id"] == rid for e in events)


def test_system_events_registrar_falha_retorna_zero(monkeypatch):
    d, db = _db()

    monkeypatch.setattr(
        "servicos.system_events_service.get_conn",
        lambda: (_ for _ in ()).throw(RuntimeError("falha sintetica")),
    )

    from servicos.system_events_service import emit_event

    rid = emit_event("test", titulo="Teste")
    assert rid == 0


def test_listar_eventos_json_quebrado():
    d, db = _db()
    from nucleo.database import get_conn
    from servicos.system_events_service import emit_event, listar_eventos

    rid = emit_event("test", titulo="Teste", payload={"a": "b"})
    with get_conn() as conn:
        conn.execute(
            "UPDATE system_events SET payload_json='lixo{' WHERE id=?",
            (rid,),
        )
        conn.commit()

    events = listar_eventos(limit=10)
    ev = next(e for e in events if e["id"] == rid)
    assert ev["payload"] == {}


# ------------------------- suporte_service -------------------------


def test_suporte_check_by_id_e_component():
    from servicos.suporte_service import _check_by_id, _component_from_check, _job_errors

    operations = {"checks": [{"id": "database", "title": "DB", "status": "ok"}]}
    c = _check_by_id(operations, "nao-existe")
    assert c["status"] == "warning"

    comp = _component_from_check(operations, "database", "DB title")
    assert comp["status"] == "ok"

    errs = _job_errors([{"job_type": "x", "last_error": "erro fatal"}])
    assert errs and errs[0]["detalhe"] == "erro fatal"


def test_suporte_structured_errors_com_falha():
    d, db = _db()
    import servicos.suporte_service as ss
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO logs_auditoria
               (username, event_type, resource, action, details, status, error, timestamp)
               VALUES ('admin', 'ERROR', 'r', 'a', '{}', 'failure', 'erro afinado', '2026-01-05T00:00:00')"""
        )
        conn.commit()

    errs = ss._structured_errors()
    assert errs
    assert errs[0]["origem"] == "logs_auditoria"


# ------------------------- analytics_projecao_pagamento -------------------------


def test_to_float():
    import pytest

    from servicos.analytics_projecao_pagamento import _to_float

    assert _to_float("") == 0.0
    assert _to_float(None) == 0.0
    assert _to_float("2.5") == 2.5

    with pytest.raises(TypeError):
        _to_float(object())


def test_montar_projecao_as_of_passado():
    from servicos.analytics_projecao_pagamento import montar_projecao_funcionario

    func = {"tipo_pagamento": "hora", "valor_hora": "50", "id": 1, "nome": "Ana", "departamento": "Ops", "cargo": "Analista"}
    historico = [
        {"mes": 1, "ano": 2025, "horas": 100.0, "extras_50": 20.0, "extras_100": 5.0, "faltas": 0.0, "vales": 100.0},
        {"mes": 2, "ano": 2026, "horas": 90.0, "extras_50": 10.0, "extras_100": 0.0, "faltas": 2.0, "vales": 150.0},
    ]
    r = montar_projecao_funcionario(
        func,
        historico,
        alvo_mes=3,
        alvo_ano=2026,
        meses_historico=2,
        as_of_date=date(2025, 2, 1),
    )
    assert isinstance(r, dict) or hasattr(r, "tipo_pagamento")


def test_lista_funcionarios_com_turno():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Proj Stat")

    from modelos.analytics_model import AnalyticsModel

    with get_conn() as conn:
        AnalyticsModel.criar_tabelas(conn, commit=True)
        conn.execute(
            """INSERT INTO fato_ponto_dia
               (funcionario_id, data_registro, mes, ano, turno, status, presente)
               VALUES (?, '2026-03-06', 3, 2026, 'noturno', 'normal', 1)""",
            (fid,),
        )
        conn.commit()

    from servicos.analytics_projecao_pagamento import listar_funcionarios_para_projecao

    resultado = listar_funcionarios_para_projecao(3, 2026, {"turno": "noturno"})
    assert isinstance(resultado, dict)
    assert fid in resultado

    resultado_empty = listar_funcionarios_para_projecao(3, 2026, {"turno": "matutino"})
    assert fid not in resultado_empty


def test_listar_funcionarios_decrypt_none(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    _add_funcionario(nome="Ana Proj None")

    from servicos import analytics_projecao_pagamento as app

    monkeypatch.setattr(app, "_DECRYPT_FUNCIONARIO", lambda row: None)

    resultado = app.listar_funcionarios_para_projecao(3, 2026, {})
    assert resultado == {}


# ------------------------- api_v1_ui_rotas -------------------------


def test_contingencias_rotas():
    d, db = _db()
    _add_funcionario(nome="Ana Conting")

    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import grant_permission
    from nucleo.database import get_conn

    grant_permission("admin", "contingencia.manage")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        security_integrity.sign_user(conn, uid)
        conn.commit()

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()

    import re

    body = c.get("/login").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', body).group(1)
    c.post("/login", data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": token})
    body = c.get("/configuracoes").get_data(as_text=True)
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', body).group(1)
    h = {"X-CSRFToken": csrf}

    # GET com status inválido → 400
    r = c.get("/api/v1/system/contingencies?status=lixo", headers=h)
    assert r.status_code == 400
    assert "filtro_invalido" in r.get_data(as_text=True)

    # POST com JSON não-objeto → contingencia_invalida
    r2 = c.post(
        "/api/v1/system/contingencies",
        json=[1, 2],
        headers=h,
    )
    assert r2.status_code == 400

    # POST feliz → 201
    payload = {
        "cenario": "internet_indisponivel",
        "severidade": "media",
        "direcao": "nao_aplicavel",
        "descricao": "contingencia de teste sintetica para cobertura",
        "funcionario_id": None,
        "data_ocorrencia": "",
        "hora_ocorrencia": "",
        "acao_tomada": "verificar",
        "responsavel": "suporte",
    }
    r3 = c.post("/api/v1/system/contingencies", json=payload, headers=h)
    assert r3.status_code == 201, r3.get_data(as_text=True)

    # PATCH item inexistente → 400 contingencia_invalida
    r4 = c.patch(
        "/api/v1/system/contingencies/999999",
        json={"status": "aberta"},
        headers=h,
    )
    assert r4.status_code == 400

    # PATCH com id existente → 200
    with get_conn() as conn:
        rid = conn.execute(
            "SELECT id FROM contingencia_operacional ORDER BY id DESC LIMIT 1"
        ).fetchone()[0]
    r5 = c.patch(
        f"/api/v1/system/contingencies/{rid}",
        json={"status": "resolvida"},
        headers=h,
    )
    assert r5.status_code == 200


# ------------------------- api_response -------------------------


def test_api_error_com_extra_nao_v1():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True})
    with app.test_request_context("/health"):
        from nucleo.api_response import api_error, api_ok

        r1 = api_error("codigos", "mensagem", status=418, foo="bar")
        json_body = r1[0].get_json() if isinstance(r1, tuple) else r1.get_json()
        assert json_body["foo"] == "bar"

        r2 = api_ok(payload={"a": "1"}, x="y")
        assert r2.get_json()["a"] == "1"
        assert r2.get_json()["x"] == "y"


def test_api_ok_caminho_v1():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True})

    with app.test_request_context("/api/v1/health"):
        from nucleo.api_response import api_ok

        r = api_ok(payload={"a": "v1"}, b="e")
        data = r.get_json()
        assert data["ok"] is True
        assert isinstance(data.get("data"), dict)
        assert data["data"]["b"] == "e"


# ------------------------- openapi_inventory + openapi_schemas -------------------------


def test_path_parameters_uuid_e_int():
    from werkzeug.routing import Map, Rule

    from nucleo.openapi_inventory import _path_parameters

    m = Map()
    m.add(Rule("/x/<uuid:uid>"))
    m.add(Rule("/y/<int:x>"))
    params_uuid = None
    params_int = None
    for rule in m.iter_rules():
        p = _path_parameters(rule)
        if "uuid" in rule.rule:
            params_uuid = p
        elif "int" in rule.rule:
            params_int = p
    assert any(p.get("format") == "uuid" for p in params_uuid)
    assert any(p.get("format") == "int64" for p in params_int)


def test_anomalias_success_schema():
    from nucleo.openapi_schemas import success_data_schema

    s = success_data_schema("GET", "/api/v1/analytics/anomalias")
    assert s["type"] == "object"
    assert "anomalias" in s["properties"]


# ------------------------- application_handlers -------------------------


def test_application_handler_nao_registrado():
    import pytest

    from app import create_app
    from nucleo.application_handlers import application_handler

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})

    with pytest.raises(RuntimeError, match="Handler de aplicacao"):
        application_handler(app, "nome_que_nunca_existira")


# ------------------------- time_utils -------------------------


def test_load_sao_paulo_timezone_fallback(monkeypatch):
    import nucleo.time_utils as tu

    def _boom(name):
        raise tu.ZoneInfoNotFoundError(name)

    monkeypatch.setattr(tu, "ZoneInfo", _boom)
    tz = tu._load_sao_paulo_timezone()
    assert tz.utcoffset(None).total_seconds() == -3 * 3600


# ------------------------- path_utils -------------------------


def test_documentacao_root_env(monkeypatch, tmp_path):
    from pathlib import Path

    from nucleo.path_utils import documentacao_root

    monkeypatch.setenv("FOLHA_PONTO_DOCUMENTACAO_DIR", str(tmp_path))
    r = documentacao_root(Path("/tmp"))
    assert r == tmp_path.resolve()


# ------------------------- domain_outbox -------------------------


def test_analytics_regras_retorna():
    from servicos.analytics_regras_service import AnalyticsRegrasService

    svc = AnalyticsRegrasService()
    r = svc.obter_regras_trabalhistas()
    assert r["limite_diario_horas"] >= 10


# ------------------------- telemetry_service -------------------------


def test_telemetry_capture_e_history(monkeypatch):
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    import servicos.telemetry_service as ts

    # seed job com falha
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO job_queue
               (job_type, payload_json, status, priority, created_by, scheduled_for, updated_at, last_error)
               VALUES ('t', '{}', 'failed', 1, 'teste', '2026-01-05T00:00:00', '2026-01-05T00:00:00', 'erro')"""
        )
        conn.commit()

    monkeypatch.setattr(
        "servicos.monitoring_service.runtime_monitor.get_latency_assessment",
        lambda *a, **kw: {"status": "warning", "p95_ms": 9999.0},
    )
    monkeypatch.setattr(
        "servicos.backup_service.backup_encryption_configured", lambda: False
    )
    monkeypatch.setattr(
        "servicos.telemetry_service.backup_encryption_configured", lambda: False
    )
    svc = ts.TelemetryService()
    snapshot = svc.capture()
    assert snapshot["status"] == "degraded"
    history = svc.history(10)
    assert history


def test_telemetry_history_missing_table(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    import servicos.telemetry_service as ts

    svc = ts.TelemetryService()
    monkeypatch.setattr(svc, "_table_exists", lambda conn, name: False)
    assert svc.history(10) == []


def test_telemetry_start_stop(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    import servicos.telemetry_service as ts

    svc = ts.TelemetryService()

    class _FakeThread:
        @staticmethod
        def is_alive():
            return True

        def join(self, timeout):
            return None

    svc._thread = _FakeThread()

    import pytest

    with pytest.raises(TimeoutError):
        svc.stop(timeout=1)

    svc._thread = None
    assert svc.start() is True
    assert svc.is_alive() is True


def test_telemetry_loop(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    import servicos.telemetry_service as ts

    svc = ts.TelemetryService()
    monkeypatch.setattr(svc, "_stop_event", _FakeStop())
    svc._loop()


class _FakeStop:
    calls = 0

    def wait(self, t):
        type(self).calls += 1
        return True

    def is_set(self):
        return True


# ------------------------- residuais do recorte (revisão pós-recorte) -------------------------


def test_analytics_regras_as_float():
    from servicos.analytics_regras_service import _as_float

    assert _as_float("") == 0.0
    assert _as_float(None) == 0.0
    assert _as_float("abc") == 0.0
    assert _as_float("2.5") == 2.5


def test_analytics_regras_sem_row():
    d, db = _db()
    from nucleo.database import get_conn
    from servicos.analytics_regras_service import AnalyticsRegrasService

    with get_conn() as conn:
        conn.execute("DELETE FROM analytics_regras_trabalhistas WHERE id=1")
        conn.commit()

    svc = AnalyticsRegrasService()
    r = svc.obter_regras_trabalhistas()
    assert r["limite_diario_horas"] == 10


def test_api_ok_sem_payload_e_extra():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True})

    with app.test_request_context("/health"):
        from nucleo.api_response import api_ok

        r = api_ok()
        assert r.get_json() == {"ok": True}


def test_api_contract_transform():
    from flask import Flask, jsonify

    from nucleo.api_contract import publish_handler_result

    app = Flask(__name__)
    with app.test_request_context("/api/v1/recurso"):
        def handler():
            return jsonify({"ok": True, "data": {"x": 1}, "meta": {"api_version": "v1"}})

        r = publish_handler_result(handler, "recurso", transform=lambda d: {**(d or {}), "y": 2})
        assert r.status_code == 200
        assert r.get_json()["data"]["y"] == 2
        assert r.get_json()["meta"]["resource"] == "recurso"


def test_api_contract_v1_error_com_data():
    from flask import Flask, jsonify

    from nucleo.api_contract import publish_handler_result

    app = Flask(__name__)
    with app.test_request_context("/api/v1/recurso"):
        def handler():
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": {"code": "badcode", "message": "Falhou", "detail": "d"},
                        "extra_key": "extra_value",
                    }
                ),
                400,
            )

        r = publish_handler_result(handler, "recurso")
        assert r.status_code == 400
        j = r.get_json()
        assert j["ok"] is False
        assert j["data"] == {"extra_key": "extra_value"}


def test_telemetry_backup_age_none(monkeypatch):
    d, db = _db()
    monkeypatch.setattr(
        "servicos.telemetry_service.list_backups", lambda **kw: [{"mtime": "0"}]
    )

    from servicos.telemetry_service import TelemetryService

    assert TelemetryService._backup_age_hours() is None


def test_telemetry_capture_migrations_pending_e_audit_chain_invalido(monkeypatch):
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    import servicos.jobs_service as js  # noqa: F401
    import servicos.telemetry_service as ts

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO job_queue
               (job_type, payload_json, status, priority, created_by, scheduled_for, updated_at, last_error)
               VALUES ('t', '{}', 'failed', 1, 'teste', '2026-01-05T00:00:00', '2026-01-05T00:00:00', 'erro')"""
        )
        conn.commit()

    monkeypatch.setattr(
        "nucleo.migrations.migration_status", lambda conn: {"pending": 1}
    )
    monkeypatch.setattr(
        "modelos.auditoria_model.verify_audit_chain", lambda conn: {"ok": False}
    )

    svc = ts.TelemetryService()
    snapshot = svc.capture()
    assert "migracoes_pendentes" in snapshot["alerts"]
    assert "cadeia_auditoria_invalida" in snapshot["alerts"]


def test_telemetry_start_com_thread_vivo():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    import servicos.telemetry_service as ts

    svc = ts.TelemetryService()

    class _Alive:
        @staticmethod
        def is_alive():
            return True

    svc._thread = _Alive()
    assert svc.start() is False
    assert svc.is_alive() is True


def test_telemetry_loop_caminho_normal(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    import servicos.telemetry_service as ts

    state = {"n": 0}

    class _FakeStop:
        def wait(self_inner, timeout):
            state["n"] += 1
            return state["n"] >= 2

        def is_set(self_inner):
            return state["n"] >= 2

    svc = ts.TelemetryService()
    monkeypatch.setattr(svc, "_stop_event", _FakeStop())
    svc._loop()
    assert state["n"] >= 2


def test_clima_mes_bh_inativo_e_credito_vencendo(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    _add_funcionario(nome="Ana BH Creditos", banco_horas_ativo=1)


    def _falso(*a, **kwargs):
        return {"ativo": True, "a_vencer_30_dias_min": 120}

    monkeypatch.setattr("servicos.clima_mes_service.calcular_banco_horas", _falso)

    from servicos.clima_mes_service import obter_clima_mes

    r = obter_clima_mes(1, 2026)
    assert r["banco_horas"]["minutos_a_vencer_30d"] >= 120

    def _falso2(*a, **kwargs):
        return {"ativo": False}

    monkeypatch.setattr("servicos.clima_mes_service.calcular_banco_horas", _falso2)
    r = obter_clima_mes(1, 2026)
    assert r["banco_horas"]["funcionarios_com_credito_a_vencer_30d"] == 0


def test_domain_outbox_lastrowid_none():
    class _FakeCursor:
        @property
        def lastrowid(self):
            return None

    class _FakeConn:
        def __enter__(self_inner):
            return self_inner

        def __exit__(self_inner, *args):
            return False

        def execute(self_inner, *a, **kw):
            return _FakeCursor()

    import pytest

    from nucleo.domain_outbox import record_domain_event

    with pytest.raises(RuntimeError):
        record_domain_event(_FakeConn(), "teste", "agg", 1, payload={"k": "v"})


def test_path_parameters_float_e_sumario_sem_docstring(monkeypatch):
    from flask import Flask
    from werkzeug.routing import Map, Rule

    from nucleo.openapi_inventory import _path_parameters, _summary

    m = Map()
    m.add(Rule("/x/<float:f>"))

    params_float = None
    for rule in m.iter_rules():
        p = _path_parameters(rule)
        if "float" in rule.rule:
            params_float = p
    assert any(p.get("format") == "double" for p in params_float)

    app = Flask(__name__)

    @app.route("/api/v1/health")
    def _no_doc():
        pass

    assert _summary(app, "_no_doc", "GET", "/api/v1/health").startswith("Get")


def test_api_contract_v1_not_dict_payload():
    from flask import Flask, jsonify

    from nucleo.api_contract import publish_handler_result

    app = Flask(__name__)
    with app.test_request_context("/api/v1/recurso"):
        def handler():
            return jsonify([1, 2, 3]), 400

        r = publish_handler_result(handler, "recurso")
        assert r.status_code == 400


def test_api_ok_sem_payload():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True})
    with app.test_request_context("/health"):
        from nucleo.api_response import api_ok

        r = api_ok()
        assert r.get_json() == {"ok": True}


def test_telemetry_backup_age_com_backups(monkeypatch):
    from datetime import datetime

    from nucleo.database import set_current_session

    d, db = _db()
    set_current_session("admin", "admin", None)
    import servicos.telemetry_service as ts

    svc = ts.TelemetryService()
    novo_mtime = str(datetime.now().timestamp())
    monkeypatch.setattr(
        "servicos.telemetry_service.list_backups",
        lambda **kw: [{"mtime": novo_mtime}, {"mtime": "0"}],
    )
    age = svc._backup_age_hours()
    assert age is not None


def test_telemetry_loop_caminho_exception(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    import servicos.telemetry_service as ts

    state = {"n": 0}

    class _FakeStop:
        def wait(self_inner, t):
            state["n"] += 1
            return state["n"] >= 2

        def is_set(self_inner):
            return state["n"] >= 2

    svc = ts.TelemetryService()
    monkeypatch.setattr(svc, "_stop_event", _FakeStop())

    def _boom():
        raise RuntimeError("falha sintetica de capture")

    monkeypatch.setattr(svc, "capture", _boom)
    svc._loop()
    assert state["n"] >= 2


def test_telemetry_capture_sem_encryption_configured(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    import servicos.telemetry_service as ts

    monkeypatch.setattr(
        "servicos.telemetry_service.backup_encryption_configured", lambda: True
    )

    svc = ts.TelemetryService()
    snapshot = svc.capture()
    assert "backup_sem_criptografia" not in snapshot["alerts"]


def test_documentacao_root_sem_env(tmp_path):
    import os as _os
    from pathlib import Path

    old = _os.environ.pop("FOLHA_PONTO_DOCUMENTACAO_DIR", None)
    try:
        from nucleo.path_utils import documentacao_root

        r = documentacao_root(Path("/x"))
        assert "documentação" in str(r)
    finally:
        if old is not None:
            _os.environ["FOLHA_PONTO_DOCUMENTACAO_DIR"] = old


def test_telemetry_backup_age_48h_recent(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from datetime import datetime

    import servicos.telemetry_service as ts

    novo_mtime = str(datetime.now().timestamp())
    monkeypatch.setattr(
        "servicos.telemetry_service.list_backups",
        lambda **kw: [{"mtime": novo_mtime}],
    )

    svc = ts.TelemetryService()
    snapshot = svc.capture()
    assert "backup_ausente_ou_desatualizado" not in snapshot["alerts"]


def test_telemetry_loop_maintenance_active(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    import servicos.telemetry_service as ts

    state = {"n": 0}

    class _FakeStop:
        def wait(self_inner, t):
            state["n"] += 1
            return state["n"] >= 2

        def is_set(self_inner):
            return state["n"] >= 2

    svc = ts.TelemetryService()
    monkeypatch.setattr(svc, "_stop_event", _FakeStop())
    monkeypatch.setattr(
        "servicos.telemetry_service.maintenance_status",
        lambda: {"active": True, "reason": "manutencao", "active_requests": 0},
    )
    svc._loop()
    assert state["n"] >= 2


def test_montar_projecao_mes_fechado():
    from datetime import date as _date

    from servicos.analytics_projecao_pagamento import montar_projecao_funcionario

    func = {"tipo_pagamento": "hora", "valor_hora": "50", "id": 1, "nome": "Ana", "departamento": "Ops", "cargo": "Analista"}
    historico = [
        {"mes": 1, "ano": 2026, "horas": 100.0, "extras_50": 20.0, "extras_100": 5.0, "faltas": 0.0, "vales": 100.0},
    ]
    # ultimo dia de fevereiro (mes_em_aberto=False) → arc (358,365)
    r = montar_projecao_funcionario(
        func,
        historico,
        alvo_mes=3,
        alvo_ano=2026,
        meses_historico=2,
        as_of_date=_date(2025, 2, 28),
    )
    assert isinstance(r, dict) or hasattr(r, "tipo_pagamento")


