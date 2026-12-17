import os
"""Caracterização estrutural de create_app e detector de inversão de hooks."""

import copy
import json
from pathlib import Path

import pytest

from tools.snapshot_app import snapshot

GOLDEN = Path(__file__).with_name("_app_snapshot.json")


def _assert_snapshot_igual(atual: dict, esperado: dict) -> None:
    for chave in esperado:
        assert atual[chave] == esperado[chave], f"mudou: {chave}"


def test_create_app_preserva_comportamento_estrutural(app):
    atual = json.loads(json.dumps(snapshot(app), sort_keys=True))
    esperado = json.loads(GOLDEN.read_text(encoding="utf-8"))
    _assert_snapshot_igual(atual, esperado)
    assert not any(
        " -> funcionario_app_login" in regra for regra in atual["rules"]
    )


def test_snapshot_detecta_inversao_na_ordem_dos_hooks(app):
    atual = json.loads(json.dumps(snapshot(app), sort_keys=True))
    alterado = copy.deepcopy(atual)
    hooks = alterado["before_request"]["None"]
    assert len(hooks) >= 2
    hooks[0], hooks[1] = hooks[1], hooks[0]

    _assert_snapshot_igual(atual, atual)  # controle idêntico continua válido
    with pytest.raises(AssertionError, match="mudou: before_request"):
        _assert_snapshot_igual(alterado, atual)


def test_snapshot_contem_somente_chaves_de_config_e_nao_valores(app):
    atual = snapshot(app)
    assert atual["config_keys"] == sorted(atual["config_keys"])
    serializado = json.dumps(atual, ensure_ascii=False)
    assert os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"] not in serializado
    assert "test-audit-key-32-chars-minimum!!" not in serializado
