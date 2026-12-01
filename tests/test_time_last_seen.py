"""Regressão P-05py/S-06: leitura única e tolerante de last_seen_at."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from nucleo.time_utils import parse_last_seen, seconds_since


def test_naive_local_aware_utc_e_string_dao_o_mesmo_resultado():
    naive = datetime.now() - timedelta(seconds=30)                    # contrato atual de sessoes_model._now_naive
    aware = datetime.now(UTC) - timedelta(seconds=30)
    off = datetime.now(UTC) - timedelta(seconds=30)
    for valor in (naive, aware, off, naive.isoformat(), aware.isoformat()):
        assert 29 <= seconds_since(valor) <= 32


def test_none_e_vazio_nao_quebram():
    assert parse_last_seen(None) is None and parse_last_seen("") is None
    assert seconds_since(None) is None


def test_comportamento_antigo_quebrava_com_valor_aware():
    # O que `datetime.now() - last_seen_at` fazia (e quebrava com valor aware).
    with pytest.raises(TypeError):
        datetime.now() - (datetime.now(UTC))                  # ainda falha no modo antigo


def test_retorno_none_para_valor_vazio_e_none():
    assert parse_last_seen(None) is None
    assert parse_last_seen("") is None
    assert seconds_since(None) is None


def test_last_seen_naive_e_aware_dao_o_mesmo_resultado():
    naive = datetime.now() - timedelta(seconds=30)
    aware = datetime.now(UTC) - timedelta(seconds=30)
    assert 29 <= seconds_since(naive) <= 32
    assert 29 <= seconds_since(aware) <= 32
    assert 29 <= seconds_since(naive.isoformat()) <= 32
    assert 29 <= seconds_since(aware.isoformat()) <= 32
