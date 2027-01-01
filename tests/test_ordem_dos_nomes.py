"""Listas em ordem alfabetica mesmo com o nome cifrado no banco. Dados sinteticos."""

from __future__ import annotations

import pytest

from modelos.assinatura_model import listar_status_aceites_espelho
from modelos.funcionarios_model import add_funcionario, get_funcionarios
from nucleo.database import get_conn, set_current_session
from nucleo.field_crypto import ENC_PREFIX, encrypt_text, ordem_nome
from servicos.analytics_projecao_pagamento import listar_funcionarios_para_projecao
from servicos.analytics_service import AnalyticsService
from servicos.tablet.acesso import listar_funcionarios_terminal
from servicos.tablet.autorizacoes import autorizar_funcionario, listar_funcionarios_piloto
from tests.test_portal_solicitacoes_contratos import portal_db as portal_db
from tests.test_portal_solicitacoes_contratos import portal_seed as portal_seed

ESPERADA = ["Álvaro", "ana", "Bruno", "Érica", "Fábio", "zulmira"]


def test_chave_ignora_acento_maiuscula_e_cifra():
    assert ordem_nome("Érica") == ordem_nome(encrypt_text(" ERICA")) == "erica"
    assert ordem_nome(None) == ordem_nome(ENC_PREFIX + "ilegivel") == ""


@pytest.fixture
def pessoas(portal_db):
    app, _fid, _outro = portal_db
    ids = [
        add_funcionario(
            nome, "", "", "", "Cargo", 0, "2025-01-01", "Ativo",
            tipo_pagamento="mensal", salario_mensal=2000, assinatura_digital_ativa=1,
        )
        for nome in ("zulmira", "Érica", "Bruno", "Álvaro", "Fábio", "ana")
    ]
    for fid in ids:
        autorizar_funcionario(fid)
    with app.app_context():
        set_current_session("admin", "admin", None)
        yield app


def _nomes(linhas, campo="nome"):
    return [linha[campo] for linha in linhas if linha[campo] in ESPERADA]


def test_listas_saem_em_ordem_alfabetica(pessoas):
    servico = AnalyticsService()
    with get_conn() as conn:
        cifrados = [r["nome"] for r in conn.execute("SELECT nome FROM funcionarios ORDER BY ordem_nome(nome)")]
    assert all(nome.startswith(ENC_PREFIX) for nome in cifrados)
    assert _nomes(get_funcionarios()) == ESPERADA
    assert _nomes(listar_funcionarios_para_projecao(1, 2026).values()) == ESPERADA
    assert _nomes(listar_funcionarios_piloto()) == ESPERADA
    assert _nomes(listar_funcionarios_terminal()) == ESPERADA
    assert _nomes(servico.obter_matriz_clt_pj_horista(1, 2026)["itens"]) == ESPERADA
    assert _nomes(listar_status_aceites_espelho(1, 2026)["itens"]) == ESPERADA
