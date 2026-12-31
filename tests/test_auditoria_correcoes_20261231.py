"""Correcoes da auditoria de 2026-12-31: batida simultanea, cache e indices."""

from __future__ import annotations

import contextlib
import re
import sqlite3
import subprocess
import threading
import uuid
from pathlib import Path

import pytest
from flask import Flask, g

from modelos import ponto_model
from modelos.funcionarios_model import add_funcionario
from nucleo import database
from nucleo.migrations import _migration_021_composite_indexes
from nucleo.utils import calc_turn_min
from servicos import fechamento_guiado_service as guiado
from servicos import ponto_import_service as imp
from servicos import ponto_service
from servicos import tablet_piloto_service as tablet
from tests._partes import trocar_nas_partes

DIA = "2026-01-05"


@pytest.fixture(autouse=True)
def banco(tmp_path):
    anterior = database._active_db_path
    database.set_db_path_for_testing(str(tmp_path / "auditoria.db"))
    database.init_db()
    database.set_current_session("admin", "admin", None)
    tablet.init_tablet_piloto_db()
    yield
    database.set_current_session("", "", None)
    database._active_db_path = anterior


@pytest.fixture
def pessoa():
    return add_funcionario("Pessoa Sintetica", "111.444.777-35", "", "", "Vigia", 0,
                           "2026-01-01", "Ativo", tipo_pagamento="mensal", salario_mensal=2200)


def _horarios(fid):
    return [str(tablet._ponto_do_dia(fid, DIA).get(c) or "")[:5] for c in tablet.SLOTS_PONTO]


def _concorrente(monkeypatch, modulo, gravar_no_meio, vezes=1):
    """Outra origem grava depois da leitura e antes da gravacao."""
    original = ponto_model.upsert_registro
    chamadas = []

    def upsert(*args, **kwargs):
        chamadas.append(args)
        if len(chamadas) <= vezes:
            gravar_no_meio(len(chamadas))
        return original(*args, **kwargs)

    trocar_nas_partes(monkeypatch, modulo, "upsert_registro", upsert)
    return chamadas


def test_batidas_simultaneas_ficam_as_duas(pessoa, monkeypatch):
    chamadas = _concorrente(
        monkeypatch, tablet,
        lambda _n: ponto_model.upsert_registro(pessoa, DIA, "08:00:00", "", "", "", "", ""),
    )
    tablet._aplicar_batida_facial_principal(pessoa, f"{DIA}T08:05:00")
    assert _horarios(pessoa)[:2] == ["08:00", "08:05"]
    assert len(chamadas) == 2


def test_conflito_persistente_vira_erro_visivel(pessoa, monkeypatch):
    chamadas = _concorrente(
        monkeypatch, tablet,
        lambda n: ponto_model.upsert_registro(pessoa, DIA, "08:00", "", "", "", "", "", observacao=str(n)),
        vezes=99,
    )
    with pytest.raises(ponto_model.PontoVersionConflict):
        tablet._aplicar_batida_facial_principal(pessoa, f"{DIA}T12:00:00")
    assert len(chamadas) == 4
    assert _horarios(pessoa)[0] == "08:00"


def test_threads_reais_nao_perdem_batida(pessoa, monkeypatch):
    """As duas threads leem o dia vazio antes de qualquer uma gravar."""
    original = ponto_model.upsert_registro
    largada = threading.Barrier(2)
    primeira = threading.local()
    erros = []

    def upsert(*args, **kwargs):
        if not getattr(primeira, "passou", False):
            primeira.passou = True
            largada.wait(timeout=20)
        return original(*args, **kwargs)

    trocar_nas_partes(monkeypatch, tablet, "upsert_registro", upsert)

    def bater(hora):
        try:
            tablet._aplicar_batida_facial_principal(pessoa, f"{DIA}T{hora}")
        except Exception as exc:
            erros.append(exc)
        finally:
            database._close_thread_connection()

    threads = [threading.Thread(target=bater, args=(h,)) for h in ("08:00:00", "08:05:00")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert erros == []
    assert sorted(h for h in _horarios(pessoa) if h) == ["08:00", "08:05"]


def test_rejeitar_batida_preserva_a_que_chegou_no_meio(pessoa, monkeypatch):
    ponto_model.upsert_registro(pessoa, DIA, "08:00:00", "", "", "", "", "")
    _concorrente(
        monkeypatch, tablet,
        lambda _n: ponto_model.upsert_registro(pessoa, DIA, "08:00:00", "12:00:00", "", "", "", ""),
    )
    assert tablet._delete_registro_ponto_for_batida(
        {"funcionario_id_sistema": pessoa, "data_hora_local": f"{DIA}T08:00:00"}
    )
    assert [h for h in _horarios(pessoa) if h] == ["12:00"]


def test_importacao_nao_sobrescreve_batida_que_chegou_no_meio(pessoa, monkeypatch):
    _concorrente(
        monkeypatch, imp,
        lambda _n: ponto_model.upsert_registro(pessoa, DIA, "08:00:00", "", "", "", "", ""),
    )
    item = {"funcionario_id": pessoa, "data": DIA, "times": ["09:00"], "tipos": ["E"]}
    resultado = imp.apply_import_items([item], usuario="teste")
    assert len(resultado["errors"]) == 1
    assert _horarios(pessoa)[0] == "08:00"


@pytest.fixture
def aparelhos(pessoa):
    """Quiosque fixo e portal pareados, para a mesma pessoa."""
    tablet.autorizar_funcionario(pessoa)
    chaves = {}
    for nome in ("quiosque", "portal"):
        codigo = tablet.criar_dispositivo(
            {"nome": nome, "identificador_unico": nome, "modo_kiosk": nome == "quiosque"}
        )["codigo_pareamento"]
        chaves[nome] = tablet.parear_dispositivo(
            {"identificador_unico": nome, "codigo": codigo}, ip_origem="10.0.0.10"
        )["credencial_dispositivo"]

    def bater(nome, hora, dia=DIA, **extra):
        return tablet.registrar_batida(
            {
                "identificador_unico": nome, "chave": chaves[nome], "uuid_batida": str(uuid.uuid4()),
                "funcionario_id_sistema": pessoa, "data_hora_local": f"{dia}T{hora}",
                "latitude": -23.5, "longitude": -46.6, "precisao_metros": 10, "obra_local": "Obra", **extra,
            },
            origem_confiavel="portal" if nome == "portal" else "tablet",
        )

    return bater


@pytest.mark.parametrize(("primeiro", "segundo"), [("quiosque", "portal"), ("portal", "quiosque")])
def test_segunda_batida_em_outro_aparelho_e_recusada_por_tres_minutos(aparelhos, primeiro, segundo):
    aparelhos(primeiro, "08:00:00")
    for hora in ("08:00:20", "08:02:30", "08:03:00"):
        with pytest.raises(tablet.BatidaRecenteError) as recusa:
            aparelhos(segundo, hora)
        assert str(recusa.value) == (
            "Ponto já registrado às 08:00. Aguarde 3 minutos ou dirija-se ao RH "
            "para informar o motivo de bater novamente."
        )
    assert aparelhos(segundo, "08:03:01")["id"]


def test_quiosque_e_portal_no_mesmo_instante_so_um_registra(aparelhos, monkeypatch):
    """Os dois chegam juntos a conferencia de batida recente."""
    original = tablet._batida_recente_funcionario
    largada = threading.Barrier(2)

    def conferir(*args):
        recente = original(*args)
        with contextlib.suppress(threading.BrokenBarrierError):
            largada.wait(timeout=1)  # sem a trava, os dois passariam daqui
        return recente

    trocar_nas_partes(monkeypatch, tablet, "_batida_recente_funcionario", conferir)
    resultados = []

    def bater(nome, hora):
        try:
            aparelhos(nome, hora)
            resultados.append("registrada")
        except tablet.BatidaRecenteError:
            resultados.append("recusada")
        finally:
            database._close_thread_connection()

    threads = [threading.Thread(target=bater, args=a) for a in (("quiosque", "08:00:00"), ("portal", "08:00:05"))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert sorted(resultados) == ["recusada", "registrada"]


def test_aviso_do_aparelho_usa_o_mesmo_prazo_do_servidor():
    script = (Path(__file__).parents[1] / "static/js/pages/tablet_ponto__context1_v26.js").read_text(encoding="utf-8")
    assert f"LOCAL_PUNCH_COOLDOWN_MS = {tablet.BATIDA_MIN_INTERVAL_MINUTES} * 60 * 1000" in script
    assert "ou dirija-se ao RH para informar o motivo de bater novamente." in script


@pytest.mark.parametrize(("restante", "texto"), [(150_000, "2 min 30 s"), (120_000, "2 min"), (45_000, "45 s")])
def test_tempo_de_espera_nao_parece_horario(restante, texto):
    script = (Path(tablet.__file__).parents[1] / "static/js/pages/tablet_ponto__context1_v26.js").read_text(encoding="utf-8")
    inicio = script.index("function formatCooldown(")
    funcao = script[inicio:script.index("function cooldownMessage(")]
    saida = subprocess.run(
        ["node", "-e", f"{funcao}; process.stdout.write(formatCooldown({restante}))"],
        capture_output=True, text=True, encoding="utf-8", check=True, timeout=30,
    )
    assert saida.stdout == texto


@pytest.mark.parametrize(
    ("marcacoes", "dia", "hora", "entrada"),
    [
        (["08:00:00"], DIA, "08:10:00", "08:00"),
        (["08:00:00"], DIA, "08:59:59", "08:00"),
        (["08:00:00", "12:00:00", "13:00:00"], DIA, "13:20:00", "13:00"),
        (["23:50:00"], "2026-01-06", "00:20:00", "23:50"),
    ],
)
def test_saida_logo_depois_da_entrada_pede_confirmacao(pessoa, aparelhos, marcacoes, dia, hora, entrada):
    ponto_model.upsert_registro(pessoa, DIA, *marcacoes, *[""] * (6 - len(marcacoes)))
    with pytest.raises(tablet.ConfirmarSaidaError) as pergunta:
        aparelhos("portal", hora, dia, aceita_confirmacao=True)
    assert str(pergunta.value) == (
        f"Você já registrou a entrada às {entrada}. Deseja registrar a saída agora?"
    )
    with tablet.get_tablet_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tablet_batidas").fetchone()[0] == 0
    # Confirmada pela pessoa, ou vinda de APK antigo e fila offline: registra.
    assert aparelhos("portal", hora, dia)["id"]


@pytest.mark.parametrize(
    ("marcacoes", "hora"),
    [
        ([], "08:10:00"),
        (["08:00:00"], "09:00:00"),
        (["08:00:00"], "07:50:00"),
        (["08:00:00", "12:00:00"], "12:40:00"),  # volta do almoco nao pergunta
        (["FALTA"], "08:10:00"),
    ],
)
def test_batida_normal_nao_pede_confirmacao(pessoa, aparelhos, marcacoes, hora):
    if marcacoes:
        ponto_model.upsert_registro(pessoa, DIA, *marcacoes, *[""] * (6 - len(marcacoes)))
    assert aparelhos("quiosque", hora, aceita_confirmacao=True)["id"]


def test_pergunta_ignora_horario_ilegivel(pessoa):
    assert tablet._pergunta_de_saida_cedo(pessoa, "lixo") == ""


def test_mes_e_percentual_sao_lidos_uma_vez_por_requisicao(monkeypatch):
    lidos = []
    monkeypatch.setattr(ponto_service, "periodo_esta_fechado", lambda *a: bool(lidos.append(a)))
    monkeypatch.setattr(ponto_service, "_ler_percentual_noturno", lambda: lidos.append("cfg") or 20.0)
    app = Flask(__name__)
    for _ in range(2):
        with app.test_request_context():
            for _dia in range(31):
                assert ponto_service._usa_calculo_antigo(1, 2026) is False
                assert ponto_service.percentual_noturno() == 20.0
    assert lidos == [(1, 2026), "cfg"] * 2
    # Job de fundo pode manter o contexto da aplicacao aberto: nada e guardado.
    with app.app_context():
        ponto_service._usa_calculo_antigo(1, 2026)
        ponto_service._usa_calculo_antigo(1, 2026)
    assert len(lidos) == 6


def test_finalizar_e_reabrir_descartam_o_valor_da_requisicao(monkeypatch):
    monkeypatch.setattr(guiado, "obter_fechamento_guiado", lambda mes, ano: {
        "bloqueios": [], "fechamento": {}, "periodo": {"mes": mes, "ano": ano},
    })
    with Flask(__name__).test_request_context():
        g._ponto_service = {"calculo_antigo": True}
        guiado.finalizar_fechamento_guiado(1, 2026, "admin")
        assert "_ponto_service" not in g
        g._ponto_service = {"calculo_antigo": True}
        guiado.reabrir_fechamento_guiado(1, 2026, "admin", "motivo sintetico")
        assert "_ponto_service" not in g


def test_reaproveitar_conexao_nao_le_os_pragmas_antes_de_gravar():
    conn = sqlite3.connect(":memory:")
    comandos = []
    conn.set_trace_callback(comandos.append)
    database._apply_security_pragmas(conn, reaffirm=True)
    conn.close()
    assert len(comandos) == 3
    assert all("=" in comando for comando in comandos)


def test_todo_indice_composto_declarado_existe_no_banco():
    fonte = Path(database.__file__).with_name("migrations.py").read_text(encoding="utf-8")
    bloco = fonte.split("def _migration_021_composite_indexes")[1].split("\ndef ")[0]
    declarados = set(re.findall(r"IF NOT EXISTS (\w+) ON", bloco))
    with database.get_conn() as conn:
        existentes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert declarados
    assert declarados <= existentes


def test_indices_compostos_toleram_base_incompleta(caplog):
    """Tabela ausente e pulada; tabela sem uma das colunas so gera aviso."""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE registros_ponto (funcionario_id INTEGER)")
    _migration_021_composite_indexes(conn)
    assert conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='index'").fetchone()[0] == 0
    conn.close()
    assert "Indice nao criado" in caplog.text


def test_hora_absurda_nao_gera_total_negativo():
    assert calc_turn_min("99:99", "08:00") == 0
    assert calc_turn_min("22:00", "06:00") == 480
