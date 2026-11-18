"""Cobertura deterministica de caminhos sensiveis ao ambiente.

Os caminhos exercitados aqui ja eram cobertos na maquina de auditoria, mas
dependiam de estado global herdado (``config.ini`` presente, ``_background_started``
deixado ligado por outro teste, scheduler ainda ativo) ou de corrida de threads.
Na execucao limpa do CI eles ficavam descobertos:

* ``app.py`` 999-1002 — trecho de sucesso de ``_rotina_backup_automatico``;
* ``app.py`` 1058 — retorno antecipado quando os servicos de background ja subiram;
* ``app.py`` 1065-1074 — criacao das threads do scheduler e da limpeza de sessoes;
* ``servicos/ponto_import_service.py`` 644 — slot 5/6 aceitando a marca;
* ``servicos/telemetry_service.py`` 179->181 — thread encerrada apos o ``join``.

Cada teste fixa explicitamente o cenario (monkeypatch de config/env/thread) e
verifica efeitos reais: quais threads foram criadas, com que alvo e nome, que o
worker/telemetria foram acionados uma unica vez, e que nenhum estado global
permanece alterado. Nenhum pragma, skip, mock de regra de negocio ou afrouxamento
de assertiva.
"""

from __future__ import annotations

import configparser
import types

import pytest
from flask import Flask


class _StopRoutine(BaseException):
    """Interrompe o ``while True`` da rotina sem mascarar excecoes do codigo."""


@pytest.fixture()
def restore_background_flag():
    """Preserva e restaura ``_background_started`` entre testes."""
    import app as app_module

    original = app_module._background_started
    try:
        yield app_module
    finally:
        app_module._background_started = original


# --------------------------------------------------------------------------
# app._rotina_backup_automatico — trecho de sucesso (999-1002)
# --------------------------------------------------------------------------


def test_rotina_backup_automatico_agenda_com_hora_do_config(monkeypatch):
    import app as app_module
    import nucleo.maintenance as manutencao

    monkeypatch.setattr(
        manutencao,
        "status",
        lambda: {"active": False, "reason": "", "active_requests": 0},
    )

    cfg = configparser.ConfigParser()
    cfg["server"] = {"backup_hora": "7"}
    monkeypatch.setattr(app_module, "_load_runtime_config", lambda: cfg)

    agendamentos: list[tuple[object, int]] = []

    def fake_agendar(agora, backup_hora):
        agendamentos.append((agora, backup_hora))
        return (17, True, "enfileirado")

    monkeypatch.setattr(app_module, "_agendar_backup_automatico", fake_agendar)

    sleeps: list[int] = []

    def fake_sleep(seconds):
        sleeps.append(seconds)
        raise _StopRoutine()

    monkeypatch.setattr(app_module.time, "sleep", fake_sleep)

    with pytest.raises(_StopRoutine):
        app_module._rotina_backup_automatico()

    assert len(agendamentos) == 1
    agora, backup_hora = agendamentos[0]
    assert backup_hora == 7
    assert agora is not None
    assert sleeps == [30]


def test_rotina_backup_automatico_usa_fallback_12_sem_chave(monkeypatch):
    import app as app_module
    import nucleo.maintenance as manutencao

    monkeypatch.setattr(
        manutencao,
        "status",
        lambda: {"active": False, "reason": "", "active_requests": 0},
    )

    cfg = configparser.ConfigParser()
    cfg["server"] = {}
    monkeypatch.setattr(app_module, "_load_runtime_config", lambda: cfg)

    vistos: list[int] = []
    monkeypatch.setattr(
        app_module,
        "_agendar_backup_automatico",
        lambda agora, backup_hora: vistos.append(backup_hora),
    )

    monkeypatch.setattr(
        app_module.time, "sleep", lambda s: (_ for _ in ()).throw(_StopRoutine())
    )

    with pytest.raises(_StopRoutine):
        app_module._rotina_backup_automatico()

    assert vistos == [12]


# --------------------------------------------------------------------------
# app._start_background_services — 1058 e 1065-1074
# --------------------------------------------------------------------------


class _RecordingThreading:
    """Substitui somente ``app.threading`` para registrar as threads criadas."""

    def __init__(self):
        self.created: list[dict[str, object]] = []

    def Thread(self, *, target=None, daemon=None, name=None):  # noqa: N802
        registro = {
            "target": target,
            "daemon": daemon,
            "name": name,
            "started": False,
        }
        self.created.append(registro)

        def _start():
            registro["started"] = True

        return types.SimpleNamespace(start=_start)


def test_start_background_services_cria_threads_e_nao_repete(
    monkeypatch, restore_background_flag
):
    app_module = restore_background_flag
    import servicos.telemetry_service as telemetria

    app_module._background_started = False
    monkeypatch.setenv("FOLHA_PONTO_ENABLE_SCHEDULER", "1")
    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: True)

    workers: list[int] = []
    monkeypatch.setattr(
        app_module.jobs_service,
        "start_worker",
        lambda *a, **k: workers.append(1),
    )

    telemetrias: list[int] = []
    monkeypatch.setattr(
        telemetria.telemetry_service, "start", lambda *a, **k: telemetrias.append(1)
    )

    shim = _RecordingThreading()
    monkeypatch.setattr(app_module, "threading", shim)

    app = Flask("teste-background")
    assert not app.config.get("TESTING", False)

    app_module._start_background_services(app)

    assert app_module._background_started is True
    assert workers == [1]
    assert telemetrias == [1]
    assert [t["name"] for t in shim.created] == [
        "folha-ponto-backup-scheduler",
        "folha-ponto-sessoes-cleanup",
    ]
    assert [t["target"] for t in shim.created] == [
        app_module._rotina_backup_automatico,
        app_module._rotina_limpeza_sessoes,
    ]
    assert all(t["daemon"] is True for t in shim.created)
    assert all(t["started"] is True for t in shim.created)

    # Segunda chamada: retorno antecipado sem novos efeitos colaterais.
    app_module._start_background_services(app)

    assert app_module._background_started is True
    assert workers == [1]
    assert telemetrias == [1]
    assert len(shim.created) == 2


def test_start_background_services_scheduler_desligado_nao_cria_threads(
    monkeypatch, restore_background_flag
):
    app_module = restore_background_flag
    import servicos.telemetry_service as telemetria

    app_module._background_started = False
    monkeypatch.setenv("FOLHA_PONTO_ENABLE_SCHEDULER", "0")
    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: True)
    monkeypatch.setattr(app_module.jobs_service, "start_worker", lambda *a, **k: None)
    monkeypatch.setattr(telemetria.telemetry_service, "start", lambda *a, **k: None)

    shim = _RecordingThreading()
    monkeypatch.setattr(app_module, "threading", shim)

    app_module._start_background_services(Flask("teste-background-off"))

    assert app_module._background_started is True
    assert shim.created == []


# --------------------------------------------------------------------------
# ponto_import_service — slot 5/6 aceita a marca (644)
# --------------------------------------------------------------------------

MEIO_DIA = 12 * 3600
FIM_EXPEDIENTE = 18 * 3600


def test_slot_accepts_mark_slots_finais_aceitam_marca():
    from servicos.ponto_import_service import _slot_accepts_mark

    quatro_preenchidos = ["07:30", "11:45", "13:30", "18:00", "", ""]

    assert _slot_accepts_mark(
        quatro_preenchidos, 4, 19 * 3600, MEIO_DIA, FIM_EXPEDIENTE
    ) is True
    assert _slot_accepts_mark(
        quatro_preenchidos, 5, 20 * 3600, MEIO_DIA, FIM_EXPEDIENTE
    ) is True

    # Regras dos slots anteriores continuam intactas.
    assert _slot_accepts_mark(
        ["", "", "", "", "", ""], 0, MEIO_DIA - 1, MEIO_DIA, FIM_EXPEDIENTE
    ) is True
    assert _slot_accepts_mark(
        ["", "", "", "", "", ""], 1, MEIO_DIA, MEIO_DIA, FIM_EXPEDIENTE
    ) is False
    assert _slot_accepts_mark(
        ["", "", "", "", "", ""], 2, FIM_EXPEDIENTE, MEIO_DIA, FIM_EXPEDIENTE
    ) is False
    assert _slot_accepts_mark(
        ["07:30", "11:45", "", "", "", ""], 2, MEIO_DIA, MEIO_DIA, FIM_EXPEDIENTE
    ) is True
    assert _slot_accepts_mark(
        ["", "", "", "", "", ""], 3, FIM_EXPEDIENTE - 1, MEIO_DIA, FIM_EXPEDIENTE
    ) is False
    assert _slot_accepts_mark(
        ["", "", "13:30", "", "", ""], 3, FIM_EXPEDIENTE - 1, MEIO_DIA, FIM_EXPEDIENTE
    ) is True


def test_find_import_slot_retorna_quinto_slot():
    from servicos.ponto_import_service import _find_import_slot

    slots = ["07:30", "11:45", "13:30", "18:00", "", ""]

    assert _find_import_slot(slots, 19 * 3600, MEIO_DIA, FIM_EXPEDIENTE) == 4
    assert _find_import_slot(
        ["07:30", "11:45", "13:30", "18:00", "19:00", ""],
        20 * 3600,
        MEIO_DIA,
        FIM_EXPEDIENTE,
    ) == 5


# --------------------------------------------------------------------------
# telemetry_service.TelemetryService.stop — 179->181
# --------------------------------------------------------------------------


def test_telemetry_stop_thread_encerra_apos_join():
    from servicos.telemetry_service import TelemetryService

    servico = TelemetryService()
    estado = {"chamadas": 0, "join": []}

    class _ThreadEncerra:
        @staticmethod
        def is_alive():
            estado["chamadas"] += 1
            return estado["chamadas"] == 1

        @staticmethod
        def join(timeout):
            estado["join"].append(timeout)

    servico._thread = _ThreadEncerra()

    assert servico.stop(timeout=3) is True
    assert estado["join"] == [3]
    assert estado["chamadas"] == 2
    assert servico._stop_event.is_set()


def test_telemetry_stop_thread_presa_estoura_timeout():
    from servicos.telemetry_service import TelemetryService

    servico = TelemetryService()

    class _ThreadPresa:
        @staticmethod
        def is_alive():
            return True

        @staticmethod
        def join(timeout):
            return None

    servico._thread = _ThreadPresa()

    with pytest.raises(TimeoutError):
        servico.stop(timeout=0)
    assert servico._stop_event.is_set()


def test_telemetry_stop_sem_thread_nao_estoura():
    from servicos.telemetry_service import TelemetryService

    servico = TelemetryService()
    assert servico._thread is None
    assert servico.stop() is True
    assert servico._stop_event.is_set()
