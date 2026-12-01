"""Contratos dos endurecimentos do sublote D3 (A-03, P-10, DB-03).

- A-03: ``security_monitor`` não importa Flask em runtime.
- P-10: prefixo de schema do tablet vem de lista fechada.
- DB-03: ``set_db_path_for_testing`` exige o marcador ``FOLHA_PONTO_TESTING=1``
  e nenhum código de produção o chama.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import nucleo.database as database
import servicos.security_monitor as security_monitor
from servicos.tablet_piloto_service import _TABLET_SCHEMA_PREFIXES, _table_prefix

RAIZ = Path(__file__).resolve().parents[1]


# --- A-03: Flask só como tipo ------------------------------------------------


def test_security_monitor_nao_carrega_flask_em_runtime():
    assert "Flask" not in vars(security_monitor)


def test_anotacoes_de_security_monitor_continuam_declaradas():
    anotacoes = security_monitor.SecurityMonitor._scan_interval_seconds.__annotations__
    assert anotacoes["app"] == "Flask"
    assert anotacoes["return"] == "float"

    assert (
        security_monitor.SecurityMonitor.maybe_scan.__annotations__["app"] == "Flask"
    )


def test_security_monitor_aceita_app_real_sem_importar_flask():
    from flask import Flask

    app = Flask(__name__)
    intervalo = security_monitor.SecurityMonitor._scan_interval_seconds(app, 12)
    assert intervalo == 12.0
    # Valor inválido cai no default de ambiente, sem exigir Flask no módulo.
    assert security_monitor.SecurityMonitor._scan_interval_seconds(app, "abc") >= 0.0


def test_security_monitor_le_intervalo_do_config_do_app(monkeypatch):
    from flask import Flask

    monkeypatch.delenv(
        security_monitor.SecurityMonitor.INTERVAL_ENV_VAR, raising=False
    )
    app = Flask(__name__)
    app.config["SECURITY_MONITOR_INTERVAL_SECONDS"] = 30

    assert (
        security_monitor.SecurityMonitor._scan_interval_seconds(app, None) == 30.0
    )
    app.config.clear()
    assert (
        security_monitor.SecurityMonitor._scan_interval_seconds(app, None)
        == security_monitor.SecurityMonitor.DEFAULT_SCAN_INTERVAL_SECONDS
    )


def test_scan_interval_ignora_config_invalido_e_respeita_ambiente(monkeypatch):
    from flask import Flask

    app = Flask(__name__)
    app.config["SECURITY_MONITOR_INTERVAL_SECONDS"] = "invalido"
    monkeypatch.setenv(security_monitor.SecurityMonitor.INTERVAL_ENV_VAR, "45")

    assert security_monitor.SecurityMonitor._scan_interval_seconds(app, None) == 45.0

    monkeypatch.setenv(security_monitor.SecurityMonitor.INTERVAL_ENV_VAR, "invalido")
    assert (
        security_monitor.SecurityMonitor._scan_interval_seconds(app, None)
        == security_monitor.SecurityMonitor.DEFAULT_SCAN_INTERVAL_SECONDS
    )


# --- P-10: prefixo de schema em lista fechada --------------------------------


def test_table_prefix_usa_lista_fechada():
    assert set(_TABLET_SCHEMA_PREFIXES) == {"", "tablet_store"}
    assert _table_prefix("") == ""
    assert _table_prefix("tablet_store") == "tablet_store."


@pytest.mark.parametrize(
    "schema",
    ["outro", "tablet_store.", "tablet_store; DROP TABLE x", " ", "main"],
)
def test_table_prefix_recusa_schema_desconhecido(schema: str):
    with pytest.raises(ValueError, match="schema do tablet desconhecido"):
        _table_prefix(schema)


# --- DB-03: validate=False só em teste ---------------------------------------


def test_set_db_path_for_testing_exige_marcador_de_teste(tmp_path, monkeypatch):
    monkeypatch.delenv("FOLHA_PONTO_TESTING", raising=False)
    anterior = database.get_current_db_path()
    destino = tmp_path / "proibido.db"

    with pytest.raises(RuntimeError, match="FOLHA_PONTO_TESTING=1"):
        database.set_db_path_for_testing(str(destino))

    assert database.get_current_db_path() == anterior
    assert not destino.exists()


def test_set_db_path_for_testing_funciona_com_marcador(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_TESTING", "1")
    destino = tmp_path / "permitido.db"
    try:
        database.set_db_path_for_testing(str(destino))
        assert Path(database.get_current_db_path()) == destino
        database.init_db()
        with database.get_conn() as conn:
            assert conn.execute("SELECT 1").fetchone()[0] == 1
        assert destino.exists()
    finally:
        database.close_all_connections()


def _chamadas_de_set_db_path(arquivo: Path) -> list[int]:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
    linhas: list[int] = []
    for node in ast.walk(arvore):
        if isinstance(node, ast.Call):
            alvo = node.func
            nome_chamado = getattr(alvo, "id", None) or getattr(alvo, "attr", None)
            if nome_chamado == "set_db_path_for_testing":
                linhas.append(node.lineno)
    return linhas


def test_producao_nao_chama_set_db_path_for_testing():
    arquivos = [RAIZ / "app.py"]
    for pacote in ("nucleo", "modelos", "servicos", "rotas"):
        arquivos.extend(sorted((RAIZ / pacote).rglob("*.py")))

    achados = {
        arquivo.relative_to(RAIZ).as_posix(): _chamadas_de_set_db_path(arquivo)
        for arquivo in arquivos
        if _chamadas_de_set_db_path(arquivo)
    }
    assert achados == {}
