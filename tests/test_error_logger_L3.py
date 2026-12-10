"""L3 — except amplo em servicos/rotas grava log detalhado sem mudar resposta.

Cada teste exercita o codigo REAL do ponto instrumentado (sem reimplementar o
log) e verifica: (1) uma linha em logs/erros.jsonl com stack/where/contexto,
(2) o retorno/comportamento ao usuario identico ao de antes.
"""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

import pytest


@pytest.fixture
def log_dir(tmp_path, monkeypatch):
    d = str(tmp_path / "logs")
    monkeypatch.setenv("FOLHA_PONTO_LOG_DIR", d)
    import nucleo.error_logger as el

    monkeypatch.setattr(el, "_loggers", {})
    return d


def _registros(log_dir, etapa=None):
    path = os.path.join(log_dir, "erros.jsonl")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        linhas = [ln for ln in fh.read().splitlines() if ln.strip()]
    import json

    saida = [json.loads(ln) for ln in linhas]
    if etapa is None:
        return saida
    return [r for r in saida if (r.get("contexto") or {}).get("etapa") == etapa]


def _db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return d


def _func_sintetico():
    return [
        {
            "id": 1,
            "nome": "Sintetico",
            "banco_horas_ativo": 1,
            "ativo": 1,
        }
    ]


# ============================================================================
# servicos/backup_service.py — _fernet devolve None e registra o erro
# ============================================================================

def test_backup_fernet_invalido_grava_log(log_dir, monkeypatch):
    import servicos.backup_service as bs

    monkeypatch.setattr(bs, "_backup_secret", lambda: "nao-e-uma-chave-valida")
    assert bs._fernet() is None
    recs = _registros(log_dir, "fernet")
    assert len(recs) == 1
    assert recs[0]["exc_type"] in {"ValueError", "TypeError", "Exception"}
    assert "Traceback" in recs[0]["stack"]
    assert recs[0]["contexto"]["origem"] == "backup_service"


# ============================================================================
# servicos/monitoring_service.py — probe do banco degrada para inacessivel
# ============================================================================

def test_monitoring_probe_banco_grava_log(log_dir, monkeypatch):
    _db()
    from servicos import monitoring_service as ms

    class _ConnRuim:
        def execute(self, *a, **k):
            raise sqlite3.OperationalError("banco sintetico fechado")

        def __enter__(self):
            return self

        def __exit__(self, *a, **k):
            return False

    monkeypatch.setattr(ms, "get_current_db_path", lambda: "C:/nao/existe.db")
    monkeypatch.setattr(ms, "get_conn", lambda: _ConnRuim())

    assert ms.build_operational_readiness_snapshot() is not None
    recs = _registros(log_dir, "probe_banco")
    assert recs, "falha da probe do banco deveria gerar log detalhado"
    assert recs[0]["exc_type"] == "OperationalError"
    assert recs[0]["contexto"]["origem"] == "monitoring"
    assert "Traceback" in recs[0]["stack"]


# ============================================================================
# servicos/clima_mes_service.py — falha por funcionario nao interrompe o mes
# ============================================================================

def test_clima_mes_build_ponto_days_falha_grava_log(log_dir, monkeypatch):
    _db()
    from servicos import clima_mes_service as cms

    monkeypatch.setattr(cms, "get_funcionarios", lambda **k: _func_sintetico())
    monkeypatch.setattr(
        cms, "build_ponto_pendencias", lambda *a, **k: {"pendencias": []}
    )
    monkeypatch.setattr(
        cms, "listar_status_aceites_espelho",
        lambda *a, **k: {"resumo": obter_resumo_vazio()},
    )
    monkeypatch.setattr(cms, "contagem_abertas", lambda **k: 0)

    def _boom(*a, **k):
        raise RuntimeError("ponto sintetico indisponivel")

    monkeypatch.setattr(cms.ponto_service, "build_ponto_days", _boom)

    resumo = cms.obter_clima_mes(12, 2026)
    assert resumo["periodo"]["mes"] == 12
    recs = _registros(log_dir, "build_ponto_days")
    assert len(recs) == 1
    assert "ponto sintetico indisponivel" in recs[0]["message"]
    assert "Traceback" in recs[0]["stack"]
    assert recs[0]["contexto"]["origem"] == "clima_mes"


def obter_resumo_vazio():
    return {"obrigatorios": 0, "assinados": 0, "pendentes": 0, "desatualizados": 0}


def test_clima_mes_banco_horas_falha_grava_log(log_dir, monkeypatch):
    _db()
    from servicos import clima_mes_service as cms

    monkeypatch.setattr(cms, "get_funcionarios", lambda **k: _func_sintetico())
    monkeypatch.setattr(cms, "build_ponto_pendencias", lambda *a, **k: {"pendencias": []})
    monkeypatch.setattr(
        cms, "listar_status_aceites_espelho",
        lambda *a, **k: {"resumo": obter_resumo_vazio()},
    )
    monkeypatch.setattr(cms, "contagem_abertas", lambda **k: 0)
    monkeypatch.setattr(cms.ponto_service, "build_ponto_days", lambda *a, **k: [])

    def _boom(*a, **k):
        raise RuntimeError("banco de horas sintetico")

    monkeypatch.setattr(cms, "calcular_banco_horas", _boom)

    resumo = cms.obter_clima_mes(12, 2026)
    # politica consultada antes do loop: o valor de falha permanece 0
    assert resumo["periodo"]["mes"] == 12
    recs = _registros(log_dir, "banco_horas")
    assert len(recs) == 1
    assert "banco de horas sintetico" in recs[0]["message"]


# ============================================================================
# servicos/system_events_service.py — payload nao serializavel vira {}
# ============================================================================

def test_system_events_payload_invalido_grava_log(log_dir, monkeypatch):
    from servicos import system_events_service as ses

    class _NaoSerializavel:
        pass

    event_id = ses.emit_event(
        "sintetico_l3",
        payload={"objeto": _NaoSerializavel()},
    )
    assert event_id >= 0
    recs = _registros(log_dir, "payload_json")
    assert len(recs) == 1
    assert recs[0]["exc_type"] in {"TypeError", "ValueError"}
    assert recs[0]["contexto"]["origem"] == "system_events"


# ============================================================================
# servicos/funcionario_timeline_service.py
# ============================================================================

def test_timeline_column_exists_grava_log(log_dir):
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    svc = FuncionarioTimelineService()

    class _ConnRuim:
        def execute(self, *a, **k):
            raise sqlite3.OperationalError("tabela sintetica inexistente")

    assert svc._column_exists(_ConnRuim(), "funcionarios", "nome") is False
    recs = _registros(log_dir, "column_exists")
    assert len(recs) == 1
    assert recs[0]["exc_type"] == "OperationalError"


def test_timeline_eventos_tablet_grava_log(log_dir, monkeypatch):
    from datetime import date

    from servicos import funcionario_timeline_service as fts

    def _boom(*a, **k):
        raise RuntimeError("tablet sintetico indisponivel")

    monkeypatch.setattr(fts, "get_tablet_conn", _boom)

    svc = fts.FuncionarioTimelineService()
    svc._adicionar_eventos_tablet([], 1, date(2026, 1, 1), date(2026, 1, 31))
    recs = _registros(log_dir, "eventos_tablet")
    assert len(recs) == 1
    assert "tablet sintetico indisponivel" in recs[0]["message"]
    assert recs[0]["contexto"]["origem"] == "timeline"


# ============================================================================
# servicos/security_monitor.py — chave do banco indecifravel vira ""
# ============================================================================

def test_security_monitor_db_key_grava_log(log_dir, monkeypatch):
    from servicos import security_monitor as sm

    monkeypatch.setattr(sm, "get_current_db_path", lambda: (_ for _ in ()).throw(RuntimeError("db sintetico")))

    assert sm.SecurityMonitor._current_db_key() == ""
    recs = _registros(log_dir, "db_key")
    assert len(recs) == 1
    assert recs[0]["exc_type"] == "RuntimeError"
    assert recs[0]["contexto"]["origem"] == "security_monitor"


# ============================================================================
# servicos/analytics_profitability.py — codigo duplicado continua recusado
# ============================================================================

def test_profitability_cliente_duplicado_grava_log(log_dir, monkeypatch):
    _db()
    from servicos import analytics_profitability as ap

    primeiro = ap.salvar_cliente({"nome": "Cliente Sintetico L3", "codigo": "L3UNICO"})
    assert primeiro
    with pytest.raises(Exception):
        ap.salvar_cliente({"nome": "Cliente Sintetico L3", "codigo": "L3UNICO"})

    recs = _registros(log_dir, "criar_cliente")
    assert recs
    assert recs[0]["contexto"]["origem"] == "analytics_profitability"
    assert recs[0]["exc_type"] == "IntegrityError"
    assert "Traceback" in recs[0]["stack"]
    assert "database.py" in recs[0]["where"]


# ============================================================================
# servicos/cache_service.py — mascara URL mesmo com valor absurdo
# ============================================================================

def test_cache_safe_url_invalida_grava_log(log_dir):
    from servicos.cache_service import CacheManager

    class _UrlRuim:
        def __str__(self):
            raise RuntimeError("url sintetica irrepresentavel")

    resultado = CacheManager._safe_url(_UrlRuim())
    assert "redis" in resultado
    recs = _registros(log_dir, "mascara_url")
    assert len(recs) == 1
    assert recs[0]["exc_type"] == "RuntimeError"
    assert recs[0]["contexto"]["origem"] == "cache"


# ============================================================================
# servicos/fechamento_guiado_service.py — ramos de consulta degeneram
# ============================================================================

def test_fechamento_guiado_contestacoes_grava_log(log_dir):
    from servicos import fechamento_guiado_service as fg

    class _ConnRuim:
        def execute(self, *a, **k):
            raise RuntimeError("consulta sintetica quebrada")

    total = fg._count_contestacoes_abertas(_ConnRuim(), 12, 2026)
    assert total == 0
    recs = _registros(log_dir, "contestacoes")
    assert len(recs) == 1
    assert "consulta sintetica quebrada" in recs[0]["message"]
    assert recs[0]["contexto"]["origem"] == "fechamento_guiado"