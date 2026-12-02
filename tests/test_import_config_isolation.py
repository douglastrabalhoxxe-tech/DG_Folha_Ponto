"""Isolamento da configuracao lida pela importacao de ponto e pelo monitoring.

Regressao de 2026-12-02: ``servicos.ponto_import_service`` lia
``BASE_DIR/config.ini`` (a configuracao do repositorio, com jornada 08:00 em
todos os campos) e ``save_expected_schedule_config`` gravava nesse mesmo
arquivo. Isso tornava ``test_cob_importacao_ponto`` dependente do ambiente e
permitia escrita em configuracao operacional durante a suite.

O conftest agora fixa os dois ``CONFIG_PATH`` no ``config.ini`` sintetico de
``tmp_path``. Estes testes comprovam o efeito real: leitura deterministica,
escrita restrita ao temporario e arquivo do repositorio intacto.
"""

from __future__ import annotations

import hashlib
from pathlib import Path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_config_paths_apontam_para_temporario(tmp_path):
    from servicos import monitoring_service, ponto_import_service

    sintetico = tmp_path / "config.ini"
    assert Path(ponto_import_service.CONFIG_PATH) == sintetico
    assert Path(monitoring_service.CONFIG_PATH) == sintetico

    operacional = Path(ponto_import_service.BASE_DIR) / "config.ini"
    assert Path(ponto_import_service.CONFIG_PATH) != operacional
    assert Path(monitoring_service.CONFIG_PATH) != operacional


def test_expected_schedule_usa_padrao_documentado_sem_config_do_repositorio():
    from servicos.ponto_import_service import (
        DEFAULT_EXPECTED_SCHEDULE,
        _schedule_boundaries_seconds,
        _time_to_seconds,
        expected_schedule_config,
    )

    assert expected_schedule_config() == dict(DEFAULT_EXPECTED_SCHEDULE)
    lunch, afternoon = _schedule_boundaries_seconds()
    # Limites sao os pontos medios reais da jornada padrao:
    # (11:45 + 13:30) / 2 e (13:30 + 18:00) / 2.
    assert lunch == (_time_to_seconds("11:45") + _time_to_seconds("13:30")) // 2
    assert afternoon == (_time_to_seconds("13:30") + _time_to_seconds("18:00")) // 2
    assert lunch == 45450  # 12:37:30
    assert afternoon == 56700  # 15:45:00


def test_save_expected_schedule_grava_apenas_no_temporario(tmp_path):
    from servicos.ponto_import_service import (
        BASE_DIR,
        CONFIG_PATH,
        DEFAULT_EXPECTED_SCHEDULE,
        expected_schedule_config,
        save_expected_schedule_config,
    )

    operacional = Path(BASE_DIR) / "config.ini"
    antes = _sha256(operacional) if operacional.exists() else None

    salvo = save_expected_schedule_config({chave: "08:00" for chave in DEFAULT_EXPECTED_SCHEDULE})

    assert salvo == {chave: "08:00" for chave in DEFAULT_EXPECTED_SCHEDULE}
    assert expected_schedule_config() == salvo
    assert Path(CONFIG_PATH) == tmp_path / "config.ini"
    assert "entrada1 = 08:00" in Path(CONFIG_PATH).read_text(encoding="utf-8")

    if antes is not None:
        assert _sha256(operacional) == antes


def test_monitoring_le_a_configuracao_sintetica():
    from servicos import monitoring_service

    cfg = monitoring_service._load_local_config()
    assert cfg.get("server", "secret_key", fallback="") == "synthetic-test-config-secret"
