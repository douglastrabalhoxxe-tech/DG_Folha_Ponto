"""Importação do relógio e terminal devem dar o mesmo resultado no turno noturno."""

from __future__ import annotations

from datetime import datetime

import pytest

from modelos.funcionarios_model import add_funcionario
from modelos.ponto_model import upsert_registro
from nucleo.database import get_conn
from servicos import ponto_import_service as imp
from servicos import ponto_service
from servicos import tablet_piloto_service as tablet

CAMPOS = (*imp.PONTO_SLOT_FIELDS, "total_horas", "noturno_min", "horas_extras_50", "horas_falta")


@pytest.fixture(autouse=True)
def banco(tmp_path):
    from nucleo import database

    anterior = database._active_db_path
    database.set_db_path_for_testing(str(tmp_path / "importacao-noturna.db"))
    database.init_db()
    database.set_current_session("admin", "admin", None)
    tablet.init_tablet_piloto_db()
    yield
    database.set_current_session("", "", None)
    database._active_db_path = anterior


def _pessoa(nome="Vigia Relogio", cpf="111.444.777-35", relogio=901):
    fid = add_funcionario(nome, cpf, "", "", "Vigia", 0, "2026-01-01", "Ativo",
                          tipo_pagamento="mensal", salario_mensal=2200)
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET relogio_id=? WHERE id=?", (relogio, fid))
        conn.commit()
    return fid


def _importar(batidas, relogio=901, tipos=None):
    linhas = ["ID\tNome\tTipo\tDataHora"]
    for i, quando in enumerate(batidas):
        momento = datetime.fromisoformat(quando).strftime("%d/%m/%Y %H:%M:%S")
        linhas.append(f"{relogio}\tVigia Relogio\t{tipos[i] if tipos else ''}\t{momento}")
    proposta = imp.build_import_preview("\n".join(linhas), "sintetico.txt")["proposal"]
    return imp.apply_import_items(proposta, usuario="teste")


def _dias(fid):
    with get_conn() as conn:
        datas = [
            linha["data"]
            for linha in conn.execute(
                "SELECT data FROM registros_ponto WHERE funcionario_id=? ORDER BY data", (fid,)
            )
        ]
    return {data: {c: imp._registro_do_dia(fid, data).get(c) for c in CAMPOS} for data in datas}


def _horarios(fid, data):
    return [valor[:5] for valor in imp._existing_slots(imp._registro_do_dia(fid, data)) if valor]


@pytest.mark.parametrize(
    "batidas",
    [
        ["2026-01-05T22:00", "2026-01-06T02:00"],
        ["2026-01-05T22:00", "2026-01-06T02:00", "2026-01-06T03:00", "2026-01-06T06:00"],
        ["2026-01-05T18:00", "2026-01-05T23:00", "2026-01-05T23:30", "2026-01-06T03:00"],
        ["2026-01-05T14:00", "2026-01-06T00:30"],
        ["2026-01-05T17:50", "2026-01-06T02:00"],
        ["2026-01-05T16:00", "2026-01-05T23:00", "2026-01-05T23:30", "2026-01-06T02:00"],
        # turnos seguidos, com virada de mês
        ["2026-01-30T22:00", "2026-01-31T06:00", "2026-01-31T22:00", "2026-02-01T06:00"],
        # batida repetida no relógio
        ["2026-01-05T22:00", "2026-01-05T22:01", "2026-01-06T02:00", "2026-01-06T02:02"],
        ["2026-01-05T22:00", "2026-01-05T23:00"],
        # turno diurno comum
        ["2026-01-05T07:30", "2026-01-05T11:45", "2026-01-05T13:30", "2026-01-05T18:00"],
    ],
)
@pytest.mark.parametrize("com_tipo", [False, True])
def test_importacao_igual_ao_terminal(batidas, com_tipo):
    relogio = _pessoa()
    terminal = _pessoa("Vigia Terminal", "529.982.247-25", 902)
    for batida in batidas:
        tablet._aplicar_batida_facial_principal(terminal, f"{batida}:00")
    tipos = ["ES"[i % 2] for i in range(len(batidas))] if com_tipo else None
    resultado = _importar(batidas, tipos=tipos)
    assert resultado["errors"] == []
    assert _dias(relogio) == _dias(terminal)


def test_saida_esquecida_nao_vira_jornada_longa():
    fid = _pessoa()
    _importar(["2026-01-05T17:00", "2026-01-06T07:30", "2026-01-06T11:45"])
    assert _horarios(fid, "2026-01-05") == ["17:00"]
    assert _horarios(fid, "2026-01-06") == ["07:30", "11:45"]


def test_resultado_explica_a_batida_que_mudou_de_dia():
    fid = _pessoa()
    resultado = _importar(["2026-01-05T22:00", "2026-01-06T02:00"])
    assert (resultado["processed"], resultado["skipped"]) == (1, 0)
    assert resultado["turnos_incompletos"] == []
    gravado, aviso = resultado["items"]
    assert gravado["marcacoes_salvas"] == ["22:00:00", "02:00:00"]
    assert (aviso["status"], aviso["data"]) == ("turno_noturno", "2026-01-06")
    assert "2026-01-05" in aviso["motivo"]
    assert _horarios(fid, "2026-01-06") == []


def test_reimportar_o_mesmo_arquivo_nao_muda_nada():
    fid = _pessoa()
    batidas = ["2026-01-05T22:00", "2026-01-06T02:00"]
    _importar(batidas)
    antes = _dias(fid)
    resultado = _importar(batidas)
    assert resultado["processed"] == 0
    assert "já registrada" in resultado["items"][-1]["motivo"]
    assert _dias(fid) == antes


def test_registro_anterior_ja_importado_e_preservado():
    fid = _pessoa()
    _importar(["2026-01-05T17:50"])
    antes = _dias(fid)
    resultado = _importar(["2026-01-06T02:00", "2026-01-06T22:00"])
    assert _dias(fid)["2026-01-05"] == antes["2026-01-05"]
    assert _horarios(fid, "2026-01-06") == ["22:00"]
    aviso = resultado["items"][0]
    assert aviso["status"] == "existing_skipped" and "manualmente" in aviso["motivo"]
    assert resultado["turnos_incompletos"][0]["data"] == "2026-01-05"


def test_entrada_no_terminal_e_saida_no_relogio():
    fid = _pessoa()
    upsert_registro(fid, "2026-01-05", "22:00", "", "", "", "", "", observacao="Ponto móvel")
    resultado = _importar(["2026-01-06T02:00"])
    assert _horarios(fid, "2026-01-05") == ["22:00", "02:00"]
    assert resultado["processed"] == 1
    assert [i["status"] for i in resultado["items"]] == ["merged_facial", "turno_noturno"]
    assert resultado["items"][0]["data"] == "2026-01-05"


def test_mes_fechado_nao_recebe_a_saida(monkeypatch):
    fid = _pessoa()
    upsert_registro(fid, "2026-01-31", "22:00", "", "", "", "", "", observacao="Ponto móvel")
    monkeypatch.setattr(ponto_service, "periodo_esta_fechado", lambda mes, _ano: mes == 1)
    resultado = _importar(["2026-02-01T02:00", "2026-02-01T22:00"])
    assert resultado["errors"] == []
    assert _horarios(fid, "2026-01-31") == ["22:00"]
    assert _horarios(fid, "2026-02-01") == ["22:00"]


def test_item_malformado_vira_erro_sem_derrubar_os_demais():
    fid = _pessoa()
    itens = [
        "texto",
        {"funcionario_id": fid, "data": "2026-01-06", "times": ["02:00", "99:99"]},
        {"funcionario_id": fid, "data": "2026-01-05", "times": ["22:00", "22:00"]},
    ]
    resultado = imp.apply_import_items(itens, usuario="teste")
    assert len(resultado["errors"]) == 2
    assert _horarios(fid, "2026-01-05") == ["22:00"]
