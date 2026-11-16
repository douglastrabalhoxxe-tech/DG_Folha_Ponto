"""Lote 12 pós-v21 — infra/segurança residuais.

- nucleo/limite_pareamento.py      (env_bool, redis redundância/cache duplo, falhas de Redis)
- nucleo/security_headers.py       (request_is_secure, apply_security_headers, wasm/mjs/HSTS/CSP)
- nucleo/access_scope.py           (EmployeeScope.empty, validação de escopos, resolução)
- nucleo/swagger_specs.py          (módulo-nunca-importado: specs declarativas)
- nucleo/maintenance.py            (maintenance_window: sobreposição e timeout)
- nucleo/structured_logger.py      (log_event status inválido/erro, get_logs_recent/count com filtros)
- servicos/security_monitor.py     (alertas existentes, violação ponto/permissão)
- servicos/analytics_forecast_freshness.py (ensure_schema, _safe_json, premissas, forecast steps, freshness states, registrar_snapshot, enriquecer_forecast persist=False)
- servicos/branding_service.py     (_source_path tenante/static, _logo_image fallback/crop/bbox, manifest)
- rotas/branding_rotas.py          (branding_asset e tenant_logo HTTP)
- servicos/branding_service.py __ (ICON generation real via PIL)
"""

import os
import sys
import tempfile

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
        nome="Ana Lote12",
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


# ------------------------- limite_pareamento -------------------------


def test_env_bool_sem_default_e_verdadeir(monkeypatch):
    import nucleo.limite_pareamento as lp

    monkeypatch.delenv("TEST_LOTE12_BOOL", raising=False)
    assert lp._env_bool("TEST_LOTE12_BOOL") is False
    assert lp._env_bool("TEST_LOTE12_BOOL", True) is True
    monkeypatch.setenv("TEST_LOTE12_BOOL", "SIM")
    assert lp._env_bool("TEST_LOTE12_BOOL") is True
    monkeypatch.setenv("TEST_LOTE12_BOOL", "TOPLESS")
    assert lp._env_bool("TEST_LOTE12_BOOL") is False


def test_redis_double_checked_retorna_cache(monkeypatch):
    import nucleo.limite_pareamento as lp

    class _FakeLock:
        def __enter__(self_inner):
            lp._redis_checked = True
            return None

        def __exit__(self_inner, *args):
            lp._redis_checked = False
            return False

    monkeypatch.setattr(lp, "_redis_lock", _FakeLock())
    monkeypatch.setattr(lp, "_redis_checked", False)
    monkeypatch.setattr(lp, "_redis_client", None)
    assert lp._redis() is None


def test_redis_url_ok_retorna_cliente(monkeypatch):
    import nucleo.limite_pareamento as lp

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.delenv("FOLHA_PONTO_DISABLE_SHARED_RATE_LIMIT", raising=False)
    lp.reset_redis_cache()

    class _FakeClient:
        def ping(self):
            return True

    monkeypatch.setattr("redis.Redis.from_url", lambda *a, **kw: _FakeClient())
    cliente = lp._redis()
    assert cliente is not None


def test_redis_url_ausente_ou_desabilitado(monkeypatch):
    import nucleo.limite_pareamento as lp

    monkeypatch.delenv("REDIS_URL", raising=False)
    lp.reset_redis_cache()
    assert lp._redis() is None

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("FOLHA_PONTO_DISABLE_SHARED_RATE_LIMIT", "true")
    lp.reset_redis_cache()
    assert lp._redis() is None


def test_shared_clear_e_sucesso(monkeypatch):
    import nucleo.limite_pareamento as lp

    class _FakeClient:
        def __init__(self):
            self.deleted = []

        def delete(self, key):
            self.deleted.append(key)

        def ping(self):
            return True

    client = _FakeClient()
    monkeypatch.setattr(lp, "_redis", lambda: client)

    lp.registrar_sucesso("ident-test", "1.2.3.4")
    assert client.deleted


def test_registrar_sucesso_sem_redis(monkeypatch):
    import nucleo.limite_pareamento as lp

    monkeypatch.setattr(lp, "_redis", lambda: None)
    lp.registrar_sucesso("ident-test", "1.2.3.4")


# ------------------------- security_headers -------------------------


def _aplicado(monkeypatch, monkeypatch_setenv, path, headers=None, env=None):
    from app import create_app

    if env:
        for key, value in env.items():
            monkeypatch.setenv(key, value)
    app = create_app({"TESTING": True})

    from nucleo.security_headers import apply_security_headers

    with app.test_request_context(path, headers=headers), app.test_request_context(path, headers=headers):
        from flask import Response as _Resp

        resp = _Resp("<x>")
        return apply_security_headers(resp)


def test_request_is_secure_com_trust_proxy_https():
    d, db = _db()
    from app import create_app

    os.environ["FOLHA_PONTO_TRUST_PROXY"] = "true"
    try:
        app = create_app({"TESTING": True})
        with app.test_request_context(
            "/health", headers={"X-Forwarded-Proto": "https"}
        ):
            from nucleo.security_headers import request_is_secure

            assert request_is_secure() is True
    finally:
        os.environ.pop("FOLHA_PONTO_TRUST_PROXY", None)


def test_apply_security_headers_wasm_e_mjs():
    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True})

    from flask import Response as _Resp

    from nucleo.security_headers import apply_security_headers

    with app.test_request_context("/foo.wasm"):
        resp = apply_security_headers(_Resp("x"))
        assert resp.headers["Content-Type"] == "application/wasm"

    with app.test_request_context("/foo.mjs"):
        resp = apply_security_headers(_Resp("x"))
        assert "javascript" in resp.headers["Content-Type"]


def test_apply_security_headers_hsts_e_csp_desabilitado(monkeypatch):
    d, db = _db()
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "true")
    monkeypatch.setenv("FOLHA_PONTO_FORCE_HSTS", "true")
    monkeypatch.setenv("FOLHA_PONTO_ENABLE_CSP", "false")

    from app import create_app

    app = create_app({"TESTING": True})

    from flask import Response as _Resp

    from nucleo.security_headers import apply_security_headers

    with app.test_request_context(
        "/health", headers={"X-Forwarded-Proto": "https"}
    ):
        resp = apply_security_headers(_Resp("x"))
        assert "Strict-Transport-Security" in resp.headers
        assert "Content-Security-Policy" not in resp.headers


def test_request_is_secure_cf_visitor_invalido_retorna_falso(monkeypatch):
    d, db = _db()
    monkeypatch.setenv("FOLHA_PONTO_TRUST_PROXY", "true")

    from app import create_app

    app = create_app({"TESTING": True})

    with app.test_request_context(
        "/health", headers={"CF-Visitor": "lixo{"}
    ):
        from nucleo.security_headers import request_is_secure

        assert request_is_secure() is False


# ------------------------- access_scope -------------------------


def test_employee_scope_empty():
    from nucleo.access_scope import EmployeeScope

    assert EmployeeScope(False).empty is True
    assert EmployeeScope(True).empty is False
    assert EmployeeScope(False, sectors=("Operacao",)).empty is False


def test_normalize_scope_setor_vazio_e_funcionario_invalido():
    import pytest

    from nucleo.access_scope import _normalize_scope

    with pytest.raises(ValueError, match="Valor"):
        _normalize_scope("setor", "")
    with pytest.raises(ValueError, match="invalido"):
        _normalize_scope("funcionario", "abc")
    with pytest.raises(ValueError, match="invalido"):
        _normalize_scope("funcionario", "-5")


def test_replace_user_scopes_usuario_inexistente_e_tipo_invalido():
    d, db = _db()

    import pytest

    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn

    with get_conn() as conn, pytest.raises(ValueError, match="Usuario"):
        replace_user_scopes(conn, "usuario-inexistente", [])

    _add_funcionario(cpf="11144477735", nome="Ana Scope User")
    from modelos.usuarios_model import add_usuario

    add_usuario("rust.scope", "SenhaForte1", "padrao")
    with get_conn() as conn:
        with pytest.raises(ValueError, match="objeto"):
            replace_user_scopes(conn, "rust.scope", ["notadict"])
        with pytest.raises(ValueError, match="Funcionario"):
            replace_user_scopes(conn, "rust.scope", [{"tipo": "funcionario", "valor": "999999"}])
        with pytest.raises(ValueError, match="Setor"):
            replace_user_scopes(conn, "rust.scope", [{"tipo": "setor", "valor": "SetorInventadoXYZ"}])


def test_replace_user_scopes_dedup_e_global():
    d, db = _db()
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn

    add_usuario("rust.dedup", "SenhaForte1", "padrao")
    from nucleo.access_scope import replace_user_scopes

    _add_funcionario(cpf="11144477735", nome="Ana Dedup OP", departamento="Operacao")
    with get_conn() as conn:
        out = replace_user_scopes(
            conn,
            "rust.dedup",
            [
                {"tipo": "setor", "valor": "Operacao"},
                {"tipo": "setor", "valor": "Operacao"},
            ],
        )
    assert out == [{"tipo": "setor", "valor": "Operacao"}]

    with get_conn() as conn:
        out2 = replace_user_scopes(
            conn,
            "rust.dedup",
            [
                {"tipo": "setor", "valor": "Operacao"},
                {"tipo": "global", "valor": "qualquer"},
            ],
        )
    assert out2 == [{"tipo": "global", "valor": "*"}]


def test_resolve_employee_scope_gestor_sem_escopo():
    d, db = _db()

    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, set_current_session

    add_usuario("gestor.noscope", "SenhaForte1", "padrao")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='gestor.noscope'").fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='gestor_setor' WHERE id=?", (uid,))
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)

    set_current_session("gestor.noscope", "padrao", None)
    from nucleo.access_scope import resolve_employee_scope

    with get_conn() as conn:
        scope = resolve_employee_scope(conn)
    assert scope.sectors == ()
    assert scope.employee_ids == ()
    assert scope.profile_key == "gestor_setor"


# ------------------------- swagger_specs -------------------------


def test_swagger_specs_interpretaveis():
    import nucleo.swagger_specs as ss

    assert ss.API_ERROR_SCHEMA["properties"]["ok"]["example"] is False
    assert ss.PONTO_SPECS["api_ponto_get"]["tags"] == ["Ponto"]
    assert ss.AUTH_SPECS["login"]["tags"] == ["Autenticação"]
    assert ss.VALES_SPECS["api_vales_get"]["tags"] == ["Vales"]
    assert ss.RELATORIOS_SPECS["api_relatorio_export"]["tags"] == ["Relatórios"]
    assert ss.DASHBOARD_SPECS["api_dashboard_get"]["tags"] == ["Dashboard"]


# ------------------------- maintenance -------------------------


def test_maintenance_window_sobreposicao_e_timeout():
    import pytest

    from nucleo.maintenance import maintenance_window, register_request, unregister_request

    with maintenance_window("primeiro", timeout=5.0), pytest.raises(RuntimeError, match="Outra operacao"), maintenance_window("segundo", timeout=5.0):
        pass

    # trava esperada quando nenhuma requisição consegue esvaziar
    assert register_request() is True
    try:
        with pytest.raises(TimeoutError), maintenance_window("vazio", current_request_registered=False, timeout=0.05):
            pass
    finally:
        unregister_request()


# ------------------------- structured_logger -------------------------


def test_log_event_status_desconhecido_vira_warning():
    d, db = _db()
    from nucleo.database import get_conn
    from nucleo.structured_logger import structured_logger

    out = structured_logger.log_event(
        username="admin",
        event_type="READ",
        resource="r",
        action="a",
        status="lixo",
    )
    assert out is True

    with get_conn() as conn:
        row = conn.execute(
            "SELECT status FROM logs_auditoria ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert row["status"] == "warning"


def test_log_event_falha_gera_false(monkeypatch):
    d, db = _db()

    def _boom():
        raise RuntimeError("falha sintetica")

    monkeypatch.setattr(
        "nucleo.structured_logger.get_conn", lambda **kw: (_ for _ in ()).throw(RuntimeError("falha sintetica"))
    )

    from nucleo.structured_logger import structured_logger

    out = structured_logger.log_event(
        username="u",
        event_type="READ",
        resource="r",
        action="a",
        status="success",
    )
    assert out is False


def test_get_logs_recent_com_filtros():
    d, db = _db()
    from modelos.usuarios_model import add_usuario

    add_usuario("alice-f1", "SenhaForte1", "padrao")
    add_usuario("bob-f2", "SenhaForte1", "padrao")

    from nucleo.structured_logger import get_logs_count, get_logs_recent, structured_logger

    structured_logger.log_event(username="alice-f1", event_type="READ", resource="r1", action="a")
    structured_logger.log_event(username="bob-f2", event_type="UPDATE", resource="r2", action="a")

    assert any(log["event_type"] == "READ" for log in get_logs_recent(username="alice-f1"))
    assert any(log["event_type"] == "UPDATE" for log in get_logs_recent(event_type="UPDATE"))
    assert any(log["resource"] == "r1" for log in get_logs_recent(resource="r1"))

    assert get_logs_count(username="alice-f1") >= 1
    assert get_logs_count(event_type="UPDATE") >= 1
    assert get_logs_count(resource="r2") >= 1


def test_get_logs_recent_e_count_falha(monkeypatch):
    d, db = _db()

    monkeypatch.setattr(
        "nucleo.structured_logger.get_conn", lambda **kw: (_ for _ in ()).throw(RuntimeError("falha sintetica"))
    )

    from nucleo.structured_logger import get_logs_count, get_logs_recent

    assert get_logs_recent() == []
    assert get_logs_count() == 0


# ------------------------- security_monitor -------------------------


def test_security_monitor_alerta_existente_e_reutilizado():
    d, db = _db()
    from nucleo.database import get_conn
    from servicos.security_monitor import SecurityMonitor

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO alertas_analytics
               (tipo_alerta, severidade, titulo, descricao, dados_alerta, resolvido, data_criacao)
               VALUES ('violacao_integridade', 'critical', 'Integridade de ponto violada', 'msg', '{}', 0, '2026-01-05T00:00:00')"""
        )
        conn.commit()

    with get_conn() as conn:
        first = conn.execute(
            "SELECT id FROM alertas_analytics WHERE titulo='Integridade de ponto violada'"
        ).fetchone()

    with get_conn() as conn:
        second = SecurityMonitor._create_alert(
            conn,
            "Integridade de ponto violada",
            "desc",
            {},
        )
    assert second == int(first["id"])


def test_security_monitor_ponto_adulterado_gera_alerta():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Monitor Ponto")
    from modelos.ponto_model import upsert_registro

    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")

    with get_conn() as conn:
        conn.execute(
            "UPDATE registros_ponto SET integridade_hash='hash-adulterado' WHERE funcionario_id=?",
            (fid,),
        )
        conn.commit()

    from servicos.security_monitor import SecurityMonitor

    alerts = SecurityMonitor.scan_integrity_violations()
    assert isinstance(alerts, list)

    with get_conn() as conn:
        exists = conn.execute(
            "SELECT COUNT(*) FROM alertas_analytics WHERE tipo_alerta=?",
            (SecurityMonitor.ALERT_TIPO,),
        ).fetchone()[0]
    assert exists >= 1


def test_security_monitor_permissao_adulterada_gera_alerta():
    d, db = _db()
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute("UPDATE usuario_permissoes SET integridade_hash='hash-adulterado'")
        conn.commit()

    from servicos.security_monitor import SecurityMonitor

    SecurityMonitor.scan_integrity_violations()

    with get_conn() as conn:
        exists = conn.execute(
            "SELECT COUNT(*) FROM alertas_analytics WHERE tipo_alerta=? AND titulo='Integridade de permissão violada'",
            (SecurityMonitor.ALERT_TIPO,),
        ).fetchone()[0]
    assert exists >= 1


# ------------------------- analytics_forecast_freshness -------------------------


def test_ensure_schema_sem_tabelas(monkeypatch):
    d, db = _db()

    class _FakeConn:
        def execute(self, *args, **kwargs):
            class _R:
                def fetchall(self_inner):
                    return []
            return _R()

    monkeypatch.setattr(
        "servicos.analytics_forecast_freshness.get_db", lambda: _FakeConn()
    )

    import pytest

    from servicos.analytics_forecast_freshness import ensure_schema

    with pytest.raises(RuntimeError, match="forecast pendente"):
        ensure_schema()


def test_safe_json_variantes():
    from servicos.analytics_forecast_freshness import _safe_json

    assert _safe_json("lixo{", {}) == {}
    assert _safe_json(123, {}) == {}
    assert _safe_json("[1,2]", {}) == {}
    assert _safe_json("{}", {}) == {}


def test_update_premissas_cenario_invalido():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    import pytest

    from servicos.analytics_forecast_freshness import salvar_premissas_cenarios

    with pytest.raises(ValueError, match="objeto"):
        salvar_premissas_cenarios([42])

    with pytest.raises(ValueError, match="Cenario desconhecido"):
        salvar_premissas_cenarios([{"chave": "inexistente"}])

    r = salvar_premissas_cenarios([{"chave": "provavel"}])
    assert any(item["chave"] == "provavel" for item in r)


def test_forecast_one_step_base_vazia():
    from servicos.analytics_forecast_freshness import _forecast_one_step

    assert _forecast_one_step([{"data": "2026-01-01", "v": 1}], 0, "v") == 0.0


def test_metric_validation_com_zero():
    from servicos.analytics_forecast_freshness import _metric_validation

    history = [
        {"mes": 1, "ano": 2026, "v": 10},
        {"mes": 2, "ano": 2026, "v": 20},
        {"mes": 3, "ano": 2026, "v": 0},
    ]
    r = _metric_validation(history, "v")
    assert r["amostras"] == 1
    assert r["mae"] is not None


def test_actual_error_zero_e_valor():
    from servicos.analytics_forecast_freshness import _actual_error

    err, pct = _actual_error(5.0, 0)
    assert err == 5.0
    assert pct is None
    err, pct = _actual_error(5.0, 10)
    assert err == 5.0
    assert pct == 50.0


def test_registrar_snapshot_sem_dados_suficientes(monkeypatch):
    d, db = _db()
    from datetime import date

    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)

    hoje = date.today()
    ano, mes = hoje.year + 1, (hoje.month % 12) + 1
    from servicos.analytics_forecast_freshness import registrar_snapshot

    r = registrar_snapshot({"dados_suficientes": False}, mes, ano)
    assert r is None


def test_avaliar_snapshots_pendentes():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)

    from servicos.analytics_forecast_freshness import avaliar_snapshots_pendentes, ensure_schema

    ensure_schema()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO analytics_forecast_snapshots
               (referencia_mes, referencia_ano, alvo_mes, alvo_ano, scope_key,
                filters_json, metodo, gerado_em, gerado_data, meses_historico,
                confianca_score, confianca_nivel, absenteismo_previsto,
                custo_previsto, custo_ampliado_previsto, faixas_json, premissas_json)
               VALUES (1, 2025, 3, 2025, 'snapscope',
                       '{}', 'media_ponderada', '2025-01-05T00:00:00', '2025-01-05',
                       6, 70, 'media', 3.0, 1000.0, 1200.0, '[]', '{}')"""
        )
        conn.commit()

    historico = [
        {"mes": 3, "ano": 2025, "absenteismo": 3.0, "custo_total": 1000.0, "custo_total_ampliado": 1200.0},
    ]

    def _loader(referencia_mes, referencia_ano, limite_meses, filters):
        return historico

    evaluated = avaliar_snapshots_pendentes(_loader)
    assert evaluated == 1


def test_avaliar_snapshots_sem_loader():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)

    from servicos.analytics_forecast_freshness import avaliar_snapshots_pendentes, ensure_schema

    ensure_schema()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO analytics_forecast_snapshots
               (referencia_mes, referencia_ano, alvo_mes, alvo_ano, scope_key,
                filters_json, metodo, gerado_em, gerado_data, meses_historico,
                confianca_score, confianca_nivel, absenteismo_previsto,
                custo_previsto, custo_ampliado_previsto, faixas_json, premissas_json)
               VALUES (1, 2025, 3, 2025, 'snapscope2',
                       '{}', 'media_ponderada', '2025-01-05T00:00:00', '2025-01-05',
                       6, 70, 'media', 3.0, 1000.0, 1200.0, '[]', '{}')"""
        )
        conn.commit()

    def _loader(referencia_mes, referencia_ano, limite_meses, filters):
        return []

    assert avaliar_snapshots_pendentes(_loader) == 0


def test_enriquecer_forecast_sem_persist(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from servicos import analytics_forecast_freshness as af

    def _loader(referencia_mes, referencia_ano, limite_meses, filters):
        return []

    class _FakeForecast:
        def get(self, key, default=None):
            return {
                "dados_suficientes": True,
                "absenteismo": 1.0,
                "confianca": {"score": 50, "nivel": "media"},
                "faixas": [],
            }.get(key, default)

        def __getitem__(self, key):
            return {"dados_suficientes": True}[key]

    forecast = {
        "dados_suficientes": True,
        "confianca": {"score": 50, "nivel": "media"},
        "faixas": [],
        "desempenho_snapshots": {},
    }

    r = af.enriquecer_forecast(forecast, 1, 2026, {}, _loader, persist=False)
    assert "snapshot_id" not in r


def test_frescor_estado_erro():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from modelos.ponto_model import upsert_registro

    fid = _add_funcionario(nome="Ana Fresco Erro")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")

    from servicos.analytics_forecast_freshness import obter_frescor_dados, registrar_fim_sincronizacao

    registrar_fim_sincronizacao("2026-01-05T00:00:00", None, erro=RuntimeError("falha"), origem="analytics_service")
    r = obter_frescor_dados()
    assert r["estado"] == "erro"


def test_frescor_estado_atrasado(monkeypatch):
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from modelos.ponto_model import upsert_registro

    fid = _add_funcionario(nome="Ana Fresco Atras")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")

    from servicos.analytics_forecast_freshness import obter_frescor_dados, registrar_inicio_sincronizacao

    monkeypatch.setattr(
        "servicos.analytics_forecast_freshness.datetime",
        __import__("datetime").datetime,
    )

    registrar_inicio_sincronizacao("analytics_service")
    r = obter_frescor_dados()
    assert r is not None


# ------------------------- branding_service + branding_rotas -------------------------


def _png_bytes(solid=True):
    import io

    from PIL import Image

    buf = io.BytesIO()
    color = (200, 30, 30, 255) if solid else None
    Image.new("RGBA", (40, 40), color).save(buf, format="PNG")
    return buf.getvalue()


def test_source_path_tennat_e_static(tmp_path, monkeypatch):
    import servicos.branding_service as bs

    brand = tmp_path / "brand"
    brand.mkdir()
    (brand / "logo.png").write_bytes(_png_bytes())

    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", str(brand))
    r = bs._source_path(str(tmp_path), "/tenant-logo/logo.png")
    assert r is not None and r.name == "logo.png"

    # traversal fora do root
    r = bs._source_path(str(tmp_path), "/tenant-logo/../escape.png")
    assert r is None

    # source configurada mas arquivo não existe
    r = bs._source_path(str(tmp_path), "/tenant-logo/nairobia.png")
    assert r is None

    monkeypatch.delenv("FOLHA_PONTO_BRANDING_DIR")
    r = bs._source_path(str(tmp_path), "/tenant-logo/logo.png")
    assert r is None


def test_source_path_static(tmp_path):
    static = tmp_path / "static"
    static.mkdir()
    (static / "icon.png").write_bytes(_png_bytes())
    import servicos.branding_service as bs

    r = bs._source_path(str(tmp_path), "/static/icon.png")
    assert r is not None

    r = bs._source_path(str(tmp_path), "/static/../icon.png")
    assert r is None

    r = bs._source_path(str(tmp_path), "/outra/x.png")
    assert r is None


def test_version_fallback_e_real(tmp_path):
    import servicos.branding_service as bs

    assert bs._version(None) == "fallback-v1"
    p = tmp_path / "x.png"
    p.write_bytes(_png_bytes())
    v = bs._version(p)
    assert "-" in v


def test_ensure_branding_icons_via_source_mat(tmp_path, monkeypatch):
    import servicos.branding_service as bs

    brand = tmp_path / "brand"
    brand.mkdir()
    (brand / "logo.png").write_bytes(_png_bytes(solid=True))

    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", str(brand))
    app_root = tmp_path / "root"
    app_root.mkdir()

    icons = bs.ensure_branding_icons(str(app_root), "/tenant-logo/logo.png")
    for _name, path in icons.items():
        assert path.is_file() and path.suffix == ".png"

    # segunda chamada: mesma versão → mesmo resultado sem reescrever
    icons2 = bs.ensure_branding_icons(str(app_root), "/tenant-logo/logo.png")
    assert icons2 == icons

    # manifest invalido → regenera
    manifest = brand / "manifest.json"
    manifest.write_text("lixo{", encoding="utf-8")
    icons3 = bs.ensure_branding_icons(str(app_root), "/tenant-logo/logo.png")
    assert icons3 == icons


def test_ensure_branding_icons_maskable():
    import servicos.branding_service as bs

    img = bs._logo_image(None, 512, 0.2, (5, 5, 7, 255))
    assert img.size == (512, 512)
    source = None
    assert bs._logo_image(source, 192, 0.1, None).size == (192, 192)


def test_logo_image_com_bbox():
    import io

    from PIL import Image

    import servicos.branding_service as bs

    buf = io.BytesIO()
    img = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    for x in range(10, 90):
        for y in range(10, 90):
            img.putpixel((x, y), (255, 0, 0, 255))
    img.save(buf, format="PNG")
    import tempfile as _tf

    with _tf.NamedTemporaryFile(suffix=".png", delete=False) as f:
        f.write(buf.getvalue())
        path = f.name
    from pathlib import Path

    result = bs._logo_image(Path(path), 192, 0.1, None)
    assert result.size == (192, 192)


def test_branding_rotas(tmp_path, monkeypatch):

    brand = tmp_path / "brand"
    brand.mkdir()
    (brand / "logo.png").write_bytes(_png_bytes())

    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", str(brand))

    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()

    r = c.get("/branding/icon-180.png")
    assert r.status_code == 200
    assert r.mimetype == "image/png"

    r = c.get("/branding/nao-existe.png")
    assert r.status_code == 404

    r = c.get("/tenant-logo/logo.png")
    assert r.status_code == 200

    r = c.get("/tenant-logo/../logo.png")
    assert r.status_code == 404

    r = c.get("/tenant-logo/nao-existe.png")
    assert r.status_code == 404


# ------------------------- residuais do recorte (revisão pós-recorte) -------------------------


def test_register_security_headers(tmp_path):
    from flask import Flask

    from nucleo.security_headers import register_security_headers

    app = Flask(__name__)
    register_security_headers(app)
    assert app.after_request_funcs is not None
    funcs = app.after_request_funcs.get(None, [])
    assert funcs


def test_request_is_secure_cf_visitor_invalido():
    d, db = _db()
    import os as _os

    from app import create_app

    _os.environ["FOLHA_PONTO_TRUST_PROXY"] = "true"
    try:
        app = create_app({"TESTING": True})
        with app.test_request_context(
            "/health", headers={"X-Forwarded-Proto": "http", "CF-Visitor": "lixo{"}
        ):
            from flask import g

            g.proxy_origin_trusted = True
            from nucleo.security_headers import request_is_secure

            assert request_is_secure() is False
    finally:
        _os.environ.pop("FOLHA_PONTO_TRUST_PROXY", None)


def test_security_monitor_execute_falha_retorna_vazio(monkeypatch):
    d, db = _db()
    import sqlite3

    class _FakeConn:
        def __enter__(self_inner):
            return self_inner

        def __exit__(self_inner, *a):
            return False

        def execute(self_inner, sql, *args, **kwargs):
            if "FROM registros_ponto" in sql:
                raise sqlite3.OperationalError("sintetico")

            class _Nothing:
                def fetchall(self__):
                    return []

            return _Nothing()

    monkeypatch.setattr("servicos.security_monitor.get_conn", lambda: _FakeConn())

    from servicos.security_monitor import SecurityMonitor

    assert SecurityMonitor.scan_integrity_violations() == []


def test_metric_validation_com_nomes_nao_vazios():
    from servicos.analytics_forecast_freshness import _metric_validation

    history = [
        {"mes": 1, "ano": 2025, "v": 10},
        {"mes": 2, "ano": 2025, "v": 20},
        {"mes": 3, "ano": 2025, "v": 40},
    ]
    r = _metric_validation(history, "v")
    assert r["amostras"] == 1
    assert r["mape"] is not None


def test_registrar_snapshot_com_alvo_futuro():
    d, db = _db()
    from datetime import date

    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from servicos.analytics_forecast_freshness import registrar_snapshot

    hoje = date.today()
    ano, mes = hoje.year + 4, hoje.month
    snap = registrar_snapshot(
        {
            "dados_suficientes": True,
            "metodo": "media_ponderada",
            "meses_historico": 8,
            "confianca": {"score": 60, "nivel": "media"},
            "forecast_absenteismo": 2.0,
            "forecast_custo_total": 500.0,
            "faixas": [],
        },
        mes,
        ano,
    )
    assert snap and snap > 0


def test_version_source_stat_oserror(monkeypatch):
    from pathlib import Path

    import servicos.branding_service as bs

    def _raiser(self, *args, **kwargs):
        raise OSError("sintetico")

    monkeypatch.setattr(Path, "stat", _raiser)
    assert bs._version(Path("qualquer")) == "fallback-v1"


def test_ensure_branding_icons_source_invalido(tmp_path, monkeypatch):
    import servicos.branding_service as bs

    brand = tmp_path / "brand"
    brand.mkdir()
    (brand / "corrupt.png").write_bytes(b"lixo-invalido{")

    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", str(brand))
    app_root = tmp_path / "root"
    app_root.mkdir()

    icons = bs.ensure_branding_icons(str(app_root), "/tenant-logo/corrupt.png")
    for _name, path in icons.items():
        assert path.is_file()


def test_ensure_branding_icons_sem_env(tmp_path, monkeypatch):
    monkeypatch.delenv("FOLHA_PONTO_BRANDING_DIR", raising=False)

    import servicos.branding_service as bs

    root = tmp_path / "root"
    root.mkdir()
    source = root / "static" / "icon.png"
    source.parent.mkdir(parents=True)
    source.write_bytes(_png_bytes())

    bs.ensure_branding_icons(str(root), "/static/icon.png")
    assert (root / "static" / "branding" / "icon-180.png").is_file()


def test_logo_image_totalmente_transparente(tmp_path):
    from PIL import Image

    buf = tmp_path / "t.png"
    img = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    img.save(buf, format="PNG")

    import servicos.branding_service as bs

    out = bs._logo_image(buf, 192, 0.1, None)
    assert out.size == (192, 192)


def test_branding_asset_empresa_quebrada(monkeypatch):
    d, db = _db()
    monkeypatch.setattr(
        "rotas.branding_rotas.get_empresa",
        lambda: (_ for _ in ()).throw(RuntimeError("falha sintetica")),
    )

    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    r = c.get("/branding/icon-180.png")
    assert r.status_code == 200


def test_tenant_logo_sem_dir(monkeypatch):
    monkeypatch.delenv("FOLHA_PONTO_BRANDING_DIR", raising=False)

    d, db = _db()
    from app import create_app

    app = create_app({"TESTING": True})
    c = app.test_client()
    r = c.get("/tenant-logo/x.png")
    assert r.status_code == 404
