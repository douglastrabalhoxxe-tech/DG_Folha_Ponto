"""F2 — PE-04: orçamento de queries no fluxo real de anomalias."""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest

from tests._query_budget import assert_sem_n_mais_1, contar_queries

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _monta_sqlite(n: int, ruim: bool):
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE f(id INTEGER PRIMARY KEY);"
        "CREATE TABLE r(id INTEGER PRIMARY KEY, fid INT, min INT);"
    )
    conn.executemany("INSERT INTO f(id) VALUES (?)", [(index,) for index in range(n)])
    conn.executemany(
        "INSERT INTO r(fid,min) VALUES (?,?)", [(index % n, 5) for index in range(n * 3)]
    )

    def n_mais_1():
        for (fid,) in conn.execute("SELECT id FROM f").fetchall():
            conn.execute("SELECT sum(min) FROM r WHERE fid=?", (fid,)).fetchone()

    def agrupado():
        conn.execute("SELECT fid, sum(min) FROM r GROUP BY fid").fetchall()

    return conn, (n_mais_1 if ruim else agrupado)


def test_agrupado_nao_cresce_com_n():
    assert assert_sem_n_mais_1(lambda n: _monta_sqlite(n, False)) == [1, 1]


def test_n_mais_1_e_detectado():
    with pytest.raises(AssertionError, match="queries crescem com N"):
        assert_sem_n_mais_1(lambda n: _monta_sqlite(n, True))


def _cpf_sintetico(indice: int) -> str:
    digits = [int(char) for char in f"{indice + 1:09d}"]
    for size in (9, 10):
        total = sum(digits[pos] * (size + 1 - pos) for pos in range(size))
        digits.append((total * 10) % 11 % 10)
    return "".join(str(value) for value in digits)


def _medir_anomalias(n: int) -> tuple[int, int]:
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, get_db, init_db, set_db_path_for_testing
    from servicos.analytics_service import AnalyticsService

    temp = Path(tempfile.mkdtemp(prefix=f"f2-query-budget-{n}-"))
    db = temp / "sintetico.db"
    os.environ["FOLHA_PONTO_DB_PATH"] = str(db)
    set_db_path_for_testing(str(db))
    init_db()
    for index in range(n):
        fid = add_funcionario(
            nome=f"Pessoa Sintética {index:03d}",
            cpf=_cpf_sintetico(index),
            cnpj_terc="",
            pix="",
            cargo="Operador",
            valor_hora=50,
            data_admissao="2025-01-01",
            status="Ativo",
            tipo_pagamento="mensal",
            salario_mensal=5000.0,
            carga_horaria_mensal=220,
            carga_horaria=10,
            departamento=f"Setor {index % 3}",
        )
        with get_conn() as conn:
            conn.execute(
                """INSERT INTO registros_ponto
                   (funcionario_id,data,entrada1,saida1,entrada2,saida2,
                    total_horas,status_dia,horas_extras,horas_extras_100)
                   VALUES (?, '2026-01-05', '08:00', '23:00', '12:00', '12:05',
                           6.0, 'Trabalho', 3.0, 0)""",
                (fid,),
            )
            conn.commit()

    app = create_app({"TESTING": True})
    with app.app_context(), contar_queries(get_db()) as statements:
        resultado = AnalyticsService().obter_analise_anomalias(1, 2026)
    return len(statements), len(resultado["anomalias"])


def test_fluxo_real_de_anomalias_nao_tem_n_mais_1():
    pequeno = _medir_anomalias(10)
    grande = _medir_anomalias(100)
    assert pequeno == (5, 10)
    assert grande == (5, 100)
