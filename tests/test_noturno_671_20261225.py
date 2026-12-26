"""Adicional noturno, encaixe de batidas, avisos, aceite de ajuste, AFD e AEJ."""

from __future__ import annotations

import base64
import json
import os
import re
from datetime import date, datetime

import pytest

from modelos.funcionarios_model import add_funcionario, get_funcionario
from modelos.ponto_model import upsert_registro
from modelos.usuarios_model import add_usuario
from nucleo import noturno
from nucleo.database import get_conn
from nucleo.security_integrity import sign_user
from nucleo.utils import calc_turn_min
from servicos import (
    ajuste_aceite_service,
    avisos_ponto_service,
    justificativa_service,
    rep_service,
)
from servicos import ponto_service as ponto
from servicos import tablet_piloto_service as tablet

FOTO = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0rosto-sintetico\xff\xd9").decode()
GPS = {"latitude": -23.5, "longitude": -46.6, "precisao": 10, "foto": FOTO}
CLT = {"carga_horaria": 8, "tipo_pagamento": "mensal"}
PJ = {**CLT, "cnpj_terceirizado": "11222333000181"}


@pytest.fixture
def sem_feriado(monkeypatch):
    monkeypatch.setattr(ponto, "is_feriado", lambda _dia: False)


@pytest.fixture(autouse=True)
def banco(tmp_path, monkeypatch):
    """Banco e chave de fotos proprios por teste."""
    from nucleo import database
    from nucleo.signature_photo_crypto import provision_signature_photo_keyring

    anterior = database._active_db_path
    database.set_db_path_for_testing(str(tmp_path / "noturno.db"))
    database.init_db()
    tablet.init_tablet_piloto_db()
    chaves = tmp_path / "fotos-chaves.json"
    monkeypatch.setenv("FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE", str(chaves))
    monkeypatch.setenv("FOLHA_PONTO_SIGNATURE_PHOTO_DIR", str(tmp_path / "fotos-assinatura"))
    provision_signature_photo_keyring(chaves, photo_root=tmp_path / "fotos-assinatura")
    yield
    database._active_db_path = anterior


@pytest.fixture
def pessoas(banco):
    clt = add_funcionario("CLT Ficticio", "111.444.777-35", "", "", "Vigia", 0,
                          "2026-01-05", "Ativo", tipo_pagamento="mensal", salario_mensal=2200)
    pj = add_funcionario("PJ Ficticio", "529.982.247-25", "11.444.777/0001-61", "", "Montador",
                         25, "2026-01-05", "Ativo")
    return clt, pj


@pytest.fixture
def rosto_ok(monkeypatch):
    monkeypatch.setattr(
        ajuste_aceite_service,
        "validar_identidade_facial_aceite",
        lambda _fid, _foto: {"motivo": "reconhecido_sintetico"},
    )


@pytest.mark.parametrize(
    "entrada,saida,esperado",
    [("22:00", "06:00", 480), ("18:00", "00:30", 390), ("08:00", "07:00", 0), ("08:00", "12:00", 240)],
)
def test_turno_que_vira_o_dia_sem_aceitar_erro_de_digitacao(entrada, saida, esperado):
    assert calc_turn_min(entrada, saida) == esperado


def test_mes_fechado_nao_vira_o_dia():
    assert calc_turn_min("22:00", "06:00", vira_dia=False) == 0


@pytest.mark.parametrize(
    "pares,fictos",
    [
        ([("22:00", "06:00")], 549),  # prorrogacao apos as 5h continua noturna
        ([("19:00", "23:00")], 69),  # parcialmente noturno
        ([("22:00", "02:00"), ("03:00", "06:00")], 480),  # intervalo de madrugada
        ([("04:00", "08:00")], 69),  # comeca de madrugada: sem prorrogacao
        ([("08:00", "12:00"), ("", "")], 0),
    ],
)
def test_minutos_noturnos(pares, fictos):
    assert noturno.noturnos_fictos(noturno.segmentos(pares)) == fictos


def test_ultimos_minutos_noturnos():
    trechos = noturno.segmentos([("14:00", "23:00")])
    assert noturno.noturnos_no_fim(trechos, 60) == 60
    assert noturno.noturnos_no_fim(trechos, 0) == 0


def test_clt_recebe_hora_reduzida_e_pj_nao(sem_feriado):
    clt = ponto.calcular_mensalista_dia(CLT, "2026-01-05", "22:00", "06:00", "", "", "", "")
    pj = ponto.calcular_mensalista_dia(PJ, "2026-01-05", "22:00", "06:00", "", "", "", "")
    assert (clt["total"], clt["noturno_min"], clt["extras_50_min"]) == (549, 549, 69)
    # hora extra noturna em cascata: 549 do adicional + metade dos 69 extras
    assert clt["adicional_noturno_min"] == round(549 + 69 * 0.5)
    assert (pj["total"], pj["noturno_min"], pj["adicional_noturno_min"]) == (480, 0, 0)


def test_horista_nao_recebe_adicional_noturno(sem_feriado):
    horista = {"carga_horaria": 8, "tipo_pagamento": "hora"}
    dia = ponto.calcular_mensalista_dia(horista, "2026-01-05", "22:00", "06:00", "", "", "", "")
    assert (dia["total"], dia["noturno_min"], dia["adicional_noturno_min"]) == (480, 0, 0)


def test_domingo_e_feriado(monkeypatch, sem_feriado):
    domingo = ponto.calcular_mensalista_dia(CLT, "2026-01-04", "22:00", "02:00", "", "", "", "")
    assert domingo["extras_100_min"] == 274
    assert domingo["adicional_noturno_min"] == 274 * 2
    monkeypatch.setattr(ponto, "is_feriado", lambda _dia: True)
    feriado = ponto.calcular_mensalista_dia(CLT, "2026-01-05", "22:00", "02:00", "", "", "", "")
    assert feriado["extras_100_min"] == 274


def test_atestado_nao_gera_adicional(sem_feriado):
    dia = ponto.calcular_mensalista_dia(CLT, "2026-01-05", "22:00", "23:00", "", "", "", "", "Atestado")
    assert (dia["total"], dia["noturno_min"]) == (480, 0)


def test_tolerancia_por_batida(monkeypatch):
    horario = {"entrada1": "08:00", "saida1": "12:00", "entrada2": "13:00", "saida2": "17:00"}
    monkeypatch.setattr(
        "servicos.ponto_import_service.expected_schedule_config", lambda: horario
    )
    atraso_unico = ["08:09", "12:00", "13:00", "17:00"]
    assert ponto.aplicar_tolerancia(9, atraso_unico, 480) == (9, 0)
    assert ponto.aplicar_tolerancia(8, ["08:04", "12:04", "13:00", "17:00"], 480) == (0, 8)
    assert ponto.aplicar_tolerancia(12, ["08:03", "11:57", "13:03", "16:57"], 480) == (12, 0)
    assert ponto.aplicar_tolerancia(5, ["08:05", "17:00"], 480) == (0, 5)


@pytest.mark.parametrize("valor,esperado", [("25", 25.0), ("5", 20.0), ("abc", 20.0)])
def test_percentual_noturno_respeita_o_minimo(tmp_path, monkeypatch, valor, esperado):
    arquivo = tmp_path / "config.ini"
    arquivo.write_text(f"[jornada]\nadicional_noturno_percentual = {valor}\n", encoding="utf-8")
    monkeypatch.setattr(ponto, "CONFIG_PATH", str(arquivo))
    assert ponto.percentual_noturno() == esperado
    assert ponto.valor_adicional_noturno(60, 10.0) == pytest.approx(esperado / 10)


@pytest.mark.parametrize(
    "slots,minuto,esperado",
    [
        (["22:00"], 6 * 60, 1),
        (["22:00", "02:00"], 3 * 60, 2),
        (["22:00", "02:00"], 2 * 60 + 2, 1),  # batida repetida
        (["14:00"], 30, 1),
        (["17:00"], 7 * 60, None),  # esqueceu a saida: nao vira jornada de 14h
        (["08:00"], 7 * 60 + 55, None),
        (["18:00", "22:00"], 7 * 60, None),
        (["22:00"], 14 * 60 + 30, None),
        ([], 60, None),
        (["1"] * 6, 60, None),
    ],
)
def test_batida_depois_da_meia_noite(slots, minuto, esperado):
    completos = (slots + [""] * 6)[:6]
    assert noturno.slot_jornada_anterior(completos, minuto) == esperado


def test_batidas_entram_em_ordem():
    vazio = [""] * 6
    assert tablet._proximo_slot(vazio, "16:00:00") == 0
    assert tablet._proximo_slot(["16:00:00", "", "", "", "", ""], "23:00:00") == 1
    assert tablet._proximo_slot(["16:00:00", "", "", "", "", ""], "08:00:00") is None
    assert tablet._proximo_slot(["08:00"] * 6, "23:00:00") is None


def test_facial_primeira_batida_as_16h_e_virada_do_mes(pessoas):
    clt, _pj = pessoas
    tablet._aplicar_batida_facial_principal(clt, "2026-01-31T16:00:00")
    tablet._aplicar_batida_facial_principal(clt, "2026-01-31T23:00:00")
    tablet._aplicar_batida_facial_principal(clt, "2026-01-31T23:30:00")
    tablet._aplicar_batida_facial_principal(clt, "2026-02-01T02:00:00")
    dia = tablet._ponto_do_dia(clt, "2026-01-31")
    assert [dia[c][:5] for c in ("entrada1", "saida1", "entrada2", "saida2")] == [
        "16:00", "23:00", "23:30", "02:00",
    ]
    assert not tablet._ponto_do_dia(clt, "2026-02-01")
    assert dia["noturno_min"] > 0


def test_avisos_de_jornada():
    func = {"carga_horaria": 8}
    textos = avisos_ponto_service.avisos_do_dia(func, {"entrada1": "16:00", "saida1": "23:00"}, "08:00")
    assert any("sem pausa" in t for t in textos)
    assert any("fora da jornada" in t for t in textos)
    longo = {"entrada1": "08:00", "saida1": "13:00", "entrada2": "14:00", "saida2": "20:00", "entrada3": "21:00"}
    textos = avisos_ponto_service.avisos_do_dia(func, longo, "08:00")
    assert any("além da jornada" in t for t in textos)
    assert any("Falta a saída do 3º" in t for t in textos)
    assert not avisos_ponto_service.avisos_do_dia(func, {"entrada1": "08:00"}, "08:00", em_andamento=True)
    assert avisos_ponto_service.avisos_do_dia(func, {"saida1": "08:00"}, "08:00") == ["Falta a entrada do 1º turno."]
    errado = avisos_ponto_service.avisos_do_dia(func, {"entrada1": "08:00", "saida1": "07:00"}, "08:00")
    assert errado == ["Saída do 1º turno antes da entrada."]
    assert not avisos_ponto_service.avisos_do_dia(func, {"entrada1": "FALTA"}, "08:00")
    assert not avisos_ponto_service.avisos_do_dia(func, {"status_dia": "Atestado"}, "08:00")


def test_listar_confirmar_e_anexar_avisos(pessoas):
    clt, _pj = pessoas
    upsert_registro(clt, "2026-01-05", "16:00", "23:00", "", "", "", "")
    (aviso,) = avisos_ponto_service.listar_avisos(clt, 1, 2026)
    assert aviso["data"] == "2026-01-05"
    avisos_ponto_service.confirmar_aviso(clt, "2026-01-05", "teste")
    assert avisos_ponto_service.listar_avisos(clt, 1, 2026) == []
    assert avisos_ponto_service.listar_avisos(999999, 1, 2026) == []
    with pytest.raises(ValueError, match="sem marcações"):
        avisos_ponto_service.confirmar_aviso(clt, "2026-01-06", "teste")
    with get_conn() as conn:
        registro = conn.execute("SELECT id FROM registros_ponto").fetchone()["id"]
    assert avisos_ponto_service.anexar_avisos({"registro_ponto_id": registro})["avisos"]
    assert "avisos" not in avisos_ponto_service.anexar_avisos({"registro_ponto_id": 999999})
    assert "avisos" not in avisos_ponto_service.anexar_avisos({})


def test_falha_no_registro_do_rep_nao_derruba_a_batida(pessoas, monkeypatch):
    def falha():
        raise RuntimeError("sintetico")

    monkeypatch.setattr(rep_service, "sincronizar", falha)
    assert avisos_ponto_service.anexar_avisos({}) == {}


@pytest.mark.parametrize(
    "tipo,data,fim,horarios,erro",
    [
        ("atestado", "2026-01-05", "2026-01-01", {}, "Data final"),
        ("esquecimento", "2026-01-05", "", {}, "ao menos um"),
        ("esquecimento", "2026-01-05", "", {"entrada1": "25:00"}, "inválido"),
        ("esquecimento", "2026-01-05", "2026-01-06", {"entrada1": "08:00"}, "único dia"),
        ("atestado", "2026-01-05", "", {"entrada1": "08:00"}, "só se aplicam"),
    ],
)
def test_pedido_invalido(tipo, data, fim, horarios, erro):
    with pytest.raises(ValueError, match=erro):
        justificativa_service.validar_pedido(tipo, data, fim, horarios)


def test_atestado_de_varios_dias_pula_fim_de_semana(pessoas):
    clt, _pj = pessoas
    justificativa_service.aplicar_aprovacao(
        {"id": 1, "tipo": "atestado", "funcionario_id": clt, "data": "2026-01-09", "data_fim": "2026-01-12"},
        "gestor",
    )
    with get_conn() as conn:
        dias = [r["data"] for r in conn.execute("SELECT data FROM registros_ponto ORDER BY data")]
    assert dias == ["2026-01-09", "2026-01-12"]
    justificativa_service.aplicar_aprovacao({"tipo": "outro"}, "gestor")


def test_ajuste_aprovado_preserva_original_e_pede_aceite(pessoas, rosto_ok):
    clt, _pj = pessoas
    upsert_registro(clt, "2026-01-05", "08:10", "", "", "", "", "")
    pedido = {
        "id": 7, "tipo": "esquecimento", "funcionario_id": clt, "data": "2026-01-05",
        "horarios": json.dumps({"entrada1": "08:10", "saida1": "17:00"}), "descricao": "esqueci",
    }
    justificativa_service.aplicar_aprovacao(pedido, "gestor")
    (aceite,) = ajuste_aceite_service.listar_aceites(clt, apenas_pendentes=True)
    assert aceite["antes"][:2] == ["08:10", ""]
    assert aceite["depois"][:2] == ["08:10", "17:00"]

    with pytest.raises(ValueError, match="Explique"):
        ajuste_aceite_service.responder_aceite(clt, aceite["id"], {**GPS, "aceito": False}, usuario="u", ip="")
    with pytest.raises(ValueError, match="localização"):
        ajuste_aceite_service.responder_aceite(clt, aceite["id"], {"aceito": True}, usuario="u", ip="")
    with pytest.raises(ValueError, match="inválida"):
        ajuste_aceite_service.responder_aceite(
            clt, aceite["id"], {**GPS, "latitude": 999, "aceito": True}, usuario="u", ip=""
        )
    with pytest.raises(ValueError, match="Não há ajuste"):
        ajuste_aceite_service.responder_aceite(clt, 999999, {**GPS, "aceito": True}, usuario="u", ip="")
    resposta = ajuste_aceite_service.responder_aceite(
        clt, aceite["id"], {**GPS, "aceito": True}, usuario="u", ip="127.0.0.1"
    )
    assert resposta["status"] == "aceito" and len(resposta["comprovante_hash"]) == 64
    assert ajuste_aceite_service.listar_aceites(clt)[0]["status"] == "aceito"


def test_pedido_do_funcionario_ja_vem_aceito(pessoas):
    clt, _pj = pessoas
    pedido = {
        "id": 8, "tipo": "esquecimento", "funcionario_id": clt, "data": "2026-01-05",
        "horarios": json.dumps({"entrada1": "08:00"}), "foto_hash": "abc", "criado_em": "2026-01-05T09:00:00",
    }
    justificativa_service.aplicar_aprovacao(pedido, "gestor")
    assert ajuste_aceite_service.listar_aceites(clt)[0]["status"] == "aceito"


def test_ajuste_que_muda_enquanto_responde(pessoas, rosto_ok, monkeypatch):
    clt, _pj = pessoas
    with get_conn() as conn:
        ajuste_aceite_service.abrir_aceite(conn, clt, "2026-01-05", [""], ["08:00"], "m", "g")
        ajuste_aceite_service.abrir_aceite(conn, clt, "2026-01-05", ["x"], ["x"], "igual", "g")
        conn.commit()
    (aceite,) = ajuste_aceite_service.listar_aceites(clt)
    original = ajuste_aceite_service.coletar_evidencia

    def concorrente(*args):
        with get_conn() as conn:
            conn.execute("UPDATE ponto_ajuste_aceites SET status='substituido'")
            conn.commit()
        return original(*args)

    monkeypatch.setattr(ajuste_aceite_service, "coletar_evidencia", concorrente)
    with pytest.raises(ValueError, match="mudou"):
        ajuste_aceite_service.responder_aceite(clt, aceite["id"], {**GPS, "aceito": True}, usuario="u", ip="")


def _inserir_batida(uuid, fid, quando, origem="portal", modo="online"):
    tablet.init_tablet_piloto_db()
    with tablet.get_tablet_conn() as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            "INSERT INTO tablet_batidas (uuid_batida, dispositivo_id, funcionario_id_sistema, "
            "data_hora_local, data_hora_servidor, origem, modo) VALUES (?, 1, ?, ?, ?, ?, ?)",
            (uuid, fid, quando, quando, origem, modo),
        )
        conn.commit()


def test_crc_do_leiaute():
    assert rep_service.crc16("123456789") == "2189"


def test_afd_aej_e_comprovante_somente_clt(pessoas):
    clt, pj = pessoas
    _inserir_batida("u1", clt, "2026-01-05T08:00:00")
    _inserir_batida("u2", clt, "2026-01-05T12:00:00", "kiosk", "offline")
    _inserir_batida("u3", pj, "2026-01-05T08:00:00")
    upsert_registro(clt, "2026-01-05", "08:00", "17:00", "", "", "", "")
    upsert_registro(clt, "2026-01-06", "", "", "", "", "", "", "Falta")
    upsert_registro(pj, "2026-01-05", "08:00", "17:00", "", "", "", "")

    nome, conteudo = rep_service.gerar_afd("2026-01-01", "2026-01-31")
    linhas = conteudo.decode("iso-8859-1").split("\r\n")[:-1]
    assert nome.startswith("AFD") and nome.endswith("REP_P.txt")
    assert [len(x) for x in linhas] == [302, 331, 118, 137, 137, 64, 100]
    assert linhas[0][-4:] == rep_service.crc16(linhas[0][:-4])
    assert linhas[3][9] == "7" and linhas[3][-64:] != linhas[4][-64:]
    assert linhas[4][70:73] == "041"  # coletor do terminal, off-line
    assert linhas[-2] == "9" * 9 + "000000001" + "0" * 18 + "000000001" + "0" * 9 + "000000002" + "9"
    assert rep_service.sincronizar() == 0

    _nome, aej = rep_service.gerar_aej("2026-01-01", "2026-01-31")
    registros = [x.split("|") for x in aej.decode("iso-8859-1").split("\r\n")[:-2]]
    assert [r[0] for r in registros] == ["01", "02", "03", "04", "05", "05", "05", "07", "08", "99"]
    fontes = {(r[4], r[6]) for r in registros if r[0] == "05"}
    assert fontes == {("E", "O"), ("S", "I"), ("D", "O")}

    with get_conn() as conn, pytest.raises(Exception, match="nao pode ser apagado"):
        conn.execute("DELETE FROM rep_registros")

    itens = rep_service.listar_comprovantes(clt)
    assert {i["nsr"] is not None for i in itens} == {True}
    assert rep_service.gerar_comprovante_pdf(clt, "u1").startswith(b"%PDF")
    assert rep_service.listar_comprovantes(pj)[0]["nsr"] is None
    assert rep_service.gerar_comprovante_pdf(pj, "u3").startswith(b"%PDF")
    assert rep_service.gerar_comprovante_pdf(clt, "u3") is None
    assert avisos_ponto_service.anexar_avisos({"uuid_batida": "u1"})["nsr"]
    assert avisos_ponto_service.anexar_avisos("texto") == "texto"


def test_cadastro_alterado_gera_novo_registro(pessoas):
    clt, _pj = pessoas
    _inserir_batida("a1", clt, "2026-01-05T08:00:00")
    rep_service.sincronizar()
    func = dict(get_funcionario(clt, force_all=True, system_access=True))
    with get_conn() as conn:
        rep_service._garantir_cadastro(conn, "5", clt, "x" * 68, rep_service.data_hora(datetime.now()))
        conn.commit()
        operacoes = conn.execute("SELECT COUNT(*) FROM rep_registros WHERE tipo='5'").fetchone()[0]
    assert func and operacoes == 2


def test_meses_fechados_mantem_a_regra_antiga(monkeypatch, sem_feriado):
    monkeypatch.setattr(ponto, "periodo_esta_fechado", lambda _m, _a: True)
    noite = ponto.calcular_mensalista_dia(CLT, "2026-01-05", "22:00", "06:00", "", "", "", "")
    assert (noite["total"], noite["noturno_min"]) == (0, 0)
    sobra = ponto.calcular_mensalista_dia(CLT, "2026-01-05", "08:00", "16:09", "", "", "", "")
    falta = ponto.calcular_mensalista_dia(CLT, "2026-01-05", "08:00", "15:51", "", "", "", "")
    assert sobra["tolerancia_aplicada_min"]["extras"] == 9
    assert falta["tolerancia_aplicada_min"]["faltas"] == 9


def _cliente(app, usuario, senha):
    cliente = app.test_client()
    pagina = cliente.get("/login").get_data(as_text=True)
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', pagina).group(1)
    cliente.post("/login", data={"username": usuario, "password": senha, "csrf_token": csrf})
    pagina = cliente.get("/", follow_redirects=True).get_data(as_text=True)
    token = re.search(r'name="csrf-token" content="([^"]+)"', pagina)
    cliente.environ_base["HTTP_X_CSRFTOKEN"] = token.group(1) if token else csrf
    return cliente


def _liberar(username):
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username=?", (username,))
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username=?", (username,)).fetchone()[0])
        sign_user(conn, uid)
        conn.commit()


def test_portal_do_funcionario(app, pessoas, rosto_ok):
    clt, _pj = pessoas
    add_usuario("clt.portal", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", clt)
    _liberar("clt.portal")
    upsert_registro(clt, date.today().replace(day=1).isoformat(), "16:00", "23:00", "", "", "", "")
    _inserir_batida("h1", clt, "2026-01-05T08:00:00")
    c = _cliente(app, "clt.portal", os.environ["FOLHA_PONTO_SENHA_TESTE"])

    assert c.get("/app/funcionario/justificativas").status_code == 200
    assert "NSR" in c.get("/app/funcionario/comprovantes").get_data(as_text=True)
    assert c.get("/app/funcionario/comprovantes/h1.pdf").data.startswith(b"%PDF")
    assert c.get("/app/funcionario/comprovantes/nao-existe.pdf").status_code == 404

    avisos = c.get("/api/v1/portal/ponto/avisos").get_json()
    assert avisos["ok"]
    dia = date.today().replace(day=1).isoformat()
    assert c.post("/api/v1/portal/ponto/avisos", json={"data": dia}).status_code == 200
    assert c.post("/api/v1/portal/ponto/avisos", json={"data": "2000-01-01"}).status_code == 400

    with get_conn() as conn:
        ajuste_aceite_service.abrir_aceite(conn, clt, "2026-01-05", [""], ["08:00"], "m", "g")
        conn.commit()
    (aceite,) = c.get("/api/v1/portal/ponto/aceites").get_json()["data"]["aceites"]
    url = f"/api/v1/portal/ponto/aceites/{aceite['id']}"
    assert c.post(url, json={"aceito": True}).status_code == 400
    assert c.post(url, json={**GPS, "aceito": True}).status_code == 200

    pedido = {"tipo": "esquecimento", "data": "2026-01-06", "descricao": "Esqueci de bater",
              "horarios": {"entrada1": "08:00"}}
    assert c.post("/api/v1/portal/justificativas", json=pedido).status_code == 400
    assert c.post("/api/v1/portal/justificativas", json={**pedido, **GPS}).status_code in (200, 201)


def test_arquivos_fiscais_so_para_admin(app, pessoas):
    clt, _pj = pessoas
    senha = os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"]
    add_usuario("clt.fiscal", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", clt)
    _liberar("admin")
    _liberar("clt.fiscal")
    admin = _cliente(app, "admin", senha)
    periodo = "?inicio=2026-01-01&fim=2026-01-31"
    for tipo in ("afd", "aej"):
        resposta = admin.get(f"/ponto/arquivos-fiscais/{tipo}{periodo}")
        assert resposta.status_code == 200 and "attachment" in resposta.headers["Content-Disposition"]
    assert admin.get(f"/ponto/arquivos-fiscais/outro{periodo}").status_code == 404
    assert admin.get("/ponto/arquivos-fiscais/afd").status_code == 400
    assert "Arquivos da fiscalização" in admin.get("/relatorios").get_data(as_text=True)

    funcionario = _cliente(app, "clt.fiscal", os.environ["FOLHA_PONTO_SENHA_TESTE"])
    assert funcionario.get(f"/ponto/arquivos-fiscais/afd{periodo}").status_code in (302, 403)


def test_gestor_ve_e_confirma_avisos(app, pessoas):
    clt, _pj = pessoas
    _liberar("admin")
    upsert_registro(clt, "2026-01-05", "16:00", "23:00", "", "", "", "")
    admin = _cliente(app, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    assert "Avisos de jornada" in admin.get("/ponto/pendencias?mes=1&ano=2026").get_data(as_text=True)
    corpo = {"funcionario_id": clt, "data": "2026-01-05"}
    assert admin.post("/api/v1/ponto/avisos/confirmar", json=corpo).status_code == 200
    assert admin.post("/api/v1/ponto/avisos/confirmar", json={**corpo, "data": "2000-01-01"}).status_code == 400


def test_gestao_mostra_os_horarios_pedidos(app, pessoas):
    clt, _pj = pessoas
    _liberar("admin")
    with app.test_request_context():
        assert app.jinja_env.filters["from_json"]('{"entrada1": "08:00"}') == {"entrada1": "08:00"}


def test_periodo_sem_tabela_de_fechamento(monkeypatch):
    import sqlite3

    from servicos import fechamento_guiado_service

    def sem_tabela(_mes, _ano):
        raise sqlite3.OperationalError("no such table")

    monkeypatch.setattr(fechamento_guiado_service, "periodo_esta_fechado", sem_tabela)
    assert ponto.periodo_esta_fechado(1, 2026) is False


def test_apagar_batida_feita_depois_da_meia_noite(pessoas):
    clt, _pj = pessoas
    tablet._aplicar_batida_facial_principal(clt, "2026-01-05T22:00:00")
    tablet._aplicar_batida_facial_principal(clt, "2026-01-06T06:00:00")
    # A mesma batida repetida cai num campo ja preenchido do dia anterior.
    tablet._aplicar_batida_facial_principal(clt, "2026-01-06T06:01:00")
    assert tablet._ponto_do_dia(clt, "2026-01-06") == {}
    assert tablet._delete_registro_ponto_for_batida(
        {"funcionario_id_sistema": clt, "data_hora_local": "2026-01-06T06:00:00"}
    )
    assert "06:00:00" not in tablet._ponto_do_dia(clt, "2026-01-05").values()


def test_paginas_do_portal_recusam_pedidos_invalidos(app, pessoas):
    clt, _pj = pessoas
    add_usuario("clt.paginas", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", clt)
    _liberar("clt.paginas")
    _liberar("admin")
    c = _cliente(app, "clt.paginas", os.environ["FOLHA_PONTO_SENHA_TESTE"])
    assert c.get("/app/funcionario/justificativas?mes=13").status_code == 400

    admin = _cliente(app, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    for pagina in ("justificativas", "comprovantes"):
        assert admin.get(f"/app/funcionario/{pagina}").status_code == 302

    with get_conn() as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("DELETE FROM funcionarios WHERE id=?", (clt,))
        conn.commit()
    for pagina in ("justificativas", "comprovantes"):
        assert c.get(f"/app/funcionario/{pagina}").status_code == 404


def test_confirmar_aviso_e_arquivos_exigem_permissao(app, pessoas, monkeypatch):
    clt, _pj = pessoas
    _liberar("admin")
    corpo = {"funcionario_id": clt, "data": "2026-01-05"}
    admin = _cliente(app, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    monkeypatch.setattr("rotas.ponto_rotas.can_access_employee", lambda _conn, _fid: False)
    assert admin.post("/api/v1/ponto/avisos/confirmar", json=corpo).status_code == 403
    monkeypatch.setattr("rotas.ponto_rotas.has_permission", lambda _permissao: False)
    assert admin.post("/api/v1/ponto/avisos/confirmar", json=corpo).status_code == 403
    with app.test_request_context("/ponto/arquivos-fiscais/afd"):
        from flask import session

        session["role"] = "padrao"
        resposta = app.make_response(app.view_functions["ponto_arquivo_fiscal"].__wrapped__("afd"))
    assert resposta.status_code in (302, 403)


def test_pdf_do_ponto_mostra_horas_noturnas(app, pessoas):
    clt, _pj = pessoas
    _liberar("admin")
    upsert_registro(clt, "2026-01-05", "22:00", "06:00", "", "", "", "")
    admin = _cliente(app, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    func = dict(get_funcionario(clt, force_all=True, system_access=True))
    days = ponto.build_ponto_days(clt, 1, 2026, force_all=True)
    totais = dict.fromkeys(
        ("total", "extras_50", "extras_100", "faltas", "dias_trabalhados", "dias_falta"), 0
    )
    assert sum(d.get("noturno_min", 0) for d in days) > 0
    with app.test_request_context():
        assert ponto.exportar_ponto_pdf(func, days, totais, 1, 2026)
    assert admin


def test_gestor_lanca_e_aprova_pedido_de_ajuste(app, pessoas, monkeypatch):
    from nucleo.database import set_current_session
    from servicos.analytics_service import AnalyticsService

    clt, _pj = pessoas
    pedido = {
        "funcionario_id": clt,
        "tipo": "esquecimento",
        "descricao": "Esqueci de bater",
        "horarios": {"entrada1": "08:00"},
    }

    def recusar(_row, _usuario):
        raise ValueError("dia sem vaga")

    with app.test_request_context():
        set_current_session("admin", "admin", None)
        servico = AnalyticsService()
        monkeypatch.setattr(justificativa_service, "aplicar_aprovacao", recusar)
        erro = servico.criar_justificativa({**pedido, "data": "2026-01-05", "status": "aprovado"})
        assert erro == {"erro": "dia sem vaga"}
        with get_conn() as conn:
            jid, status = conn.execute("SELECT id, status FROM justificativas_ponto").fetchone()
        assert status == "pendente"
        assert servico.atualizar_justificativa(jid, {"status": "aprovado"}) == erro

        monkeypatch.setattr(justificativa_service, "aplicar_aprovacao", lambda _r, _u: None)
        assert isinstance(
            servico.criar_justificativa({**pedido, "data": "2026-01-06", "status": "aprovado"}), list
        )
        assert isinstance(servico.atualizar_justificativa(jid, {"status": "aprovado"}), list)
        assert "erro" in servico.atualizar_justificativa(jid, {"status": "pendente"})


def test_empresa_sem_chave_de_fotos_recebe_aviso_claro(pessoas, rosto_ok, tmp_path, monkeypatch):
    clt, _pj = pessoas
    monkeypatch.setenv("FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE", str(tmp_path / "ausente.json"))
    with pytest.raises(ValueError, match="guarda das fotos"):
        ajuste_aceite_service.coletar_evidencia(clt, "2026-01-05", GPS)


def test_tela_inicial_mostra_o_que_espera_decisao(app, pessoas):
    clt, _pj = pessoas
    _liberar("admin")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO justificativas_ponto (funcionario_id, data, tipo, descricao, status, "
            "horarios, criado_em, atualizado_em) VALUES (?, '2026-01-05', 'esquecimento', "
            "'Esqueci de bater', 'pendente', ?, '2026-01-05', '2026-01-05')",
            (clt, '{"entrada1": "08:00"}'),
        )
        conn.commit()
    admin = _cliente(app, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    pedidos = admin.get("/api/v1/dashboard").get_json()["data"]["pedidos_pendentes"]
    (item,) = pedidos["justificativas"]
    assert (item["nome"], item["horarios"], item["tem_anexo"]) == ("CLT Ficticio", {"entrada1": "08:00"}, False)
    assert (pedidos["ferias"], pedidos["documentos"]) == (0, 0)
    assert 'id="pedidos-wrap"' in admin.get("/dashboard").get_data(as_text=True)
