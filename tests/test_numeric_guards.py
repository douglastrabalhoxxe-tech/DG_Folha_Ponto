"""Testes dos triggers de validação numérica (DB-01)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

import pytest

import nucleo.database as database
from nucleo.migrations import _migration_024_numeric_guards


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(":memory:", isolation_level=None)
    connection.execute(
        """
        CREATE TABLE funcionarios(
            id INTEGER PRIMARY KEY,
            valor_hora REAL NOT NULL DEFAULT 0,
            valor_hora_centavos INTEGER NOT NULL DEFAULT 0,
            salario_mensal REAL DEFAULT 0,
            salario_mensal_centavos INTEGER NOT NULL DEFAULT 0,
            carga_horaria REAL DEFAULT 8.0
        )
        """
    )
    # Linha legada inválida: a migração preserva o dado, sem reescrever a tabela.
    connection.execute("INSERT INTO funcionarios(valor_hora) VALUES (-5)")
    connection.execute("BEGIN")
    connection.execute("SAVEPOINT migration_24")
    _migration_024_numeric_guards(connection)
    _migration_024_numeric_guards(connection)  # idempotente dentro do SAVEPOINT
    connection.execute("RELEASE migration_24")
    connection.execute("COMMIT")
    try:
        yield connection
    finally:
        connection.close()


def test_insercao_valida(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        INSERT INTO funcionarios(
            valor_hora, valor_hora_centavos,
            salario_mensal, salario_mensal_centavos, carga_horaria
        ) VALUES (50, 5000, 3200, 320000, 8)
        """
    )
    assert conn.execute("SELECT COUNT(*) FROM funcionarios").fetchone()[0] == 2


@pytest.mark.parametrize("valor", [-1, 1e10])
def test_recusa_valor_hora_fora_da_faixa(
    conn: sqlite3.Connection, valor: float
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="valor numerico fora da faixa"):
        conn.execute("INSERT INTO funcionarios(valor_hora) VALUES (?)", (valor,))


@pytest.mark.parametrize("valor", [-1, 100_000_000_001])
def test_recusa_valor_hora_centavos_fora_da_faixa(
    conn: sqlite3.Connection, valor: int
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="valor numerico fora da faixa"):
        conn.execute(
            "INSERT INTO funcionarios(valor_hora_centavos) VALUES (?)", (valor,)
        )


@pytest.mark.parametrize("valor", [-100, 1e13])
def test_recusa_salario_mensal_fora_da_faixa(
    conn: sqlite3.Connection, valor: float
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="valor numerico fora da faixa"):
        conn.execute("INSERT INTO funcionarios(salario_mensal) VALUES (?)", (valor,))


@pytest.mark.parametrize("valor", [-1, 100_000_000_000_001])
def test_recusa_salario_mensal_centavos_fora_da_faixa(
    conn: sqlite3.Connection, valor: int
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="valor numerico fora da faixa"):
        conn.execute(
            "INSERT INTO funcionarios(salario_mensal_centavos) VALUES (?)", (valor,)
        )


@pytest.mark.parametrize("valor", [0, 25])
def test_recusa_carga_horaria_zero_ou_acima_de_24(
    conn: sqlite3.Connection, valor: int
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="valor numerico fora da faixa"):
        conn.execute("INSERT INTO funcionarios(carga_horaria) VALUES (?)", (valor,))


def test_update_da_propria_coluna_invalida_e_recusado(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="valor_hora: valor fora da faixa"):
        conn.execute("UPDATE funcionarios SET valor_hora = -6 WHERE id = 1")
    assert conn.execute(
        "SELECT valor_hora FROM funcionarios WHERE id = 1"
    ).fetchone()[0] == -5


def test_linha_legada_invalida_nao_bloqueia_update_de_outra_coluna(
    conn: sqlite3.Connection,
) -> None:
    # A linha legada tem valor_hora=-5, mas editar outra coluna não revalida esse
    # campo antigo. Apenas o UPDATE da própria coluna inválida é bloqueado.
    conn.execute("UPDATE funcionarios SET salario_mensal = 4000 WHERE id = 1")
    assert conn.execute(
        "SELECT salario_mensal FROM funcionarios WHERE id = 1"
    ).fetchone()[0] == 4000


def test_init_db_real_aplica_triggers_e_bookkeeping(tmp_path) -> None:
    """Prova de integração com o runner real, usando exclusivamente banco novo."""
    database.set_db_path_for_testing(str(tmp_path / "numeric-guards.db"))
    database.init_db()
    database.init_db()  # migração 24 e CREATE TRIGGER IF NOT EXISTS são idempotentes

    with database.get_conn() as connection:
        version = connection.execute(
            "SELECT name FROM schema_migrations WHERE version = 24"
        ).fetchone()
        assert version is not None
        assert version[0] == "numeric_guards"

        triggers = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                "AND tbl_name = 'funcionarios'"
            ).fetchall()
        }
        assert triggers == {
            "trg_funcionarios_chk_ins",
            "trg_funcionarios_chk_upd_valor_hora",
            "trg_funcionarios_chk_upd_valor_hora_centavos",
            "trg_funcionarios_chk_upd_salario_mensal",
            "trg_funcionarios_chk_upd_salario_mensal_centavos",
            "trg_funcionarios_chk_upd_carga_horaria",
        }

        connection.execute(
            "INSERT INTO funcionarios(nome, cargo, valor_hora, valor_hora_centavos) "
            "VALUES ('Pessoa Sintetica', 'Teste', 30, 3000)"
        )
        funcionario_id = connection.execute("SELECT MAX(id) FROM funcionarios").fetchone()[0]
        with pytest.raises(sqlite3.IntegrityError, match="valor_hora_centavos"):
            connection.execute(
                "UPDATE funcionarios SET valor_hora_centavos = -1 WHERE id = ?",
                (funcionario_id,),
            )
        assert connection.execute(
            "SELECT valor_hora_centavos FROM funcionarios WHERE id = ?",
            (funcionario_id,),
        ).fetchone()[0] == 3000
