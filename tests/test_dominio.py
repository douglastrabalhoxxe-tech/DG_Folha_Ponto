import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")


def test_money_as_decimal():
    from nucleo.money import as_decimal

    assert as_decimal(None) == Decimal("0.00")
    assert as_decimal("") == Decimal("0.00")
    assert as_decimal("10,50") == Decimal("10.50")
    assert as_decimal("R$ 1.234,56") == Decimal("1234.56")
    assert as_decimal(10) == Decimal("10.00")
    assert as_decimal(10.005) == Decimal("10.01")
    assert as_decimal(Decimal("3.141")) == Decimal("3.14")


def test_money_as_decimal_invalido():
    from nucleo.money import as_decimal

    try:
        as_decimal("abc")
        raise AssertionError("deveria recusar valor invalido")
    except ValueError:
        pass


def test_money_to_from_cents():
    from nucleo.money import from_cents, legacy_real, to_cents

    assert to_cents("10,50") == 1050
    assert to_cents(None) == 0
    assert from_cents(1050) == Decimal("10.50")
    assert legacy_real(1050) == 10.5


def test_jornada_flags():
    from nucleo.jornada import aplica_horario_fixo, eh_mensalista, tem_cnpj_terceirizado

    assert eh_mensalista({"tipo_pagamento": "mensal"}) is True
    assert eh_mensalista({"tipo_pagamento": "hora"}) is False
    assert eh_mensalista(None) is False
    assert tem_cnpj_terceirizado({"cnpj_terceirizado": "12.345.678/0001-99"}) is True
    assert tem_cnpj_terceirizado({"cnpj_terceirizado": ""}) is False
    assert tem_cnpj_terceirizado(None) is False
    # aplica_horario_fixo = mensalista SEM cnpj de terceirizado (regra real).
    assert aplica_horario_fixo({"tipo_pagamento": "mensal"}) is True
    assert aplica_horario_fixo({"tipo_pagamento": "hora"}) is False
    assert aplica_horario_fixo(
        {"tipo_pagamento": "mensal", "cnpj_terceirizado": "12.345.678/0001-99"}
    ) is False
    assert aplica_horario_fixo(None) is False


def test_api_response_ok_error():
    from flask import Flask

    from nucleo.api_response import api_error, api_ok

    app = Flask(__name__)
    with app.test_request_context("/"):
        r = api_ok({"a": 1})
        assert getattr(r, "status_code", 200) == 200
        e = api_error("cod", "msg", status=400)
        assert getattr(e, "status_code", 400) == 400


def test_time_utils():
    from nucleo.time_utils import local_now, utc_now_iso

    assert isinstance(utc_now_iso(), str)
    assert local_now() is not None


def test_utils_row_to_dict():
    import sqlite3

    from nucleo.utils import row_to_dict, rows_to_list

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE t (a INTEGER, b TEXT)")
    conn.execute("INSERT INTO t VALUES (1, 'x')")
    rows = conn.execute("SELECT * FROM t").fetchall()
    d = row_to_dict(rows[0])
    assert d["a"] == 1 and d["b"] == "x"
    lst = rows_to_list(rows)
    assert isinstance(lst, list) and lst[0]["a"] == 1


def test_maintenance_status():
    from nucleo.maintenance import status

    s = status()
    assert "active" in s


def test_access_scope():
    import sqlite3

    from nucleo.access_scope import can_access_employee, employee_scope_clause, resolve_employee_scope

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE funcionarios (id INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO funcionarios (id) VALUES (1)")
    conn.execute(
        "CREATE TABLE usuarios (username TEXT PRIMARY KEY, role TEXT, funcionario_id INTEGER, profile_key TEXT NOT NULL DEFAULT '')"
    )
    conn.execute("INSERT INTO usuarios VALUES ('admin', 'admin', NULL, '')")
    from nucleo.database import set_current_session

    # Admin tem acesso global; portal sem vinculo NAO acessa outro funcionario.
    set_current_session("admin", "admin", None)
    assert can_access_employee(conn, 1) is True
    set_current_session("portal.sem.vinculo", "padrao", 999)
    assert can_access_employee(conn, 1) is False
    set_current_session(None, None, None)
    clause, params = employee_scope_clause(conn, 1)
    assert isinstance(clause, str)
    assert isinstance(params, list)
    resolve_employee_scope(conn, 1)


def test_path_utils():
    from pathlib import Path

    from nucleo.path_utils import documentacao_root

    root = documentacao_root(Path("/tmp"))
    assert "document" in str(root).lower()
