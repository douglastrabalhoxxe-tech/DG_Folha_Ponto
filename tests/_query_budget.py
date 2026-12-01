"""PE-04: contagem de SQL e orçamento contra N+1, apenas para testes."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager

WRITE_PREFIXES = {"SELECT", "INSERT", "UPDATE", "DELETE"}


@contextmanager
def contar_queries(conn: sqlite3.Connection) -> Iterator[list[str]]:
    """Conta SELECT/INSERT/UPDATE/DELETE executados durante o bloco."""
    statements: list[str] = []

    def record(sql: str) -> None:
        if sql.lstrip()[:6].upper() in WRITE_PREFIXES:
            statements.append(sql)

    conn.set_trace_callback(record)
    try:
        yield statements
    finally:
        conn.set_trace_callback(None)


def assert_sem_n_mais_1(
    fn_factory: Callable[[int], tuple[sqlite3.Connection, Callable[[], object]]],
    tamanhos: tuple[int, int] = (10, 100),
    tolerancia: int = 2,
) -> list[int]:
    """Exige que a quantidade de queries não cresça com N além da tolerância."""
    contagens: list[int] = []
    for tamanho in tamanhos:
        conn, executar = fn_factory(tamanho)
        with contar_queries(conn) as statements:
            executar()
        contagens.append(len(statements))
    aumento = contagens[1] - contagens[0]
    assert aumento <= tolerancia, (
        f"queries crescem com N: {dict(zip(tamanhos, contagens, strict=False))}"
    )
    return contagens
