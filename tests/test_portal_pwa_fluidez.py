"""Ativacao de notificacoes e troca de telas do Portal (PWA)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

RAIZ = Path(__file__).resolve().parents[1]


def _node(script: str, *args: str) -> Any:
    saida = subprocess.run(
        ["node", str(RAIZ / "tests" / script), *args],
        cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", check=True, timeout=60,
    )
    return json.loads(saida.stdout)


def _ativar(**cenario: Any) -> Any:
    return _node("portal_push_harness.js", json.dumps(cenario))


def test_dois_toques_fazem_uma_so_inscricao_e_um_so_aviso():
    r = _ativar()
    assert r["subscribe"] == 1 and r["inscricoes"] == 1
    assert len(r["toasts"]) == 1 and r["toasts"][0].startswith("Notificações ativadas")


def test_falha_passageira_do_servico_de_push_e_repetida():
    r = _ativar(erros=["AbortError", "AbortError"])
    assert r["subscribe"] == 3
    assert r["toasts"][0].startswith("Notificações ativadas")


def test_falha_persistente_informa_o_codigo_e_registra_o_erro_real():
    r = _ativar(erros=["AbortError"] * 3)
    assert r["subscribe"] == 3 and len(r["toasts"]) == 1
    assert "AbortError" in r["toasts"][0]
    resultado = r["diagnosticos"][-1]
    assert resultado["motivo"] == "subscribe-falhou:AbortError"
    assert resultado["contexto"]["erro"] == "falha simulada"


def test_bloqueio_do_aparelho_nao_e_repetido_e_orienta_a_permitir():
    r = _ativar(erros=["NotAllowedError"])
    assert r["subscribe"] == 1
    assert "bloqueando as notificações" in r["toasts"][0]


@pytest.mark.parametrize(("existente", "trocas"), [("chave-antiga", 1), ("chave-atual", 0)])
def test_inscricao_presa_a_outra_chave_do_servidor_e_trocada(existente, trocas):
    r = _ativar(existente=existente)
    assert r["unsubscribe"] == r["subscribe"] == trocas
    assert r["inscricoes"] == 1


def test_troca_de_tela_nao_reenvia_a_inscricao():
    assert _ativar(automatico=True)["inscricoes"] == 1


def test_sair_da_tela_no_meio_registra_em_que_etapa_parou():
    r = _ativar(travado=True)
    assert r["diagnosticos"][-1]["motivo"] == "interrompido:navegador"
    assert r["botao"] == "Ativando… até 1 minuto"


def test_ativacao_interrompida_e_retomada_na_tela_seguinte_e_avisa_uma_vez():
    r = _ativar(retomada=True)
    assert r["subscribe"] == 1 and len(r["toasts"]) == 1
    assert r["diagnosticos"][-1]["motivo"] == "ok"


def test_service_worker_e_leve_e_reaproveita_o_que_ja_baixou():
    r = _node("portal_sw_harness.js")
    assert r["instalacao_baixou_wasm"] is False
    assert r["downloads_wasm"] == 1
    assert r["rede_mesma_versao"] == ["/static/js/a.js?v=1"]
    assert r["versoes_guardadas"] == ["v=2"]
    assert r["api"] == "direto"
    assert r["offline_outra_versao"] == "default"
    # Sem push: os tres mais recentes, cada um uma vez, e tambem em segundo
    # plano (9). Com inscricao ativa (10) quem entrega e o push.
    assert [titulo for titulo, _url in r["avisos"]] == ["Aviso 3", "Aviso 4", "Aviso 5", "Aviso 6", "Aviso 9"]
    assert r["avisos"][0][1] == "/app/funcionario/mes#avisos-rh"


def test_falha_automatica_nao_insiste_a_cada_tela_mas_o_toque_tenta_na_hora():
    # Aberturas em 0, 0, +16, +16 e +61 min: uma tentativa por vez, e a espera
    # cresce de 15 min para 1 h e 4 h.
    r = _ativar(falhaAutomatica=True, erros=["AbortError"] * 3)
    assert r["automaticas"] == [1, 1, 2, 2, 3]
    assert r["subscribe"] == 4
    assert r["toasts"][0].startswith("Notificações ativadas")


def test_recusa_do_servidor_tambem_espera_antes_de_tentar_sozinho():
    """Tres aberturas seguidas com o servidor recusando: um so envio."""
    assert _ativar(automatico=True, servidorRecusa=True)["inscricoes"] == 1


def test_portal_e_bater_ponto_registram_o_mesmo_endereco_de_service_worker():
    """Enderecos diferentes reinstalavam o SW (13 MB) e recarregavam a tela."""
    base = (RAIZ / "templates/funcionario_app_base.html").read_text(encoding="utf-8")
    ponto = (RAIZ / "static/js/pages/tablet_ponto__context1_v26.js").read_text(encoding="utf-8")
    assert "data-sw-url=\"{{ url_for('funcionario_app_service_worker') }}\"" in base
    assert "register('/app/funcionario/sw.js', {scope: '/'})" in ponto
    portal = (RAIZ / "static/js/pages/funcionario_app_base.js").read_text(encoding="utf-8")
    assert not re.search(r"location\.reload\(", portal + ponto.split("PORTAL_PONTO_MODE && 'serviceWorker'")[-1])


def test_horario_esperado_e_lido_uma_vez_por_requisicao(monkeypatch):
    from flask import Flask

    from servicos import ponto_import_service, ponto_service

    leituras: list[int] = []
    original = ponto_import_service.expected_schedule_config

    def _contar():
        leituras.append(1)
        return original()

    monkeypatch.setattr(ponto_import_service, "expected_schedule_config", _contar)
    batidas = ["08:00", "12:00", "13:00", "17:00"]
    with Flask(__name__).test_request_context():
        for _ in range(3):
            ponto_service.aplicar_tolerancia(4, batidas, 480)
    assert len(leituras) == 1
