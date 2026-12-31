"""Turnos de cada funcionario e falta do turno separada da hora extra (dados sinteticos)."""

import os
import re
from datetime import date

import pytest

from modelos.analytics_model import AnalyticsModel
from modelos.funcionarios_model import add_funcionario, get_funcionario
from modelos.ponto_model import upsert_registro
from nucleo import database
from nucleo.database import get_conn, set_current_session
from nucleo.security_integrity import sign_user
from rotas.funcionarios import turnos as rotas_turnos
from servicos import atrasos_service, fechamento_guiado_service
from servicos import ponto_service as ponto
from servicos import turnos_funcionario_service as turnos
from servicos.analytics_service import AnalyticsService

SEMANA = [0, 1, 2, 3, 4]
OITO_HORAS = {"dias": SEMANA, "entrada1": "08:00", "saida1": "12:00", "entrada2": "13:00", "saida2": "17:00"}


@pytest.fixture
def pessoas(tmp_path):
    anterior = database._active_db_path
    database.set_db_path_for_testing(str(tmp_path / "turnos.db"))
    database.init_db()
    set_current_session("admin", "admin", None)

    def pessoa(nome, cpf, cnpj="", tipo="mensal"):
        return add_funcionario(nome, cpf, cnpj, "", "Cargo", 25, "2025-01-05", "Ativo", tipo_pagamento=tipo,
                               salario_mensal=2200, carga_horaria=8)

    yield {
        "clt": pessoa("CLT Ficticio", "111.444.777-35"),
        "pj": pessoa("PJ Mensal", "529.982.247-25", "11.444.777/0001-61"),
        "horista": pessoa("Horista", "168.995.350-09", tipo="hora"),
    }
    set_current_session(None, None, None)
    database._active_db_path = anterior


def _dia(fid, dia, *batidas):
    batidas = (*batidas, *[""] * (6 - len(batidas)))
    calculo = ponto.calcular_mensalista_dia(dict(get_funcionario(fid, force_all=True)), dia, *batidas, "Trabalho")
    return calculo["extras_50_min"], calculo["faltas_min"]


def _fechar(mes, ano, regra):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO fechamento_mensal_guiado (mes, ano, status, regra_calculo) VALUES (?, ?, 'fechado', ?)",
            (mes, ano, regra),
        )
        conn.commit()


@pytest.mark.parametrize(
    "batidas,esperado",
    [
        (("08:00", "13:00", "FALTA", "FALTA"), (60, 240)),  # decisao do usuario: nao se abatem
        (("FALTA", "FALTA", "13:00", "18:00"), (60, 240)),
        (("08:00", "12:00", "FALTA", "FALTA"), (0, 240)),
        (("08:00", "11:30", "FALTA", "FALTA"), (0, 270)),
        (("08:00", "11:57", "FALTA", "FALTA"), (0, 240)),  # 3 min tolerados no turno trabalhado
        (("FALTA", "FALTA", "FALTA", "FALTA"), (0, 480)),
        (("08:00", "12:00", "13:00", "17:00", "FALTA", "FALTA"), (0, 0)),
        (("09:00", "12:00", "13:00", "18:00"), (0, 0)),  # atraso compensado segue pelo total do dia
    ],
)
def test_falta_do_turno_e_extra_em_separado(pessoas, batidas, esperado):
    turnos.salvar_turnos(pessoas["clt"], "2026-03-01", [OITO_HORAS], "rh")
    assert _dia(pessoas["clt"], "2026-03-02", *batidas) == esperado


def test_sem_turnos_vale_o_total_do_dia(pessoas):
    cinco_horas = ("08:00", "13:00", "FALTA", "FALTA")
    assert _dia(pessoas["clt"], "2026-03-02", *cinco_horas) == (0, 180)
    turnos.salvar_turnos(pessoas["clt"], "2026-03-03", [{**OITO_HORAS, "dias": [1]}], "rh")
    assert _dia(pessoas["clt"], "2026-03-02", *cinco_horas) == (0, 180)  # antes do inicio
    assert _dia(pessoas["clt"], "2026-03-03", *cinco_horas) == (60, 240)
    assert _dia(pessoas["clt"], "2026-03-04", *cinco_horas) == (0, 180)  # dia da semana sem turnos


def test_horario_por_dia_da_semana_e_mudanca_no_meio_do_mes(pessoas):
    clt = pessoas["clt"]
    sexta = {"dias": [4], "entrada1": "08:00", "saida1": "12:00", "entrada2": "13:00", "saida2": "16:00"}
    turnos.salvar_turnos(clt, "2026-03-01", [{**OITO_HORAS, "dias": [0, 1, 2, 3]}, sexta], "rh")
    turnos.salvar_turnos(clt, "2026-03-16", [{**OITO_HORAS, "saida1": "13:00", "entrada2": "14:00"}], "rh")
    manha = ("08:00", "12:00", "FALTA", "FALTA")
    assert _dia(clt, "2026-03-05", *manha) == (0, 240)
    assert _dia(clt, "2026-03-06", *manha) == (0, 180)  # sexta mais curta
    assert _dia(clt, "2026-03-16", *manha) == (0, 240)  # manha de 5h com 1h a menos, tarde de 3h
    # Corrigir a partir de uma data substitui o que valeria dali em diante.
    turnos.salvar_turnos(clt, "2026-03-10", [OITO_HORAS], "rh")
    with get_conn() as conn:
        inicios = [r[0] for r in conn.execute("SELECT DISTINCT inicio FROM escalas_funcionarios ORDER BY inicio")]
    assert inicios == ["2026-03-01", "2026-03-10"]


def test_turno_unico_e_turno_noturno(pessoas):
    clt = pessoas["clt"]
    turnos.salvar_turnos(clt, "2026-03-01", [{"dias": SEMANA, "entrada1": "08:00", "saida1": "16:00"}], "rh")
    assert turnos.duracoes_previstas(clt, "2026-03-02", 480) == [480, 0]
    assert _dia(clt, "2026-03-02", "08:00", "13:00", "FALTA", "FALTA") == (0, 180)  # nao tem 2o turno a faltar
    assert turnos.obter_turnos(clt)["turnos"] == [
        {"dias": SEMANA, "entrada1": "08:00", "saida1": "16:00", "entrada2": "", "saida2": ""}
    ]
    noite = {"dias": SEMANA, "entrada1": "22:00", "saida1": "02:00", "entrada2": "03:00", "saida2": "07:00"}
    turnos.salvar_turnos(clt, "2026-03-01", [noite], "rh")
    assert turnos.duracoes_previstas(clt, "2026-03-02", 480) == [240, 240]  # carga em horas de relogio
    curta = {**noite, "saida2": "06:00"}
    turnos.salvar_turnos(clt, "2026-03-01", [curta], "rh")
    primeira, segunda = turnos.duracoes_previstas(clt, "2026-03-02", 480)
    assert primeira == 274 and segunda > 180  # carga ja com a hora reduzida


def test_mes_fechado_nao_muda(pessoas):
    clt = pessoas["clt"]
    cinco_horas = ("08:00", "13:00", "FALTA", "FALTA")
    turnos.salvar_turnos(clt, "2026-01-01", [OITO_HORAS], "rh")
    _fechar(2, 2026, 3)
    _fechar(3, 2026, 4)
    assert _dia(clt, "2026-02-02", *cinco_horas) == (0, 180)  # finalizado na regra anterior
    assert _dia(clt, "2026-03-02", *cinco_horas) == (60, 240)
    for inicio in ("2026-02-01", "2026-03-15"):
        with pytest.raises(ValueError, match="mês já fechado"):
            turnos.salvar_turnos(clt, inicio, [OITO_HORAS], "rh")
    turnos.salvar_turnos(clt, "2026-04-01", [{**OITO_HORAS, "saida2": "18:00"}], "rh")
    assert _dia(clt, "2026-03-02", *cinco_horas) == (60, 240)
    assert turnos.inicio_sugerido(date(2026, 3, 20)) == "2026-04-01"
    assert turnos.inicio_sugerido(date(2026, 6, 20)) == "2026-05-01"
    assert fechamento_guiado_service.REGRA_CALCULO_ATUAL == 4


@pytest.mark.parametrize(
    "inicio,grupos,erro",
    [
        ("", [OITO_HORAS], "data"),
        ("2026-03-01", [], "pelo menos um dia"),
        ("2026-03-01", None, "pelo menos um dia"),
        ("2026-03-01", [{**OITO_HORAS, "dias": []}], "dias da semana"),
        ("2026-03-01", [{**OITO_HORAS, "dias": [7]}], "dias da semana"),
        ("2026-03-01", [OITO_HORAS, {**OITO_HORAS, "dias": [4]}], "dois horários"),
        ("2026-03-01", [{**OITO_HORAS, "saida1": ""}], "entrada e a saída"),
        ("2026-03-01", [{**OITO_HORAS, "saida1": "25:00"}], "entrada e a saída"),
        ("2026-03-01", [{**OITO_HORAS, "saida1": "08:00"}], "depois da entrada"),
        ("2026-03-01", [{**OITO_HORAS, "saida2": "13:00"}], "depois da entrada"),
        ("2026-03-01", [{**OITO_HORAS, "entrada2": "07:00", "saida2": "09:00"}], "depois do 1º"),
    ],
)
def test_turnos_invalidos(pessoas, inicio, grupos, erro):
    with pytest.raises(ValueError, match=erro):
        turnos.salvar_turnos(pessoas["clt"], inicio, grupos, "rh")
    assert turnos.obter_turnos(pessoas["clt"])["turnos"] == []


def test_so_clt_tem_turnos(pessoas):
    for quem in ("pj", "horista"):
        with pytest.raises(ValueError, match="CLT"):
            turnos.obter_turnos(pessoas[quem])
    with pytest.raises(LookupError):
        turnos.obter_turnos(9999)
    assert [item["nome"] for item in turnos.funcionarios_sem_turnos()] == ["CLT Ficticio"]
    turnos.salvar_turnos(pessoas["clt"], "2026-03-01", [OITO_HORAS], "rh")
    assert turnos.funcionarios_sem_turnos() == []


def test_sugestao_pelas_batidas(pessoas):
    clt = pessoas["clt"]
    hoje = date(2026, 3, 30)

    def sugestao():
        return turnos._sugestoes([clt], hoje)[clt]

    assert sugestao() == []
    for dia in ("02", "03", "04", "05"):
        upsert_registro(clt, f"2026-03-{dia}", "08:02", "12:01", "12:58", "17:03", "", "")
    assert sugestao() == []  # poucos dias
    for dia in ("09", "10", "11", "12"):
        upsert_registro(clt, f"2026-03-{dia}", "07:59", "12:00", "13:00", "17:00", "", "")
    for dia in ("06", "13"):
        upsert_registro(clt, f"2026-03-{dia}", "08:00", "12:00", "13:00", "16:00", "", "")
    upsert_registro(clt, "2026-03-07", "08:00", "12:00", "13:00", "17:00", "", "")  # sabado avulso
    upsert_registro(clt, "2026-03-16", "08:00", "12:00", "FALTA", "FALTA", "", "")
    upsert_registro(clt, "2026-03-17", "08:00", "15:00", "", "", "", "")
    sexta = {**OITO_HORAS, "dias": [4], "saida2": "16:00"}
    assert sugestao() == [{**OITO_HORAS, "dias": [0, 1, 2, 3]}, sexta]


def test_sugestao_em_volta_da_meia_noite():
    dias = [(d, ["18:00", hora]) for d, hora in zip([0, 0, 1, 1, 2, 2], ["23:58", "00:02"] * 3, strict=True)]
    assert turnos._sugerir(dias) == [
        {"dias": [0, 1, 2], "entrada1": "18:00", "saida1": "00:00", "entrada2": "", "saida2": ""}
    ]


def test_atrasos_e_paineis_usam_os_turnos_da_data(pessoas):
    clt = pessoas["clt"]
    turnos.salvar_turnos(clt, "2026-03-01", [OITO_HORAS], "rh")
    turnos.salvar_turnos(clt, "2026-03-10", [{**OITO_HORAS, "entrada1": "09:00", "saida2": "18:00"}], "rh")
    upsert_registro(clt, "2026-03-09", "09:00", "12:00", "13:00", "18:00", "", "")
    upsert_registro(clt, "2026-03-10", "09:00", "12:00", "13:00", "18:00", "", "")
    func = dict(get_funcionario(clt, force_all=True))
    itens = atrasos_service.relatorio(3, 2026, [func])["itens"]
    assert [(i["data"], i["atraso_min"]) for i in itens] == [("2026-03-09", 60)]
    AnalyticsModel.sincronizar_funcionario_periodo(clt, 3, 2026)
    with get_conn() as conn:
        fatos = conn.execute("SELECT data_registro, atraso_minutos FROM fato_ponto_dia ORDER BY 1").fetchall()
    assert [tuple(f) for f in fatos] == [("2026-03-09", 60), ("2026-03-10", 0)]


def test_tela_de_escalas_nao_altera_os_turnos(app, pessoas):
    turnos.salvar_turnos(pessoas["clt"], "2026-03-01", [OITO_HORAS], "rh")
    with app.test_request_context():
        resposta = AnalyticsService().salvar_escala_formal({"funcionario_id": pessoas["clt"], "hora_entrada": "10:00"})
    assert "cadastro" in resposta["erro"]


def test_rotas(app, pessoas, monkeypatch):
    clt = pessoas["clt"]
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        sign_user(conn, int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]))
        conn.commit()
    pedidos = []
    monkeypatch.setattr(rotas_turnos.jobs_service, "enqueue_analytics_refresh", lambda **kw: pedidos.append(kw))
    cliente = app.test_client()

    def csrf(pagina, padrao):
        return re.search(padrao, cliente.get(pagina).get_data(as_text=True)).group(1)

    cliente.post("/login", data={
        "username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
        "csrf_token": csrf("/login", r'name="csrf_token" value="([^"]+)"'),
    })
    cabecalho = {"X-CSRFToken": csrf("/funcionarios", r'csrf[-_]?[tT]oken"[^>]*(?:content|value)="([^"]+)"')}
    pendentes = cliente.get("/api/v1/funcionarios/turnos/pendentes").get_json()
    assert pendentes["meta"]["count"] == 1 and pendentes["data"]["inicio_sugerido"]
    url = f"/api/v1/funcionarios/{clt}/turnos"
    corpo = {"inicio": "2026-03-01", "turnos": [OITO_HORAS]}
    assert cliente.put(url, json=corpo, headers=cabecalho).get_json()["data"]["turnos"] == [OITO_HORAS]
    assert len(pedidos) == 1
    assert cliente.get(url).get_json()["data"]["inicio"] == "2026-03-01"
    assert cliente.get("/api/v1/funcionarios/9999/turnos").status_code == 404
    invalido = cliente.put(url, json={"inicio": "2026-03-01", "turnos": ["x"]}, headers=cabecalho)
    assert invalido.status_code == 400 and invalido.get_json()["error"]["message"] == "Turnos inválidos."

    def falha(**_kw):
        raise RuntimeError("fila parada")

    monkeypatch.setattr(rotas_turnos.jobs_service, "enqueue_analytics_refresh", falha)
    assert cliente.put(url, json=corpo, headers=cabecalho).status_code == 200  # os turnos ficam salvos
    monkeypatch.setattr(rotas_turnos, "_can_manage_funcionarios", lambda: False)
    assert cliente.get(url).status_code == cliente.get("/api/v1/funcionarios/turnos/pendentes").status_code == 403
