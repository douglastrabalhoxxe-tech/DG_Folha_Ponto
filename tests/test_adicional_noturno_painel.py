"""O adicional noturno do painel executivo tem de bater com o do fechamento."""

from __future__ import annotations

import os
import re

import pytest

from modelos.analytics_model import AnalyticsModel
from modelos.funcionarios_model import add_funcionario, get_funcionario
from modelos.ponto_model import upsert_registro
from nucleo import database
from nucleo.database import get_conn, set_current_session
from nucleo.security_integrity import sign_user
from servicos.analytics_adicional_noturno import adicional_noturno_por_funcionario
from servicos.analytics_service import AnalyticsService
from servicos.cache_service import CacheManager
from servicos.fechamento_pacote_service import _calcular_financeiro_funcionario

MES, ANO = 3, 2026
NOITES = {
    "2026-03-02": ("22:00", "06:00"),  # noite com hora extra a 50%
    "2026-03-03": ("22:00", "02:00"),
    "2026-03-04": ("08:00", "16:00"),  # dia comum, sem adicional
    "2026-03-08": ("22:00", "02:00"),  # domingo, a 100%
}


@pytest.fixture
def equipe(tmp_path):
    anterior = database._active_db_path
    database.set_db_path_for_testing(str(tmp_path / "painel.db"))
    database.init_db()
    CacheManager().clear_all()

    def pessoa(nome, cpf, cnpj="", tipo="mensal", **extra):
        fid = add_funcionario(nome, cpf, cnpj, "", "Vigia", 25, "2026-01-05", "Ativo",
                              tipo_pagamento=tipo, salario_mensal=2200, **extra)
        for dia, (entrada, saida) in NOITES.items():
            upsert_registro(fid, dia, entrada, saida, "", "", "", "")
        return fid

    ids = {
        "clt": pessoa("CLT Ficticio", "111.444.777-35", departamento="Noite"),
        "clt2": pessoa("CLT Dois", "390.533.447-05", carga_horaria_mensal=180),
        "pj": pessoa("PJ Mensal", "529.982.247-25", "11.444.777/0001-61"),
        "horista": pessoa("Horista", "168.995.350-09", tipo="hora"),
    }
    for fid in ids.values():
        AnalyticsModel.sincronizar_funcionario_periodo(fid, MES, ANO)
    set_current_session("admin", "admin", None)
    yield ids
    set_current_session(None, None, None)
    CacheManager().clear_all()
    database._active_db_path = anterior


def _fechamento(fid):
    func = dict(get_funcionario(fid, system_access=True))
    return _calcular_financeiro_funcionario(func, MES, ANO, force_all=True)["adicional_noturno"]


def test_adicional_bate_com_o_fechamento_por_pessoa(app, equipe):
    with app.test_request_context():
        painel = adicional_noturno_por_funcionario(MES, ANO)
        assert set(painel) == {equipe["clt"], equipe["clt2"]}
        assert painel == {fid: _fechamento(fid) for fid in painel}
        assert min(painel.values()) > 0
        assert _fechamento(equipe["pj"]) == _fechamento(equipe["horista"]) == 0
        assert set(adicional_noturno_por_funcionario(MES, ANO, {"departamento": "Noite"})) == {equipe["clt"]}


def test_custo_total_historico_e_ranking_somam_o_adicional(app, equipe):
    with app.test_request_context():
        svc = AnalyticsService()
        esperado = round(sum(_fechamento(fid) for fid in equipe.values()), 2)
        painel = svc.obter_dashboard_financeiro(MES, ANO)
        assert painel["adicional_noturno"] == esperado
        custo = painel["indicadores"]["custo_total_periodo"]
        assert custo == pytest.approx(painel["horas_extras"]["custo_estimado"] + esperado, abs=0.01)

        mes = svc.obter_consolidado_mensal(MES, ANO)[-1]
        assert (mes["adicional_noturno"], mes["custo_total"]) == (esperado, custo)

        ranking = {i["funcionario_id"]: i for i in svc.obter_ranking_impacto_financeiro(MES, ANO)}
        clt = ranking[equipe["clt"]]
        assert clt["adicional_noturno"] == _fechamento(equipe["clt"])
        assert clt["custo_total"] == pytest.approx(clt["custo_horas_extras"] + clt["adicional_noturno"], abs=0.01)
        assert ranking[equipe["pj"]]["adicional_noturno"] == 0


def test_dia_antigo_sem_coluna_preenchida_e_mes_fechado(app, equipe):
    with app.test_request_context():
        antes = adicional_noturno_por_funcionario(MES, ANO)
        with get_conn() as conn:
            conn.execute("UPDATE registros_ponto SET adicional_noturno_min=0")
            conn.commit()
        assert adicional_noturno_por_funcionario(MES, ANO) == antes
        assert _fechamento(equipe["clt"]) == antes[equipe["clt"]]
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO fechamento_mensal_guiado (mes, ano, status) VALUES (?, ?, 'fechado')",
                (MES, ANO),
            )
            conn.commit()
        assert adicional_noturno_por_funcionario(MES, ANO) == {}
        assert _fechamento(equipe["clt"]) == 0


def test_tela_executiva_mostra_o_adicional(app, equipe):
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        sign_user(conn, int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]))
        conn.commit()
    esperado = sum(_fechamento(fid) for fid in equipe.values())
    cliente = app.test_client()
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', cliente.get("/login").get_data(as_text=True))
    cliente.post("/login", data={
        "username": "admin",
        "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
        "csrf_token": csrf.group(1),
    })
    pagina = cliente.get(f"/analytics/executivo?mes={MES}&ano={ANO}")
    assert pagina.status_code == 200
    assert f"Inclui R$ {esperado:.2f} de adicional noturno" in pagina.get_data(as_text=True)
