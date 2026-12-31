"""Fechamento das lacunas de cobertura apontadas pelo CI em 2026-12-06.

Cada teste cobre uma linha/arco exato do relatorio do portao de cobertura
(run 47706462429). Nenhuma regra de negocio e alterada; as sessoes usadas sao
persistidas de verdade e os cenarios verificam efeitos concretos (linhas no
banco, cabecalhos, redirecionamentos), nao apenas ausencia de excecao.
"""

import contextlib
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import types
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_TESTING", "1")
os.environ.setdefault(
    "FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters"
)
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "A" * 32)
os.environ.setdefault("FOLHA_PONTO_HMAC_KEY", "B" * 32)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _db():
    from nucleo.database import init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    set_current_session(None, None, None)
    return d, db


def _add_funcionario(**kwargs):
    from modelos.funcionarios_model import add_funcionario

    base = dict(
        nome="Gap2 Pessoa",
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
        carga_horaria=8,
        departamento="Operacao",
    )
    base.update(kwargs)
    return add_funcionario(**base)


def _new_app():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "app.db"))
    init_db()
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    return app, d


def _push_session(app, username, role, fid=None, permissions=None):
    """Abre um contexto com sessao Flask e SID persistida real."""
    from flask import session

    from modelos.sessoes_model import create_session
    from nucleo.time_utils import utc_now_iso

    ctx = app.test_request_context("/")
    ctx.push()
    session.clear()
    session.update(
        logged_in=True,
        username=username,
        role=role,
        funcionario_id=fid,
        sid=create_session(username, funcionario_id=fid),
        last_activity=utc_now_iso(),
        permissions=list(permissions or []),
    )
    return ctx


def _status(resp):
    if isinstance(resp, tuple):
        return resp[1]
    return getattr(resp, "status_code", 200)


# ---------------------------------------------------------------------------
# modelos/auditoria_model.py
# ---------------------------------------------------------------------------


def test_audit_secret_e_connection_identity():
    from modelos import auditoria_model as am

    raw = (os.environ.get("FOLHA_PONTO_AUDIT_KEY") or "").strip()
    assert am._audit_secret() == raw.encode("utf-8")

    class _Boom:
        def execute(self, *args, **kwargs):
            raise RuntimeError("falha de conexao sintetica")

    assert am._connection_identity(_Boom()) is None

    class _Cursor:
        def __init__(self, rows):
            self._rows = rows

        def fetchall(self):
            return self._rows

    class _Conn:
        def __init__(self, rows):
            self._rows = rows

        def execute(self, *args, **kwargs):
            return _Cursor(self._rows)

    # Nenhuma entrada "main" -> percorre o loop e cai no return None.
    conn = _Conn([("temp", "/tmp/x"), ("other", "/tmp/y")])
    assert am._connection_identity(conn) is None


def test_verify_audit_chain_memoria_sem_limite():
    from modelos import auditoria_model as am

    mem = sqlite3.connect(":memory:")
    mem.row_factory = sqlite3.Row
    mem.execute(
        """
        CREATE TABLE auditoria_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario TEXT NOT NULL,
            acao TEXT NOT NULL,
            tabela TEXT,
            registro_id INTEGER,
            detalhes TEXT,
            data_hora TEXT NOT NULL,
            hash_anterior TEXT,
            hash_registro TEXT
        )
        """
    )
    mem.commit()
    am.invalidate_audit_chain_cache()
    am.log_acao("admin", "INSERIR", "tabela_gap", registro_id=1, conn=mem)
    am.log_acao("admin", "ALTERAR", "tabela_gap", registro_id=1, conn=mem)
    mem.commit()

    resultado = am.verify_audit_chain(mem, limit=None)
    assert resultado["ok"] is True
    assert resultado["checked"] == 2
    assert resultado["complete"] is True


def test_verify_audit_chain_cache_fronteira_removida():
    from modelos import auditoria_model as am
    from nucleo.database import get_conn

    _db()
    am.invalidate_audit_chain_cache()
    with get_conn() as conn:
        am.log_acao("admin", "A1", "tabela_gap", registro_id=1, conn=conn)
        am.log_acao("admin", "A2", "tabela_gap", registro_id=2, conn=conn)
        conn.commit()

    inicial = am.verify_audit_chain(limit=100)
    assert inicial["ok"] is True and inicial["checked"] == 2

    with get_conn() as conn:
        ultimo = int(
            conn.execute("SELECT MAX(id) FROM auditoria_log").fetchone()[0]
        )
        conn.execute("DELETE FROM auditoria_log WHERE id=?", (ultimo,))
        conn.commit()

    resultado = am.verify_audit_chain(limit=1)
    # Sem a linha de fronteira o cursor em cache e descartado; a cadeia
    # remanescente (1 registro) continua valida e o cache NAO regride.
    assert resultado["ok"] is True
    assert resultado["checked"] == 1
    assert resultado["complete"] is True
    assert am._chain_cache["last_id"] == ultimo


def test_verify_audit_chain_cache_fronteira_adulterada():
    from modelos import auditoria_model as am
    from nucleo.database import get_conn

    _db()
    am.invalidate_audit_chain_cache()
    with get_conn() as conn:
        am.log_acao("admin", "B1", "tabela_gap", registro_id=1, conn=conn)
        am.log_acao("admin", "B2", "tabela_gap", registro_id=2, conn=conn)
        conn.commit()

    assert am.verify_audit_chain(limit=100)["checked"] == 2
    with get_conn() as conn:
        conn.execute(
            "UPDATE auditoria_log SET hash_anterior='TAMPER' WHERE id=2"
        )
        conn.commit()

    resultado = am.verify_audit_chain(limit=1)
    # hash_anterior divergente invalida o cache; o lote seguinte recomeca do
    # inicio e nao reescreve o cursor (last_id 1 < 2).
    assert resultado["ok"] is True
    assert resultado["checked"] == 1
    assert resultado["complete"] is False
    assert am._chain_cache["last_id"] == 2


# ---------------------------------------------------------------------------
# nucleo/time_utils.py e modelos/sessoes_model.py
# ---------------------------------------------------------------------------


def test_time_utils_utc_iso_string_e_datetime_naive():
    from nucleo.time_utils import utc_iso

    assert utc_iso("2026-01-01T00:00:00") == "2026-01-01T03:00:00Z"
    assert utc_iso(datetime(2026, 1, 1)) == "2026-01-01T03:00:00Z"


def test_sessoes_model_utc_iso_datetime_naive():
    from modelos import sessoes_model as sm

    assert sm.utc_iso(datetime(2026, 1, 1)) == "2026-01-01T00:00:00Z"


# ---------------------------------------------------------------------------
# nucleo/security_headers.py
# ---------------------------------------------------------------------------


def test_security_headers_static_remove_vary_cookie():
    from flask import Flask, Response

    from nucleo.security_headers import apply_security_headers

    app = Flask(__name__)
    with app.test_request_context("/static/app.js"):
        resposta = Response("conteudo")
        resposta.headers["Vary"] = "Cookie"
        apply_security_headers(resposta)
        assert "Vary" not in resposta.headers
        assert resposta.headers["Cache-Control"] == "public, max-age=3600"


# ---------------------------------------------------------------------------
# servicos/analytics_risco_trabalhista.py e servicos/jornada_5x2_service.py
# ---------------------------------------------------------------------------


def test_divisor_salario_vigente_invalido_e_zero():
    from nucleo import jornada_legal
    from servicos.analytics_risco_trabalhista import divisor_salario_vigente

    data = date(2026, 1, 1)
    assert divisor_salario_vigente(data, "abc") == float(
        jornada_legal.divisor_salario_hora(data)
    )
    assert divisor_salario_vigente(data, 0) == 0.0


def test_jornada_5x2_normalizar_data_e_renda_invalida():
    from servicos.jornada_5x2_service import _normalizar_data, salvar_regime

    assert _normalizar_data(datetime(2026, 3, 4, 15, 30)) == date(2026, 3, 4)
    with pytest.raises(ValueError, match="numerica"):
        salvar_regime(123, {"renda_mensal": "abc"})


# ---------------------------------------------------------------------------
# modelos/empresa_model.py e servicos/android_apk_service.py
# ---------------------------------------------------------------------------


def test_get_empresa_decriptografia_falha_retorna_vazio(monkeypatch):
    from modelos import empresa_model
    from nucleo.database import get_conn

    _db()
    with get_conn() as conn:
        existe = conn.execute("SELECT COUNT(*) FROM empresa WHERE id=1").fetchone()[0]
        if not existe:
            conn.execute("INSERT INTO empresa (id) VALUES (1)")
            conn.commit()

    def _boom(_row):
        raise RuntimeError("FIELD_KEY divergente (sintetico)")

    monkeypatch.setattr(empresa_model, "decrypt_empresa", _boom)
    assert empresa_model.get_empresa() == {}


def test_apk_mime_diretorio_oserror_retorna_false():
    from servicos.android_apk_service import _apk_mime_is_valid

    assert _apk_mime_is_valid(Path(tempfile.mkdtemp())) is False


# ---------------------------------------------------------------------------
# servicos/kpi_service.py
# ---------------------------------------------------------------------------


def test_kpi_dias_uteis_datetime_mes_futuro_e_sem_admissao():
    from servicos.kpi_service import KPIService

    # referencia datetime -> .date()
    assert KPIService._calcular_dias_uteis_referencia_com_feriados(
        1, 2026, set(), as_of_date=datetime(2026, 1, 31)
    ) > 0
    # mes futuro -> 0
    assert (
        KPIService._calcular_dias_uteis_referencia_com_feriados(
            2, 2026, set(), as_of_date=date(2026, 1, 31)
        )
        == 0
    )
    # data_admissao ausente -> nao ajusta o inicio
    assert (
        KPIService._calcular_dias_uteis_referencia_com_feriados(
            1, 2026, set(), as_of_date=date(2026, 1, 31), data_admissao=None
        )
        > 0
    )


def test_kpi_absenteismo_sem_data_limite():
    from nucleo.database import set_current_session
    from servicos.kpi_service import KPIService

    set_current_session("admin", "admin", None)
    _db()
    fid = _add_funcionario(nome="KPI Sem Limite", tipo_pagamento="mensal")
    resultado = KPIService.calcular_absenteismo(
        fid, 1, 2026, as_of_date=date(2026, 1, 1)
    )
    assert resultado["aplicavel"] is True
    assert resultado["faltas"] == 0


# ---------------------------------------------------------------------------
# nucleo/structured_logger.py
# ---------------------------------------------------------------------------


def test_structured_logger_details_corrompido_cai_para_vazio():
    from nucleo.database import get_conn
    from nucleo.structured_logger import get_logs_recent

    _db()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO logs_auditoria
                (username, event_type, resource, action, details, status, timestamp)
            VALUES ('admin', 'gap2', 'recurso', 'acao', 'enc:v1:garbage', 'success', ?)
            """,
            (datetime(2026, 1, 1).isoformat(),),
        )
        conn.commit()

    logs = get_logs_recent(limit=20)
    alvo = [item for item in logs if item.get("event_type") == "gap2"]
    assert alvo, "log inserido nao foi listado"
    assert alvo[0]["details"] == {}


# ---------------------------------------------------------------------------
# nucleo/database.py
# ---------------------------------------------------------------------------


def test_database_branches_residuais(monkeypatch):
    from nucleo import database as dbmod

    _db()
    with dbmod.get_conn() as conn:
        # PRAGMAs ja aplicados na conexao -> skip (linha 332-333).
        dbmod._apply_security_pragmas(conn)
        estado = dbmod.get_security_pragmas(conn)
        assert estado == dbmod.get_security_pragmas(conn)

    monkeypatch.setitem(sys.modules, "nucleo.structured_logger", None)
    assert dbmod._redact_slow_query_value("texto", key="nome") == "[REDACTED]"

    formatado = dbmod._format_slow_query_params(
        "SELECT * FROM t WHERE nome=? AND senha=?", ["Ana", "segredo"]
    )
    # Sem o redutor canonico (import bloqueado acima) o modulo falha fechado:
    # valores textuais viram "[REDACTED]" e o ramo de lista (nao tupla) devolve
    # o repr da lista, exercitando a linha de retorno final.
    assert formatado == "['[REDACTED]', '[REDACTED]']"

    # Chave NAO sensivel e nao vazia com o import do redutor bloqueado:
    # cai no except ImportError (linha 399) e na falha fechada da linha 401 —
    # texto vira "[REDACTED]", valor nao-textual passa intacto.
    assert dbmod._redact_slow_query_value("texto livre", key="observacao") == "[REDACTED]"
    assert dbmod._redact_slow_query_value(123, key="observacao") == 123

    saida = []

    def _run():
        try:
            dbmod._close_thread_connection()
            saida.append("ok")
        except Exception as exc:  # pragma: no cover - falha inesperada
            saida.append(exc)

    t = threading.Thread(target=_run)
    t.start()
    t.join()
    assert saida == ["ok"]


# ---------------------------------------------------------------------------
# modelos/usuarios_model.py
# ---------------------------------------------------------------------------


def test_replace_permissions_lista_vazia_remove_tudo():
    from modelos.usuarios_model import (
        add_usuario,
        get_user_permissions,
        grant_permission,
        replace_permissions,
    )
    from nucleo.database import get_conn

    _db()
    add_usuario("perms.vazio", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    grant_permission("perms.vazio", "ponto.view")
    assert get_user_permissions("perms.vazio")

    assert replace_permissions("perms.vazio", []) == []
    with get_conn() as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM usuario_permissoes WHERE username=?",
            ("perms.vazio",),
        ).fetchone()[0]
    assert total == 0


def test_replace_permissions_sem_linha_ignorada(monkeypatch):
    from contextlib import contextmanager

    from modelos import usuarios_model as um
    from nucleo.database import get_conn

    _db()
    um.add_usuario("perms.proxy", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    um.grant_permission("perms.proxy", "ponto.view")

    real = get_conn()

    class _Cursor:
        def __init__(self, lastrowid=None, row=None):
            self.lastrowid = lastrowid
            self._row = row

        def fetchone(self):
            return self._row

    class _Proxy:
        def execute(self, sql, params=()):
            normal = " ".join(str(sql).split())
            if normal.startswith("INSERT OR IGNORE INTO usuario_permissoes"):
                # Simula a colisao que nao insere e devolve lastrowid falsy.
                return _Cursor(lastrowid=None)
            if normal.startswith("SELECT id FROM usuario_permissoes"):
                return _Cursor(row=None)
            return real.execute(sql, params)

        def commit(self):
            return real.commit()

    @contextmanager
    def _fake_get_conn():
        try:
            yield _Proxy()
        except Exception:
            real.rollback()
            raise

    monkeypatch.setattr(um, "get_conn", _fake_get_conn)
    resultado = um.replace_permissions("perms.proxy", ["config.manage"])
    assert resultado == ["config.manage"]

    with contextlib.suppress(Exception):
        real.close()
    with get_conn() as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM usuario_permissoes WHERE username=?",
            ("perms.proxy",),
        ).fetchone()[0]
    # INSERT interceptado nao gravou a permissao e o SELECT vazio pulou o
    # assinador; o efeito observavel e a ausencia de linha.
    assert total == 0


# ---------------------------------------------------------------------------
# servicos/jobs_service.py
# ---------------------------------------------------------------------------


def test_jobs_worker_loop_sem_log_queue_depth(monkeypatch):
    from servicos import jobs_service as js

    _db()
    monkeypatch.setattr(js, "maintenance_status", lambda: {"active": False})

    svc = js.JobsService()
    svc.poll_interval = 0.0
    svc.log_queue_depth = False
    chamadas = {"log": 0, "process": 0}

    def _nao_loga():
        chamadas["log"] += 1

    def _processa():
        chamadas["process"] += 1
        svc._stop_event.set()
        return False

    monkeypatch.setattr(svc, "_log_queue_depth", _nao_loga)
    monkeypatch.setattr(svc, "process_next_job", _processa)
    svc._worker_loop()

    assert svc._stop_event.is_set()
    assert chamadas == {"log": 0, "process": 1}
    assert svc._last_heartbeat is not None


# ---------------------------------------------------------------------------
# servicos/tablet_piloto_service.py e servicos/funcionario_timeline_service.py
# ---------------------------------------------------------------------------


def test_tablet_piloto_listar_batidas_funcionario_invalido():
    from servicos.tablet_piloto_service import listar_batidas

    _db()
    resultado = listar_batidas(limit=10, funcionario_id="abc")
    assert isinstance(resultado, list)


def test_timeline_sem_escopo_retorna_none():
    from nucleo.database import set_current_session
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    set_current_session("admin", "admin", None)
    _db()
    fid = _add_funcionario(nome="Timeline Fora")
    set_current_session("outsider", "padrao", 999999)

    assert FuncionarioTimelineService().obter_timeline_funcionario(fid) is None


# ---------------------------------------------------------------------------
# servicos/banco_horas_service.py
# ---------------------------------------------------------------------------


def test_banco_horas_credito_a_vencer_em_30_dias():
    from nucleo.database import set_current_session
    from servicos.banco_horas_service import add_ajuste, calcular_banco_horas

    _db()
    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="BH A Vencer", banco_horas_ativo=1)
    # Credito de 07/2025 expira em 31/01/2026 (validade padrao de 6 meses):
    # coincide com o as_of do mes de referencia e entra na janela de 30 dias.
    add_ajuste(fid, mes=7, ano=2025, minutos=60, criado_por="admin")

    resultado = calcular_banco_horas(fid, 1, 2026)
    assert resultado["a_vencer_30_dias_min"] == 60
    assert resultado["a_vencer_30_dias_fmt"] == "01:00"


# ---------------------------------------------------------------------------
# servicos/analytics_service.py
# ---------------------------------------------------------------------------


def test_analytics_banco_horas_saldo_negativo():
    from flask import Flask

    from nucleo.database import get_conn, set_current_session
    from servicos.analytics_service import AnalyticsService

    _db()
    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Analytics Neg", banco_horas_ativo=1)
    with get_conn() as conn:
        # Dia util marcado como falta: mensalista CLT acumula faltas de 8h
        # (480 min) sem extras, portanto saldo negativo no banco de horas.
        # mes/ano sao colunas filtradas por get_registros_mes e precisam ser
        # gravadas junto do registro.
        conn.execute(
            """
            INSERT INTO registros_ponto
                (funcionario_id, data, mes, ano, status_dia)
            VALUES (?, '2026-01-05', 1, 2026, 'Falta')
            """,
            (fid,),
        )
        conn.commit()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        resultado = AnalyticsService().obter_banco_horas_analytics(1, 2026)

    itens = resultado["top_saldos"]
    assert itens and itens[0]["funcionario_id"] == fid
    assert itens[0]["saldo_min"] < 0
    assert resultado["saldo_negativo_min"] == -itens[0]["saldo_min"]
    assert resultado["saldo_negativo_min"] > 0


# ---------------------------------------------------------------------------
# rotas/ponto_rotas.py
# ---------------------------------------------------------------------------


def test_ponto_self_adjust_sem_funcionario_na_sessao():
    from flask import session

    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import (
        PONTO_SELF_ADJUST_PERMISSION,
        add_usuario,
        grant_permission,
    )
    from nucleo.time_utils import utc_now_iso

    app, _ = _new_app()
    add_usuario("self.sem_fid", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    # A permissao precisa existir no banco: login_required re-hidrata a sessao
    # a partir de sessoes_ativas e recarrega permissions do banco, descartando
    # o cache injetado apenas no cookie.
    grant_permission("self.sem_fid", PONTO_SELF_ADJUST_PERMISSION)
    fid = _add_funcionario(nome="Ponto Sem Fid")
    payload = {
        "funcionario_id": fid,
        "data": "2026-05-04",
        "entrada1": "08:00",
        "saida1": "17:00",
    }
    with app.test_request_context("/", method="POST", json=payload):
        session.update(
            logged_in=True,
            username="self.sem_fid",
            role="padrao",
            sid=create_session("self.sem_fid"),
            last_activity=utc_now_iso(),
            permissions=[PONTO_SELF_ADJUST_PERMISSION],
        )
        resposta = app.view_functions["api_ponto_post"]()
    # Tem a permissao dedicada, mas o usuario nao tem funcionario vinculado na
    # sessao -> nao e auto-ajuste permitido, cai no gate de lancamento manual.
    assert _status(resposta) == 403
    assert resposta[0].get_json()["code"] == "lancamento_manual_funcionario_negado"


def test_ponto_self_adjust_proprio_ponto_e_salvo():
    from flask import session

    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import (
        PONTO_SELF_ADJUST_PERMISSION,
        add_usuario,
        grant_permission,
    )
    from nucleo.database import get_conn
    from nucleo.time_utils import utc_now_iso

    app, _ = _new_app()
    fid = _add_funcionario(nome="Ponto Proprio")
    add_usuario("self.com_fid", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    grant_permission("self.com_fid", PONTO_SELF_ADJUST_PERMISSION)
    payload = {
        "funcionario_id": fid,
        "data": "2026-05-04",
        "e1": "08:00",
        "s1": "17:00",
        "status_dia": "Trabalho",
        "justificativa_alteracao": "ajuste proprio de teste",
    }
    with app.test_request_context("/", method="POST", json=payload):
        session.update(
            logged_in=True,
            username="self.com_fid",
            role="padrao",
            funcionario_id=fid,
            sid=create_session("self.com_fid", funcionario_id=fid),
            last_activity=utc_now_iso(),
            permissions=[PONTO_SELF_ADJUST_PERMISSION],
        )
        resposta = app.view_functions["api_ponto_post"]()
    assert _status(resposta) == 200
    corpo = resposta.get_json() if hasattr(resposta, "get_json") else resposta[0].get_json()
    assert corpo.get("ok") is True
    with get_conn() as conn:
        row = conn.execute(
            "SELECT entrada1, saida1 FROM registros_ponto "
            "WHERE funcionario_id=? AND data='2026-05-04'",
            (fid,),
        ).fetchone()
    assert row is not None
    assert row["entrada1"] == "08:00:00"
    assert row["saida1"] == "17:00:00"


# ---------------------------------------------------------------------------
# rotas/funcionarios_rotas.py
# ---------------------------------------------------------------------------


def test_portal_funcionario_sem_fid_redireciona_login():
    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import add_usuario

    app, _ = _new_app()
    add_usuario("portal.sem_fid", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    ctx = _push_session(app, "portal.sem_fid", "padrao", None, [])
    try:
        with app.test_request_context("/portal-funcionario"):
            from flask import session

            session.update(
                {
                    "logged_in": True,
                    "username": "portal.sem_fid",
                    "role": "padrao",
                    "sid": create_session("portal.sem_fid"),
                    "last_activity": __import__(
                        "nucleo.time_utils", fromlist=["utc_now_iso"]
                    ).utc_now_iso(),
                }
            )
            resposta = app.view_functions["portal_funcionario"]()
        assert _status(resposta) == 302
        assert "login" in resposta.headers["Location"]
    finally:
        ctx.pop()


def test_avisos_portal_bloqueia_funcionario_do_portal():
    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import add_usuario

    app, _ = _new_app()
    fid = _add_funcionario(nome="Portal Avisos")
    add_usuario("portal.avisos", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    ctx = _push_session(app, "portal.avisos", "padrao", fid, [])
    try:
        with app.test_request_context("/avisos-portal"):
            from flask import session

            session.update(
                {
                    "logged_in": True,
                    "username": "portal.avisos",
                    "role": "padrao",
                    "funcionario_id": fid,
                    "sid": create_session("portal.avisos", funcionario_id=fid),
                    "last_activity": __import__(
                        "nucleo.time_utils", fromlist=["utc_now_iso"]
                    ).utc_now_iso(),
                }
            )
            pagina = app.view_functions["avisos_portal_page"]()
        assert _status(pagina) == 302
        assert "/app/funcionario" in pagina.headers["Location"]
        assert f"fid={fid}" in pagina.headers["Location"]

        with app.test_request_context("/api/avisos-portal", method="GET"):
            from flask import session

            session.update(
                {
                    "logged_in": True,
                    "username": "portal.avisos",
                    "role": "padrao",
                    "funcionario_id": fid,
                    "sid": create_session("portal.avisos", funcionario_id=fid),
                    "last_activity": __import__(
                        "nucleo.time_utils", fromlist=["utc_now_iso"]
                    ).utc_now_iso(),
                }
            )
            api_lista = app.view_functions["api_avisos_portal_admin"]()
        assert _status(api_lista) == 403

        with app.test_request_context("/api/avisos-portal/1", method="DELETE"):
            from flask import session

            session.update(
                {
                    "logged_in": True,
                    "username": "portal.avisos",
                    "role": "padrao",
                    "funcionario_id": fid,
                    "sid": create_session("portal.avisos", funcionario_id=fid),
                    "last_activity": __import__(
                        "nucleo.time_utils", fromlist=["utc_now_iso"]
                    ).utc_now_iso(),
                }
            )
            api_item = app.view_functions["api_avisos_portal_item"](1)
        assert _status(api_item) == 403
    finally:
        ctx.pop()


# ---------------------------------------------------------------------------
# rotas/tablet_rotas.py
# ---------------------------------------------------------------------------


def test_batidas_sem_permissao_tablet_retorna_403():
    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import add_usuario

    app, _ = _new_app()
    add_usuario("tablet.sem_perm", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    ctx = _push_session(app, "tablet.sem_perm", "padrao", None, [])
    try:
        with app.test_request_context("/batidas"):
            from flask import session

            session.update(
                {
                    "logged_in": True,
                    "username": "tablet.sem_perm",
                    "role": "padrao",
                    "sid": create_session("tablet.sem_perm"),
                    "last_activity": __import__(
                        "nucleo.time_utils", fromlist=["utc_now_iso"]
                    ).utc_now_iso(),
                    "permissions": [],
                }
            )
            resposta = app.view_functions["batidas"]()
        assert _status(resposta) == 403
    finally:
        ctx.pop()


# ---------------------------------------------------------------------------
# rotas/config_rotas.py
# ---------------------------------------------------------------------------


def test_full_backup_dir_legacy_com_colisao_nao_move(tmp_path, monkeypatch):
    from rotas import config_rotas as cr

    root = Path(tmp_path)
    legacy = root / "runtime" / "full_backups"
    destino_dir = root / "dados" / "full_backups"
    legacy.mkdir(parents=True)
    destino_dir.mkdir(parents=True)
    nome = "backup_sistema_20260101_000000.tar.gz.aesgcm"
    origem = legacy / nome
    origem.write_bytes(b"legado")
    destino = destino_dir / nome
    destino.write_bytes(b"novo")

    trocar_nas_partes(monkeypatch, cr, "BASE_DIR", root)
    monkeypatch.setattr(
        cr.paths, "data_path", lambda *partes: root / "dados" / Path(*partes)
    )

    resultado = cr._full_backup_dir()
    assert resultado.resolve() == destino_dir.resolve()
    assert origem.exists()
    assert destino.read_bytes() == b"novo"


def test_list_uploaded_backups_ignora_extensao(tmp_path, monkeypatch):
    from rotas import config_rotas as cr

    (tmp_path / "notas.txt").write_text("x", encoding="utf-8")
    (tmp_path / "restore.db").write_bytes(b"db")
    trocar_nas_partes(monkeypatch, cr, "_restore_upload_dir", lambda: tmp_path)

    itens = cr._list_uploaded_backups((".db", ".db.enc"))
    assert [item["filename"] for item in itens] == ["restore.db"]


def test_full_backup_download_non_v1_sem_header(tmp_path, monkeypatch):
    from app import create_app
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user
    from nucleo.time_utils import utc_now_iso
    from rotas import config_rotas as cr
    from tests._cob_helpers import sid_real

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "app.db"))
    init_db()
    with get_conn() as conn:
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='admin'"
        )
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='admin'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()

    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    arquivo = tmp_path / "pacote.tar.gz.aesgcm"
    arquivo.write_bytes(b"PK\x03\x04gap2")
    trocar_nas_partes(monkeypatch, cr, "_resolve_full_backup_package", lambda _name: arquivo)

    sid = sid_real("admin")
    assert sid
    # Chamada direta da view registrada (ja embrulhada por login_required) com
    # sessao admin real; evita depender do roteamento/allowlist de host.
    with app.test_request_context(f"/api/full_backup/download/{arquivo.name}"):
        from flask import session

        session.update(
            logged_in=True,
            username="admin",
            role="admin",
            sid=sid,
            last_activity=utc_now_iso(),
        )
        resposta = app.view_functions["api_full_backup_download"](arquivo.name)
    # Rota fora de /api/v1/ nao deve anunciar X-API-Version no download.
    assert _status(resposta) == 200
    assert "X-API-Version" not in resposta.headers


# ---------------------------------------------------------------------------
# app.py
# ---------------------------------------------------------------------------


def test_app_tailscale_em_proxies_e_force_https(monkeypatch):
    import app as app_module
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "app.db"))
    init_db()

    monkeypatch.setattr(
        app_module,
        "_discover_local_network_hosts",
        lambda: {"127.0.0.1", "::1", "localhost", "100.101.102.103"},
    )
    app_obj = app_module.create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "TRUSTED_HOSTS": None,
        }
    )
    # Em TESTING o create_app forca FORCE_HTTPS=False; reativamos para
    # exercitar o middleware de redirecionamento HTTP->HTTPS com origem publica.
    app_obj.config["FORCE_HTTPS"] = True

    assert "100.101.102.103" in app_obj.config["TRUSTED_PROXY_IPS"]
    cliente = app_obj.test_client()
    resposta = cliente.get(
        "/login",
        base_url="http://localhost",
        environ_base={"REMOTE_ADDR": "8.8.8.8"},
    )
    assert resposta.status_code == 301
    assert resposta.headers["Location"].startswith("https://")


def test_app_discover_hosts_ipv6_publico_nao_entra(monkeypatch):
    import app as app_module

    class _Addr:
        def __init__(self, family, address):
            self.family = family
            self.address = address

    fake = types.ModuleType("psutil")
    fake.net_if_addrs = lambda: {
        "eth0": [_Addr(socket.AF_INET6, "2606:4700::1111")]
    }
    monkeypatch.setitem(sys.modules, "psutil", fake)

    hosts = app_module._discover_local_network_hosts()
    assert "2606:4700::1111" not in hosts
    assert "127.0.0.1" in hosts


# ---------------------------------------------------------------------------
# rotas/ponto_rotas.py - timeout de cookie nao numerico (nucleo/auth.py)
# ---------------------------------------------------------------------------


def test_login_required_timeout_nao_numerico_cai_para_dez():
    from app import create_app
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user
    from nucleo.time_utils import utc_now_iso
    from tests._cob_helpers import sid_real

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "app.db"))
    init_db()
    with get_conn() as conn:
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='admin'"
        )
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='admin'"
            ).fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()

    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SESSION_TIMEOUT_MINUTES": "abc",
        }
    )
    sid = sid_real("admin")
    assert sid
    cliente = app.test_client()
    with cliente.session_transaction() as sessao:
        sessao.update(
            {
                "logged_in": True,
                "username": "admin",
                "role": "admin",
                "sid": sid,
                "last_activity": utc_now_iso(),
            }
        )
    resposta = cliente.get("/configuracoes")
    assert resposta.status_code == 200


# ---------------------------------------------------------------------------
# nucleo/auth.py - sessao do portal expirada por inatividade
# ---------------------------------------------------------------------------


def test_portal_session_expirada_revoga_e_limpa():
    from datetime import UTC

    from flask import Flask, session

    from modelos.sessoes_model import create_session
    from modelos.usuarios_model import add_usuario
    from nucleo.auth import PortalSessionInvalidError, get_validated_portal_funcionario_id
    from nucleo.database import get_conn

    _db()
    fid = _add_funcionario(nome="Portal Expirado")
    add_usuario("portal.expirado", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    sid = create_session("portal.expirado", funcionario_id=fid)

    antigo = (datetime.now(UTC) - timedelta(hours=2)).isoformat(timespec="seconds")
    with get_conn() as conn:
        conn.execute(
            "UPDATE sessoes_ativas SET last_seen_at=? WHERE username=?",
            (antigo, "portal.expirado"),
        )
        conn.commit()

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY="segredo-de-teste",
        FUNCIONARIO_APP_SESSION_TIMEOUT_MINUTES=10,
    )
    with app.test_request_context("/"):
        session.update(
            {
                "logged_in": True,
                "username": "portal.expirado",
                "role": "padrao",
                "funcionario_id": fid,
                "sid": sid,
                "last_activity": datetime.now(UTC).isoformat(),
            }
        )
        with pytest.raises(PortalSessionInvalidError, match="inatividade"):
            get_validated_portal_funcionario_id()
        assert not session.get("logged_in")

    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT revoked_at FROM sessoes_ativas
            WHERE username=? ORDER BY id DESC LIMIT 1
            """,
            ("portal.expirado",),
        ).fetchone()
    assert row is not None and row["revoked_at"]
