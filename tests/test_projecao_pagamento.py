"""Projecao do mes: horas trabalhadas, jornada que falta e vales ja pagos (dados sinteticos)."""

from __future__ import annotations

import os
import re
from datetime import date

import pytest

from modelos.feriados_model import add_feriado
from modelos.funcionarios_model import add_funcionario, get_funcionario
from modelos.ponto_model import upsert_registro
from modelos.vales_model import add_vale
from nucleo import database
from nucleo.database import get_conn, set_current_session
from nucleo.security_integrity import sign_user
from servicos.analytics_projecao_pagamento import obter_projecao_pagamento
from servicos.cache_service import CacheManager
from servicos.fechamento_pacote_service import _calcular_financeiro_funcionario
from servicos.folha import configuracao as configuracao_folha
from servicos.turnos_funcionario_service import salvar_turnos

OITO_HORAS = ("08:00", "12:00", "13:00", "17:00")
# Janeiro de 2027: 21 dias de segunda a sexta, contando a sexta-feira dia 1.
MES, ANO = 1, 2027


class SemCache:
    def get(self, key):
        return None

    def set(self, key, value, ttl=3600):
        return None


@pytest.fixture
def pessoa(tmp_path, app):
    anterior = database._active_db_path
    database.set_db_path_for_testing(str(tmp_path / "projecao.db"))
    database.init_db()
    CacheManager().clear_all()
    set_current_session("admin", "admin", None)

    def criar(cpf="111.444.777-35", tipo="mensal", admissao="2026-01-05", **extra):
        return add_funcionario(
            "Pessoa Ficticia", cpf, "", "", "Cargo", 35, admissao, "Ativo",
            tipo_pagamento=tipo, salario_mensal=2100, **extra,
        )

    with app.test_request_context():
        yield criar
    set_current_session(None, None, None)
    CacheManager().clear_all()
    database._active_db_path = anterior


def _ponto(fid, *dias, batidas=OITO_HORAS, status="Trabalho"):
    for dia in dias:
        upsert_registro(fid, f"2027-01-{dia:02d}", *(*batidas, "", "")[:6], status)


def _projetar(fid, dia, mes=MES, ano=ANO):
    resultado = obter_projecao_pagamento(SemCache(), mes, ano, {"funcionario_id": fid}, date(2027, 1, dia))
    return resultado["funcionarios"][0]


def _fechamento(fid):
    return _calcular_financeiro_funcionario(dict(get_funcionario(fid, system_access=True)), MES, ANO, force_all=True)


def test_horista_soma_trabalhado_com_a_jornada_dos_dias_uteis_que_faltam(pessoa):
    fid = pessoa(tipo="hora", carga_horaria=8.75)
    add_feriado("2027-01-01", "Feriado ficticio")
    _ponto(fid, 4, 5)  # o dia 6 passou sem batida: nao conta
    add_vale(fid, "2027-01-05", 300, mes_desconto=1, ano_desconto=2027)
    add_vale(fid, "2027-01-05", 50, mes_desconto=2, ano_desconto=2027)
    with get_conn() as conn:
        conn.executemany(
            "INSERT INTO ajustes_financeiros (funcionario_id, mes, ano, tipo, valor) VALUES (?, ?, ?, ?, ?)",
            [(fid, MES, ANO, "credito", 100), (fid, MES, ANO, "debito", 30)],
        )
        conn.commit()
    item = _projetar(fid, 7)
    assert (item["dias_previstos"], item["feriados_cadastrados"]) == (17, True)
    assert (item["horas_trabalhadas"], item["horas_previstas"]) == (16, 17 * 8.75)
    assert item["valor_bruto_projetado"] == (16 + 17 * 8.75) * 35
    assert (item["vales_projetados"], item["ajustes_projetados"]) == (300, 70)
    assert item["valor_liquido_projetado"] == item["valor_bruto_projetado"] - 300 + 70


def test_hoje_vale_a_jornada_ate_ser_completada(pessoa):
    fid = pessoa(tipo="hora", carga_horaria=8)
    _ponto(fid, 4, batidas=("08:00", "12:00", "", ""))
    item = _projetar(fid, 4)
    assert (item["horas_trabalhadas"], item["horas_projetadas"], item["dias_previstos"]) == (4, 160, 20)
    _ponto(fid, 4, batidas=("08:00", "12:00", "13:00", "18:00"))
    item = _projetar(fid, 4)
    assert (item["horas_trabalhadas"], item["horas_projetadas"], item["dias_previstos"]) == (9, 161, 19)


@pytest.mark.parametrize("tipo", ["mensal", "hora"])
def test_mes_encerrado_bate_com_o_fechamento(pessoa, tipo):
    fid = pessoa(tipo=tipo, carga_horaria=8)
    _ponto(fid, 4, batidas=("08:00", "12:00", "13:00", "19:00"))
    _ponto(fid, 5, batidas=("08:00", "12:00", "13:00", "15:00"))
    _ponto(fid, 9, 10)
    _ponto(fid, 11, batidas=("", "", "", ""), status="Falta")
    add_vale(fid, "2027-01-05", 300)
    item = obter_projecao_pagamento(SemCache(), MES, ANO, {}, date(2027, 2, 1))["funcionarios"][0]
    fechado = _fechamento(fid)
    assert (item["valor_bruto_projetado"], item["valor_liquido_projetado"]) == (
        fechado["valor_bruto"], fechado["valor_final"]
    )
    assert item["horas_trabalhadas"] == item["horas_projetadas"] == fechado["total_min"] / 60
    assert item["dias_previstos"] == 0


def test_clt_usa_salario_mais_extra_menos_falta_ja_registradas(pessoa):
    fid = pessoa(carga_horaria=8)
    assert _projetar(fid, 1)["valor_bruto_projetado"] == 2100
    _ponto(fid, 4, batidas=("08:00", "12:00", "13:00", "19:00"))
    _ponto(fid, 5, batidas=("08:00", "12:00", "13:00", "16:00"))
    _ponto(fid, 20, batidas=("", "", "", ""), status="Férias")
    item = _projetar(fid, 6)
    assert (item["extras_projetadas"], item["faltas_projetadas"]) == (2, 1)
    assert item["valor_bruto_projetado"] == 2100 + 2 * 15 - 10
    assert (item["horas_trabalhadas"], item["dias_previstos"]) == (17, 17)  # dia 20 marcado como ferias
    assert item["horas_previstas"] == 18 * 8


def test_clt_com_turnos_cadastrados_segue_os_dias_e_horarios_deles(pessoa):
    fid = pessoa(carga_horaria=8)
    turnos = [
        {"dias": [0, 1, 2], "entrada1": "08:00", "saida1": "12:00", "entrada2": "13:00", "saida2": "16:00"},
        {"dias": [5], "entrada1": "22:00", "saida1": "02:00", "entrada2": "", "saida2": ""},
    ]
    salvar_turnos(fid, "2027-01-11", turnos, "rh")
    item = _projetar(fid, 1)
    # Ate o dia 10 vale a jornada de segunda a sexta: 6 dias de 8h. Depois, 9 dias de 7h e 3 sabados.
    assert item["dias_previstos"] == 6 + 9 + 3
    noite = round(4 * 60 * 60 / 52.5) / 60
    assert item["horas_projetadas"] == pytest.approx(6 * 8 + 9 * 7 + 3 * noite, abs=0.01)
    assert (item["extras_projetadas"], item["faltas_projetadas"]) == (0, 0)
    assert item["valor_bruto_projetado"] == pytest.approx(2100 + 3 * noite * 10 * 0.2, abs=0.01)


def test_conta_so_a_partir_da_admissao(pessoa):
    fid = pessoa(tipo="hora", admissao="2027-01-25", carga_horaria=8)
    assert _projetar(fid, 1)["dias_previstos"] == 5


def _entrar(app, usuario, senha):
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username=?", (usuario,))
        sign_user(conn, int(conn.execute("SELECT id FROM usuarios WHERE username=?", (usuario,)).fetchone()[0]))
        conn.commit()
    cliente = app.test_client()
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', cliente.get("/login").get_data(as_text=True))
    cliente.post("/login", data={"username": usuario, "password": senha, "csrf_token": csrf.group(1)})
    return cliente


def test_telas_mostram_a_projecao_em_reais(pessoa, app):
    fid = pessoa(tipo="hora", carga_horaria=8)
    hoje = date.today()
    add_vale(fid, hoje.isoformat(), 1234.5, mes_desconto=hoje.month, ano_desconto=hoje.year)
    cliente = _entrar(app, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    pagina = cliente.get(f"/perfil/{fid}").get_data(as_text=True)
    assert "Falta receber em" in pagina
    assert "R$ 1.234,50" in pagina
    assert "ainda não foram cadastrados em Configurações" in pagina
    painel = cliente.get("/analytics/financeiro").get_data(as_text=True)
    assert "Já pago em vales" in painel
    assert "Horas previstas" in painel


def test_clt_com_a_folha_ligada_avisa_que_falta_o_inss(pessoa, app):
    fid = pessoa(carga_horaria=8)
    cliente = _entrar(app, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    aviso = "Estimativa sem INSS e imposto de renda"
    assert aviso not in cliente.get(f"/perfil/{fid}").get_data(as_text=True)
    configuracao_folha.ligar(True, usuario="admin")
    assert aviso in cliente.get(f"/perfil/{fid}").get_data(as_text=True)
