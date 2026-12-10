"""Regressao: o Portal (PWA) precisa restaurar o roster autorizado offline.

Sem wifi/dados, a tela Bater Ponto (shell cacheado do Service Worker) nao pode
acessar o servidor. `loadPersistedPortalDevice()` recupera o contexto do Portal
do localStorage, mas tambem precisa repopular `funcionariosPiloto` — do
contrario `openFrontCamera()` acusa "Nenhum funcionario autorizado" e a camera
nao abre. O roster contem qualquer funcionario com "bater ponto" habilitado,
habilitado para bater no telefone daquele usuario (regra do Portal).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "static" / "js" / "pages" / "tablet_ponto__context1_v26.js"


def _load() -> str:
    return JS.read_text(encoding="utf-8")


def test_loadpersisted_repopula_funcionarios() -> None:
    src = _load()
    bloco = src.split("function loadPersistedPortalDevice()", 1)[1].split("function ", 1)[0]
    # Restaura o roster autorizado e o rotulo do dispositivo junto do contexto.
    assert "populateFuncionarios(" in bloco
    assert "data.funcionarios" in bloco
    assert "updateDeviceLabel()" in bloco


def test_openfrontcamera_ainda_exige_funcionario() -> None:
    src = _load()
    bloco = src.split("async function openFrontCamera(", 1)[1].split("async function ", 1)[0]
    # Garantia de identidade preservada: sem funcionario autorizado nao abre.
    assert "funcionariosPiloto.length" in bloco
    assert "Nenhum funcion" in bloco


def test_contexto_persiste_roster_completo() -> None:
    src = _load()
    # setDevice (portal) grava o objeto inteiro, incluindo `funcionarios`, para
    # que a restauracao offline tenha o roster (nao so o proprio usuario).
    bloco = src.split("function setDevice(data)", 1)[1].split("function ", 1)[0]
    assert "PORTAL_DEVICE_KEY" in bloco
    assert "JSON.stringify(data)" in bloco