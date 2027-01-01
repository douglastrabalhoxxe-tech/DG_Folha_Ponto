"""Pessoas e lancamentos sinteticos para os testes da folha de pagamento."""

from __future__ import annotations

import itertools

import pytest

from modelos.funcionarios_model import add_funcionario
from modelos.ponto_model import upsert_registro
from modelos.vales_model import add_vale
from nucleo.database import get_conn, set_current_session
from servicos.folha import cadastro, configuracao, registro
from servicos.ponto_service import calcular_mensalista_dia

_numero = itertools.count(100)


@pytest.fixture
def folha_db(tmp_path):
    from modelos.feriados_model import _feriados_cache
    from nucleo import database

    anterior = database._active_db_path
    database.set_db_path_for_testing(str(tmp_path / "folha.db"))
    database.init_db()
    sql("DELETE FROM feriados")
    _feriados_cache.clear()
    set_current_session("admin", "admin", None)
    yield
    set_current_session(None, None, None)
    database._active_db_path = anterior
    _feriados_cache.clear()


def sql(comando, *valores):
    with get_conn() as conn:
        cursor = conn.execute(comando, valores)
        conn.commit()
        return cursor.lastrowid


def feriado(data):
    from modelos.feriados_model import _feriados_cache

    sql("INSERT INTO feriados (data, descricao) VALUES (?, 'Feriado sintetico')", data)
    _feriados_cache.clear()


def _cpf():
    """CPF sintetico valido, diferente a cada pessoa."""
    nove = [int(c) for c in f"{next(_numero):09d}"]
    for tamanho in (10, 11):
        resto = sum(d * (tamanho - i) for i, d in enumerate(nove)) * 10 % 11
        nove.append(resto % 10)
    return "".join(map(str, nove))


def pessoa(salario=3000.0, admissao="2025-01-10", cnpj="", nome="Pessoa Ficticia"):
    return add_funcionario(nome, _cpf(), cnpj, "", "Auxiliar", 0, admissao, "Ativo",
                           tipo_pagamento="mensal", salario_mensal=salario, carga_horaria=8)


def clt(salario="3000,00", admissao="2025-01-10", banco=False, nome="Pessoa Ficticia", **ficha):
    fid = pessoa(float((salario or "0").replace(",", ".")), admissao, nome=nome)
    dados = {"clt": "1", "categoria": "101", "matricula": "1", "cbo": "", **ficha}
    cadastro.salvar_ficha(fid, dados, usuario="u")
    if salario:
        cadastro.registrar_salario(
            fid, {"vigencia": admissao, "valor": salario, "motivo": "admissao"}, usuario="u"
        )
    if banco:
        sql("UPDATE funcionarios SET banco_horas_ativo=1 WHERE id=?", fid)
    return fid


def dia(fid, data, *batidas, status="Trabalho"):
    from modelos.funcionarios_model import get_funcionario

    horas = [*batidas, *[""] * (6 - len(batidas))]
    func = dict(get_funcionario(fid, force_all=True))
    conta = calcular_mensalista_dia(func, data, *horas, status)
    upsert_registro(fid, data, *horas, status, conta["extras_50_min"] / 60, conta["extras_100_min"] / 60,
                    conta["faltas_min"] / 60, "", usuario="u")


def vale(fid, data, valor):
    add_vale(fid, data, valor, "vale sintetico")
    with get_conn() as conn:
        return conn.execute("SELECT MAX(id) FROM vales").fetchone()[0]


def ajuste(fid, mes, ano, tipo, valor):
    return sql(
        "INSERT INTO ajustes_financeiros (funcionario_id, mes, ano, tipo, valor, valor_centavos, descricao) "
        "VALUES (?, ?, ?, ?, ?, ?, 'ajuste sintetico')", fid, mes, ano, tipo, valor, valor * 100,
    )


def lancar(fid, verba, valor, inicio="2026-01", **campos):
    cadastro.lancar(fid, {"verba": verba, "valor": valor, "inicio": inicio, "descricao": "caso sintetico", **campos},
                    usuario="u")


def opcoes(**novas):
    configuracao.salvar_opcoes({**configuracao.carregar()["opcoes"], **novas}, usuario="u")


def marcar_ferias(fid, periodo, inicio, dias, *, abono=0, status="aprovado", historico=0):
    from datetime import date, timedelta

    fim = date.fromisoformat(inicio) + timedelta(days=dias - 1)
    return sql(
        "INSERT INTO ferias (funcionario_id, periodo, inicio, fim, dias, abono, historico, solicitado_por, "
        "solicitado_em, status) VALUES (?, ?, ?, ?, ?, ?, ?, 'u', '2026-01-01', ?)",
        fid, periodo, inicio, fim.isoformat(), dias, abono, historico, status,
    )


def gravar(fid, tipo, referencia, **campos):
    pedido = {"funcionario_id": fid, "tipo": tipo, "referencia": referencia, **campos}
    return registro.gravar(pedido, usuario="u", ator_id=None)["id"]


def cancelar(calculo_id):
    registro.avancar(calculo_id, "cancelar", {"motivo": "caso sintetico"}, usuario="u", ator_id=None)


def verba(resultado, codigo):
    """Valor da verba no resultado, ou None quando ela nao aparece."""
    valores = [i["valor"] for i in resultado["linhas"] if i["codigo"] == codigo]
    return valores[0] if valores else None
