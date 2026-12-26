"""Ferias, locais permitidos, atrasos, documentos pedidos e entregas de EPI."""

from __future__ import annotations

import base64
import io
import os
import re
from datetime import date, timedelta

import pytest
from werkzeug.datastructures import FileStorage

from modelos.funcionarios_model import add_funcionario, get_funcionario
from modelos.ponto_model import upsert_registro
from modelos.usuarios_model import add_usuario, get_permission_profile, replace_access_policy
from nucleo.database import get_conn, set_current_session
from nucleo.security_integrity import sign_user
from rotas import rh_rotas
from servicos import (
    ajuste_aceite_service,
    atrasos_service,
    avisos_ponto_service,
    cerca_service,
    documentos_rh_service,
    equipamentos_service,
    ferias_service,
    rh_comum_service,
)
from servicos import tablet_piloto_service as tablet

FOTO = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0rosto-sintetico\xff\xd9").decode()
GPS = {"latitude": -23.5, "longitude": -46.6, "precisao": 10, "foto": FOTO}
PDF = b"%PDF-1.4 documento sintetico"
SEDE = {"nome": "Sede", "latitude": "-23,5", "longitude": "-46.6", "raio_metros": "100"}


class Relogio(date):
    """Data fixa: 01/07/2026, uma quarta-feira."""

    atual = date(2026, 7, 1)

    @classmethod
    def today(cls):
        return cls(cls.atual.year, cls.atual.month, cls.atual.day)


@pytest.fixture(autouse=True)
def banco(tmp_path, monkeypatch):
    """Banco e chave de fotos proprios por teste, com sessao de administrador."""
    from nucleo import database
    from nucleo.signature_photo_crypto import provision_signature_photo_keyring

    anterior = database._active_db_path
    database.set_db_path_for_testing(str(tmp_path / "rh.db"))
    database.init_db()
    tablet.init_tablet_piloto_db()
    chaves = tmp_path / "fotos-chaves.json"
    monkeypatch.setenv("FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE", str(chaves))
    monkeypatch.setenv("FOLHA_PONTO_SIGNATURE_PHOTO_DIR", str(tmp_path / "fotos-assinatura"))
    provision_signature_photo_keyring(chaves, photo_root=tmp_path / "fotos-assinatura")
    set_current_session("admin", "admin", None)
    yield
    set_current_session(None, None, None)
    database._active_db_path = anterior


@pytest.fixture
def relogio(monkeypatch):
    monkeypatch.setattr(Relogio, "atual", date(2026, 7, 1))
    for modulo in (ferias_service, atrasos_service, equipamentos_service):
        monkeypatch.setattr(modulo, "date", Relogio)
    monkeypatch.setattr(ferias_service, "is_feriado", lambda _dia: False)
    monkeypatch.setattr(atrasos_service, "is_feriado", lambda _dia: False)
    return Relogio


@pytest.fixture
def pessoas(banco):
    clt = add_funcionario("CLT Ficticio", "111.444.777-35", "", "", "Vigia", 0, "2025-03-10", "Ativo",
                          tipo_pagamento="mensal", salario_mensal=2200, carga_horaria=8.75, departamento="Obra")
    pj = add_funcionario("PJ Ficticio", "529.982.247-25", "11.444.777/0001-61", "", "Montador", 25,
                         "2025-03-10", "Ativo", departamento="Loja")
    return clt, pj


@pytest.fixture
def rosto_ok(monkeypatch):
    monkeypatch.setattr(
        ajuste_aceite_service, "validar_identidade_facial_aceite", lambda _fid, _foto: {"motivo": "reconhecido"}
    )


def _func(fid):
    return dict(get_funcionario(fid, force_all=True))


def _dia(fid, dia):
    with get_conn() as conn:
        linha = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?", (fid, dia)
        ).fetchone()
    return dict(linha) if linha else None


def _pedir(fid, inicio, dias, *, periodo="2025-03-10", gestor=False, ator=None, **extra):
    dados = {"periodo": periodo, "inicio": inicio, "dias": dias, **extra}
    return ferias_service.registrar(fid, dados, usuario="u", gestor=gestor, ator_id=ator)


def _decidir(ferias_id, acao, motivo="motivo sintetico", ator=None):
    return ferias_service.decidir(ferias_id, acao, {"motivo": motivo}, usuario="gestor", ator_id=ator)


def _batida(uuid, fid, quando, *, lat=None, lon=None, precisao=None, registro=None):
    with tablet.get_tablet_conn() as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            "INSERT INTO tablet_batidas (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local, "
            "data_hora_servidor, origem, modo, latitude, longitude, precisao_metros, registro_ponto_id) "
            "VALUES (?, 1, ?, ?, ?, 'mobile', 'online', ?, ?, ?, ?)",
            (uuid, fid, quando, quando, lat, lon, precisao, registro),
        )
        conn.commit()


def _arquivo(conteudo=PDF, nome="rg.pdf"):
    return FileStorage(stream=io.BytesIO(conteudo), filename=nome)


# --- Ferias -----------------------------------------------------------------


@pytest.mark.parametrize(
    "faltas,dias",
    [(0, 30), (5, 30), (6, 24), (14, 24), (15, 18), (23, 18), (24, 12), (32, 12), (33, 0)],
)
def test_faltas_reduzem_o_direito(faltas, dias):
    assert ferias_service.direito_dias(faltas) == dias


def test_periodos_aquisitivos(relogio, pessoas):
    clt, pj = pessoas
    for passo in range(6):
        upsert_registro(clt, (date(2025, 6, 2) + timedelta(days=passo)).isoformat(), "", "", "", "", "", "", "Falta")
    primeiro, segundo = ferias_service.periodos(_func(clt))
    assert (primeiro["inicio"], primeiro["fim"], primeiro["limite"]) == ("2025-03-10", "2026-03-09", "2027-03-09")
    assert (primeiro["faltas"], primeiro["direito"], primeiro["saldo"], primeiro["alerta"]) == (6, 24, 24, "")
    assert (segundo["inicio"], segundo["direito"]) == ("2026-03-10", 30)
    assert ferias_service.periodos(_func(pj)) == []
    base = {**_func(clt), "data_admissao": ""}
    assert ferias_service.periodos(base) == []
    assert ferias_service.periodos({**base, "data_admissao": "2026-12-01"}) == []
    assert len(ferias_service.periodos({**base, "data_admissao": "2025-12-01"})) == 1
    bissexto = ferias_service.periodos({**base, "data_admissao": "2024-02-29"})
    assert [p["inicio"] for p in bissexto] == ["2024-02-29", "2025-03-01", "2026-03-01"]


def test_alerta_do_prazo_de_concessao(relogio, pessoas):
    clt, pj = pessoas
    assert ferias_service.prazos([_func(clt), _func(pj)]) == []
    assert "termina em 09/03/2027" in ferias_service.periodos(_func(clt), date(2027, 1, 20))[0]["alerta"]
    relogio.atual = date(2027, 4, 1)
    (prazo,) = ferias_service.prazos([_func(clt)])
    assert prazo["nome"] == "CLT Ficticio" and "venceu em 09/03/2027" in prazo["alerta"]


@pytest.mark.parametrize(
    "campos,erro",
    [
        ({"inicio": "2026-08-03", "dias": 31}, "dias"),
        ({"inicio": "", "dias": 30}, "obrigatorio"),
        ({"inicio": "2026-08-03", "dias": 30, "periodo": "2030-01-01"}, "não encontrado"),
        ({"inicio": "2026-06-01", "dias": 30}, "já passou"),
        ({"inicio": "2026-08-03", "dias": 30, "periodo": "2026-03-10"}, "completar o período"),
        ({"inicio": "2026-08-07", "dias": 30}, "2 dias antes"),
        ({"inicio": "2026-08-08", "dias": 30}, "2 dias antes"),
        ({"inicio": "2026-08-11", "dias": 30}, "2 dias antes"),
        ({"inicio": "2026-08-03", "dias": 13}, None),
        ({"inicio": "2026-08-03", "dias": 4}, "Divisão"),
        ({"inicio": "2026-08-03", "dias": 27}, "Divisão"),
        ({"inicio": "2026-08-03", "dias": 30, "abono": 1}, "Saldo insuficiente"),
        ({"inicio": "2026-08-03", "dias": 20, "abono": 10}, "abono devia ser pedido até 22/02/2026"),
    ],
)
def test_regras_do_pedido(relogio, pessoas, monkeypatch, campos, erro):
    monkeypatch.setattr(ferias_service, "is_feriado", lambda dia: dia == "2026-08-13")
    clt, _pj = pessoas
    if erro is None:
        assert _pedir(clt, **campos)["avisos"] == []
        return
    with pytest.raises(ValueError, match=erro):
        _pedir(clt, **campos)


def test_divisao_em_ate_tres_periodos(relogio, pessoas):
    clt, pj = pessoas
    _pedir(clt, "2026-08-03", 8)
    _pedir(clt, "2026-09-01", 8)
    with pytest.raises(ValueError, match="Divisão"):  # sobrariam 4 dias num quarto periodo
        _pedir(clt, "2026-10-05", 10)
    with pytest.raises(ValueError, match="nessas datas"):
        _pedir(clt, "2026-08-10", 14)
    _pedir(clt, "2026-10-05", 14)
    with pytest.raises(ValueError, match="restam 0 dias"):
        _pedir(clt, "2026-11-03", 5)
    with pytest.raises(ValueError, match="só para funcionário CLT"):
        _pedir(pj, "2026-08-03", 30)


def test_abono_dentro_do_prazo_e_limite_de_um_terco(relogio, pessoas):
    clt, _pj = pessoas
    novo = {"periodo": "2026-03-10"}
    with pytest.raises(ValueError, match="1/3"):
        for passo in range(6):
            upsert_registro(clt, f"2026-04-{passo + 6:02d}", "", "", "", "", "", "", "Falta")
        _pedir(clt, "2027-03-15", 14, abono=9, **novo)
    assert _pedir(clt, "2027-03-15", 16, abono=8, **novo)["avisos"] == []


def test_gestor_recebe_avisos_sem_bloqueio(relogio, pessoas):
    clt, _pj = pessoas
    fora_do_prazo = _pedir(clt, "2026-07-06", 20, abono=10, gestor=True)
    assert "abono devia ser pedido" in fora_do_prazo["avisos"][0]
    assert "menos de 30 dias" in fora_do_prazo["avisos"][1]
    _decidir(fora_do_prazo["id"], "recusar")
    (passa_do_limite,) = _pedir(clt, "2027-03-01", 30)["avisos"]
    assert "depois do prazo de concessão (09/03/2027)" in passa_do_limite
    relogio.atual = date(2027, 1, 20)
    _decidir(2, "cancelar")
    (perto,) = _pedir(clt, "2027-02-22", 15)["avisos"][:1]
    assert "termina em 09/03/2027" in perto


def test_aprovar_marca_so_dias_livres_e_cancelar_desfaz(relogio, pessoas, monkeypatch):
    clt, _pj = pessoas
    upsert_registro(clt, "2026-08-05", "07:30", "11:45", "", "", "", "")
    pedido = _pedir(clt, "2026-08-03", 30)["id"]
    fechado = ["nenhum"]
    monkeypatch.setattr(ferias_service, "periodo_esta_fechado", lambda mes, _ano: mes == fechado[0])
    aprovado = _decidir(pedido, "aprovar", motivo="")
    assert aprovado["status"] == "aprovado" and aprovado["dias_pulados"] == ["2026-08-05"]
    assert _dia(clt, "2026-08-05")["status_dia"] == "Trabalho"
    assert {_dia(clt, dia)["status_dia"] for dia in ("2026-08-03", "2026-08-04", "2026-09-01")} == {"Férias"}
    assert _dia(clt, "2026-08-03")["horas_falta"] == 0

    upsert_registro(clt, "2026-08-10", "07:30", "11:45", "13:30", "18:00", "", "", "Férias")
    upsert_registro(clt, "2026-08-11", "", "", "", "", "", "", "Falta")
    fechado[0] = 9
    cancelado = _decidir(pedido, "cancelar")
    assert cancelado["dias_pulados"] == ["2026-09-01"]
    assert _dia(clt, "2026-08-03") is None
    trabalhado = _dia(clt, "2026-08-10")
    assert (trabalhado["status_dia"], trabalhado["entrada1"]) == ("Trabalho", "07:30")
    assert _dia(clt, "2026-08-11")["status_dia"] == "Falta"
    assert _dia(clt, "2026-09-01")["status_dia"] == "Férias"
    with pytest.raises(ValueError, match="já foi decidido"):
        _decidir(pedido, "cancelar")


def test_aprovar_nao_toca_mes_fechado(relogio, pessoas, monkeypatch):
    clt, _pj = pessoas
    pedido = _pedir(clt, "2026-08-03", 30)["id"]
    monkeypatch.setattr(ferias_service, "periodo_esta_fechado", lambda mes, _ano: mes == 9)
    assert _decidir(pedido, "aprovar", motivo="")["dias_pulados"] == ["2026-09-01"]
    assert _dia(clt, "2026-09-01") is None


def test_ninguem_decide_as_proprias_ferias(relogio, pessoas):
    clt, _pj = pessoas
    pedido = _pedir(clt, "2026-08-03", 30, gestor=True, ator=clt)["id"]
    with pytest.raises(PermissionError):
        _decidir(pedido, "aprovar", ator=clt)
    with pytest.raises(PermissionError):
        _pedir(clt, "2026-05-04", 10, gestor=True, ator=clt, historico="1")
    with pytest.raises(ValueError, match="Ação inválida"):
        _decidir(pedido, "apagar")
    with pytest.raises(ValueError, match="Registro não encontrado"):
        _decidir(999, "aprovar")
    with pytest.raises(ValueError, match="motivo"):
        _decidir(pedido, "recusar", motivo="x")


def test_faltas_novas_barram_a_aprovacao(relogio, pessoas):
    clt, _pj = pessoas
    pedido = _pedir(clt, "2026-08-03", 30)["id"]
    for passo in range(6):
        upsert_registro(clt, f"2026-02-{passo + 2:02d}", "", "", "", "", "", "", "Falta")
    with pytest.raises(ValueError, match="faltas do período"):
        _decidir(pedido, "aprovar", motivo="")


def test_historico_acerta_o_saldo_sem_mexer_no_ponto(relogio, pessoas):
    clt, _pj = pessoas
    with pytest.raises(ValueError, match="já começaram"):
        _pedir(clt, "2026-08-03", 10, gestor=True, historico="1")
    _pedir(clt, "2026-05-04", 3, gestor=True, historico=True)
    assert _dia(clt, "2026-05-04") is None
    assert ferias_service.periodos(_func(clt))[0]["saldo"] == 27
    # O funcionario nao registra historico: vira pedido comum e segue as regras.
    with pytest.raises(ValueError, match="já passou"):
        _pedir(clt, "2026-06-01", 5, historico="1")
    _pedir(clt, "2026-08-03", 13)
    assert _pedir(clt, "2026-09-01", 14)["avisos"] == []


def test_listar_e_calendario(relogio, pessoas):
    clt, pj = pessoas
    _pedir(clt, "2026-05-28", 10, gestor=True, historico="1")
    pedido = _pedir(clt, "2026-08-03", 20)["id"]
    pendente, historico = ferias_service.listar([_func(clt)])
    assert (pendente["id"], pendente["avisos"], historico["historico"]) == (pedido, [], 1)
    assert ferias_service.listar([_func(pj)]) == []
    semanas = ferias_service.calendario([pendente, historico], 6, 2026)
    assert semanas[0][0] == {"dia": 31, "do_mes": False, "nomes": ["CLT Ficticio"]}
    assert semanas[1][0]["nomes"] == [] and semanas[0][6]["nomes"] == ["CLT Ficticio"]
    sem_admissao = {**_func(clt), "data_admissao": ""}
    assert "data de admissão" in ferias_service.listar([sem_admissao])[0]["avisos"][0]


# --- Locais permitidos ------------------------------------------------------


def test_cadastro_de_locais():
    sede = cerca_service.salvar_local(SEDE, usuario="admin")
    assert cerca_service.salvar_local({**SEDE, "id": sede, "nome": "Sede nova", "ativo": "0"}, usuario="admin") == sede
    (local,) = cerca_service.listar_locais()
    assert (local["nome"], local["latitude"], local["ativo"]) == ("Sede nova", -23.5, 0)
    assert cerca_service.listar_locais(apenas_ativos=True) == []
    for ruim in ({"latitude": "91"}, {"longitude": "abc"}, {"raio_metros": "5"}, {"nome": ""}, {"latitude": "nan"}):
        with pytest.raises(ValueError):
            cerca_service.salvar_local({**SEDE, **ruim}, usuario="admin")


def test_batida_fora_so_avisa(pessoas):
    clt, pj = pessoas
    for fid in pessoas:
        upsert_registro(fid, "2026-01-05", "07:30", "11:45", "13:30", "18:00", "", "")
    registro = {fid: _dia(fid, "2026-01-05")["id"] for fid in pessoas}
    _batida("perto", clt, "2026-01-05T07:30:00", lat=-23.5005, lon=-46.6, registro=registro[clt])
    _batida("longe", clt, "2026-01-05T11:45:00", lat=-23.51, lon=-46.6, precisao=20, registro=registro[clt])
    _batida("impreciso", clt, "2026-01-05T13:30:00", lat=-23.51, lon=-46.6, precisao=1100, registro=registro[clt])
    _batida("sem-gps", clt, "2026-01-05T18:00:00", registro=registro[clt])
    _batida("vizinho", pj, "2026-01-05T07:30:00", lat=-23.503, lon=-46.6, registro=registro[pj])
    equipe = [_func(clt), _func(pj)]
    antes = _dia(clt, "2026-01-05")

    assert cerca_service.batidas_fora(1, 2026, equipe) == []  # sem local cadastrado
    assert avisos_ponto_service.listar_avisos(clt, 1, 2026) == []
    batida = {"uuid_batida": "x", "latitude": -23.51, "longitude": -46.6, "data_hora_local": "2026-01-05T11:45:00"}
    assert avisos_ponto_service.anexar_avisos(batida) == batida

    cerca_service.salvar_local(SEDE, usuario="admin")
    (aviso,) = avisos_ponto_service.listar_avisos(clt, 1, 2026)
    assert aviso["avisos"] == ["Batida das 11:45 fora dos locais permitidos: a 1.1 km de Sede."]
    (do_pj,) = avisos_ponto_service.listar_avisos(pj, 1, 2026)
    assert do_pj["avisos"] == ["Batida das 07:30 fora dos locais permitidos: a 334 m de Sede."]
    assert [item["nome"] for item in cerca_service.batidas_fora(1, 2026, equipe)] == ["CLT Ficticio", "PJ Ficticio"]
    assert _dia(clt, "2026-01-05") == antes

    sem_registro = avisos_ponto_service.anexar_avisos(batida)
    com_registro = avisos_ponto_service.anexar_avisos({**batida, "registro_ponto_id": registro[clt]})
    assert sem_registro["avisos"] == com_registro["avisos"] == aviso["avisos"]
    dentro = {**batida, "latitude": -23.5}
    assert avisos_ponto_service.anexar_avisos(dentro) == dentro
    assert cerca_service.aviso_da_batida({"latitude": None}) == []

    avisos_ponto_service.confirmar_aviso(clt, "2026-01-05", "gestor")
    assert avisos_ponto_service.listar_avisos(clt, 1, 2026) == []


def test_falha_na_conferencia_nao_derruba_a_batida(monkeypatch):
    def quebra(**_kwargs):
        raise RuntimeError("banco ocupado")

    monkeypatch.setattr(cerca_service, "listar_locais", quebra)
    assert cerca_service.aviso_da_batida({"latitude": 0, "longitude": 0}) == []


# --- Atrasos ----------------------------------------------------------------


def _escala(fid, entrada, saida, dias):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO escalas_funcionarios (funcionario_id, nome, hora_entrada, hora_saida, dias_semana) "
            "VALUES (?, 'Escala', ?, ?, ?)",
            (fid, entrada, saida, dias),
        )
        conn.commit()


def test_atrasos_pela_jornada_configurada(relogio, pessoas, monkeypatch):
    clt, pj = pessoas
    monkeypatch.setattr(atrasos_service, "is_feriado", lambda dia: dia == "2026-06-04")
    cheio = ("07:50", "11:45", "13:30", "18:00", "", "")
    for dia, marcas, status in (
        ("2026-06-01", cheio, "Trabalho"),
        ("2026-06-02", ("07:30", "11:45", "13:30", "17:00", "", ""), "Trabalho"),
        ("2026-06-03", ("07:34", "11:45", "13:30", "18:00", "", ""), "Trabalho"),  # tolerado
        ("2026-06-04", cheio, "Trabalho"),  # feriado
        ("2026-06-05", cheio, "Folga"),
        ("2026-06-06", cheio, "Trabalho"),  # sabado
        ("2026-06-08", ("07:50", "", "", "", "", ""), "Trabalho"),  # incompleto
        ("2026-06-09", ("FALTA", "FALTA", "13:30", "18:00", "", ""), "Trabalho"),
    ):
        upsert_registro(clt, dia, *marcas, status)
    upsert_registro(pj, "2026-06-01", "10:00", "12:00", "", "", "", "")
    upsert_registro(clt, "2026-07-01", "07:30", "11:45", "", "", "", "")  # hoje, ainda em andamento
    dados = atrasos_service.relatorio(6, 2026, [_func(clt), _func(pj)])
    assert [(i["data"], i["atraso_min"], i["saida_antecipada_min"]) for i in dados["itens"]] == [
        ("2026-06-01", 20, 0), ("2026-06-02", 0, 60),
    ]
    assert dados["totais"] == [
        {"funcionario": "CLT Ficticio", "dias": 2, "atraso_min": 20, "saida_antecipada_min": 60}
    ]
    assert dados["conferir"] == [] and atrasos_service.relatorio(7, 2026, [_func(clt)])["itens"] == []
    csv = atrasos_service.gerar_csv(dados["itens"]).decode("utf-8-sig").splitlines()
    assert csv[0].startswith("funcionario,data") and csv[1].endswith(",07:30,07:50,18:00,18:00,20,0")


def test_atrasos_pela_escala_que_vira_o_dia(relogio, pessoas):
    clt, _pj = pessoas
    _escala(clt, "23:50", "06:00", "0, 6")
    upsert_registro(clt, "2026-06-01", "00:10", "05:30", "", "", "", "")
    upsert_registro(clt, "2026-06-07", "23:54", "06:00", "", "", "", "")  # domingo previsto, tolerado
    (item,) = atrasos_service.relatorio(6, 2026, [_func(clt)])["itens"]
    assert (item["atraso_min"], item["saida_antecipada_min"], item["entrada_prevista"]) == (20, 30, "23:50")


def test_atrasos_avisa_carga_sem_escala(relogio, pessoas):
    clt, _pj = pessoas
    meio = {**_func(clt), "carga_horaria": 4}
    upsert_registro(clt, "2026-06-01", "07:30", "11:45", "", "", "", "")
    assert atrasos_service.relatorio(6, 2026, [meio])["conferir"] == ["CLT Ficticio"]


# --- Documentos -------------------------------------------------------------


def _pedir_documento(*ids, **extra):
    dados = {"funcionarios": list(ids), "titulo": "RG", "prazo": "2026-08-01", **extra}
    return documentos_rh_service.solicitar(dados, usuario="rh")


def test_ciclo_do_documento(pessoas, tmp_path):
    clt, pj = pessoas
    assert _pedir_documento(clt, str(pj), clt) == [clt, pj]
    assert _pedir_documento(clt, funcionarios=clt) == [clt]
    with pytest.raises(ValueError, match="ao menos um"):
        _pedir_documento()
    with pytest.raises(PermissionError):
        _pedir_documento(999)
    with pytest.raises(ValueError, match="não encontrado"):
        documentos_rh_service.abrir(1)

    documentos_rh_service.enviar(1, _arquivo(), usuario="clt")
    (primeiro,) = [p for p in (tmp_path / "documentacao").rglob("*") if p.is_file()]
    assert b"PDF" not in primeiro.read_bytes() and b"JVBER" not in primeiro.read_bytes()
    assert documentos_rh_service.abrir(1) == (PDF, "documento-1.pdf")
    with pytest.raises(ValueError, match="já foi enviado"):
        documentos_rh_service.enviar(1, _arquivo(), usuario="clt")
    with pytest.raises(ValueError, match="motivo"):
        documentos_rh_service.decidir(1, "recusar", {}, usuario="rh")
    with pytest.raises(ValueError, match="Ação inválida"):
        documentos_rh_service.decidir(1, "apagar", {}, usuario="rh")
    recusado = documentos_rh_service.decidir(1, "recusar", {"motivo": "ilegível"}, usuario="rh")
    assert (recusado["status"], recusado["funcionario_id"]) == ("recusado", clt)

    documentos_rh_service.enviar(1, _arquivo(b"\xff\xd8\xff\xe0foto", "RG.JPEG"), usuario="clt")
    assert not primeiro.exists()
    assert documentos_rh_service.abrir(1) == (b"\xff\xd8\xff\xe0foto", "documento-1.jpg")
    assert documentos_rh_service.decidir(1, "aprovar", {}, usuario="rh")["status"] == "aprovado"
    with pytest.raises(ValueError, match="esperando conferência"):
        documentos_rh_service.decidir(1, "aprovar", {}, usuario="rh")
    assert [d["id"] for d in documentos_rh_service.listar([_func(clt)])] == [3, 1]


def test_envio_recusado_nao_deixa_arquivo(pessoas, tmp_path, monkeypatch):
    clt, _pj = pessoas
    _pedir_documento(clt)
    for ruim in (None, _arquivo(nome="virus.exe"), _arquivo(b"MZ falso"), _arquivo(b"")):
        with pytest.raises(ValueError):
            documentos_rh_service.enviar(1, ruim, usuario="clt")
    monkeypatch.setattr(documentos_rh_service, "LIMITE_BYTES", 5)
    with pytest.raises(ValueError, match="12 MB"):
        documentos_rh_service.enviar(1, _arquivo(), usuario="clt")
    assert not [p for p in (tmp_path / "documentacao").rglob("*") if p.is_file()]


def test_envio_simultaneo_grava_so_um(pessoas, tmp_path, monkeypatch):
    clt, _pj = pessoas
    _pedir_documento(clt)
    pendente = rh_comum_service.carregar("documentos_solicitados", 1)
    documentos_rh_service.enviar(1, _arquivo(), usuario="clt")
    monkeypatch.setattr(documentos_rh_service, "carregar", lambda _tabela, _id: pendente)
    with pytest.raises(ValueError, match="mudou"):
        documentos_rh_service.enviar(1, _arquivo(b"%PDF-outro"), usuario="clt")
    assert len([p for p in (tmp_path / "documentacao").rglob("*") if p.is_file()]) == 1


# --- Equipamentos -----------------------------------------------------------


def _entregar(fid, **extra):
    dados = {"funcionario_id": fid, "equipamento_id": 1, "quantidade": 2, "data": "2026-06-10",
             "motivo": "Admissão", **extra}
    return equipamentos_service.entregar(dados, usuario="rh")


def test_catalogo_e_entrega(relogio, pessoas):
    clt, pj = pessoas
    capacete = {"nome": "Capacete", "ca_numero": "12345", "ca_validade": "2026-01-31"}
    assert equipamentos_service.salvar_equipamento(capacete, usuario="rh") == 1
    entrega = _entregar(clt)
    assert entrega["avisos"] == ["O CA deste item venceu em 31/01/2026."]
    equipamentos_service.salvar_equipamento({**capacete, "id": 1, "ca_validade": "2030-01-31"}, usuario="rh")
    assert _entregar(pj)["avisos"] == []
    (antiga,) = equipamentos_service.listar_entregas([_func(clt)])
    assert antiga["ca_validade"] == "2026-01-31"  # guarda o CA do dia da entrega
    with pytest.raises(ValueError, match="futura"):
        _entregar(clt, data="2026-07-02")
    equipamentos_service.salvar_equipamento({"id": 1, "nome": "Capacete", "ativo": "0"}, usuario="rh")
    assert equipamentos_service.listar_equipamentos()[0]["ativo"] == 0
    with pytest.raises(ValueError, match="inativo"):
        _entregar(clt)
    with get_conn() as conn, pytest.raises(Exception, match="nao pode ser apagada"):
        conn.execute("DELETE FROM equipamento_entregas")


def test_baixa_mantem_o_historico(relogio, pessoas):
    clt, _pj = pessoas
    equipamentos_service.salvar_equipamento({"nome": "Luva"}, usuario="rh")
    for _ in range(2):
        _entregar(clt)
    estado = {"motivo": "gasta", "data": "2026-06-30"}
    with pytest.raises(ValueError, match="Ação inválida"):
        equipamentos_service.baixar(1, "apagar", estado, usuario="rh")
    with pytest.raises(ValueError, match="entre a entrega e hoje"):
        equipamentos_service.baixar(1, "devolver", {**estado, "data": "2026-06-09"}, usuario="rh")
    equipamentos_service.baixar(1, "devolver", estado, usuario="rh")
    equipamentos_service.baixar(2, "cancelar", {"motivo": "lançada errada"}, usuario="rh")
    with pytest.raises(ValueError, match="já foi encerrada"):
        equipamentos_service.baixar(1, "devolver", estado, usuario="rh")
    cancelada, devolvida = equipamentos_service.listar_entregas([_func(clt)])
    assert (devolvida["status"], devolvida["baixa_data"], devolvida["baixa_condicao"]) == (
        "devolvido", "2026-06-30", "gasta")
    assert (cancelada["status"], cancelada["baixa_data"]) == ("cancelado", "2026-07-01")
    with pytest.raises(ValueError, match="esperando a sua confirmação"):
        equipamentos_service.confirmar_recebimento(1, GPS, usuario="clt", ip="")


def test_recibo_com_rosto_e_gps(relogio, pessoas, rosto_ok, monkeypatch):
    clt, _pj = pessoas
    equipamentos_service.salvar_equipamento({"nome": "Bota <b>", "ca_numero": "9", "ca_validade": "2030-01-01"}, usuario="rh")
    equipamentos_service.salvar_equipamento({"nome": "Luva"}, usuario="rh")
    _entregar(clt)
    _entregar(clt, equipamento_id=2)
    with pytest.raises(ValueError, match="GPS"):
        equipamentos_service.confirmar_recebimento(1, {"foto": FOTO}, usuario="clt", ip="")
    pendente = rh_comum_service.carregar("equipamento_entregas", 1)
    comprovante = equipamentos_service.confirmar_recebimento(1, GPS, usuario="clt", ip="127.0.0.1")
    gravada = rh_comum_service.carregar("equipamento_entregas", 1)
    assert gravada["comprovante_hash"] == comprovante and len(comprovante) == 64
    assert gravada["facial"] == "reconhecido" and gravada["foto_hash"]
    equipamentos_service.baixar(2, "devolver", {"motivo": "boa", "data": "2026-06-20"}, usuario="rh")
    assert equipamentos_service.gerar_ficha_pdf(clt).startswith(b"%PDF")
    monkeypatch.setattr(equipamentos_service, "carregar", lambda _tabela, _id: pendente)
    with pytest.raises(ValueError, match="mudou"):
        equipamentos_service.confirmar_recebimento(1, GPS, usuario="clt", ip="")


# --- Telas, permissao e escopo ----------------------------------------------


def _cliente(app, usuario, senha):
    cliente = app.test_client()
    pagina = cliente.get("/login").get_data(as_text=True)
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', pagina).group(1)
    cliente.post("/login", data={"username": usuario, "password": senha, "csrf_token": csrf})
    pagina = cliente.get("/", follow_redirects=True).get_data(as_text=True)
    token = re.search(r'name="csrf-token" content="([^"]+)"', pagina)
    cliente.environ_base["HTTP_X_CSRFTOKEN"] = token.group(1) if token else csrf
    return cliente


def _usuario(app, nome, fid=None, perfil="", setor=""):
    senha = os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD" if nome == "admin" else "FOLHA_PONTO_SENHA_TESTE"]
    if nome != "admin":
        add_usuario(nome, senha, "padrao", fid)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username=?", (nome,))
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username=?", (nome,)).fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    if perfil:
        replace_access_policy(uid, get_permission_profile(perfil)["permissions"], profile_key=perfil,
                              scopes=[{"tipo": "setor", "valor": setor}])
    return _cliente(app, nome, senha)


def test_telas_da_gestao(app, relogio, pessoas):
    clt, pj = pessoas
    admin = _usuario(app, "admin")

    def post(url, **dados):
        return admin.post(f"/api/v1/rh/{url}", json=dados)

    ferias = {"funcionario_id": clt, "periodo": "2025-03-10", "dias": 30}
    assert "Atenção" in post("ferias", **ferias, inicio="2026-07-06").get_json()["message"]
    upsert_registro(clt, "2026-07-08", "07:30", "11:45", "", "", "", "")
    pagina = admin.get(f"/rh/ferias?fid={clt}&mes=7&ano=2026").get_data(as_text=True)
    assert "Aprovar" in pagina and "menos de 30 dias" in pagina and "10/03/2025" in pagina
    aprovado = post("ferias/1/aprovar").get_json()
    assert "não foram alterados: 08/07/2026" in aprovado["message"]
    assert "Cancelar" in admin.get("/rh/ferias?mes=7&ano=2026").get_data(as_text=True)
    assert post("ferias/1/recusar", motivo="tarde demais").status_code == 400
    assert post("ferias/1/cancelar", motivo="mudou a obra").status_code == 200
    assert admin.post("/api/v1/rh/ferias", data="texto").status_code == 400
    assert admin.post(f"/api/v1/rh/ferias/{10**30}/aprovar", json=[1]).status_code == 400
    assert admin.get("/rh/ferias?mes=13").status_code == 400

    assert post("documentos", funcionarios=[clt, pj], titulo="RG", prazo="2026-08-01").status_code == 200
    documentos_rh_service.enviar(1, _arquivo(), usuario="clt")
    assert "Baixar" in admin.get("/rh/documentos").get_data(as_text=True)
    baixado = admin.get("/rh/documentos/1/arquivo")
    assert baixado.data == PDF and "attachment" in baixado.headers["Content-Disposition"]
    with get_conn() as conn:
        links = {linha["url"] for linha in conn.execute("SELECT url FROM notificacoes_portal")}
    assert links == {"/app/funcionario/rh"}
    assert admin.get("/rh/documentos/2/arquivo").status_code == 404
    assert post("documentos/1/recusar", motivo="ilegível").status_code == 200

    assert post("equipamentos", nome="Bota", ca_numero="77").status_code == 200
    entrega = {"funcionario_id": clt, "equipamento_id": 1, "quantidade": 1, "data": "2026-06-10", "motivo": "Troca"}
    assert post("equipamentos/entregas", **entrega).status_code == 200
    assert "Ficha em PDF" in admin.get("/rh/equipamentos").get_data(as_text=True)
    assert admin.get(f"/rh/equipamentos/{clt}/ficha.pdf").data.startswith(b"%PDF")
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET status='Inativo', ativo=0 WHERE id=?", (clt,))
        conn.commit()
    assert "Ficha em PDF" in admin.get("/rh/equipamentos").get_data(as_text=True)  # quem saiu ainda devolve
    assert post("equipamentos/entregas/1/devolver", motivo="gasta", data="2026-06-20").status_code == 200

    assert post("locais", **SEDE).status_code == 200
    _batida("fora", clt, "2026-06-10T07:30:00", lat=-23.6, lon=-46.6)
    pagina = admin.get("/rh/locais?mes=6&ano=2026").get_data(as_text=True)
    assert "CLT Ficticio" in pagina and "10/06/2026 07:30" in pagina
    upsert_registro(clt, "2026-06-01", "08:30", "11:45", "13:30", "18:00", "", "")
    assert "60 min" in admin.get("/rh/atrasos?mes=6&ano=2026").get_data(as_text=True)
    csv = admin.get(f"/rh/atrasos.csv?mes=6&ano=2026&fid={clt}")
    assert "2026-06-01" in csv.get_data(as_text=True) and "atrasos-2026-06.csv" in csv.headers["Content-Disposition"]
    assert "2026-06-01" not in admin.get("/rh/atrasos.csv?mes=6&ano=2026&fid=999").get_data(as_text=True)


def test_gestor_fica_no_proprio_setor(app, relogio, pessoas):
    clt, pj = pessoas
    _pedir_documento(clt, pj)
    documentos_rh_service.enviar(1, _arquivo(), usuario="clt")
    rh = _usuario(app, "rh.loja", perfil="rh", setor="Loja")
    pagina = rh.get("/rh/documentos").get_data(as_text=True)
    assert "PJ Ficticio" in pagina and "CLT Ficticio" not in pagina
    assert rh.get("/rh/documentos/1/arquivo").status_code == 404
    assert rh.post("/api/v1/rh/documentos/1/aprovar", json={}).status_code == 403
    assert rh.get(f"/rh/equipamentos/{clt}/ficha.pdf").status_code == 403
    assert rh.get("/rh/locais").status_code == 200
    assert rh.post("/api/v1/rh/locais", json=SEDE).status_code == 403  # so quem configura o sistema


def test_portal_so_mostra_o_que_e_da_pessoa(app, relogio, pessoas, rosto_ok, monkeypatch):
    clt, pj = pessoas
    _pedir_documento(clt, pj)
    equipamentos_service.salvar_equipamento({"nome": "Bota", "ca_numero": "77"}, usuario="rh")
    _entregar(clt)
    _entregar(pj)
    c = _usuario(app, "clt.portal", clt)
    pagina = c.get("/app/funcionario/rh").get_data(as_text=True)
    assert "Pedir férias" in pagina and "Confirmar com foto" in pagina and "RG" in pagina
    assert "Meu RH" in c.get("/app/funcionario", follow_redirects=True).get_data(as_text=True)

    pedido = {"periodo": "2025-03-10", "inicio": "2026-08-03", "dias": 30}
    assert c.post("/api/v1/portal/rh/ferias", json=pedido).status_code == 200
    assert c.post("/api/v1/portal/rh/ferias", json=pedido).status_code == 400

    def enviar(documento_id):
        return c.post(f"/api/v1/portal/rh/documentos/{documento_id}",
                      data={"arquivo": (io.BytesIO(PDF), "rg.pdf")}, content_type="multipart/form-data")

    assert (enviar(1).status_code, enviar(2).status_code) == (200, 403)
    set_current_session("admin", "admin", None)  # as requisicoes trocaram a sessao desta thread
    documentos_rh_service.enviar(2, _arquivo(), usuario="pj")
    assert c.get("/app/funcionario/rh/documentos/1").data == PDF
    assert c.get("/app/funcionario/rh/documentos/2").status_code == 404
    assert c.post("/api/v1/portal/rh/equipamentos/1/ciencia", json=GPS).status_code == 200
    assert c.post("/api/v1/portal/rh/equipamentos/2/ciencia", json=GPS).status_code == 403
    assert "Recebimento confirmado" in c.get("/app/funcionario/rh").get_data(as_text=True)
    for proibida in ("/rh/ferias", "/rh/documentos/1/arquivo", "/rh/atrasos.csv"):
        assert c.get(proibida).status_code in (302, 403)
    assert c.post("/api/v1/rh/ferias/1/aprovar", json={}).status_code == 403

    set_current_session("admin", "admin", None)
    prestador = _usuario(app, "pj.portal", pj)
    assert "Minhas férias" not in prestador.get("/app/funcionario/rh").get_data(as_text=True)
    monkeypatch.setattr(rh_rotas, "_build_funcionario_app_context", lambda _fid: None)
    assert c.get("/app/funcionario/rh").status_code == 404


def test_portal_exige_vinculo_de_funcionario(app, pessoas):
    admin = _usuario(app, "admin")
    assert admin.get("/app/funcionario/rh").status_code == 302
    assert admin.post("/api/v1/portal/rh/ferias", json={}).status_code == 403
    assert app.test_client().get("/rh/ferias").status_code == 302


def test_falha_no_aviso_nao_desfaz_o_pedido(app, pessoas, monkeypatch):
    def quebra(*_args, **_kwargs):
        raise RuntimeError("push fora do ar")

    clt, _pj = pessoas
    monkeypatch.setattr(rh_rotas, "notify_funcionario", quebra)
    admin = _usuario(app, "admin")
    corpo = {"funcionarios": [clt], "titulo": "CPF", "prazo": "2026-08-01"}
    assert admin.post("/api/v1/rh/documentos", json=corpo).status_code == 200
