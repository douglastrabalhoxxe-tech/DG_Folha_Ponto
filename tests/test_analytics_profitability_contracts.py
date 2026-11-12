"""Contratos de lucratividade com base SQLite estritamente sintética.

Cobre os caminhos faltantes na global v16 de servicos/analytics_profitability.py
(ensure_schema, helpers de coerção, CRUD/unique, itens de custo e painel
completo) sem alterar regras: contratos exigem cliente ativo, vigência válida,
receita positiva e modelo conhecido — tudo validado com asserções de conteúdo
(valores exatos de custo, margem, cobertura, vales).
"""

from __future__ import annotations

import pytest

import nucleo.database as database
import servicos.analytics_profitability as pnl

MES, ANO = 1, 2026


def _add_funcionario(nome, cpf, cnpj, *args, **kwargs):
    from modelos.funcionarios_model import add_funcionario

    return add_funcionario(nome, cpf, cnpj, *args, **kwargs)


def _add_registro(fid, dia, hora_ini="08:00", pausa_ini="12:00", pausa_fim="13:00",
                  hora_fim="17:00", tipo="Trabalho"):
    from modelos.ponto_model import upsert_registro

    upsert_registro(fid, f"{ANO}-{MES:02d}-{dia:02d}", hora_ini, pausa_ini, pausa_fim,
                    hora_fim, "", "", tipo)


def _seed():
    """Três funcionários (CLT/Horista/PJ) com pontos e vales sintéticos."""
    ana = _add_funcionario("Ana CLT", "11144477735", "", "", "Analista", 0,
                           "2025-01-01", "Ativo", tipo_pagamento="mensal",
                           salario_mensal=1000, departamento="Operacao")
    beto = _add_funcionario("Beto Horista", "22255588846", "", "", "Pintor", 10,
                            "2025-01-01", "Ativo", tipo_pagamento="hora",
                            departamento="Terceiros", relogio_id=None)
    bruno = _add_funcionario("Bruno PJ", "33366699957", "12345678000195", "", "Consultor", 0,
                             "2025-01-01", "Ativo", tipo_pagamento="mensal",
                             salario_mensal=2000, departamento="Projetos")
    _add_registro(ana, 5)
    _add_registro(ana, 6)
    _add_registro(beto, 5)
    from modelos.vales_model import add_vale

    # Registrar a sessão admin sintética (add_vale exige escopo de permissão).
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    add_vale(ana, f"{ANO}-{MES:02d}-05", 100.0, "vale sintetico",
             mes_desconto=MES, ano_desconto=ANO)
    with database.get_conn() as conn:
        # Vale em texto plano legível apenas por este cenário sintético (fallback de decrypt).
        conn.execute(
            "INSERT INTO vales (funcionario_id, data, valor, mes_desconto, ano_desconto) "
            "VALUES (?,?,?,?,?)",
            (ana, f"{ANO}-{MES:02d}-06", "25.0", MES, ANO),
        )
        # Turno noturno sintético para o filtro EXISTS (noite).
        conn.execute(
            "INSERT INTO fato_ponto_dia (funcionario_id, data_registro, turno, mes, ano) "
            "VALUES (?,?,?,?,?)",
            (ana, f"{ANO}-{MES:02d}-10", "noturno", MES, ANO),
        )
        conn.commit()
    return ana, beto, bruno


@pytest.fixture()
def db(tmp_path):
    database.set_db_path_for_testing(str(tmp_path / "profitability.db"))
    database.init_db()
    return tmp_path


# --------------------------------------------------------------------------- #
# ensure_schema e helpers de coerção                                          #
# --------------------------------------------------------------------------- #

def test_ensure_schema_sem_tabelas(tmp_path):
    database.set_db_path_for_testing(str(tmp_path / "empty.db"))  # sem init_db
    with pytest.raises(RuntimeError, match="Schema de lucratividade pendente"):
        pnl.ensure_schema()


def test_bool_default_str_none():
    assert pnl._bool(None) is True
    assert pnl._bool(None, default=False) is False
    assert pnl._bool("0") is False
    assert pnl._bool("false") is False
    assert pnl._bool("não") is False
    assert pnl._bool("sim") is True
    assert pnl._bool(0) is False
    assert pnl._bool(1) is True


def test_money_numerico_negativo_e_valido():
    assert pnl._money(None, "campo") == 0.0
    assert pnl._money("12.34", "campo") == 12.34
    with pytest.raises(ValueError, match="deve ser numerico"):
        pnl._money("abc", "campo")
    with pytest.raises(ValueError, match="nao pode ser negativo"):
        pnl._money("-0.01", "campo")


def test_iso_date_valida_e_invalida():
    assert pnl._iso_date("", "campo") is None
    with pytest.raises(ValueError, match="obrigatorio"):
        pnl._iso_date("", "campo", required=True)
    with pytest.raises(ValueError, match="AAAA-MM-DD"):
        pnl._iso_date("2026-13-40", "campo")


# --------------------------------------------------------------------------- #
# CRUD de clientes: payload, UNIQUE e falha de banco não-UNIQUE               #
# --------------------------------------------------------------------------- #

def test_salvar_cliente_nome_vazio(db):
    with pytest.raises(ValueError, match="nome e obrigatorio"):
        pnl.salvar_cliente({"nome": "   "})


def test_salvar_cliente_inexistente_update(db):
    with pytest.raises(LookupError, match="Cliente nao encontrado"):
        pnl.salvar_cliente({"nome": "x"}, cliente_id=99999)


def test_salvar_cliente_update_caminho(db):
    cliente = pnl.salvar_cliente({"nome": "antes", "codigo": "UPD-CLI"})
    atualizado = pnl.salvar_cliente({"nome": "depois"}, cliente_id=cliente["id"])
    assert atualizado["id"] == cliente["id"]
    assert atualizado["nome"] == "depois"
    assert atualizado["codigo"] == "UPD-CLI"


def test_desativar_cliente_inexistente(db):
    with pytest.raises(LookupError, match="Cliente nao encontrado"):
        pnl.desativar_cliente(99999)


def test_salvar_contrato_contrato_inexistente(db):
    _cliente(db, "CLI-NOTFOUND")
    with pytest.raises(LookupError, match="Contrato nao encontrado"):
        pnl.salvar_contrato({"nome": "x"}, contrato_id=99999)


def test_salvar_contrato_cliente_inexistente(db):
    cliente = _cliente(db, "CLI-MISS")
    with pytest.raises(ValueError, match="Cliente informado nao existe"):
        pnl.salvar_contrato({"cliente_id": 99999, "nome": "x",
                             "vigencia_inicio": f"{ANO}-01-01"})
    assert cliente["nome"] == "Cliente Contratos"


def test_salvar_contrato_nome_vazio(db):
    cliente = _cliente(db, "CLI-NONAME")
    with pytest.raises(ValueError, match="nome e obrigatorio"):
        pnl.salvar_contrato({"cliente_id": cliente["id"], "nome": "   ",
                             "vigencia_inicio": f"{ANO}-01-01"})


def test_desativar_contrato_inexistente(db):
    with pytest.raises(LookupError, match="Contrato nao encontrado"):
        pnl.desativar_contrato(99999)


def test_salvar_cliente_payload_nao_dict(db):
    with pytest.raises(ValueError, match="Payload de cliente invalido"):
        pnl.salvar_cliente(["nao-dict"])


def test_salvar_cliente_unique_codigo(db):
    pnl.salvar_cliente({"nome": "A", "codigo": "UNQ-CLI"})
    with pytest.raises(ValueError, match="Ja existe cliente com este codigo"):
        pnl.salvar_cliente({"nome": "B", "codigo": "unq-cli"})  # índice em lower(codigo)


class _FailConn:
    """Delega tudo ao conn real exceto o INSERT marcado, que falha sinteticamente."""

    def __init__(self, conn, fail_on: str, exc: Exception):
        self._conn = conn
        self._fail_on = fail_on
        self._exc = exc

    def execute(self, sql, *args, **kwargs):
        if self._fail_on in sql:
            raise self._exc
        return self._conn.execute(sql, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def test_salvar_cliente_erro_db_nao_unique_e_re_levantado(db, monkeypatch):
    real_get_db = pnl.get_db

    def fake_get_db():
        conn = real_get_db()
        return _FailConn(conn, "INSERT INTO analytics_clientes_receita",
                         RuntimeError("falha sintetica de banco"))

    monkeypatch.setattr(pnl, "get_db", fake_get_db)
    with pytest.raises(RuntimeError, match="falha sintetica"):
        pnl.salvar_cliente({"nome": "X", "codigo": "CLI-ERR"})


def test_desativar_cliente_com_contrato_ativo(db):
    cliente = pnl.salvar_cliente({"nome": "Cli", "codigo": "ATIVA"})
    pnl.salvar_contrato({
        "cliente_id": cliente["id"], "nome": "Contrato ativo",
        "vigencia_inicio": f"{ANO}-01-01", "modelo_receita": "mensal",
        "receita_mensal": 1000,
    })
    with pytest.raises(PermissionError, match="Desative os contratos ativos"):
        pnl.desativar_cliente(cliente["id"])
    contratos = pnl.listar_contratos(cliente_id=cliente["id"])
    assert len(contratos) == 1
    pnl.desativar_contrato(contratos[0]["id"])
    inativo = pnl.desativar_cliente(cliente["id"])
    assert inativo["ativo"] is False


# --------------------------------------------------------------------------- #
# CRUD de contratos: payload, validações, UPDATE, UNIQUE e falha não-UNIQUE   #
# --------------------------------------------------------------------------- #

def _cliente(db, codigo="CLI-CT"):
    return pnl.salvar_cliente({"nome": "Cliente Contratos", "codigo": codigo})


def test_salvar_contrato_payload_nao_dict(db):
    _cliente(db)
    with pytest.raises(ValueError, match="Payload de contrato invalido"):
        pnl.salvar_contrato(["nao-dict"])


def test_salvar_contrato_cliente_id_invalido(db):
    cliente = _cliente(db)
    with pytest.raises(ValueError, match="cliente_id invalido"):
        pnl.salvar_contrato({"cliente_id": "abc", "nome": "x",
                             "vigencia_inicio": f"{ANO}-01-01"})
    assert cliente["nome"] == "Cliente Contratos"


def test_salvar_contrato_vigencia_fim_anterior(db):
    cliente = _cliente(db)
    with pytest.raises(ValueError, match="vigencia_fim nao pode ser anterior"):
        pnl.salvar_contrato({
            "cliente_id": cliente["id"], "nome": "vigencia",
            "vigencia_inicio": f"{ANO}-03-01", "vigencia_fim": f"{ANO}-02-01",
            "modelo_receita": "mensal", "receita_mensal": 100,
        })


def test_salvar_contrato_modelo_invalido(db):
    cliente = _cliente(db)
    with pytest.raises(ValueError, match="modelo_receita deve ser"):
        pnl.salvar_contrato({
            "cliente_id": cliente["id"], "nome": "modelo",
            "vigencia_inicio": f"{ANO}-01-01", "modelo_receita": "anual",
            "receita_mensal": 100,
        })


def test_salvar_contrato_mensal_exige_receita(db):
    cliente = _cliente(db)
    with pytest.raises(ValueError, match="mensal exige receita_mensal maior que zero"):
        pnl.salvar_contrato({
            "cliente_id": cliente["id"], "nome": "sem receita",
            "vigencia_inicio": f"{ANO}-01-01", "modelo_receita": "mensal",
            "receita_mensal": 0,
        })


def test_salvar_contrato_hora_exige_valor_e_horas(db):
    cliente = _cliente(db)
    with pytest.raises(ValueError, match="Contrato por hora exige"):
        pnl.salvar_contrato({
            "cliente_id": cliente["id"], "nome": "sem hora",
            "vigencia_inicio": f"{ANO}-01-01", "modelo_receita": "hora",
            "valor_hora": 0, "horas_vendidas": 40,
        })


def test_salvar_contrato_com_cliente_inativo(db):
    cliente = pnl.salvar_cliente({"nome": "Inativo", "codigo": "INAT-CLI", "ativo": False})
    assert cliente["ativo"] is False
    with pytest.raises(ValueError, match="Ative o cliente antes"):
        pnl.salvar_contrato({
            "cliente_id": cliente["id"], "nome": "contrato",
            "vigencia_inicio": f"{ANO}-01-01", "modelo_receita": "mensal",
            "receita_mensal": 100,
        })


def test_salvar_contrato_update_caminho(db):
    cliente = _cliente(db, "CLI-UPD")
    criado = pnl.salvar_contrato({
        "cliente_id": cliente["id"], "nome": "antes", "codigo": "CTR-UPD",
        "vigencia_inicio": f"{ANO}-01-01", "modelo_receita": "mensal",
        "receita_mensal": 1000,
    })
    atualizado = pnl.salvar_contrato({
        "nome": "depois", "receita_mensal": 2500, "centro_custo": "Obra",
    }, contrato_id=criado["id"])
    assert atualizado["id"] == criado["id"]
    assert atualizado["nome"] == "depois"
    assert atualizado["receita_mensal"] == 2500.0
    assert atualizado["centro_custo"] == "Obra"
    assert atualizado["vigencia_inicio"] == criado["vigencia_inicio"]


def test_salvar_contrato_unique_codigo(db):
    cliente = _cliente(db, "CLI-UNQ")
    pnl.salvar_contrato({
        "cliente_id": cliente["id"], "nome": "um", "codigo": "CTR-UNQ",
        "vigencia_inicio": f"{ANO}-01-01", "modelo_receita": "mensal",
        "receita_mensal": 1000,
    })
    with pytest.raises(ValueError, match="Ja existe contrato com este codigo"):
        pnl.salvar_contrato({
            "cliente_id": cliente["id"], "nome": "dois", "codigo": "ctr-unq",
            "vigencia_inicio": f"{ANO}-01-01", "modelo_receita": "mensal",
            "receita_mensal": 2000,
        })


def test_salvar_contrato_erro_db_nao_unique_e_re_levantado(db, monkeypatch):
    cliente = _cliente(db, "CLI-ERR")
    real_get_db = pnl.get_db

    def fake_get_db():
        conn = real_get_db()
        return _FailConn(conn, "INSERT INTO analytics_contratos_receita",
                         RuntimeError("falha sintetica de banco"))

    monkeypatch.setattr(pnl, "get_db", fake_get_db)
    with pytest.raises(RuntimeError, match="falha sintetica"):
        pnl.salvar_contrato({
            "cliente_id": cliente["id"], "nome": "ct",
            "vigencia_inicio": f"{ANO}-01-01", "modelo_receita": "mensal",
            "receita_mensal": 1000,
        })


# --------------------------------------------------------------------------- #
# Itens de custo: filtros, vales e categorias                                   #
# --------------------------------------------------------------------------- #

def test_itens_custo_filtro_funcionario(db):
    ana, beto, bruno = _seed()
    itens = pnl._itens_custo(MES, ANO, {"funcionario_id": ana})
    assert [item["funcionario_id"] for item in itens] == [ana]


def test_itens_custo_filtro_departamento(db):
    ana, beto, bruno = _seed()
    itens = pnl._itens_custo(MES, ANO, {"departamento": "Terceiros"})
    assert [item["funcionario_id"] for item in itens] == [beto]


def test_itens_custo_filtro_turno_exists(db):
    ana, beto, bruno = _seed()
    itens = pnl._itens_custo(MES, ANO, {"turno": "noturno"})
    assert [item["funcionario_id"] for item in itens] == [ana]
    itens_matutinos = pnl._itens_custo(MES, ANO, {"turno": "matutino"})
    assert ana not in [item["funcionario_id"] for item in itens_matutinos]


def test_itens_custo_vales_e_categorias(db):
    ana, beto, bruno = _seed()
    itens = {item["funcionario_id"]: item for item in pnl._itens_custo(MES, ANO)}
    assert itens[ana]["vales"] == 125.0  # 100.0 (criptografado via add_vale) + 25.0 (texto plano)
    assert itens[ana]["categoria"] == "CLT"
    assert itens[beto]["categoria"] == "Horista"
    assert itens[bruno]["categoria"] == "PJ mensal"
    assert itens[ana]["custo_total"] == pytest.approx(1000.0, abs=0.01)
    assert itens[beto]["custo_total"] == pytest.approx(80.0, abs=0.01)
    assert itens[beto]["eficiencia_aplicavel"] is False
    assert itens[ana]["eficiencia_aplicavel"] is True
    assert itens[ana]["eficiencia_referencia"] is not None
    assert itens[beto]["eficiencia_referencia"] is None


# --------------------------------------------------------------------------- #
# Vigência e receita por contrato (funções puras)                               #
# --------------------------------------------------------------------------- #

def test_vigency_factor_parcial_completo_e_zero():
    base = {"vigencia_inicio": f"{ANO}-01-15", "vigencia_fim": None}
    assert pnl._vigency_factor(base, MES, ANO) == pytest.approx(17 / 31)
    fim = {"vigencia_inicio": f"{ANO}-01-01", "vigencia_fim": f"{ANO}-01-20"}
    assert pnl._vigency_factor(fim, MES, ANO) == pytest.approx(20 / 31)
    antes = {"vigencia_inicio": f"{ANO}-02-01", "vigencia_fim": f"{ANO}-02-28"}
    assert pnl._vigency_factor(antes, MES, ANO) == 0.0
    inteiro = {"vigencia_inicio": f"{ANO}-01-01", "vigencia_fim": None}
    assert pnl._vigency_factor(inteiro, MES, ANO) == 1.0


def test_contract_revenue_mensal_e_hora():
    mensal = {"vigencia_inicio": f"{ANO}-01-01", "vigencia_fim": None,
              "modelo_receita": "mensal", "receita_mensal": 1000.0,
              "valor_hora": 0.0, "horas_vendidas": 0.0}
    assert pnl._contract_revenue(mensal, MES, ANO) == 1000.0
    hora = {"vigencia_inicio": f"{ANO}-01-16", "vigencia_fim": None,
            "modelo_receita": "hora", "receita_mensal": 0.0,
            "valor_hora": 50.0, "horas_vendidas": 40.0}
    assert pnl._contract_revenue(hora, MES, ANO) == round(50.0 * 40.0 * (16 / 31), 2)


# --------------------------------------------------------------------------- #
# Painel: alocação por departamento, geral, filtros e sem contrato              #
# --------------------------------------------------------------------------- #

def _criar_clientes_e_contratos():
    cli_obra = pnl.salvar_cliente({"nome": "Cliente Obra", "codigo": "OBRA-CLI"})
    cli_geral = pnl.salvar_cliente({"nome": "Cliente Geral", "codigo": "GERAL-CLI"})
    obra = pnl.salvar_contrato({
        "cliente_id": cli_obra["id"], "nome": "Contrato Obra", "codigo": "OBRA-CT",
        "vigencia_inicio": f"{ANO}-01-01", "vigencia_fim": f"{ANO}-12-31",
        "modelo_receita": "mensal", "receita_mensal": 10000,
        "departamento": "Operacao",
    })
    geral = pnl.salvar_contrato({
        "cliente_id": cli_geral["id"], "nome": "Contrato Geral", "codigo": "GERAL-CT",
        "vigencia_inicio": f"{ANO}-01-01",
        "modelo_receita": "mensal", "receita_mensal": 5000,
    })
    return obra, geral


def _painel_por_id(painel):
    return {contrato["id"]: contrato for contrato in painel["contratos"]}


def test_painel_lucratividade_end_to_end(db):
    ana, beto, bruno = _seed()
    obra, geral = _criar_clientes_e_contratos()
    painel = pnl.calcular_painel_lucratividade(MES, ANO)

    contratos = _painel_por_id(painel)
    obra_ct = contratos[obra["id"]]
    geral_ct = contratos[geral["id"]]

    assert obra_ct["fator_vigencia"] == pytest.approx(1.0)
    assert obra_ct["receita"] == 10000.0
    assert obra_ct["custo_monitorado"] == pytest.approx(1000.0, abs=0.01)
    assert obra_ct["horas_realizadas"] == pytest.approx(16.0, abs=0.01)
    assert obra_ct["margem_valor"] == pytest.approx(9000.0, abs=0.01)
    assert obra_ct["margem_percentual"] == pytest.approx(90.0, abs=0.01)
    assert obra_ct["margem_disponivel"] is True
    assert obra_ct["status_financeiro"] == "positivo"
    assert obra_ct["ponto_equilibrio_receita"] == pytest.approx(1000.0, abs=0.01)

    assert geral_ct["receita"] == 5000.0
    assert geral_ct["custo_monitorado"] == pytest.approx(2000.0 + 80.0, abs=0.01)
    assert geral_ct["horas_realizadas"] == pytest.approx(8.0, abs=0.01)
    assert geral_ct["margem_valor"] == pytest.approx(2920.0, abs=0.01)
    assert geral_ct["status_financeiro"] == "positivo"

    resumo = painel["resumo"]
    assert resumo["receita_total"] == 15000.0
    assert resumo["custo_total"] == pytest.approx(3080.0, abs=0.01)
    assert resumo["margem_valor"] == pytest.approx(11920.0, abs=0.01)
    assert resumo["custo_alocado"] == pytest.approx(3080.0, abs=0.01)
    assert resumo["custo_sem_contrato"] == 0.0
    assert resumo["cobertura_custos_percentual"] == 100.0
    assert resumo["vales_total"] == 125.0
    assert resumo["contratos_ativos"] == 2
    assert resumo["contratos_com_receita"] == 2
    assert resumo["contratos_sem_receita"] == 0
    assert "R$" not in " ".join(painel["avisos"])

    itens = {item["funcionario_id"]: item for item in painel["itens"]}
    assert itens[ana]["vales"] == 125.0
    assert itens[ana]["mensagem_receita"]
    assert itens[beto]["categoria"] == "Horista"
    assert itens[bruno]["categoria"] == "PJ mensal"


def test_painel_com_filtro_funcionario_id_restringe_itens(db):
    ana, beto, bruno = _seed()
    obra, geral = _criar_clientes_e_contratos()
    # Departamento do funcionário filtrado passa a ser o escopo; contrato geral permanece (fallback).
    painel = pnl.calcular_painel_lucratividade(MES, ANO, {"funcionario_id": ana})
    contratos = _painel_por_id(painel)
    assert set(contratos) == {obra["id"], geral["id"]}
    assert contratos[obra["id"]]["custo_monitorado"] == pytest.approx(1000.0, abs=0.01)
    assert contratos[geral["id"]]["custo_monitorado"] == 0.0
    assert [item["funcionario_id"] for item in painel["itens"]] == [ana]


def test_painel_com_filtro_funcionario_inexistente(db):
    _seed()
    obra, geral = _criar_clientes_e_contratos()
    painel = pnl.calcular_painel_lucratividade(MES, ANO, {"funcionario_id": 99999})
    contratos = _painel_por_id(painel)
    assert set(contratos) == {obra["id"], geral["id"]}  # sem escopo: todos os contratos
    assert painel["itens"] == []
    assert painel["resumo"]["custo_total"] == 0.0


def test_painel_sem_contratos_gera_custo_sem_alocacao(db):
    ana, beto, bruno = _seed()
    painel = pnl.calcular_painel_lucratividade(MES, ANO)
    assert painel["contratos"] == []
    assert painel["receita_disponivel"] is False
    assert painel["resumo"]["receita_total"] == 0.0
    assert painel["resumo"]["custo_alocado"] == 0.0
    assert painel["resumo"]["custo_sem_contrato"] == pytest.approx(3080.0, abs=0.01)
    assert any("Nenhum contrato" in aviso for aviso in painel["avisos"])
    assert any("custo monitorado nao possui contrato" in aviso for aviso in painel["avisos"])


def test_painel_com_contrato_modelo_hora_e_ponto_equilibrio(db):
    ana, beto, bruno = _seed()
    cliente = pnl.salvar_cliente({"nome": "Hora Cliente", "codigo": "HORA-CLI"})
    pnl.salvar_contrato({
        "cliente_id": cliente["id"], "nome": "Hora", "codigo": "HORA-CT",
        "vigencia_inicio": f"{ANO}-01-01",
        "modelo_receita": "hora", "valor_hora": 50, "horas_vendidas": 40,
    })
    painel = pnl.calcular_painel_lucratividade(MES, ANO)
    (contrato,) = painel["contratos"]
    assert contrato["receita"] == pytest.approx(2000.0, abs=0.01)  # 50 * 40 * fator 1.0
    assert contrato["custo_monitorado"] == pytest.approx(3080.0, abs=0.01)
    assert contrato["horas_realizadas"] == pytest.approx(24.0, abs=0.01)
    assert contrato["ponto_equilibrio_horas"] == pytest.approx(3080.0 / 50, abs=0.01)
    assert contrato["cobertura_horas_percentual"] == pytest.approx(24.0 / 40 * 100, abs=0.01)
    assert contrato["status_financeiro"] == "negativo"  # custo 3080 > receita 2000
