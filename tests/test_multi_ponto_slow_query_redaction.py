"""Regressões A7 — redação de parâmetros em slow-query.

Somente SQLite em memória, valores sintéticos e stacks fabricados. Nenhum banco,
log operacional ou arquivo de produção é lido/gravado.
"""

from __future__ import annotations

import ast
import builtins
import logging
import os
import traceback

import pytest

from nucleo import database


@pytest.fixture
def conn():
    c = database._LoggingConnection(":memory:")
    c._slow_query_threshold = 0.0
    yield c
    c.close()


def _records(caplog):
    return [r for r in caplog.records if "Slow query detected" in r.getMessage()]


def _ticks(*values, fallback):
    seq = iter(values)

    def fake():
        try:
            return next(seq)
        except StopIteration:
            return fallback

    return fake


def test_param_keys_insert_update_select():
    insert = (
        "INSERT INTO usuarios (username, password, funcionario_id, detalhes) "
        "VALUES (?, ?, ?, ?)"
    )
    assert database._slow_query_param_keys(insert) == [
        "username",
        "password",
        "funcionario_id",
        "detalhes",
    ]
    insert_or = "INSERT OR REPLACE INTO usuarios (username, password) VALUES (?, ?)"
    assert database._slow_query_param_keys(insert_or) == ["username", "password"]

    quoted = 'INSERT INTO t ("username", [password], tbl.detalhes) VALUES (?, ?, ?)'
    assert database._slow_query_param_keys(quoted) == [
        "username",
        "password",
        "detalhes",
    ]

    update = "UPDATE usuarios SET password = ?, funcionario_id = ? WHERE username = ?"
    assert database._slow_query_param_keys(update) == [
        "password",
        "funcionario_id",
        "username",
    ]
    select = "SELECT * FROM usuarios WHERE username = ? AND login = ?"
    assert database._slow_query_param_keys(select) == ["username", "login"]
    assert database._slow_query_param_keys("SELECT 1") == []


@pytest.mark.parametrize(
    "key",
    [
        "username",
        "USERNAME",
        " Username ",
        "login",
        "funcionario_id",
        "funcionario",
        "detalhes",
        "detalhes_json",
        "DETALHES-JSON",
        "password",
        "senha",
        "Authorization",
    ],
)
def test_redact_value_por_chave_sensivel(key):
    original = "valor-sensivel-123"
    assert database._redact_slow_query_value(original, key) == "[REDACTED]"
    assert original == "valor-sensivel-123"


@pytest.mark.parametrize(
    "value",
    [b"abcd", bytearray(b"abcd"), memoryview(b"abcd")],
)
def test_redact_value_bytes(value):
    assert database._redact_slow_query_value(value) == "<4 bytes>"


def test_redact_value_none_e_escalar():
    assert database._redact_slow_query_value(None) is None
    assert database._redact_slow_query_value(42) == 42
    assert database._redact_slow_query_value("Bearer abc123") == "Bearer [REDACTED]"


def test_redact_value_fallback_de_import(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "nucleo.structured_logger":
            raise ImportError("import sintetico indisponivel")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert database._redact_slow_query_value("valor-sem-chave") == "[REDACTED]"


def test_format_params_mapping():
    params = {
        "username": "admin",
        "password": "pw",
        "funcionario_id": 7,
        "detalhes": "texto",
        "detalhes_json": '{"gps": 1}',
        "publico": "visivel",
    }
    resultado = ast.literal_eval(database._format_slow_query_params("", params))
    assert resultado == {
        "username": "[REDACTED]",
        "password": "[REDACTED]",
        "funcionario_id": "[REDACTED]",
        "detalhes": "[REDACTED]",
        "detalhes_json": "[REDACTED]",
        "publico": "visivel",
    }
    assert database._format_slow_query_params("", None) == "None"


def test_format_params_tupla_com_chaves():
    insert = (
        "INSERT INTO usuarios (username, password, funcionario_id, detalhes) "
        "VALUES (?, ?, ?, ?)"
    )
    out = ast.literal_eval(
        database._format_slow_query_params(insert, ("admin", "pw", 7, "texto"))
    )
    assert out == ("[REDACTED]", "[REDACTED]", "[REDACTED]", "[REDACTED]")

    select = "SELECT * FROM usuarios WHERE username = ? AND password = ?"
    out = ast.literal_eval(
        database._format_slow_query_params(select, ("admin", "pw"))
    )
    assert out == ("[REDACTED]", "[REDACTED]")


def test_format_params_tupla_sem_chaves_e_vazia():
    query = "SELECT * FROM t WHERE ? = ?"
    out = ast.literal_eval(
        database._format_slow_query_params(query, ("admin", b"xy"))
    )
    assert out == ("admin", "<2 bytes>")
    assert database._format_slow_query_params(query, ()) == "()"
    assert database._format_slow_query_params("", 42) == "42"


def test_format_params_executemany_amostra_aninhada():
    query = "INSERT INTO usuarios (username, password) VALUES (?, ?)"
    linhas = [("admin", "pw"), ("root", "pw2")]
    out = ast.literal_eval(database._format_slow_query_params(query, linhas))
    assert out == [
        "('[REDACTED]', '[REDACTED]')",
        "('[REDACTED]', '[REDACTED]')",
    ]


def test_get_slow_query_threshold(monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_SLOW_QUERY_MS", "250")
    assert database._get_slow_query_threshold() == 0.25
    monkeypatch.setenv("FOLHA_PONTO_SLOW_QUERY_MS", "invalido")
    assert database._get_slow_query_threshold() == 0.5
    monkeypatch.delenv("FOLHA_PONTO_SLOW_QUERY_MS", raising=False)
    assert database._get_slow_query_threshold() == 0.5


def test_log_slow_query_abaixo_do_limite(conn, caplog):
    conn._slow_query_threshold = 1.0
    with caplog.at_level(logging.WARNING, logger="nucleo.database"):
        conn._log_slow_query(
            "SELECT * FROM usuarios WHERE username = ?", ("admin",), 0.5
        )
    assert _records(caplog) == []


def test_log_slow_query_trunca_e_redige(conn, caplog):
    longa = "SELECT * FROM t WHERE " + ("x" * 600) + " AND username = ?"
    with caplog.at_level(logging.WARNING, logger="nucleo.database"):
        conn._log_slow_query(longa, ("admin",), 1.25)
        conn._log_slow_query("SELECT 1", (), 0.75)
    registros = _records(caplog)
    assert len(registros) == 2
    primeira = registros[0].getMessage()
    assert "... [truncated]" in primeira
    assert "[REDACTED]" in primeira
    assert "admin" not in primeira
    assert "... [truncated]" not in registros[1].getMessage()


def test_log_slow_query_total_sem_sufixo_quando_igual_ou_sem_params(conn, caplog):
    with caplog.at_level(logging.WARNING, logger="nucleo.database"):
        conn._log_slow_query("SELECT 1", ("a",), 1.0, total=1)
        conn._log_slow_query("SELECT 2", None, 1.0, total=99)
    texto = caplog.text
    assert "more" not in texto
    assert "Params: None" in texto


def test_execute_registra_parametros_redigidos(conn, monkeypatch, caplog):
    conn._slow_query_threshold = 10.0
    conn.execute(
        "CREATE TABLE usuarios "
        "(username TEXT, password TEXT, funcionario_id INTEGER, detalhes TEXT)"
    )
    conn._slow_query_threshold = 0.0
    monkeypatch.setattr(database.time, "perf_counter", _ticks(0.0, 2.0, fallback=2.0))

    with caplog.at_level(logging.WARNING, logger="nucleo.database"):
        conn.execute(
            "INSERT INTO usuarios (username, password, funcionario_id, detalhes) "
            "VALUES (?, ?, ?, ?)",
            ("admin", "pw", 7, "texto"),
        )
    texto = caplog.text
    assert texto.count("[REDACTED]") == 4
    assert "admin" not in texto
    assert "pw" not in texto


def test_executemany_registra_amostra_e_total(conn, monkeypatch, caplog):
    conn._slow_query_threshold = 10.0
    conn.execute("CREATE TABLE usuarios (username TEXT, password TEXT)")
    conn._slow_query_threshold = 0.0
    monkeypatch.setattr(database.time, "perf_counter", _ticks(0.0, 3.0, fallback=3.0))

    linhas = [
        ("admin", "pw"),
        ("root", "pw2"),
        ("user", "pw3"),
        ("fourth", "pw4"),
    ]
    with caplog.at_level(logging.WARNING, logger="nucleo.database"):
        conn.executemany(
            "INSERT INTO usuarios (username, password) VALUES (?, ?)", linhas
        )
    texto = caplog.text
    assert " ... +1 more" in texto
    assert texto.count("[REDACTED]") == 6
    assert "admin" not in texto
    assert "pw2" not in texto


def test_log_slow_query_stack_com_backslash(conn, monkeypatch, caplog):
    base = "C:\\proj"
    frames = [
        traceback.FrameSummary(
            os.path.join(base, "nucleo", "database.py"), 10, "execute"
        ),
        traceback.FrameSummary(
            os.path.join("C:\\Python", "sqlite3", "dbapi2.py"), 20, "call"
        ),
        traceback.FrameSummary(
            os.path.join(base, "tests", "test_multi_ponto_slow_query_redaction.py"),
            77,
            "teste",
        ),
        traceback.FrameSummary(
            os.path.join(base, "rotas", "ponto_rotas.py"), 88, "registrar"
        ),
    ]
    monkeypatch.setattr(database.traceback, "extract_stack", lambda: frames)
    with caplog.at_level(logging.WARNING, logger="nucleo.database"):
        conn._log_slow_query("SELECT 1", (), 1.0)
    mensagem = _records(caplog)[0].getMessage()
    assert (
        f'File "{os.path.join(base, "rotas", "ponto_rotas.py")}", '
        "line 88, in registrar"
    ) in mensagem
    assert (
        f'File "{os.path.join(base, "tests", "test_multi_ponto_slow_query_redaction.py")}", '
        "line 77, in teste"
    ) in mensagem
    assert "database.py" not in mensagem
    assert "sqlite3" not in mensagem


def test_log_slow_query_stack_sem_frames_relevantes(conn, monkeypatch, caplog):
    frames = [
        traceback.FrameSummary(
            os.path.join("C:\\proj", "nucleo", "database.py"), 10, "execute"
        ),
        traceback.FrameSummary(
            os.path.join("C:\\Python", "sqlite3", "dbapi2.py"), 20, "call"
        ),
    ]
    monkeypatch.setattr(database.traceback, "extract_stack", lambda: frames)
    with caplog.at_level(logging.WARNING, logger="nucleo.database"):
        conn._log_slow_query("SELECT 1", (), 1.0)
    assert "(stack trace not available)" in _records(caplog)[0].getMessage()


def test_executescript_curto_e_longo(conn, monkeypatch, caplog):
    monkeypatch.setattr(
        database.time,
        "perf_counter",
        _ticks(0.0, 1.0, 2.0, 3.0, fallback=3.0),
    )
    with caplog.at_level(logging.WARNING, logger="nucleo.database"):
        conn.executescript("SELECT 1;")
        conn.executescript("SELECT 1; -- " + ("p" * 300))
    registros = _records(caplog)
    assert len(registros) == 2
    assert "... [truncated]" not in registros[0].getMessage()
    assert "..." in registros[1].getMessage()
