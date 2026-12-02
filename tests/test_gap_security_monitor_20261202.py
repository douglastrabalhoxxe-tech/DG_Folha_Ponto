"""Fechamento de lacunas de cobertura de ``servicos/security_monitor.py`` (2026-12-02).

Cobre os ramos ainda abertos com cenarios reais ou doubles de conexao/IO:

* ``_env_float``/``_env_int`` com valor invalido; ``_clamp_sample_rate`` com
  nao-numerico/NaN/inf/negativo/maior-que-1; ``_deterministic_sample`` com
  rate 0; ``_current_db_key`` com falha de ``get_current_db_path``;
* ``reset_scan_state`` com e sem chave de base;
* ``_scan_table`` incremental completo (linhas novas + amostra + boundary),
  checkpoint com tipos invalidos, full periodico, erros de SQLite no probe,
  no corpo e no fingerprint (full -> ``_ScanUnavailable``, incremental ->
  ``_IncrementalFallback``);
* ``scan_integrity_violations`` com modo desconhecido (fallback full) e com
  estado incremental corrompido (fallback full apos ``_IncrementalFallback``);
* ``maybe_scan(background=True)`` inicia a thread daemon e retorna [].

Nenhum pragma ou afrouxamento.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


def _mem_conn():
    """Conexao :memory: com a tabela minima usada pelo scanner (id + carimbo)."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE registros_ponto (id INTEGER PRIMARY KEY, funcionario_id INTEGER, "
        "data TEXT, status TEXT, integridade_atualizada_em TEXT)"
    )
    conn.commit()
    return conn


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows


class _ScriptedConn:
    """Double de conexao: cada chamada a ``execute`` segue o proximo passo do script.

    Passos: ("rows", [...]) devolve linhas; ("raise", exc) levanta o erro.
    """

    def __init__(self, steps):
        self.steps = list(steps)
        self.queries = []

    def execute(self, sql, params=()):
        self.queries.append(sql)
        step = self.steps.pop(0) if self.steps else ("rows", [])
        kind, payload = step
        if kind == "raise":
            raise payload
        return _FakeCursor(payload)


_OK_VERIFY = lambda row: {"status": "ok"}  # noqa: E731
_OK_BUILD = lambda row, status: {"id": row["id"]}  # noqa: E731


# ---------------------------------------------------------------------------
# helpers puros
# ---------------------------------------------------------------------------


def test_env_float_valor_invalido_retorna_default(monkeypatch):
    from servicos.security_monitor import _env_float

    monkeypatch.setenv("FOLHA_PONTO_TESTE_FLOAT_INVALIDO", "abc")
    assert _env_float("FOLHA_PONTO_TESTE_FLOAT_INVALIDO", 1.5) == 1.5


def test_env_int_valor_invalido_retorna_default(monkeypatch):
    from servicos.security_monitor import _env_int

    monkeypatch.setenv("FOLHA_PONTO_TESTE_INT_INVALIDO", "1.5.2")
    assert _env_int("FOLHA_PONTO_TESTE_INT_INVALIDO", 7) == 7


def test_clamp_sample_rate_caminhos_de_falha_fechada():
    from servicos.security_monitor import _clamp_sample_rate

    assert _clamp_sample_rate("nao-numero") == 1.0
    assert _clamp_sample_rate(None) == 1.0
    assert _clamp_sample_rate(float("nan")) == 1.0
    assert _clamp_sample_rate(float("inf")) == 1.0
    assert _clamp_sample_rate(-0.5) == 0.0
    assert _clamp_sample_rate(2.5) == 1.0
    assert _clamp_sample_rate(0.25) == 0.25


def test_deterministic_sample_rate_zero_retorna_vazio():
    from servicos.security_monitor import _deterministic_sample

    assert _deterministic_sample([1, 2, 3], 0.0, 0) == []
    assert _deterministic_sample([1, 2, 3], 1.0, 0) == [1, 2, 3]
    assert _deterministic_sample([], 0.5, 0) == []


def test_current_db_key_com_falha_retorna_vazio(monkeypatch):
    import servicos.security_monitor as sm

    def _boom():
        raise RuntimeError("sem caminho")

    monkeypatch.setattr(sm, "get_current_db_path", _boom)
    assert sm.SecurityMonitor._current_db_key() == ""


def test_reset_scan_state_com_chave_remove_somente_ela():
    from servicos.security_monitor import SecurityMonitor

    SecurityMonitor._scan_state["base-a"] = {"t": {"last_id": 1}}
    SecurityMonitor._scan_state["base-b"] = {"t": {"last_id": 2}}
    SecurityMonitor.reset_scan_state("base-a")
    assert "base-a" not in SecurityMonitor._scan_state
    assert "base-b" in SecurityMonitor._scan_state
    SecurityMonitor.reset_scan_state()
    assert SecurityMonitor._scan_state == {}


# ---------------------------------------------------------------------------
# _scan_table: ramos de erro e incremental completo
# ---------------------------------------------------------------------------


def test_scan_table_probe_falha_incremental_gera_fallback():
    from servicos.security_monitor import SecurityMonitor, _IncrementalFallback

    conn = _ScriptedConn([("raise", sqlite3.Error("probe quebrado"))])
    with pytest.raises(_IncrementalFallback):
        SecurityMonitor._scan_table(
            conn, "registros_ponto", _OK_VERIFY, _OK_BUILD,
            checkpoint={"last_id": 0}, full=False, rate=1.0, now=100.0,
        )


def test_scan_table_corpo_falha_full_gera_unavailable():
    from servicos.security_monitor import SecurityMonitor, _ScanUnavailable

    probe = [{"n": 0, "max_id": 0}]
    conn = _ScriptedConn([("rows", probe), ("raise", sqlite3.Error("corpo quebrado"))])
    with pytest.raises(_ScanUnavailable):
        SecurityMonitor._scan_table(
            conn, "registros_ponto", _OK_VERIFY, _OK_BUILD,
            checkpoint=None, full=True, rate=1.0, now=100.0,
        )


def test_scan_table_corpo_falha_incremental_gera_fallback():
    from servicos.security_monitor import SecurityMonitor, _IncrementalFallback

    probe = [{"n": 2, "max_id": 2}]
    conn = _ScriptedConn([
        ("rows", probe),                                        # probe
        ("rows", [dict(n=2, max_id=2, max_updated="")]),        # fingerprint da regiao
        ("raise", sqlite3.Error("new rows quebrado")),
    ])
    with pytest.raises(_IncrementalFallback):
        SecurityMonitor._scan_table(
            conn, "registros_ponto", _OK_VERIFY, _OK_BUILD,
            checkpoint={"last_id": 1, "count": 2, "max_id": 2, "fingerprint": ""},
            full=False, rate=1.0, now=100.0,
        )


def test_scan_table_fingerprint_final_falha(monkeypatch):
    from servicos.security_monitor import SecurityMonitor, _IncrementalFallback, _ScanUnavailable

    probe = [{"n": 1, "max_id": 1}]
    # full: probe ok, SELECT * ok, fingerprint final falha -> _ScanUnavailable
    conn_full = _ScriptedConn([
        ("rows", probe),
        ("rows", []),
        ("raise", sqlite3.Error("fingerprint quebrado")),
    ])
    with pytest.raises(_ScanUnavailable):
        SecurityMonitor._scan_table(
            conn_full, "registros_ponto", _OK_VERIFY, _OK_BUILD,
            checkpoint=None, full=True, rate=1.0, now=100.0,
        )

    # incremental: fingerprint de regiao ok, new rows ok, ids ok, sample vazio,
    # fingerprint final falha -> _IncrementalFallback
    conn_inc = _ScriptedConn([
        ("rows", probe),
        ("rows", [dict(n=1, max_id=1, max_updated="")]),   # fingerprint regiao (last_id=1)
        ("rows", []),                                       # new rows id > 1
        ("rows", [(1,)]),                                   # ids <= 1 (acesso por indice r[0])
        ("raise", sqlite3.Error("fingerprint final quebrado")),  # fingerprint final (rate 0 -> sem fetch_by_ids)
    ])
    with pytest.raises(_IncrementalFallback):
        SecurityMonitor._scan_table(
            conn_inc, "registros_ponto", _OK_VERIFY, _OK_BUILD,
            checkpoint={"last_id": 1, "count": 1, "max_id": 1, "fingerprint": "1:1:"},
            full=False, rate=0.0, now=100.0,
        )


def test_scan_table_checkpoint_com_tipos_invalidos_gera_fallback():
    from servicos.security_monitor import SecurityMonitor, _IncrementalFallback

    conn = _ScriptedConn([("rows", [{"n": 1, "max_id": 1}])])
    with pytest.raises(_IncrementalFallback):
        SecurityMonitor._scan_table(
            conn, "registros_ponto", _OK_VERIFY, _OK_BUILD,
            checkpoint={"last_id": "abc"}, full=False, rate=1.0, now=100.0,
        )


def test_scan_table_checkpoint_inconsistente_vira_full():
    from servicos.security_monitor import SecurityMonitor

    conn = _mem_conn()
    conn.execute(
        "INSERT INTO registros_ponto (id, funcionario_id, data, status, integridade_atualizada_em) "
        "VALUES (1, 1, '2026-01-05', 'Trabalho', '2026-01-05T08:00:00')"
    )
    conn.commit()
    # checkpoint diz last_id=5, mas a tabela so tem id ate 2 -> inconsistente -> full
    checkpoint = {
        "last_id": 5, "count": 1, "max_id": 5, "scans_since_full": 3,
        "scan_count": 3, "rotation": 0, "last_full_scan": 100.0, "fingerprint": "",
    }
    violations, state = SecurityMonitor._scan_table(
        conn, "registros_ponto", _OK_VERIFY, _OK_BUILD,
        checkpoint=checkpoint, full=False, rate=1.0, now=100.0,
    )
    assert violations == []
    assert state["scans_since_full"] == 0  # recomposto como full
    assert state["last_id"] == 1


def test_scan_table_full_periodico_por_contador(monkeypatch):
    from servicos.security_monitor import SecurityMonitor

    monkeypatch.setattr(SecurityMonitor, "FULL_SCAN_EVERY_SCANS", 2)
    monkeypatch.setattr(SecurityMonitor, "FULL_SCAN_INTERVAL_SECONDS", 0.0)
    conn = _mem_conn()
    conn.execute(
        "INSERT INTO registros_ponto (id, funcionario_id, data, status, integridade_atualizada_em) "
        "VALUES (1, 1, '2026-01-05', 'Trabalho', '2026-01-05T08:00:00')"
    )
    conn.commit()
    checkpoint = {
        "last_id": 1, "count": 1, "max_id": 1, "scans_since_full": 5,
        "scan_count": 5, "rotation": 0, "last_full_scan": 0.0, "fingerprint": "",
    }
    violations, state = SecurityMonitor._scan_table(
        conn, "registros_ponto", _OK_VERIFY, _OK_BUILD,
        checkpoint=checkpoint, full=False, rate=1.0, now=100.0,
    )
    assert violations == []
    # full periodico disparado: estado recomposto como full.
    assert state["scans_since_full"] == 0
    assert state["last_full_scan"] == 100.0


def test_scan_table_incremental_com_linhas_novas_avanca_boundary():
    from servicos.security_monitor import SecurityMonitor

    conn = _mem_conn()
    for i in (1, 2, 3):
        conn.execute(
            "INSERT INTO registros_ponto (id, funcionario_id, data, status, integridade_atualizada_em) "
            "VALUES (?, 1, '2026-01-05', 'Trabalho', '2026-01-05T08:00:00')",
            (i,),
        )
    conn.commit()
    checkpoint = {
        "last_id": 1, "count": 1, "max_id": 1, "scans_since_full": 0,
        "scan_count": 0, "rotation": 0, "last_full_scan": 100.0, "fingerprint": "",
    }
    violations, state = SecurityMonitor._scan_table(
        conn, "registros_ponto", _OK_VERIFY, _OK_BUILD,
        checkpoint=checkpoint, full=False, rate=0.5, now=100.0,
    )
    assert violations == []
    # boundary avancou incluindo as linhas novas (id 3).
    assert state["last_id"] == 3
    assert state["max_id"] == 3
    assert state["scans_since_full"] == 1
    assert state["rotation"] == 1


# ---------------------------------------------------------------------------
# API publica: modo desconhecido e fallback apos estado incremental corrompido
# ---------------------------------------------------------------------------


def test_scan_violations_modo_desconhecido_faz_full():
    _db()
    from nucleo.database import get_current_db_path
    from servicos.security_monitor import SecurityMonitor

    db_key = get_current_db_path()
    SecurityMonitor.reset_scan_state(db_key)
    alerts = SecurityMonitor.scan_integrity_violations(mode="modo-inexistente")
    assert isinstance(alerts, list)
    # modo desconhecido -> full: checkpoint populado com scans_since_full=0
    state = SecurityMonitor._scan_state[db_key]["registros_ponto"]
    assert state["scans_since_full"] == 0
    SecurityMonitor.reset_scan_state()


def test_scan_violations_fallback_full_apos_estado_incremental_corrompido():
    _db()
    from nucleo.database import get_current_db_path
    from servicos.security_monitor import SecurityMonitor

    db_key = get_current_db_path()
    SecurityMonitor.reset_scan_state(db_key)
    # um full inicial cria checkpoint saudavel
    SecurityMonitor.scan_integrity_violations(mode="full")
    # corrompe o checkpoint de uma tabela: tipos invalidos -> _IncrementalFallback
    SecurityMonitor._scan_state[db_key]["registros_ponto"]["last_id"] = "corrompido"
    alerts = SecurityMonitor.scan_integrity_violations(mode="incremental")
    assert isinstance(alerts, list)
    # apos o fallback full, o checkpoint volta a ser saudavel
    state = SecurityMonitor._scan_state[db_key]["registros_ponto"]
    assert isinstance(state["last_id"], int)
    assert state["scans_since_full"] == 0
    SecurityMonitor.reset_scan_state()


# ---------------------------------------------------------------------------
# maybe_scan(background=True)
# ---------------------------------------------------------------------------


def test_maybe_scan_background_inicia_thread_e_retorna_vazio(monkeypatch):
    _db()
    from app import create_app
    from servicos.security_monitor import SecurityMonitor

    a = create_app({"TESTING": True})
    SecurityMonitor.reset_scan_state()

    chamadas = []

    def _record(*args, **kwargs):
        chamadas.append((args, kwargs))
        return [1]

    monkeypatch.setattr(
        SecurityMonitor, "scan_integrity_violations", staticmethod(_record)
    )

    resultado = SecurityMonitor.maybe_scan(a, 0, background=True, mode="full")
    assert resultado == []
    thread = SecurityMonitor._scan_thread
    assert thread is not None
    assert thread.name == SecurityMonitor.BACKGROUND_THREAD_NAME
    assert thread.daemon is True
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert len(chamadas) == 1
    assert chamadas[0][1].get("mode") == "full"
    SecurityMonitor.reset_scan_state()


def test_maybe_scan_background_engole_excecao_e_log(monkeypatch, caplog):
    _db()
    from app import create_app
    from servicos.security_monitor import SecurityMonitor

    a = create_app({"TESTING": True})
    SecurityMonitor.reset_scan_state()

    def _boom(*args, **kwargs):
        raise RuntimeError("falha sintetica no scan background")

    monkeypatch.setattr(SecurityMonitor, "scan_integrity_violations", staticmethod(_boom))

    with caplog.at_level("ERROR", logger="servicos.security_monitor"):
        resultado = SecurityMonitor.maybe_scan(a, 0, background=True, mode="full")
    assert resultado == []
    thread = SecurityMonitor._scan_thread
    assert thread is not None
    thread.join(timeout=10)
    assert not thread.is_alive()  # a excecao foi engolida e logada, nao propagou
    assert any("falhou" in rec.message for rec in caplog.records)
    SecurityMonitor.reset_scan_state()
